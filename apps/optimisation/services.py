from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_DOWN
import uuid

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.capacity.models import StorageCapacity
from apps.facilities.models import Facility
from apps.forecasting.models import StockoutPeriod
from apps.geography.models import AdministrativeArea
from apps.inventory.models import (CommodityCompatibility, ConsumptionObservation, InventoryBatch,
                                   StorageRequirement)
from apps.optimisation.models import (CountryTransferPolicy, InventoryCommitment, OptimisationRun,
                                      Recommendation, RouteEstimate)
from engines.optimisation import MODEL_VERSION, OBJECTIVE_METHOD
from engines.optimisation.solver import compare_optimisation_to_baseline, solve_optimisation


def descendant_area_ids(area_id):
    if not area_id:
        return []
    result, frontier = [area_id], [area_id]
    while frontier:
        children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        result.extend(children)
        frontier = children
    return result


def effective_transfer_policy(country_id, commodity_id):
    return (CountryTransferPolicy.objects.select_for_update(of=("self",)).filter(
                country_id=country_id, commodity_id=commodity_id,
                                                 is_active=True).first()
            or CountryTransferPolicy.objects.select_for_update(of=("self",)).filter(
                                                    country_id=country_id, commodity__isnull=True,
                                                    is_active=True).first())


def _d(value):
    return Decimal(str(value or 0))


def _consumption_rate(facility_id, commodity_id, as_of, *, lookback_days=90, minimum_days=7):
    start = as_of - timedelta(days=lookback_days)
    observations = list(ConsumptionObservation.objects.filter(
        facility_id=facility_id, commodity_id=commodity_id, interval_start__gte=start, interval_end__lte=as_of,
    ).select_related("provenance").order_by("interval_start", "interval_end"))
    stockouts = list(StockoutPeriod.objects.filter(
        facility_id=facility_id, commodity_id=commodity_id, starts_on__lte=as_of,
    ).filter(Q(ends_on__isnull=True) | Q(ends_on__gt=start)))
    eligible = [row for row in observations if not any(
        row.interval_start < (outage.ends_on or (as_of + timedelta(days=1))) and
        row.interval_end > outage.starts_on for outage in stockouts
    )]
    ordered = sorted(eligible, key=lambda row: (row.interval_start, row.interval_end))
    if any(current.interval_start < previous.interval_end for previous, current in zip(ordered, ordered[1:])):
        return {"status": "MISSING", "dailyRate": None, "observedDays": 0,
                "provenanceIds": [str(row.provenance_id) for row in eligible],
                "provenanceOrigins": [row.provenance.origin for row in eligible],
                "warning": "OVERLAPPING_CONSUMPTION_PERIODS"}
    observed_days = sum((row.interval_end - row.interval_start).days for row in eligible)
    if observed_days < minimum_days:
        return {"status": "MISSING", "dailyRate": None, "observedDays": observed_days,
                "provenanceIds": [str(row.provenance_id) for row in eligible],
                "provenanceOrigins": [row.provenance.origin for row in eligible]}
    total = sum((row.quantity_consumed for row in eligible), Decimal("0"))
    return {"status": "ZERO" if total == 0 else "AVAILABLE", "dailyRate": total / observed_days,
            "observedDays": observed_days, "provenanceIds": [str(row.provenance_id) for row in eligible],
            "provenanceOrigins": [row.provenance.origin for row in eligible]}


def _available_by_facility(facility_ids, commodity_id, as_of):
    grouped = defaultdict(lambda: Decimal("0"))
    batches = InventoryBatch.objects.filter(
        facility_id__in=facility_ids, commodity_id=commodity_id, unit__isnull=False,
        storage_condition=InventoryBatch.StorageCondition.COMPLIANT,
    ).filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=as_of)).select_related("provenance")
    for batch in batches:
        if batch.expiry_date is None or batch.unit != batch.commodity.unit_of_measure:
            continue
        grouped[batch.facility_id] += max(Decimal("0"), batch.on_hand_quantity - batch.reserved_quantity)
    return grouped


