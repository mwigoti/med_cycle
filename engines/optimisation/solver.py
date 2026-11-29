"""Pure OR-Tools CP-SAT optimisation and deterministic nearest-source baseline."""

from decimal import Decimal, InvalidOperation, ROUND_DOWN

from ortools.sat.python import cp_model

from . import COST_SCALE, FAIRNESS_SCALE, MODEL_VERSION, OBJECTIVE_METHOD, QUANTITY_SCALE

REQUIRED_CONSTRAINTS = (
    "source_surplus", "destination_unmet_requirement", "commodity_compatibility", "batch_not_expired",
    "minimum_shelf_life", "storage_compatible", "cold_chain_supported", "transport_capacity",
    "receiving_capacity", "country_transfer_permitted", "reserved_stock_excluded", "commitments_respected",
)


def _decimal(value):
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
    return parsed if parsed.is_finite() else Decimal("0")


def _quantity(value):
    """Convert a non-negative quantity to inventory's 0.001 unit integer scale, rounding down."""
    return int((_decimal(value) * QUANTITY_SCALE).to_integral_value(rounding=ROUND_DOWN))


def _decimal_string(scaled, scale=QUANTITY_SCALE):
    return str((Decimal(int(scaled)) / Decimal(scale)).quantize(Decimal("0.001" if scale == QUANTITY_SCALE else "0.0001")))


def _eligible_candidates(snapshot):
    eligible, rejected = [], []
    for candidate in snapshot.get("candidates", []):
        checks = candidate.get("constraints", {})
        failures = [name for name in REQUIRED_CONSTRAINTS if checks.get(name) is not True]
        if failures:
            rejected.append({"candidateId": candidate.get("candidateId"),
                             "sourceFacilityId": candidate.get("sourceFacilityId"),
                             "destinationFacilityId": candidate.get("destinationFacilityId"),
                             "batchId": candidate.get("batchId"),
                             "failedConstraints": failures})
        elif _quantity(candidate.get("eligibleQuantity", 0)) <= 0:
            rejected.append({"candidateId": candidate.get("candidateId"),
                             "failedConstraints": ["source_surplus_quantity_is_zero"]})
        else:
            eligible.append(candidate)
    return eligible, rejected


def _objective_value(solver, expression):
    return int(solver.Value(expression)) if not isinstance(expression, int) else expression


def _solve_lexicographic(model, objectives, max_seconds):
    """Optimize integer objectives in order, fixing each prior optimum."""
    last_solver = None
    final_status = "OPTIMAL"
    for sense, expression in objectives:
        model.ClearObjective()
        if sense == "MAX":
            model.Maximize(expression)
        else:
            model.Minimize(expression)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max_seconds
        solver.parameters.num_search_workers = 1
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if status == cp_model.INFEASIBLE:
                return None, "INFEASIBLE"
            return last_solver, "UNKNOWN"
        value = _objective_value(solver, expression)
        model.Add(expression == value)
        last_solver = solver
        if status == cp_model.FEASIBLE:
            final_status = "FEASIBLE"
            break
    return last_solver, final_status


