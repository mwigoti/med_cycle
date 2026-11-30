"""Deterministic what-if calculations over immutable, JSON-safe input snapshots."""

MODEL_VERSION = "medcycle-simulation-v1"
SUPPORTED_SCENARIOS = {
    "DISEASE_DEMAND", "ROUTE_INACCESSIBLE", "SUPPLIER_DELAY", "COLD_CHAIN_FAILURE",
    "UNEXPECTED_DEPLETION", "COMBINED",
}


def run_simulation(snapshot, scenario_type, parameters):
    if scenario_type not in SUPPORTED_SCENARIOS:
        raise ValueError("Unsupported scenario type")
    baseline_rows = [dict(row) for row in snapshot.get("facility_commodities", [])]
    scenario_rows = [dict(row) for row in baseline_rows]
    disruptions = parameters.get("disruptions", []) if scenario_type == "COMBINED" else [scenario_type]
    disruptions = set(disruptions)
    if not disruptions.issubset(SUPPORTED_SCENARIOS - {"COMBINED"}):
        raise ValueError("Combined scenarios contain an unsupported disruption")

    for row in scenario_rows:
        demand = float(row.get("daily_demand", 0)) * int(snapshot.get("horizon_days", 30))
        stock = float(row.get("available_stock", 0))
        incoming = float(row.get("expected_inbound", 0))
        expiry = float(row.get("expiry_risk_quantity", 0))
        if "DISEASE_DEMAND" in disruptions:
            demand *= max(0.0, 1 + float(parameters.get("demand_increase_percent", 25)) / 100)
        if "SUPPLIER_DELAY" in disruptions:
            delay_days = max(0, int(parameters.get("delay_days", 14)))
            incoming *= max(0.0, 1 - delay_days / max(1, int(snapshot.get("horizon_days", 30))))
        if "COLD_CHAIN_FAILURE" in disruptions and row.get("cold_chain_required"):
            failure_pct = min(100.0, max(0.0, float(parameters.get("cold_chain_loss_percent", 100))))
            expiry += stock * failure_pct / 100
            stock *= 1 - failure_pct / 100
        if "UNEXPECTED_DEPLETION" in disruptions:
            depletion_pct = min(100.0, max(0.0, float(parameters.get("depletion_percent", 30))))
            stock *= 1 - depletion_pct / 100

        accessible = bool(row.get("route_accessible", True))
        if "ROUTE_INACCESSIBLE" in disruptions:
            inaccessible_ids = set(parameters.get("facilityIds", []))
            if not inaccessible_ids or str(row.get("facility_id")) in inaccessible_ids:
                accessible = False
        route_accessibility = ("BLOCKED" if not accessible else
                               row.get("route_accessibility", "ACCESSIBLE"))
        effective_supply = stock + (incoming if accessible else 0)
        shortage = max(0.0, demand - effective_supply)
        redistribution = max(0.0, effective_supply - demand)
        row.update({
            "demand": round(demand, 3), "available_stock": round(stock, 3), "expected_inbound": round(incoming, 3),
            "shortage": round(shortage, 3), "unmet_demand": round(shortage, 3),
            "expiry_risk_quantity": round(expiry, 3), "redistribution_requirement": round(shortage, 3),
            "transport_cost": round(float(row.get("transport_cost_per_unit", 0)) * redistribution, 2),
            "route_accessible": accessible, "route_accessibility": route_accessibility,
        })

    for row in baseline_rows:
        demand = float(row.get("daily_demand", 0)) * int(snapshot.get("horizon_days", 30))
        supply = float(row.get("available_stock", 0)) + float(row.get("expected_inbound", 0))
        row.update({"demand": round(demand, 3), "shortage": round(max(0.0, demand - supply), 3),
                    "unmet_demand": round(max(0.0, demand - supply), 3),
                    "expiry_risk_quantity": float(row.get("expiry_risk_quantity", 0)),
                    "redistribution_requirement": round(max(0.0, demand - supply), 3),
                    "transport_cost": round(float(row.get("transport_cost_per_unit", 0)) * max(0.0, demand - supply), 2),
                    "route_accessible": bool(row.get("route_accessible", True)),
                    "route_accessibility": row.get("route_accessibility", "ACCESSIBLE")})

    def summarize(rows):
        facilities = {}
        geographic = {}
        for row in rows:
            facility_id = str(row["facility_id"])
            area_id = str(row.get("administrative_area_id") or "unassigned")
            summary = {key: row[key] for key in ("demand", "shortage", "unmet_demand", "expiry_risk_quantity",
                                                   "redistribution_requirement", "transport_cost", "route_accessible",
                                                   "route_accessibility")}
            summary.update({"facility_id": facility_id, "facility_name": row.get("facility_name"),
                            "commodity_id": str(row["commodity_id"]), "commodity_name": row.get("commodity_name"),
                            "unit": row.get("unit"), "priority": round(row["shortage"] + row["expiry_risk_quantity"], 3)})
            facilities.setdefault(facility_id, {"facility_id": facility_id, "facility_name": row.get("facility_name"),
                                                 "administrative_area_id": area_id, "commodities": []})["commodities"].append(summary)
            geo = geographic.setdefault(area_id, {"administrative_area_id": area_id, "facilities": set(),
                "unmet_demand": 0.0, "expiry_risk": 0.0, "redistribution_requirement": 0.0,
                "transport_cost": 0.0, "inaccessible_facility_commodities": 0})
            geo["facilities"].add(facility_id)
            geo["unmet_demand"] += row["unmet_demand"]
            geo["expiry_risk"] += row["expiry_risk_quantity"]
            geo["redistribution_requirement"] += row["redistribution_requirement"]
            geo["transport_cost"] += row["transport_cost"]
            geo["inaccessible_facility_commodities"] += int(not row["route_accessible"])
            unit = row.get("unit") or "unspecified"
            unit_metrics = geo.setdefault("quantities_by_unit", {}).setdefault(unit, {
                "unmet_demand": 0.0, "expiry_risk": 0.0, "redistribution_requirement": 0.0,
            })
            unit_metrics["unmet_demand"] += row["unmet_demand"]
            unit_metrics["expiry_risk"] += row["expiry_risk_quantity"]
            unit_metrics["redistribution_requirement"] += row["redistribution_requirement"]
        for geo in geographic.values():
            geo["facility_count"] = len(geo.pop("facilities"))
            geo["quantity_unit_basis"] = "Use quantities_by_unit when commodities have different units."
            for key in ("unmet_demand", "expiry_risk", "redistribution_requirement", "transport_cost"):
                geo[key] = round(geo[key], 3)
            for unit_metrics in geo["quantities_by_unit"].values():
                for key in unit_metrics:
                    unit_metrics[key] = round(unit_metrics[key], 3)
        shortages = sum(row["shortage"] > 0 for row in rows)
        quantities_by_unit = {}
        for row in rows:
            unit = row.get("unit") or "unspecified"
            values = quantities_by_unit.setdefault(unit, {"estimated_unmet_demand": 0.0, "expiry_risk": 0.0,
                                                          "redistribution_requirements": 0.0})
            values["estimated_unmet_demand"] += row["unmet_demand"]
            values["expiry_risk"] += row["expiry_risk_quantity"]
            values["redistribution_requirements"] += row["redistribution_requirement"]
        return {
            "metrics": {
                "facilities_affected": sum(any(c["shortage"] > 0 or c["expiry_risk_quantity"] > 0
                                               or not c["route_accessible"] for c in f["commodities"])
                                            for f in facilities.values()),
                "commodity_shortages": shortages,
                "estimated_unmet_demand": round(sum(row["unmet_demand"] for row in rows), 3),
                "expiry_risk": round(sum(row["expiry_risk_quantity"] for row in rows), 3),
                "redistribution_requirements": round(sum(row["redistribution_requirement"] for row in rows), 3),
                "transport_cost": round(sum(row["transport_cost"] for row in rows), 2),
                "inaccessible_routes": sum(not row["route_accessible"] for row in rows),
                "unknown_route_accessibility": sum(row["route_accessibility"] == "UNKNOWN" for row in rows),
                "priority_changes": 0,
                "quantity_unit_basis": "Totals may combine commodity units; use quantities_by_unit for comparable quantities.",
                "quantities_by_unit": quantities_by_unit,
            },
            "facility_summaries": sorted(facilities.values(), key=lambda value: value["facility_name"] or ""),
            "geographic_summaries": sorted(geographic.values(), key=lambda value: value["administrative_area_id"]),
        }

    baseline = summarize(baseline_rows)
    scenario = summarize(scenario_rows)
    def priorities(summary):
        return {(str(facility["facility_id"]), str(item["commodity_id"])): item["priority"]
                for facility in summary["facility_summaries"] for item in facility["commodities"]}
    baseline_priorities, scenario_priorities = priorities(baseline), priorities(scenario)
    scenario["metrics"]["priority_changes"] = sum(
        baseline_priorities.get(key, 0) != scenario_priorities.get(key, 0)
        for key in set(baseline_priorities) | set(scenario_priorities)
    )
    return {"model_version": MODEL_VERSION, "illustrative_estimates": True, "baseline": baseline,
            "scenario": scenario, "change": {key: round(scenario["metrics"][key] - value, 3)
                                               for key, value in baseline["metrics"].items()}}
