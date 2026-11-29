from datetime import timedelta
from decimal import Decimal
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.inventory.models import Commodity, CommodityCompatibility, ConsumptionObservation, InventoryBatch
from apps.optimisation.models import OptimisationRun
from tests.inventory_factories import grant_inventory_access
from tests.optimisation_factories import make_optimisation_case

pytestmark = pytest.mark.django_db


def _client(country):
    user = get_user_model().objects.create_user(username=f"optimisation-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(user, country, role="analyst")
    client = APIClient()
    client.force_authenticate(user)
    return client


def _create(client, case):
    return client.post(reverse("v1:optimisation-run-create"), {
        "countryCode": case["country"].code,
        "commodityId": str(case["commodity"].pk),
        "administrativeAreaId": str(case["area"].pk),
        "asOf": case["asOf"].isoformat(),
        "planningHorizonDays": 30,
    }, format="json")


@pytest.mark.parametrize("country_code", ["KE", "NG"])
def test_optimisation_run_uses_country_policy_commitments_and_returns_advisory_candidate(country_code):
    case = make_optimisation_case(country_code=country_code)
    client = _client(case["country"])
    response = _create(client, case)
    assert response.status_code == 202, response.data
    assert response.data["status"] == OptimisationRun.Status.COMPLETED
    assert response.data["solverStatus"] == "OPTIMAL"
    assert response.data["countryCode"] == country_code
    assert response.data["assumptions"]["sourceSafetyStockDays"] == 30
    recommendation = response.data["recommendations"][0]
    assert recommendation["recommendedQuantity"] == "35.000"
    assert recommendation["sourceSurplus"] == "40.000"
    assert recommendation["destinationDemand"] == "60.000"
    assert recommendation["estimatedTransportCost"] == "17.5000"
    assert recommendation["constraintsFailed"] == []
    assert recommendation["approvalRequired"] is True
    assert recommendation["advisoryOnly"] is True
    assert case["batch"].movements.count() == 0

    detail = client.get(reverse("v1:optimisation-run-detail", args=[response.data["id"]]))
    listing = client.get(reverse("v1:recommendation-list"), {"runId": response.data["id"]})
    item = client.get(reverse("v1:recommendation-detail", args=[recommendation["id"]]))
    comparison = client.post(reverse("v1:recommendation-compare", args=[recommendation["id"]]), {}, format="json")
    assert detail.status_code == listing.status_code == item.status_code == comparison.status_code == 200
    assert listing.data["results"][0]["id"] == recommendation["id"]
    assert comparison.data["baselineMethod"] == "NEAREST_FEASIBLE_SURPLUS_FACILITY_FEFO_TIEBREAK"
    assert comparison.data["baseline"]["shortageCoverageQuantity"] == "35.000"
    assert OptimisationRun.objects.get(pk=response.data["id"]).comparison


@pytest.mark.parametrize(
    ("case_kwargs", "failed_constraint"),
    [
        ({"expiry_days": 10}, "minimum_shelf_life"),
        ({"receiving_capacity": "0"}, "receiving_capacity"),
        ({"cold_chain": True, "route_cold_chain": False}, "cold_chain_supported"),
    ],
)
def test_hard_batch_storage_cold_chain_and_receiver_constraints_block_suggestions(case_kwargs, failed_constraint):
    case = make_optimisation_case(**case_kwargs)
    client = _client(case["country"])
    created = _create(client, case)
    assert created.status_code == 202, created.data
    assert created.data["recommendations"] == []
    assert created.data["solverStatus"] == "INFEASIBLE"
    assert any(failed_constraint in candidate["failedConstraints"]
               for candidate in created.data["inputSummary"]["rejectedCandidates"])


def test_incompatible_destination_storage_of_commodity_blocks_candidate():
    case = make_optimisation_case()
    other = Commodity.objects.create(
        code="OTHER-COM", name="Synthetic incompatible commodity", category=case["commodity"].category,
        unit_of_measure=case["commodity"].unit_of_measure,
    )
    CommodityCompatibility.objects.create(commodity=case["commodity"], compatible_commodity=other,
                                          is_compatible=False, reason="Synthetic co-storage exclusion")
    InventoryBatch.objects.create(
        facility=case["destination"], commodity=other, lot_number="INCOMPATIBLE-LOT",
        quantity_received=Decimal("1"), on_hand_quantity=Decimal("1"), unit=other.unit_of_measure,
        expiry_date=case["asOf"] + timedelta(days=100), storage_condition=InventoryBatch.StorageCondition.COMPLIANT,
        provenance=case["provenance"], source=case["source"],
    )
    response = _create(_client(case["country"]), case)
    assert response.status_code == 202
    assert response.data["recommendations"] == []
    assert any("commodity_compatibility" in candidate["failedConstraints"]
               for candidate in response.data["inputSummary"]["rejectedCandidates"])


def test_optimisation_country_scope_cannot_be_widened():
    kenya = make_optimisation_case(country_code="KE")
    nigeria = make_optimisation_case(country_code="NG")
    response = _create(_client(kenya["country"]), nigeria)
    assert response.status_code == 404
    assert OptimisationRun.objects.filter(country=nigeria["country"]).count() == 0


def test_recommendations_require_existing_consumption_evidence():
    case = make_optimisation_case(outbound_commitment="0")
    ConsumptionObservation.objects.filter(facility__in=[case["facility"], case["destination"]],
                                          commodity=case["commodity"]).delete()
    response = _create(_client(case["country"]), case)
    assert response.status_code == 202
    assert response.data["recommendations"] == []
    assert any(warning.startswith("CONSUMPTION_DATA_MISSING:") for warning in response.data["warnings"])