def _make_allocations(candidates, quantities):
    results = []
    for candidate, scaled_quantity in zip(candidates, quantities):
        if scaled_quantity <= 0:
            continue
        quantity = Decimal(scaled_quantity) / QUANTITY_SCALE
        cost = None
        if candidate.get("costPerUnit") is not None:
            cost = (quantity * _decimal(candidate["costPerUnit"])).quantize(Decimal("0.0001"))
        expiry_days = candidate.get("daysUntilExpiry")
        risk_window = int(candidate.get("expiryRiskWindowDays", 0) or 0)
        expiry_assessment = "EXPIRING_BEFORE_POLICY_WINDOW" if expiry_days is not None and expiry_days <= risk_window else "IN_DATE"
        passed = [name for name in REQUIRED_CONSTRAINTS if candidate.get("constraints", {}).get(name) is True]
        results.append({
            "candidateId": candidate["candidateId"], "sourceFacilityId": candidate["sourceFacilityId"],
            "sourceFacilityName": candidate["sourceFacilityName"],
            "destinationFacilityId": candidate["destinationFacilityId"],
            "destinationFacilityName": candidate["destinationFacilityName"],
            "commodityId": candidate["commodityId"], "commodityCode": candidate["commodityCode"],
            "batchId": candidate["batchId"], "batchNumber": candidate["batchNumber"],
            "recommendedQuantity": _decimal_string(scaled_quantity), "unit": candidate["unit"],
            "sourceSurplus": candidate["sourceSurplus"], "destinationDemand": candidate["destinationDemand"],
            "travelDistanceKm": candidate["travelDistanceKm"], "estimatedTravelTimeMinutes": candidate["travelTimeMinutes"],
            "estimatedTransportCost": str(cost) if cost is not None else None,
            "currencyCode": candidate.get("currencyCode") if cost is not None else None,
            "daysUntilExpiry": expiry_days, "expiryAssessment": expiry_assessment,
            "storageCompatibility": candidate.get("storageAssessment", "COMPATIBLE"),
            "coldChainAssessment": candidate.get("coldChainAssessment", "SUPPORTED"),
            "constraintsPassed": passed, "constraintsFailed": [],
            "expectedShortageCoverage": _decimal_string(scaled_quantity),
            "explanation": candidate.get("explanation") or (
                f"Covers {quantity} {candidate['unit']} of evidenced unmet requirement using eligible surplus; "
                f"{expiry_assessment.lower().replace('_', ' ')} stock is considered after coverage and equity objectives."
            ),
            "routeEstimateId": candidate.get("routeEstimateId"),
            "travelTimeMethod": candidate.get("travelTimeMethod"),
            "modelVersion": MODEL_VERSION,
        })
    return results


def calculate_metrics(allocations, demand_by_destination):
    destination_served = {key: Decimal("0") for key in demand_by_destination}
    total_quantity = Decimal("0")
    distance_qty = Decimal("0")
    time_qty = Decimal("0")
    cost_total = Decimal("0")
    all_costs_present = True
    expiry_quantity = Decimal("0")
    routes = set()
    for row in allocations:
        quantity = Decimal(row["recommendedQuantity"])
        total_quantity += quantity
        destination_served[row["destinationFacilityId"]] = destination_served.get(
            row["destinationFacilityId"], Decimal("0")) + quantity
        distance_qty += quantity * _decimal(row["travelDistanceKm"])
        time_qty += quantity * _decimal(row["estimatedTravelTimeMinutes"])
        if row["estimatedTransportCost"] is None:
            all_costs_present = False
        else:
            cost_total += Decimal(row["estimatedTransportCost"])
        if row["expiryAssessment"] == "EXPIRING_BEFORE_POLICY_WINDOW":
            expiry_quantity += quantity
        routes.add((row["sourceFacilityId"], row["destinationFacilityId"]))
    ratios = []
    for facility_id, demand in demand_by_destination.items():
        demand = Decimal(str(demand))
        if demand > 0:
            ratios.append(float(min(Decimal("1"), destination_served.get(facility_id, Decimal("0")) / demand)))
    fairness = None
    if ratios:
        fairness = (sum(ratios) ** 2 / (len(ratios) * sum(value * value for value in ratios))) if any(ratios) else 0.0
    total_demand = sum((Decimal(str(value)) for value in demand_by_destination.values()), Decimal("0"))
    return {
        "shortageCoverageQuantity": str(total_quantity),
        "shortageCoverageRatio": float(total_quantity / total_demand) if total_demand else None,
        "quantityWeightedDistanceKm": str(distance_qty),
        "quantityWeightedTravelMinutes": str(time_qty),
        "estimatedTransportCost": str(cost_total) if allocations and all_costs_present else None,
        "costCompleteness": 1.0 if allocations and all_costs_present else (0.0 if allocations else None),
        "eligibleStockRecovered": str(total_quantity), "expiryRiskQuantityRecovered": str(expiry_quantity),
        "destinationCoverageJainIndex": round(fairness, 6) if fairness is not None else None,
        "minimumDestinationCoverageRatio": min(ratios) if ratios else None,
        "routesUsed": len(routes),
    }


