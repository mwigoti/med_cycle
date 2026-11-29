from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.test import APIClient

from apps.capacity.models import FacilityCapacity
from apps.surveillance.models import DiseaseSignal, ReportingPeriod
from tests.health_factories import grant_health_access, make_health_record


pytestmark = pytest.mark.django_db


def _reader(country):
    user = get_user_model().objects.create_user(username=f"reader-{country.code}-{get_user_model().objects.count()}")
    grant_health_access(user, country)
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_reporting_period_rejects_reversed_dates():
    item = make_health_record()
    period = ReportingPeriod(country=item["country"], period_type="CUSTOM", start_date=date.today(),
                              end_date=date.today() - timedelta(days=1))
    with pytest.raises(ValidationError):
        period.full_clean()


def test_trends_preserve_missing_values_and_observed_zero():
    item = make_health_record(cases=None, confirmed=0)
    prior = make_health_record(period_start=date.today() - timedelta(days=21), cases=5)
    client = _reader(item["country"])
    response = client.get(reverse("v1:surveillance-disease-trends", args=[item["disease"].pk]))

    assert response.status_code == 200
    assert len(response.data["results"]) == 2
    row = response.data["results"][1]
    assert row["casesReported"] is None
    assert row["casesConfirmed"] == 0
    assert row["hospitalisations"] is None
    assert response.data["results"][0]["reportingPeriodId"] == str(prior["period"].pk)


def test_modelled_risk_not_exposed_as_reported_disease_count():
    item = make_health_record(classification=DiseaseSignal.Classification.MODELLED_RISK,
                              verification=DiseaseSignal.VerificationStatus.NOT_ASSESSED)
    item["signal"].classification = DiseaseSignal.Classification.MODELLED_RISK
    item["signal"].cases_reported = 4
    with pytest.raises(ValidationError):
        item["signal"].full_clean()

    item["signal"].cases_reported = None
    item["signal"].save()
    client = _reader(item["country"])
    all_signals = client.get(reverse("v1:surveillance-signal-list"))
    trends = client.get(reverse("v1:surveillance-disease-trends", args=[item["disease"].pk]))

    assert all_signals.status_code == 200
    assert all_signals.data["results"][0]["signalClassification"] == "MODELLED_RISK"
    assert trends.data["results"] == []


def test_verification_filter_and_country_isolation_apply_before_aggregation():
    kenya = make_health_record(country_code="KE", cases=3, verification=DiseaseSignal.VerificationStatus.VERIFIED,
                               classification=DiseaseSignal.Classification.VERIFIED)
    nigeria = make_health_record(country_code="NG", cases=80)
    client = _reader(kenya["country"])

    all_signals = client.get(reverse("v1:surveillance-signal-list"))
    widened = client.get(reverse("v1:surveillance-signal-list"), {"countryCode": "NG"})
    verified = client.get(reverse("v1:surveillance-verification-status"))
    trends = client.get(reverse("v1:surveillance-disease-trends", args=[kenya["disease"].pk]))

    assert all_signals.status_code == 200
    assert {row["countryCode"] for row in all_signals.data["results"]} == {"KE"}
    assert widened.data["results"] == []
    assert verified.data["results"][0]["signalCount"] == 1
    assert trends.data["results"][0]["casesReported"] == 3


def test_reporting_coverage_uses_mapped_area_denominator():
    item = make_health_record()
    client = _reader(item["country"])
    response = client.get(reverse("v1:surveillance-reporting-coverage"))

    assert response.status_code == 200
    assert response.data["results"][0]["reportingAreas"] == 1
    assert response.data["results"][0]["mappedAreas"] == 1
    assert response.data["results"][0]["coveragePercent"] == 100


def test_capacity_readiness_keeps_missing_values_unknown():
    item = make_health_record()
    client = _reader(item["country"])
    response = client.get(reverse("v1:facility-readiness"), {"facilityId": str(item["facility"].pk)})
    summary = client.get(reverse("v1:facility-capacity-summary"))

    assert response.status_code == 200
    assert response.data["readinessStatus"] == "UNKNOWN"
    assert response.data["results"][0]["bedCapacity"] is None
    assert response.data["results"][0]["availableBeds"] is None
    assert summary.status_code == 200
    assert summary.data["results"][0]["readinessStatus"] == "UNKNOWN"


def test_capacity_model_rejects_cross_country_reporting_period():
    kenya = make_health_record(country_code="KE")
    nigeria = make_health_record(country_code="NG")
    record = FacilityCapacity(facility=kenya["facility"], reporting_period=nigeria["period"],
                              provenance=kenya["provenance"])
    with pytest.raises(ValidationError):
        record.full_clean()


def test_capacity_scope_cannot_be_widened_to_another_country():
    kenya = make_health_record(country_code="KE")
    nigeria = make_health_record(country_code="NG")
    FacilityCapacity.objects.filter(pk=kenya["capacity"].pk).update(
        bed_capacity=12, occupied_beds=4, available_beds=8,
    )
    FacilityCapacity.objects.filter(pk=nigeria["capacity"].pk).update(
        bed_capacity=100, occupied_beds=30, available_beds=70,
    )
    client = _reader(kenya["country"])

    scoped = client.get(reverse("v1:facility-capacity-summary"))
    attempted_widening = client.get(reverse("v1:facility-capacity-summary"), {"countryCode": "NG"})

    assert scoped.status_code == 200
    assert {row["countryCode"] for row in scoped.data["results"]} == {"KE"}
    assert attempted_widening.data["results"] == []
