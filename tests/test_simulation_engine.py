from copy import deepcopy

from engines.simulation.engine import run_simulation


SYNTHETIC_SNAPSHOT = {
    "horizon_days": 30,
    "facility_commodities": [
        {"facility_id": "facility-1", "facility_name": "Synthetic Clinic A", "administrative_area_id": "area-1",
         "commodity_id": "commodity-1", "commodity_name": "Synthetic medicine", "unit": "dose",
         "available_stock": 60, "daily_demand": 2, "expected_inbound": 0,
         "expiry_risk_quantity": 5, "route_accessible": True, "transport_cost_per_unit": 0.25,
         "cold_chain_required": True},
        {"facility_id": "facility-2", "facility_name": "Synthetic Clinic B", "administrative_area_id": "area-2",
         "commodity_id": "commodity-1", "commodity_name": "Synthetic medicine", "unit": "dose",
         "available_stock": 120, "daily_demand": 2, "expected_inbound": 30,
         "expiry_risk_quantity": 0, "route_accessible": True, "transport_cost_per_unit": 0.25,
         "cold_chain_required": False},
    ],
}


def test_synthetic_disease_scenario_is_deterministic_and_keeps_snapshot_isolated():
    frozen = deepcopy(SYNTHETIC_SNAPSHOT)
    first = run_simulation(SYNTHETIC_SNAPSHOT, "DISEASE_DEMAND", {"demand_increase_percent": 50})
    second = run_simulation(SYNTHETIC_SNAPSHOT, "DISEASE_DEMAND", {"demand_increase_percent": 50})
    assert first == second
    assert SYNTHETIC_SNAPSHOT == frozen
    assert first["scenario"]["metrics"]["estimated_unmet_demand"] == 30


def test_combined_cold_chain_and_route_disruptions_are_reproducible():
    result = run_simulation(SYNTHETIC_SNAPSHOT, "COMBINED", {
        "disruptions": ["COLD_CHAIN_FAILURE", "ROUTE_INACCESSIBLE"],
        "cold_chain_loss_percent": 100,
    })
    assert result["illustrative_estimates"] is True
    assert result["scenario"]["metrics"]["inaccessible_routes"] == 2
    assert result["scenario"]["facility_summaries"][0]["commodities"][0]["expiry_risk_quantity"] == 65