def solve_optimisation(snapshot, *, max_seconds=20):
    """Solve a frozen, already validated input snapshot with CP-SAT.

    All quantities are modeled as integer thousandths. Objectives are lexicographic,
    avoiding arbitrary weights across unlike units.
    """
    candidates, rejected = _eligible_candidates(snapshot)
    demand = snapshot.get("demandByDestination", {})
    if not candidates:
        return {"solverStatus": "INFEASIBLE", "recommendations": [], "rejectedCandidates": rejected,
                "metrics": calculate_metrics([], demand), "objectiveMethod": OBJECTIVE_METHOD,
                "warnings": list(dict.fromkeys(snapshot.get("warnings", []) +
                                               ["NO_CANDIDATE_PASSED_ALL_HARD_CONSTRAINTS"]))}

    model = cp_model.CpModel()
    variables, used = [], []
    for index, candidate in enumerate(candidates):
        upper = min(_quantity(candidate["eligibleQuantity"]),
                    _quantity(candidate.get("transportCapacity", candidate["eligibleQuantity"])),
                    _quantity(candidate.get("receivingCapacity", candidate["eligibleQuantity"])),
                    _quantity(demand.get(candidate["destinationFacilityId"], candidate["destinationDemand"])))
        x = model.NewIntVar(0, max(0, upper), f"x_{index}")
        y = model.NewBoolVar(f"used_{index}")
        model.Add(x <= max(0, upper) * y)
        model.Add(x >= y)
        variables.append(x)
        used.append(y)

    # Shared source batch stock, receiving capacity, and route vehicle capacity.
    for field in ("batchId", "receivingCapacityGroup", "routeEstimateId"):
        grouped = {}
        for index, candidate in enumerate(candidates):
            key = candidate.get(field)
            if key is not None:
                grouped.setdefault(key, []).append(index)
        for key, indices in grouped.items():
            if field == "batchId":
                limit = _quantity(min((_decimal(candidates[i]["eligibleQuantity"]) for i in indices)))
            elif field == "receivingCapacityGroup":
                receiver = _quantity(min((_decimal(candidates[i].get("receivingCapacity", 0)) for i in indices)))
                limit = receiver
            else:
                limit = _quantity(min((_decimal(candidates[i].get("transportCapacity", 0)) for i in indices)))
            model.Add(sum(variables[i] for i in indices) <= limit)

    # Destination demand is shared across every compatible storage class and route.
    for destination, required in demand.items():
        indices = [i for i, candidate in enumerate(candidates)
                   if candidate["destinationFacilityId"] == destination]
        if indices:
            model.Add(sum(variables[i] for i in indices) <= _quantity(required))

    total_coverage = sum(variables)
    objectives = [("MAX", total_coverage)]

    reachable_destinations = {candidate["destinationFacilityId"] for candidate in candidates}
    positive_destinations = {key: _quantity(value) for key, value in demand.items()
                             if _quantity(value) > 0 and key in reachable_destinations}
    if positive_destinations:
        minimum_ratio = model.NewIntVar(0, FAIRNESS_SCALE, "minimum_destination_coverage")
        for destination, required in positive_destinations.items():
            served = sum(variables[index] for index, candidate in enumerate(candidates)
                         if candidate["destinationFacilityId"] == destination)
            model.Add(minimum_ratio * required <= served * FAIRNESS_SCALE)
        objectives.append(("MAX", minimum_ratio))

    expiry_recovery = sum(variables[i] for i, candidate in enumerate(candidates)
                          if candidate.get("daysUntilExpiry") is not None and
                          int(candidate["daysUntilExpiry"]) <= int(candidate.get("expiryRiskWindowDays", 0)))
    objectives.append(("MAX", expiry_recovery))

    warnings = list(snapshot.get("warnings", []))
    if all(candidate.get("costPerUnit") is not None for candidate in candidates):
        cost = sum(variables[i] * int((_decimal(candidate["costPerUnit"]) * COST_SCALE).to_integral_value())
                   for i, candidate in enumerate(candidates))
        objectives.append(("MIN", cost))
    else:
        warnings.append("COST_OBJECTIVE_SKIPPED_MISSING_ROUTE_COST")

    distance = sum(variables[i] * int((_decimal(candidate["travelDistanceKm"]) * 1000).to_integral_value())
                   for i, candidate in enumerate(candidates))
    travel_time = sum(variables[i] * int(_decimal(candidate["travelTimeMinutes"]).to_integral_value())
                      for i, candidate in enumerate(candidates))
    objectives.extend([("MIN", distance), ("MIN", travel_time), ("MIN", sum(used))])
    solver, status = _solve_lexicographic(model, objectives, max_seconds)
    if solver is None:
        return {"solverStatus": status, "recommendations": [], "rejectedCandidates": rejected,
                "metrics": calculate_metrics([], demand), "objectiveMethod": OBJECTIVE_METHOD,
                "warnings": list(dict.fromkeys(warnings))}
    allocations = _make_allocations(candidates, [solver.Value(variable) for variable in variables])
    if status == "UNKNOWN":
        warnings.append("SOLVER_STOPPED_BEFORE_OBJECTIVES_COMPLETED")
    return {"solverStatus": status, "recommendations": allocations, "rejectedCandidates": rejected,
            "metrics": calculate_metrics(allocations, demand), "objectiveMethod": OBJECTIVE_METHOD,
            "modelVersion": MODEL_VERSION, "warnings": list(dict.fromkeys(warnings))}