def _effective_storage_requirement(commodity, as_of, batch_requirement=None):
    requirement = batch_requirement if batch_requirement and batch_requirement.is_active else None
    if requirement is None:
        requirement = StorageRequirement.objects.filter(
            commodity=commodity, is_active=True,
        ).filter(Q(valid_from__isnull=True) | Q(valid_from__lte=as_of)).filter(
            Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)
        ).order_by("-valid_from", "-created_at").first()
    if requirement:
        minimum = requirement.temperature_min_c if requirement.temperature_min_c is not None else commodity.temperature_min_c
        maximum = requirement.temperature_max_c if requirement.temperature_max_c is not None else commodity.temperature_max_c
        cold = requirement.cold_chain_required or commodity.cold_chain_required
        conditions = (requirement.storage_conditions or commodity.storage_conditions or "").strip().upper()
    else:
        minimum, maximum, cold = commodity.temperature_min_c, commodity.temperature_max_c, commodity.cold_chain_required
        conditions = (commodity.storage_conditions or "").strip().upper()
    if "FROZEN" in conditions or (maximum is not None and maximum <= Decimal("-15")):
        storage_type = StorageCapacity.StorageType.FROZEN
    elif cold or "COLD" in conditions or (maximum is not None and maximum <= Decimal("8")):
        storage_type = StorageCapacity.StorageType.COLD
    elif "SECURE" in conditions:
        storage_type = StorageCapacity.StorageType.SECURE
    elif not conditions or any(term in conditions for term in ("AMBIENT", "ROOM TEMPERATURE", "DRY")):
        storage_type = StorageCapacity.StorageType.AMBIENT
    else:
        storage_type = None
    return {"requirement": requirement, "minimum": minimum, "maximum": maximum,
            "coldChain": cold, "storageType": storage_type, "conditions": conditions}


def _destination_storage(facility_id, required, as_of, max_age_days=90):
    if required["storageType"] is None:
        return {"compatible": False, "capacity": Decimal("0"), "reason": "STORAGE_CONDITION_NOT_CLASSIFIED",
                "provenanceIds": [], "provenanceOrigins": []}
    rows = StorageCapacity.objects.select_for_update().filter(
        facility_id=facility_id, reporting_period__end_date__lte=as_of,
        reporting_period__end_date__gte=as_of - timedelta(days=max_age_days),
        storage_type=required["storageType"],
    ).select_related("reporting_period", "provenance").order_by("-reporting_period__end_date")
    latest_period = rows.values_list("reporting_period__end_date", flat=True).first()
    if latest_period is None:
        return {"compatible": False, "capacity": Decimal("0"), "reason": "RECEIVING_STORAGE_CAPACITY_NOT_REPORTED",
                "provenanceIds": [], "provenanceOrigins": []}
    rows = list(rows.filter(reporting_period__end_date=latest_period))
    capacity = Decimal("0")
    compatible = False
    provenance_ids, provenance_origins = [], []
    for row in rows:
        if row.unit == "" or row.capacity_quantity is None or row.occupied_quantity is None:
            continue
        # Capacity must be in the same unit as the inventory; no volume-to-pack conversion is invented.
        if required.get("unit") != row.unit:
            continue
        lower_ok = required["minimum"] is None or (row.temperature_min_c is not None and
                                                   row.temperature_min_c >= required["minimum"])
        upper_ok = required["maximum"] is None or (row.temperature_max_c is not None and
                                                   row.temperature_max_c <= required["maximum"])
        if not lower_ok or not upper_ok:
            continue
        compatible = True
        capacity += max(Decimal("0"), row.capacity_quantity - row.occupied_quantity)
        provenance_ids.append(str(row.provenance_id))
        provenance_origins.append(row.provenance.origin)
    reason = "COMPATIBLE" if compatible else "NO_MATCHING_STORAGE_UNIT_OR_TEMPERATURE"
    return {"compatible": compatible, "capacity": capacity, "reason": reason,
            "provenanceIds": list(dict.fromkeys(provenance_ids)),
            "provenanceOrigins": list(dict.fromkeys(provenance_origins))}


