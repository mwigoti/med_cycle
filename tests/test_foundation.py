import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_api_root_is_versioned_and_public():
    response = APIClient().get(reverse("v1:api-root"))

    assert response.status_code == 200
    assert response.json() == {"service": "MedCycle API", "version": "v1"}


def test_live_health_does_not_depend_on_services():
    response = APIClient().get("/health/live/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]


def test_ready_health_checks_postgis_and_redis():
    response = APIClient().get("/health/ready/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


def test_cors_allows_existing_vite_origins():
    response = APIClient().get(reverse("v1:api-root"), HTTP_ORIGIN="http://localhost:5173")

    assert response.status_code == 200
    assert response["Access-Control-Allow-Origin"] == "http://localhost:5173"


def test_jwt_authentication_uses_uuid_identity():
    user_model = get_user_model()
    user = user_model.objects.create_user(username="foundation-test", password="not-a-real-secret")
    client = APIClient()

    token_response = client.post(
        reverse("v1:token-obtain-pair"),
        {"username": user.username, "password": "not-a-real-secret"},
        format="json",
    )
    assert token_response.status_code == 200
    assert "access" in token_response.data
    assert "refresh" in token_response.data

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}")
    response = client.get(reverse("v1:current-user"))

    assert response.status_code == 200
    assert response.data["id"] == str(user.pk)
    assert response.data["username"] == user.username


def test_invalid_jwt_uses_consistent_api_error_envelope():
    response = APIClient().get(
        reverse("v1:current-user"),
        HTTP_AUTHORIZATION="Bearer invalid-token",
    )

    assert response.status_code == 401
    assert response.data["error"]["code"] == "authentication_required"
    assert response.data["error"]["requestId"]


def test_openapi_and_documentation_pages_load():
    client = APIClient()
    schema = client.get("/api/schema/")
    swagger = client.get("/api/docs/")
    redoc = client.get("/api/redoc/")

    assert schema.status_code == 200
    assert "MedCycle API" in str(schema.data)
    assert "/api/v1/auth/me/" in schema.data["paths"]
    assert schema.data["paths"]["/api/v1/"]["get"]["responses"]["200"]["content"]
    assert swagger.status_code == 200
    assert redoc.status_code == 200
