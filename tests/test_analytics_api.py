import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APIClient

from tests.inventory_factories import grant_inventory_access, make_inventory
from apps.identity.models import RoleGrant

pytestmark = pytest.mark.django_db


def _observer(country):
    user = get_user_model().objects.create_user(username=f"analytics-{uuid.uuid4().hex[:10]}")
    grant_inventory_access(user, country, role=RoleGrant.Role.READ_ONLY_OBSERVER)
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_dashboard_returns_country_scoped_aggregates_and_provenance():
    case = make_inventory(lot=f"AN-{uuid.uuid4().hex[:6]}")
    case["facility"].location = Point(36.8, -1.3, srid=4326)
    case["facility"].save(update_fields=("location", "updated_at"))
    client = _observer(case["country"])

    response = client.get(reverse("v1:analytics-dashboard"), {"countryCode": case["country"].code})

    assert response.status_code == 200
    assert response.data["data"]["facilitiesMonitored"] == 1
    assert response.data["metadata"]["countryCode"] == case["country"].code
    assert response.data["metadata"]["provenance"]


def test_geojson_honours_bbox_and_returns_bounded_feature_collection():
    case = make_inventory(lot=f"GEO-{uuid.uuid4().hex[:6]}")
    case["facility"].location = Point(36.8, -1.3, srid=4326)
    case["facility"].save(update_fields=("location", "updated_at"))
    client = _observer(case["country"])

    included = client.get(reverse("v1:analytics-geography", args=["facilities"]), {
        "countryCode": case["country"].code, "bbox": "36,-2,38,0", "limit": 1,
    })
    excluded = client.get(reverse("v1:analytics-geography", args=["facilities"]), {
        "countryCode": case["country"].code, "bbox": "30,-2,32,0",
    })

    assert included.status_code == 200
    assert included.data["type"] == "FeatureCollection"
    assert len(included.data["features"]) == 1
    assert included.data["pagination"]["pageSize"] == 1
    assert excluded.status_code == 200 and excluded.data["features"] == []


def test_dashboard_does_not_disclose_another_country():
    kenya = make_inventory(country_code="KE", lot=f"KE-{uuid.uuid4().hex[:6]}")
    make_inventory(country_code="NG", lot=f"NG-{uuid.uuid4().hex[:6]}")
    client = _observer(kenya["country"])

    response = client.get(reverse("v1:analytics-dashboard"), {"countryCode": "NG"})

    assert response.status_code == 404


def test_dashboard_rejects_invalid_date_range():
    case = make_inventory(lot=f"DATE-{uuid.uuid4().hex[:6]}")
    client = _observer(case["country"])

    response = client.get(reverse("v1:analytics-dashboard"), {
        "countryCode": case["country"].code, "startDate": "not-a-date",
    })

    assert response.status_code == 400