def _commitment_totals(facility_ids, commodity_id, as_of, horizon_end):
    rows = InventoryCommitment.objects.select_for_update(of=("self",)).filter(
        facility_id__in=facility_ids, commodity_id=commodity_id, status=InventoryCommitment.Status.ACTIVE,
    ).filter(Q(due_date__isnull=True) | Q(due_date__lte=horizon_end)).select_related("provenance")
    inbound = defaultdict(lambda: Decimal("0"))
    outbound = defaultdict(lambda: Decimal("0"))
    outbound_batch = defaultdict(lambda: Decimal("0"))
    provenance_ids, provenance_origins = [], []
    for row in rows:
        if row.unit != row.commodity.unit_of_measure:
            continue
        if row.direction == InventoryCommitment.Direction.INBOUND:
            inbound[row.facility_id] += row.quantity
        else:
            outbound[row.facility_id] += row.quantity
            outbound_batch[row.batch_id] += row.quantity
        provenance_ids.append(str(row.provenance_id))
        provenance_origins.append(row.provenance.origin)
    return inbound, outbound, outbound_batch, provenance_ids, provenance_origins


def _area_permitted(policy, origin, destination):
    if origin.country_id != destination.country_id:
        return False
    if origin.administrative_area_id == destination.administrative_area_id:
        return True
    return policy.allow_cross_admin_area


