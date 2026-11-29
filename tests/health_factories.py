from datetime import date, timedelta

from django.utils import timezone

from apps.capacity.models import FacilityCapacity
from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.identity.models import RoleGrant
from apps.provenance.models import DataSource, ProvenanceRecord
from apps.surveillance.models import Disease, DiseaseSignal, ReportingPeriod, SurveillanceSource


def make_health_record(*, country_code="KE", period_start=None, cases=None, confirmed=None, hospitalisations=None,
                       deaths=None, classification=DiseaseSignal.Classification.REPORTED,
                       verification=DiseaseSignal.VerificationStatus.PENDING, area_level="ward"):
    country, _ = Country.objects.get_or_create(
        code=country_code,
        defaults={"name": f"{country_code} synthetic country", "currency_code": "KES" if country_code == "KE" else "NGN",
                  "time_zone": "Africa/Nairobi" if country_code == "KE" else "Africa/Lagos"},
    )
    area, _ = AdministrativeArea.objects.get_or_create(country=country, level_code=area_level,
                                                         name=f"Synthetic {country_code} area {area_level}")
    period_start = period_start or date.today() - timedelta(days=7)
    period, _ = ReportingPeriod.objects.get_or_create(
        country=country, period_type=ReportingPeriod.PeriodType.WEEK, start_date=period_start,
        end_date=period_start + timedelta(days=6), defaults={"label": "Synthetic week"},
    )
    disease, _ = Disease.objects.get_or_create(code="TEST-DISEASE", defaults={"name": "Synthetic test disease"})
    source, _ = SurveillanceSource.objects.get_or_create(
        name=f"Synthetic {country_code} test surveillance source", defaults={"source_type": SurveillanceSource.SourceType.SYNTHETIC,
                                                               "country": country},
    )
    data_source, _ = DataSource.objects.get_or_create(
        name="Synthetic surveillance fixture", defaults={"source_type": DataSource.SourceType.SYNTHETIC},
    )
    provenance, _ = ProvenanceRecord.objects.get_or_create(
        origin=ProvenanceRecord.Origin.SIMULATED, source=data_source,
        source_record_id="synthetic-health-fixture", defaults={"quality": "synthetic"},
    )
    signal, _ = DiseaseSignal.objects.get_or_create(
        disease=disease, country=country, administrative_area=area, reporting_period=period, source=source,
        defaults={"provenance": provenance, "cases_reported": cases, "cases_confirmed": confirmed,
                  "hospitalisations": hospitalisations, "deaths": deaths, "classification": classification,
                  "verification_status": verification, "confidence": None, "last_updated_at": timezone.now()},
    )
    facility, _ = Facility.objects.get_or_create(
        country=country, name=f"Synthetic {country_code} capacity test facility", defaults={"administrative_area": area},
    )
    capacity, _ = FacilityCapacity.objects.get_or_create(
        facility=facility, reporting_period=period,
        defaults={"provenance": provenance, "last_updated_at": timezone.now()},
    )
    return {"country": country, "area": area, "period": period, "disease": disease, "source": source,
            "provenance": provenance, "signal": signal, "facility": facility, "capacity": capacity}


def grant_health_access(user, country, *, role=RoleGrant.Role.ANALYST, administrative_area=None):
    from apps.identity.models import Membership, Organization

    organization, _ = Organization.objects.get_or_create(name="Synthetic health test organization")
    membership, _ = Membership.objects.get_or_create(user=user, organization=organization)
    return RoleGrant.objects.create(membership=membership, role=role, country=country,
                                    administrative_area=administrative_area)