def nearest_surplus_baseline(snapshot):
    """Allocate eligible stock to each need from its nearest feasible surplus batch."""
    candidates, rejected = _eligible_candidates(snapshot)
    demand = {key: _quantity(value) for key, value in snapshot.get("demandByDestination", {}).items()}
    supply = {}
    route_caps = {}
    receiver_caps = {}
    for candidate in candidates:
        supply[candidate["batchId"]] = min(supply.get(candidate["batchId"], _quantity(candidate["eligibleQuantity"])),
                                           _quantity(candidate["eligibleQuantity"]))
        route_caps[candidate["routeEstimateId"]] = min(
            route_caps.get(candidate["routeEstimateId"], _quantity(candidate["transportCapacity"])),
            _quantity(candidate["transportCapacity"]))
        receiving_group = candidate.get("receivingCapacityGroup", candidate["destinationFacilityId"])
        receiver_caps[receiving_group] = min(
            receiver_caps.get(receiving_group, _quantity(candidate["receivingCapacity"])),
            _quantity(candidate["receivingCapacity"]))
    allocations = []
    for destination in sorted(demand):
        options = [candidate for candidate in candidates if candidate["destinationFacilityId"] == destination]
        options.sort(key=lambda row: (_decimal(row["travelDistanceKm"]), row.get("daysUntilExpiry") or 10**9,
                                      row["sourceFacilityId"], row["batchId"]))
        for candidate in options:
            quantity = min(demand[destination], supply[candidate["batchId"]],
                           route_caps[candidate["routeEstimateId"]],
                           receiver_caps[candidate.get("receivingCapacityGroup", destination)])
            if quantity <= 0:
                continue
            candidate_copy = dict(candidate)
            candidate_copy["eligibleQuantity"] = _decimal_string(quantity)
            allocations.append((candidate_copy, quantity))
            demand[destination] -= quantity
            supply[candidate["batchId"]] -= quantity
            route_caps[candidate["routeEstimateId"]] -= quantity
            receiver_caps[candidate.get("receivingCapacityGroup", destination)] -= quantity
            if demand[destination] <= 0:
                break
    recommendations = _make_allocations([row for row, _ in allocations], [qty for _, qty in allocations])
    return {"solverStatus": "BASELINE", "recommendations": recommendations,
            "rejectedCandidates": rejected,
            "metrics": calculate_metrics(recommendations, snapshot.get("demandByDestination", {})),
            "method": "NEAREST_FEASIBLE_SURPLUS_FACILITY_FEFO_TIEBREAK"}


def compare_optimisation_to_baseline(snapshot, optimisation_result):
    baseline = nearest_surplus_baseline(snapshot)
    optimised = optimisation_result["metrics"]
    base = baseline["metrics"]
    differences = {}
    for field in ("shortageCoverageQuantity", "quantityWeightedDistanceKm", "quantityWeightedTravelMinutes",
                  "eligibleStockRecovered", "expiryRiskQuantityRecovered"):
        differences[field] = str((Decimal(str(optimised[field] or 0)) - Decimal(str(base[field] or 0))).quantize(
            Decimal("0.001")))
    differences["estimatedTransportCost"] = (
        str((Decimal(str(optimised["estimatedTransportCost"])) -
             Decimal(str(base["estimatedTransportCost"]))).quantize(Decimal("0.0001")))
        if optimised["estimatedTransportCost"] is not None and base["estimatedTransportCost"] is not None else None
    )
    differences["destinationCoverageJainIndex"] = (
        optimised["destinationCoverageJainIndex"] - base["destinationCoverageJainIndex"]
        if optimised["destinationCoverageJainIndex"] is not None and base["destinationCoverageJainIndex"] is not None
        else None
    )
    return {"baseline": baseline["metrics"], "optimised": optimised, "difference": differences,
            "baselineMethod": baseline["method"]}