def _build_candidates(run):
    as_of = run.as_of
    policy = effective_transfer_policy(run.country_id, run.commodity_id)
    assumptions = {
        "sourceSafetyStockDays": policy.source_safety_stock_days if policy else None,
        "destinationTargetStockDays": policy.destination_target_stock_days if policy else None,
        "minimumRemainingShelfLifeDays": policy.minimum_remaining_shelf_life_days if policy else None,
        "expiryRiskWindowDays": policy.expiry_risk_window_days if policy else None,
        "receivingCapacityMaxAgeDays": policy.receiving_capacity_max_age_days if policy else 90,
        "countryTransferPolicyId": str(policy.pk) if policy else None,
        "allowCrossAdminArea": policy.allow_cross_admin_area if policy else None,
        "planningHorizonDays": run.planning_horizon_days,
        "objectiveMethod": OBJECTIVE_METHOD,
        "quantityPrecision": "0.001",
        "approvalRequired": True,
        "automaticExecution": False,
    }
    warnings = []
    if policy is None or not policy.allow_in_country_transfers:
        warnings.append("COUNTRY_TRANSFER_POLICY_MISSING_OR_MOVEMENT_NOT_PERMITTED")
    facilities = Facility.objects.filter(country=run.country, is_active=True).select_related(
        "administrative_area", "country",
    ).order_by("name")
    if run.administrative_area_scope_id:
        facilities = facilities.filter(administrative_area_id__in=descendant_area_ids(run.administrative_area_scope_id))
    facilities = list(facilities)
    facility_map = {row.pk: row for row in facilities}
    facility_ids = list(facility_map)
    commodity = run.commodity
    batches = list(InventoryBatch.objects.select_for_update(of=("self",)).filter(
        facility_id__in=facility_ids, commodity=commodity, unit=commodity.unit_of_measure,
        storage_condition=InventoryBatch.StorageCondition.COMPLIANT,
    ).filter(Q(expiry_date__isnull=False) & Q(expiry_date__gte=as_of)).select_related(
        "facility", "commodity", "provenance", "storage_requirement",
    ).order_by("expiry_date", "received_at", "created_at"))
    batches_by_facility = defaultdict(list)
    for batch in batches:
        batches_by_facility[batch.facility_id].append(batch)

    horizon_end = as_of + timedelta(days=run.planning_horizon_days)
    inbound, outbound, outbound_batch, commitment_provenance_ids, commitment_origins = _commitment_totals(
        facility_ids, run.commodity_id, as_of, horizon_end)
    current_available = _available_by_facility(facility_ids, run.commodity_id, as_of)
    rates = {facility_id: _consumption_rate(facility_id, run.commodity_id, as_of) for facility_id in facility_ids}
    source_surplus, demand = {}, {}
    for facility_id in facility_ids:
        rate = rates[facility_id]
        if rate.get("warning"):
            warnings.append(f"{rate['warning']}:{facility_id}")
        if rate["dailyRate"] is None:
            warnings.append(f"CONSUMPTION_DATA_MISSING:{facility_id}")
            source_surplus[facility_id] = Decimal("0")
            demand[facility_id] = Decimal("0")
            continue
        if not policy:
            source_surplus[facility_id] = Decimal("0")
            demand[facility_id] = Decimal("0")
            continue
        facility_stock = current_available[facility_id]
        safety_stock = rate["dailyRate"] * policy.source_safety_stock_days
        source_surplus[facility_id] = max(Decimal("0"), facility_stock - outbound[facility_id] - safety_stock)
        requirement = rate["dailyRate"] * policy.destination_target_stock_days
        demand[facility_id] = max(Decimal("0"), requirement - facility_stock - inbound[facility_id])

    # Allocate each source's proven surplus to its batches in FEFO order.
    eligible_batch_supply = {}
    for facility_id, stock_batches in batches_by_facility.items():
        remaining = source_surplus.get(facility_id, Decimal("0"))
        for batch in stock_batches:
            free = max(Decimal("0"), batch.available_quantity - outbound_batch[batch.pk])
            allocated = min(free, remaining)
            eligible_batch_supply[batch.pk] = allocated
            remaining -= allocated

    stock_commodity_ids = defaultdict(set)
    for batch in InventoryBatch.objects.filter(facility_id__in=facility_ids).exclude(
        storage_condition=InventoryBatch.StorageCondition.COMPROMISED
    ).values_list("facility_id", "commodity_id"):
        stock_commodity_ids[batch[0]].add(batch[1])
    routes = RouteEstimate.objects.select_for_update(of=("self",)).filter(
        origin_id__in=facility_ids, destination_id__in=facility_ids, commodity=commodity, is_active=True,
        valid_from__lte=as_of,
    ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)).select_related(
        "origin", "origin__country", "origin__administrative_area", "destination",
        "destination__administrative_area", "commodity", "provenance",
    ).order_by("origin_id", "destination_id", "-valid_from", "-created_at")
    route_map = {}
    for route in routes:
        # Most recently effective estimate is used for each directed pair.
        route_map.setdefault((route.origin_id, route.destination_id), route)
    destination_facility_ids = [facility_id for facility_id in facility_ids if demand.get(facility_id, 0) > 0]
    candidates = []
    provenance_ids = set(commitment_provenance_ids)
    provenance_origins = set(commitment_origins)
    for rate in rates.values():
        provenance_ids.update(rate.get("provenanceIds", []))
        provenance_origins.update(rate.get("provenanceOrigins", []))
    for source_id, stock_batches in batches_by_facility.items():
        source = facility_map[source_id]
        remaining_source = source_surplus.get(source_id, Decimal("0"))
        for batch in stock_batches:
            batch_surplus = eligible_batch_supply.get(batch.pk, Decimal("0"))
            if batch_surplus <= 0 or remaining_source <= 0:
                continue
            remaining_source -= batch_surplus
            provenance_ids.add(str(batch.provenance_id))
            provenance_origins.add(batch.provenance.origin)
            for destination_id in destination_facility_ids:
                if source_id == destination_id:
                    continue
                destination = facility_map[destination_id]
                route = route_map.get((source_id, destination_id))
                days_until_expiry = (batch.expiry_date - as_of).days
                batch_storage = _effective_storage_requirement(commodity, as_of, batch.storage_requirement)
                batch_storage["unit"] = commodity.unit_of_measure
                destination_capacity = _destination_storage(
                    destination_id, batch_storage, as_of,
                    policy.receiving_capacity_max_age_days if policy else 90,
                )
                provenance_ids.update(destination_capacity.get("provenanceIds", []))
                provenance_origins.update(destination_capacity.get("provenanceOrigins", []))
                compatible = not CommodityCompatibility.objects.filter(
                    commodity=commodity, is_compatible=False,
                    compatible_commodity_id__in=stock_commodity_ids[destination_id],
                ).exists() and not CommodityCompatibility.objects.filter(
                    compatible_commodity=commodity, is_compatible=False,
                    commodity_id__in=stock_commodity_ids[destination_id],
                ).exists()
                storage_compatible = destination_capacity["compatible"]
                transport_cold_chain = bool(route and (
                    route.supports_frozen if batch_storage["storageType"] == StorageCapacity.StorageType.FROZEN
                    else route.supports_cold_chain))
                cold_supported = (not batch_storage["coldChain"] or
                                  (transport_cold_chain and destination_capacity["compatible"]))
                route_ok = bool(route and route.capacity_unit == commodity.unit_of_measure and route.transport_capacity > 0 and
                            route.distance_km is not None and route.travel_time_minutes is not None)
                country_allowed = bool(policy and policy.allow_in_country_transfers and
                                       source.country_id == destination.country_id == run.country_id and
                                       _area_permitted(policy, source, destination))
                constraints = {
                    "source_surplus": batch_surplus > 0,
                    "destination_unmet_requirement": demand[destination_id] > 0,
                    "commodity_compatibility": compatible,
                    "batch_not_expired": days_until_expiry >= 0,
                    "minimum_shelf_life": bool(policy and days_until_expiry >= policy.minimum_remaining_shelf_life_days),
                    "storage_compatible": storage_compatible,
                    "cold_chain_supported": cold_supported,
                    "transport_capacity": route_ok,
                    "receiving_capacity": destination_capacity["capacity"] > 0,
                    "country_transfer_permitted": country_allowed,
                    "reserved_stock_excluded": batch.available_quantity >= 0,
                    "commitments_respected": batch.available_quantity - outbound_batch[batch.pk] >= batch_surplus,
                }
                if not route:
                    candidates.append({
                        "candidateId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{batch.pk}:{destination_id}:NO_ROUTE")),
                        "sourceFacilityId": str(source_id), "sourceFacilityName": source.name,
                        "destinationFacilityId": str(destination_id), "destinationFacilityName": destination.name,
                        "batchId": str(batch.pk), "batchNumber": batch.lot_number,
                        "eligibleQuantity": str(batch_surplus), "sourceSurplus": str(source_surplus[source_id]),
                        "destinationDemand": str(demand[destination_id]), "constraints": constraints,
                    })
                    continue  # a missing sourced route fails transport/cold-chain evidence explicitly
                if route.provenance_id:
                    provenance_ids.add(str(route.provenance_id))
                    provenance_origins.add(route.provenance.origin)
                if route.transport_cost_per_unit is not None and route.currency_code != run.country.currency_code:
                    warnings.append(f"ROUTE_COST_CURRENCY_UNVERIFIED:{route.pk}")
                candidates.append({
                    "candidateId": str(uuid.uuid5(uuid.NAMESPACE_URL,
                        f"{batch.pk}:{destination_id}:{route.pk}")),
                    "sourceFacilityId": str(source_id), "sourceFacilityName": source.name,
                    "destinationFacilityId": str(destination_id), "destinationFacilityName": destination.name,
                    "commodityId": str(commodity.pk), "commodityCode": commodity.code,
                    "batchId": str(batch.pk), "batchNumber": batch.lot_number,
                    "eligibleQuantity": str(batch_surplus), "sourceSurplus": str(source_surplus[source_id]),
                    "destinationDemand": str(demand[destination_id]),
                    "receivingCapacity": str(destination_capacity["capacity"]),
                    "receivingCapacityGroup": f"{destination_id}:{batch_storage['storageType']}",
                    "transportCapacity": str(route.transport_capacity), "unit": commodity.unit_of_measure,
                    "routeEstimateId": str(route.pk), "travelDistanceKm": str(route.distance_km),
                    "travelTimeMinutes": route.travel_time_minutes,
                    "costPerUnit": (str(route.transport_cost_per_unit)
                                    if route.transport_cost_per_unit is not None and
                                    route.currency_code == run.country.currency_code else None),
                    "currencyCode": (route.currency_code if route.transport_cost_per_unit is not None and
                                     route.currency_code == run.country.currency_code else None),
                    "daysUntilExpiry": days_until_expiry, "expiryRiskWindowDays": policy.expiry_risk_window_days if policy else 0,
                    "storageAssessment": "COMPATIBLE" if storage_compatible else destination_capacity["reason"],
                    "coldChainAssessment": "SUPPORTED" if cold_supported else "NOT_SUPPORTED",
                    "travelTimeMethod": route.travel_time_method or route.method,
                    "constraints": constraints,
                    "explanation": (f"Sourced eligible batch {batch.lot_number} covers up to {demand[destination_id]} "
                                   f"{commodity.unit_of_measure} of evidenced unmet requirement at {destination.name}; "
                                   "the proposal remains subject to independent approval and live revalidation."),
                })
    if "SIMULATED" in provenance_origins:
        warnings.append("SIMULATED_INPUTS_INCLUDED_NOT_OPERATIONAL_RECOMMENDATIONS")
    return {"candidates": candidates, "demandByDestination": {str(key): str(value) for key, value in demand.items()},
            "warnings": list(dict.fromkeys(warnings)), "provenanceIds": sorted(provenance_ids),
            "provenanceOrigins": sorted(provenance_origins),
            "facilityCount": len(facilities), "batchCount": len(batches), "sourceSurplusByFacility": {
                str(key): str(value) for key, value in source_surplus.items()},
            "demandRateStatusByFacility": {str(key): value["status"] for key, value in rates.items()},
            "demandRateInputsByFacility": {str(key): {
                "status": value["status"],
                "dailyRate": str(value["dailyRate"]) if value["dailyRate"] is not None else None,
                "observedDays": value["observedDays"], "provenanceIds": value["provenanceIds"],
            } for key, value in rates.items()},
            "dataCutoff": timezone.now().isoformat(), "assumptions": assumptions}


