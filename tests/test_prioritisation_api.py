from datetime import date, timedelta
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.prioritisation.models import PriorityRun
from tests.health_factories import grant_health_access, make_health_record
from tests.inventory_factories import make_inventory

pytestmark = pytest.mark.django_db


def _client(country):
    user = get_user_model().objects.create_user(username=f"priority-{uuid.uuid4().hex[:8]}")
    grant_health_access(user, country)
    client = APIClient()
    client.force_authenticate(user)
    return client


def _create(client, fixture):
    return client.post(reverse("v1:priority-run-create"), {
        "countryCode": fixture["country"].code,
        "commodityId": str(fixture["commodity"].pk),
        "periodId": str(fixture["period"].pk),
        "scopeType": "FACILITY",
    }, format="json")


def test_priority_run_and_read_apis_return_transparent_score_rows():
    inventory = make_inventory(country_code="KE", lot="PRIORITY-API")
    health = make_health_record(country_code="KE", period_start=date.today() - timedelta(days=7))
    # Use a shared facility/area to make this a single country cohort.
    health["facility"].is_active = False
    health["facility"].save(update_fields=("is_active",))
    client = _client(inventory["country"])

    created = _create(client, {**inventory, "period": health["period"]})
    assert created.status_code == 202, created.data
    assert created.data["status"] == PriorityRun.Status.COMPLETED
    assert created.data["provisionalWeights"] is True
    assert "PROVISIONAL_GHRPI_WEIGHTS_PENDING_EXPERT_VALIDATION" in created.data["qualityWarnings"]

    detail = client.get(reverse("v1:priority-run-detail", args=[created.data["id"]]))
    scores = client.get(reverse("v1:priority-scores"), {"runId": created.data["id"]})
    rankings = client.get(reverse("v1:priority-rankings"), {"runId": created.data["id"]})
    map_result = client.get(reverse("v1:priority-map"), {"runId": created.data["id"]})
    assert detail.status_code == scores.status_code == rankings.status_code == map_result.status_code == 200
    assert len(detail.data["scores"]) == 1
    assert scores.data["results"][0]["dataCompleteness"] == "0.0000"
    assert scores.data["results"][0]["priorityScore"] is None
    assert scores.data["results"][0]["indicatorContributions"]["E"]["missingReason"] == \
        "NO_DISEASE_COMMODITY_RELEVANCE_CONFIGURED"
    assert map_result.data["type"] == "FeatureCollection"
    assert map_result.data["features"][0]["geometry"] is None

    previous = created.data["id"]
    current = _create(client, {**inventory, "period": health["period"]})
    comparison = client.get(reverse("v1:priority-rankings"), {
        "runId": current.data["id"], "compareToRunId": previous,
    })
    assert comparison.status_code == 200
    assert comparison.data["results"][0]["previousPriorityScore"] is None
    assert comparison.data["results"][0]["scoreDelta"] is None


def test_priority_scope_cannot_widen_to_another_country():
    kenya = make_inventory(country_code="KE", lot="PRIORITY-KE")
    nigeria = make_inventory(country_code="NG", lot="PRIORITY-NG")
    period = make_health_record(country_code="NG")["period"]
    client = _client(kenya["country"])
    denied = _create(client, {**nigeria, "period": period})
    assert denied.status_code == 404
    assert PriorityRun.objects.filter(country=nigeria["country"]).count() == 0
