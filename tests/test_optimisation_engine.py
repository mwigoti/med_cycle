import pytest

from engines.optimisation import MODEL_VERSION, QUANTITY_SCALE
from engines.optimisation.solver import (REQUIRED_CONSTRAINTS, compare_optimisation_to_baseline,
                                         nearest_surplus_baseline, solve_optimisation)


def candidate(candidate_id, *, source="s1", destination="d1", batch="b1", quantity="5.000", distance="10",
              time=60, cost="1.0000", days=120, route="r1", route_cap="10", receiving="10"):
    return {
        "candidateId": candidate_id, "sourceFacilityId": source, "sourceFacilityName": source.upper(),
        "destinationFacilityId": destination, "destinationFacilityName": destination.upper(),
        "commodityId": "c1", "commodityCode": "MED-1", "batchId": batch, "batchNumber": batch.upper(),
        "eligibleQuantity": quantity, "sourceSurplus": quantity, "destinationDemand": "5.000",
        "receivingCapacity": receiving, "transportCapacity": route_cap, "unit": "unit",
        "routeEstimateId": route, "travelDistanceKm": distance, "travelTimeMinutes": time,
        "costPerUnit": cost, "currencyCode": "KES", "daysUntilExpiry": days,
        "expiryRiskWindowDays": 90, "storageAssessment": "COMPATIBLE",
        "coldChainAssessment": "NOT_REQUIRED", "travelTimeMethod": "SYNTHETIC_FIXTURE",
        "constraints": {name: True for name in REQUIRED_CONSTRAINTS},
    }


def test_solver_respects_demand_batch_route_and_receiving_capacity():
    snapshot = {
        "candidates": [candidate("x", quantity="10", route_cap="4", receiving="3")],
        "demandByDestination": {"d1": "8"},
    }
    result = solve_optimisation(snapshot)
    assert result["solverStatus"] == "OPTIMAL"
    assert result["recommendations"][0]["recommendedQuantity"] == "3.000"
    assert result["recommendations"][0]["constraintsFailed"] == []
    assert result["recommendations"][0]["modelVersion"] == MODEL_VERSION


def test_destination_demand_is_shared_across_storage_capacity_groups():
    ambient = candidate("ambient", batch="b1", route="r1", quantity="10", receiving="10")
    cold = candidate("cold", batch="b2", route="r2", quantity="10", receiving="10")
    ambient["receivingCapacityGroup"] = "d1:AMBIENT"
    cold["receivingCapacityGroup"] = "d1:COLD"
    result = solve_optimisation({
        "candidates": [ambient, cold],
        "demandByDestination": {"d1": "5"},
    })
    assert sum(float(row["recommendedQuantity"]) for row in result["recommendations"]) == 5


@pytest.mark.parametrize("failed", REQUIRED_CONSTRAINTS)
def test_any_failed_hard_constraint_excludes_recommendation(failed):
    arc = candidate("blocked")
    arc["constraints"][failed] = False
    result = solve_optimisation({"candidates": [arc], "demandByDestination": {"d1": "5"}})
    assert result["solverStatus"] == "INFEASIBLE"
    assert result["recommendations"] == []
    assert failed in result["rejectedCandidates"][0]["failedConstraints"]


def test_missing_cost_is_not_silently_treated_as_zero():
    first = candidate("cost-known", destination="d1", route="r1", cost="1")
    second = candidate("cost-missing", destination="d2", source="s2", batch="b2", route="r2", cost=None)
    result = solve_optimisation({"candidates": [first, second], "demandByDestination": {"d1": "5", "d2": "5"}})
    assert "COST_OBJECTIVE_SKIPPED_MISSING_ROUTE_COST" in result["warnings"]
    assert result["metrics"]["estimatedTransportCost"] is None


def test_lexicographic_fairness_splits_limited_supply_between_destinations():
    arcs = [
        candidate("to-d1", destination="d1", quantity="8", route="r1", route_cap="8"),
        candidate("to-d2", destination="d2", quantity="8", route="r2", route_cap="8"),
    ]
    result = solve_optimisation({"candidates": arcs, "demandByDestination": {"d1": "10", "d2": "10"}})
    allocated = {row["destinationFacilityId"]: row["recommendedQuantity"] for row in result["recommendations"]}
    assert allocated == {"d1": "4.000", "d2": "4.000"}
    assert result["metrics"]["destinationCoverageJainIndex"] == 1


def test_expiry_risk_recovery_precedes_transport_cost_optimisation():
    expiring = candidate("expiring", batch="b1", route="r1", days=20, cost="4")
    in_date = candidate("in-date", batch="b2", route="r2", days=180, cost="1")
    result = solve_optimisation({"candidates": [expiring, in_date], "demandByDestination": {"d1": "5"}})
    assert len(result["recommendations"]) == 1
    assert result["recommendations"][0]["candidateId"] == "expiring"
    assert result["metrics"]["expiryRiskQuantityRecovered"] == "5.000"


def test_baseline_uses_nearest_feasible_facility_and_comparison_reports_differences():
    nearest = candidate("near", source="s1", batch="b1", route="r1", distance="2", cost="10")
    cheaper = candidate("cheap", source="s2", batch="b2", route="r2", distance="20", cost="1")
    snapshot = {"candidates": [nearest, cheaper], "demandByDestination": {"d1": "5"}}
    baseline = nearest_surplus_baseline(snapshot)
    optimised = solve_optimisation(snapshot)
    comparison = compare_optimisation_to_baseline(snapshot, optimised)
    assert baseline["recommendations"][0]["candidateId"] == "near"
    assert optimised["recommendations"][0]["candidateId"] == "cheap"
    assert comparison["difference"]["estimatedTransportCost"] == "-45.0000"
    assert comparison["difference"]["quantityWeightedDistanceKm"] == "90.000"


def test_quantity_scale_is_documented_as_milliunits():
    assert QUANTITY_SCALE == 1000