def _persist_recommendations(run, records):
    bulk = []
    routes = {str(route.pk): route for route in RouteEstimate.objects.filter(
        pk__in=[row.get("routeEstimateId") for row in records])}
    batches = {str(batch.pk): batch for batch in InventoryBatch.objects.filter(
        pk__in=[row["batchId"] for row in records])}
    facilities = {str(facility.pk): facility for facility in Facility.objects.filter(
        pk__in={row["sourceFacilityId"] for row in records} | {row["destinationFacilityId"] for row in records})}
    for row in records:
        bulk.append(Recommendation(
            run=run, country=run.country,
            source_facility=facilities[row["sourceFacilityId"]],
            destination_facility=facilities[row["destinationFacilityId"]],
            commodity=run.commodity, batch=batches[row["batchId"]], route_estimate=routes[row["routeEstimateId"]],
            recommended_quantity=Decimal(row["recommendedQuantity"]), unit=row["unit"],
            source_surplus=Decimal(row["sourceSurplus"]), destination_demand=Decimal(row["destinationDemand"]),
            travel_distance_km=Decimal(row["travelDistanceKm"]), travel_time_minutes=row["estimatedTravelTimeMinutes"],
            estimated_transport_cost=Decimal(row["estimatedTransportCost"]) if row["estimatedTransportCost"] else None,
            currency_code=row["currencyCode"] or "", days_until_expiry=row["daysUntilExpiry"],
            expiry_assessment=row["expiryAssessment"], storage_assessment=row["storageCompatibility"],
            cold_chain_assessment=row["coldChainAssessment"], constraints_passed=row["constraintsPassed"],
            constraints_failed=row["constraintsFailed"],
            expected_shortage_coverage=Decimal(row["expectedShortageCoverage"]),
            explanation=row["explanation"], model_version=row["modelVersion"], advisory_only=True,
        ))
    Recommendation.objects.bulk_create(bulk)


