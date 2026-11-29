from datetime import date, timedelta
from decimal import Decimal
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.forecasting.models import CommodityPriceObservation, ForecastRun, StockoutPeriod
from apps.inventory.models import ConsumptionObservation
from apps.provenance.models import DataSource, ProvenanceRecord
from tests.health_factories import make_health_record
from tests.inventory_factories import grant_inventory_access, make_inventory


pytestmark = pytest.mark.django_db


def _history(fixture, days=14, quantity=Decimal("2")):
    today = date.today()
    for ago in range(days, 0, -1):
        start = today - timedelta(days=ago)
        ConsumptionObservation.objects.create(
            facility=fixture["facility"], commodity=fixture["commodity"],
            interval_start=start, interval_end=start + timedelta(days=1),
            quantity_consumed=quantity, unit=fixture["commodity"].unit_of_measure,
            provenance=fixture["provenance"],
        )


def _client(country):
    user = get_user_model().objects.create_user(username=f"forecast-user-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(user, country, role="analyst")
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_forecast_run_api_executes_async_task_and_returns_daily_values():
    fixture = make_inventory(country_code="KE", lot="FC-API", expiry_days=200, on_hand="100")
    _history(fixture, days=14, quantity=Decimal("2"))
    client = _client(fixture["country"])

    response = client.post(reverse("v1:forecast-run-create"), {
        "countryCode": "KE", "facilityId": str(fixture["facility"].pk),
        "commodityId": str(fixture["commodity"].pk), "horizonDays": 4,
    }, format="json")

    assert response.status_code == 202
    assert response.data["status"] == ForecastRun.Status.COMPLETED
    assert response.data["method"] == "MOVING_AVERAGE_28D"
    assert len(response.data["values"]) == 4
    assert all(Decimal(str(point["forecastQuantity"])) == Decimal("2.000")
               for point in response.data["values"]), response.data["values"]
    assert response.data["inputSummary"]["currentAvailableInventory"] == "100.000"

    detail = client.get(reverse("v1:forecast-run-detail", args=[response.data["id"]]))
    demand = client.get(reverse("v1:forecast-demand-list"), {"runId": response.data["id"]})
    assert detail.status_code == 200
    assert len(demand.data["results"]) == 4


def test_forecast_excludes_stockout_periods_and_reports_insufficient_history():
    fixture = make_inventory(country_code="KE", lot="FC-STOCKOUT", expiry_days=200)
    _history(fixture, days=10, quantity=Decimal("2"))
    StockoutPeriod.objects.create(
        facility=fixture["facility"], commodity=fixture["commodity"],
        starts_on=date.today() - timedelta(days=6), ends_on=date.today() - timedelta(days=2),
        provenance=fixture["provenance"],
    )
    client = _client(fixture["country"])
    response = client.post(reverse("v1:forecast-run-create"), {
        "countryCode": "KE", "facilityId": str(fixture["facility"].pk),
        "commodityId": str(fixture["commodity"].pk), "horizonDays": 2,
    }, format="json")

    assert response.status_code == 202
    assert response.data["status"] == ForecastRun.Status.COMPLETED
    assert response.data["values"] == []
    assert "INSUFFICIENT_NON_STOCKOUT_CONSUMPTION_HISTORY" in response.data["qualityWarnings"]
    assert "STOCKOUT_PERIOD_CONSUMPTION_EXCLUDED_UNMET_DEMAND_NOT_IMPUTED" in response.data["qualityWarnings"]


def test_expiry_risk_excludes_reserved_quantity_and_requires_verified_price():
    fixture = make_inventory(country_code="KE", lot="EXP-RISK", expiry_days=10, on_hand="10", reserved="2")
    _history(fixture, days=14, quantity=Decimal("0.5"))
    client = _client(fixture["country"])
    CommodityPriceObservation.objects.create(
        country=fixture["country"], commodity=fixture["commodity"], unit_price=Decimal("1.0000"),
        unit=fixture["commodity"].unit_of_measure, currency_code=fixture["country"].currency_code,
        valid_from=date.today() - timedelta(days=1),
        verification_status=CommodityPriceObservation.VerificationStatus.VERIFIED,
        provenance=ProvenanceRecord.objects.create(
            origin=ProvenanceRecord.Origin.VERIFIED, source=fixture["source"], quality="HIGH",
        ),
    )

    no_price = client.get(reverse("v1:inventory-expiry-risk"), {"countryCode": "KE"})
    row = no_price.data["results"][0]
    assert row["availableQuantityAtRisk"] == Decimal("8.000")
    assert row["estimatedDemandBeforeExpiry"] == Decimal("5.000")
    assert row["estimatedValueAtRisk"] is None
    assert row["redistributionIsRecommendation"] is False

    price = CommodityPriceObservation.objects.create(
        country=fixture["country"], commodity=fixture["commodity"], unit_price=Decimal("12.5000"),
        unit=fixture["commodity"].unit_of_measure, currency_code=fixture["country"].currency_code,
        valid_from=date.today() - timedelta(days=1),
        verification_status=CommodityPriceObservation.VerificationStatus.VERIFIED,
        provenance=ProvenanceRecord.objects.create(
            origin=ProvenanceRecord.Origin.PUBLIC_SOURCE,
            source=DataSource.objects.create(name="Verified published price list",
                                             source_type=DataSource.SourceType.PUBLIC),
            quality="HIGH",
        ),
    )
    with_price = client.get(reverse("v1:inventory-expiry-risk"), {"countryCode": "KE"})
    assert with_price.data["results"][0]["estimatedValueAtRisk"] == Decimal("37.5000")
    assert with_price.data["results"][0]["valueCurrency"] == "KES"


def test_forecast_scope_does_not_allow_country_widening():
    kenya = make_inventory(country_code="KE", lot="FC-KE")
    nigeria = make_inventory(country_code="NG", lot="FC-NG")
    _history(kenya, days=7)
    _history(nigeria, days=7)
    client = _client(kenya["country"])
    denied = client.post(reverse("v1:forecast-run-create"), {
        "countryCode": "NG", "facilityId": str(nigeria["facility"].pk),
        "commodityId": str(nigeria["commodity"].pk), "horizonDays": 2,
    }, format="json")
    assert denied.status_code == 404

    created = client.post(reverse("v1:forecast-run-create"), {
        "countryCode": "KE", "facilityId": str(kenya["facility"].pk),
        "commodityId": str(kenya["commodity"].pk), "horizonDays": 2,
    }, format="json")
    assert created.status_code == 202
    widened = client.get(reverse("v1:forecast-demand-list"), {"countryCode": "NG"})
    assert widened.data["results"] == []


def test_forecasting_openapi_routes_are_exposed():
    schema = APIClient().get("/api/schema/")
    assert schema.status_code == 200
    assert "/api/v1/forecasting/runs/" in schema.data["paths"]
    assert "/api/v1/forecasting/demand/" in schema.data["paths"]
    assert "/api/v1/inventory/expiry-risk/" in schema.data["paths"]
