import uuid
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.inventory.models import StockMovement
from tests.inventory_factories import grant_inventory_access, make_inventory


pytestmark = pytest.mark.django_db


def test_inventory_endpoints_require_authentication():
    response = APIClient().get(reverse("v1:inventory-batch-list"))
    assert response.status_code == 401


def test_catalog_batch_detail_facility_and_summary_apis():
    fixture = make_inventory(country_code="KE", on_hand="10", reserved="2")
    client = APIClient()
    reader = get_user_model().objects.create_user(username="inventory-reader")
    grant_inventory_access(reader, fixture["country"])
    client.force_authenticate(reader)

    catalog = client.get(reverse("v1:commodity-list"))
    batches = client.get(reverse("v1:inventory-batch-list"), {"countryCode": "KE"})
    detail = client.get(reverse("v1:inventory-batch-detail", args=[fixture["batch"].pk]))
    facility_inventory = client.get(reverse("v1:facility-inventory", args=[fixture["facility"].pk]))
    summary = client.get(reverse("v1:inventory-summary"), {"countryCode": "KE", "groupBy": "commodity"})
    by_area = client.get(reverse("v1:inventory-by-commodity-area"), {"countryCode": "KE"})

    assert catalog.status_code == 200
    assert batches.status_code == 200
    assert batches.data["results"][0]["quantityAvailable"] == Decimal("8.000")
    assert batches.data["results"][0]["provenance"]["origin"] == "SIMULATED"
    assert detail.status_code == 200
    assert detail.data["id"] == str(fixture["batch"].pk)
    assert facility_inventory.status_code == 200
    assert summary.status_code == 200
    assert summary.data["results"][0]["quantityAvailable"] == Decimal("8.000")
    assert by_area.status_code == 200
    assert by_area.data["results"][0]["commodityCode"] == "TEST-COM"


def test_expiry_risk_and_batch_status_filters():
    due = make_inventory(lot="LOT-DUE", expiry_days=20, on_hand="8")
    make_inventory(lot="LOT-LATER", expiry_days=200, on_hand="8")
    client = APIClient()
    reader = get_user_model().objects.create_user(username="inventory-status-reader")
    grant_inventory_access(reader, due["country"])
    client.force_authenticate(reader)

    expiry = client.get(reverse("v1:inventory-expiry-risk"), {"countryCode": "KE"})
    expiring = client.get(reverse("v1:inventory-batch-list"), {"countryCode": "KE", "batchStatus": "EXPIRING"})
    bounded = client.get(reverse("v1:inventory-batch-list"), {"countryCode": "KE", "expiryPeriodDays": "30"})

    assert expiry.status_code == 200
    assert [row["id"] for row in expiry.data["results"]] == [str(due["batch"].pk)]
    assert expiring.status_code == 200
    assert [row["id"] for row in expiring.data["results"]] == [str(due["batch"].pk)]
    assert len(bounded.data["results"]) == 1


def test_staff_can_record_stock_movement_and_non_staff_cannot():
    fixture = make_inventory(on_hand="10")
    payload = {
        "batchId": str(fixture["batch"].pk), "movementType": "RESERVATION", "quantity": "3",
        "provenanceId": str(fixture["provenance"].pk), "sourceId": str(fixture["source"].pk),
        "idempotencyKey": str(uuid.uuid4()),
    }
    non_staff = get_user_model().objects.create_user(username="inventory-operator")
    grant_inventory_access(non_staff, fixture["country"], role="analyst")
    denied = APIClient()
    denied.force_authenticate(non_staff)
    assert denied.post(reverse("v1:inventory-movement-create"), payload, format="json").status_code == 403

    staff = get_user_model().objects.create_user(username="inventory-admin", is_staff=True)
    grant_inventory_access(staff, fixture["country"], role="country_admin")
    client = APIClient()
    client.force_authenticate(staff)
    response = client.post(reverse("v1:inventory-movement-create"), payload, format="json")
    repeated = client.post(reverse("v1:inventory-movement-create"), payload, format="json")
    fixture["batch"].refresh_from_db()

    assert response.status_code == 201
    assert repeated.status_code == 200
    assert fixture["batch"].available_quantity == Decimal("7")
    assert StockMovement.objects.filter(batch=fixture["batch"], movement_type="RESERVATION").count() == 1


def test_fefo_issue_api_uses_ordered_batches_for_scoped_writer():
    early = make_inventory(lot="API-FEFO-EARLY", expiry_days=10, on_hand="4")
    late = make_inventory(lot="API-FEFO-LATE", expiry_days=70, on_hand="10")
    writer = get_user_model().objects.create_user(username="fefo-writer")
    grant_inventory_access(writer, early["country"], role="data_steward")
    client = APIClient()
    client.force_authenticate(writer)
    payload = {
        "facilityId": str(early["facility"].pk), "commodityId": str(early["commodity"].pk),
        "quantity": "7", "provenanceId": str(early["provenance"].pk),
        "sourceId": str(early["source"].pk), "idempotencyKey": str(uuid.uuid4()),
    }

    response = client.post(reverse("v1:inventory-fefo-issue"), payload, format="json")
    early["batch"].refresh_from_db()
    late["batch"].refresh_from_db()

    assert response.status_code == 201
    assert [row["batchId"] for row in response.data] == [str(early["batch"].pk), str(late["batch"].pk)]
    assert early["batch"].on_hand_quantity == Decimal("0")
    assert late["batch"].on_hand_quantity == Decimal("7")


def test_country_scope_is_applied_before_filters_and_aggregates():
    kenya = make_inventory(country_code="KE", lot="KE-LOT", on_hand="10")
    nigeria = make_inventory(country_code="NG", lot="NG-LOT", on_hand="90")
    user = get_user_model().objects.create_user(username="kenya-viewer")
    grant_inventory_access(user, kenya["country"])
    client = APIClient()
    client.force_authenticate(user)

    all_rows = client.get(reverse("v1:inventory-batch-list"))
    widened = client.get(reverse("v1:inventory-batch-list"), {"countryCode": "NG"})
    summary = client.get(reverse("v1:inventory-summary"), {"groupBy": "commodity"})

    assert all_rows.status_code == 200
    assert {row["countryCode"] for row in all_rows.data["results"]} == {"KE"}
    assert widened.data["results"] == []
    assert summary.data["results"][0]["quantityAvailable"] == Decimal("10")


def test_api_schema_includes_inventory_routes():
    schema = APIClient().get("/api/schema/")
    assert schema.status_code == 200
    assert "/api/v1/commodities/" in schema.data["paths"]
    assert "/api/v1/inventory/batches/" in schema.data["paths"]
    assert "/api/v1/inventory/movements/record/" in schema.data["paths"]
    assert "/api/v1/inventory/fefo-issues/" in schema.data["paths"]