def run_optimisation(run_id):
    with transaction.atomic():
        run = OptimisationRun.objects.select_for_update().select_related("country", "commodity").get(pk=run_id)
        if run.status in (OptimisationRun.Status.RUNNING, OptimisationRun.Status.COMPLETED):
            return run
        run.status = OptimisationRun.Status.RUNNING
        run.error_code = ""
        run.error_message = ""
        run.save(update_fields=("status", "error_code", "error_message", "updated_at"))
    with transaction.atomic():
        run = OptimisationRun.objects.select_for_update().select_related("country", "commodity").get(pk=run_id)
        if run.input_snapshot:
            snapshot = run.input_snapshot
        else:
            snapshot = _build_candidates(run)
            # Persist an immutable input snapshot before solving so any retry uses identical inputs.
            run.input_snapshot = snapshot
            run.assumptions = {**run.assumptions, **snapshot["assumptions"]}
            run.input_summary = {key: snapshot[key] for key in (
                "facilityCount", "batchCount", "provenanceIds", "provenanceOrigins", "dataCutoff",
                "demandRateStatusByFacility", "demandRateInputsByFacility", "sourceSurplusByFacility",
            )}
            run.model_version = MODEL_VERSION
            run.objective_method = OBJECTIVE_METHOD
            run.save(update_fields=("input_snapshot", "assumptions", "input_summary", "model_version",
                                    "objective_method", "updated_at"))
    result = solve_optimisation(snapshot)
    with transaction.atomic():
        run = OptimisationRun.objects.select_for_update().get(pk=run_id)
        run.recommendations.all().delete()
        _persist_recommendations(run, result["recommendations"])
        run.status = OptimisationRun.Status.COMPLETED
        run.solver_status = result["solverStatus"]
        run.metrics = result["metrics"]
        run.warnings = result["warnings"]
        run.input_summary["rejectedCandidates"] = result["rejectedCandidates"]
        run.input_summary["eligibleCandidateCount"] = len([row for row in snapshot["candidates"]
                                                            if all(row.get("constraints", {}).get(name) is True
                                                                   for name in (
                                                                       "source_surplus", "destination_unmet_requirement",
                                                                       "commodity_compatibility", "batch_not_expired",
                                                                       "minimum_shelf_life", "storage_compatible",
                                                                       "cold_chain_supported", "transport_capacity",
                                                                       "receiving_capacity", "country_transfer_permitted",
                                                                       "reserved_stock_excluded", "commitments_respected",
                                                                   ))])
        run.generated_at = timezone.now()
        run.completed_at = timezone.now()
        run.save(update_fields=("status", "solver_status", "metrics", "warnings", "generated_at", "completed_at",
                                "input_summary", "updated_at"))
    return run


def fail_optimisation_run(run_id, *, error_code="OPTIMISATION_FAILED", message="Optimisation run failed."):
    OptimisationRun.objects.filter(pk=run_id, status__in=(OptimisationRun.Status.PENDING,
                                                           OptimisationRun.Status.RUNNING)).update(
        status=OptimisationRun.Status.FAILED, error_code=error_code, error_message=message,
        completed_at=timezone.now(),
    )


def compare_run(run):
    comparison = compare_optimisation_to_baseline(run.input_snapshot, {"metrics": run.metrics})
    run.comparison = comparison
    run.save(update_fields=("comparison", "updated_at"))
    return comparison
