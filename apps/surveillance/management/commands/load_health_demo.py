from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.capacity.models import FacilityCapacity, FacilityServiceCapability, StorageCapacity
from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.provenance.models import DataSource, ProvenanceRecord
from apps.surveillance.models import Disease, DiseaseSignal, ReportingPeriod, SurveillanceSource


class Command(BaseCommand):
    help = "Load clearly synthetic Kenya/Nigeria surveillance and capacity examples for development only."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Synthetic health demo data can only be loaded when DEBUG=True.")
        now = timezone.now()
        start = timezone.localdate() - timedelta(days=7)
        for code, country_name, currency, zone, level, values in (
            ("KE", "Synthetic Kenya", "KES", "Africa/Nairobi", "ward", (7, 12, 4)),
            ("NG", "Synthetic Nigeria", "NGN", "Africa/Lagos", "ward", (11, 20, 8)),
        ):
            country, _ = Country.objects.get_or_create(code=code, defaults={
                "name": country_name, "currency_code": currency, "time_zone": zone,
            })
            area, _ = AdministrativeArea.objects.get_or_create(
                country=country, level_code=level, name=f"Synthetic {code} Demonstration Ward",
            )
            period, _ = ReportingPeriod.objects.get_or_create(
                country=country, period_type=ReportingPeriod.PeriodType.WEEK, start_date=start,
                end_date=start + timedelta(days=6), defaults={"label": "SIMULATED demonstration week"},
            )
            data_source, _ = DataSource.objects.get_or_create(
                name="MedCycle Synthetic Demonstration Dataset",
                defaults={"source_type": DataSource.SourceType.SYNTHETIC, "owner": "MedCycle demo"},
            )
            provenance, _ = ProvenanceRecord.objects.get_or_create(
                origin=ProvenanceRecord.Origin.SIMULATED,
                source=data_source,
                source_record_id=f"demo-health-{code}",
                defaults={"quality": "synthetic", "dataset_version": "demo-1", "observed_at": now,
                          "notes": "Synthetic demonstration values only; not real surveillance or facility data."},
            )
            source, _ = SurveillanceSource.objects.get_or_create(
                name=f"Synthetic {code} demonstration source",
                defaults={"source_type": SurveillanceSource.SourceType.SYNTHETIC, "country": country,
                          "organization": "MedCycle demo"},
            )
            disease, _ = Disease.objects.get_or_create(
                code="DEMO-SYNTHETIC-DISEASE", defaults={"name": "Synthetic demonstration disease"},
            )
            DiseaseSignal.objects.get_or_create(
                disease=disease, country=country, administrative_area=area, reporting_period=period,
                source=source,
                defaults={"provenance": provenance, "cases_reported": values[0], "cases_confirmed": None,
                          "hospitalisations": values[1], "deaths": values[2],
                          "reporting_status": DiseaseSignal.ReportingStatus.PARTIAL,
                          "classification": DiseaseSignal.Classification.REPORTED,
                          "verification_status": DiseaseSignal.VerificationStatus.NOT_ASSESSED,
                          "confidence": None, "quality_metadata": {"fixture": "SIMULATED"},
                          "last_updated_at": now,
                          "notes": "Synthetic demonstration values; not real public health data."},
            )
            facility, _ = Facility.objects.get_or_create(
                country=country, name=f"Synthetic {code} Demonstration Facility",
                defaults={"administrative_area": area, "facility_type_code": "DEMO"},
            )
            capacity, _ = FacilityCapacity.objects.get_or_create(
                facility=facility, reporting_period=period,
                defaults={"bed_capacity": 40, "occupied_beds": values[1], "available_beds": 40 - values[1],
                          "staff_available_count": None, "critical_care_capable": None,
                          "laboratory_capable": None, "cold_chain_capacity": None,
                          "provenance": provenance, "last_updated_at": now},
            )
            StorageCapacity.objects.get_or_create(
                facility=facility, reporting_period=period,
                storage_type=StorageCapacity.StorageType.COLD, unit="synthetic_litre",
                defaults={"capacity_quantity": 100, "occupied_quantity": None, "provenance": provenance,
                          "last_updated_at": now},
            )
            FacilityServiceCapability.objects.get_or_create(
                facility=facility, reporting_period=period, code="DEMO_LAB",
                defaults={"name": "Synthetic demo laboratory capability", "is_available": None,
                          "provenance": provenance, "last_updated_at": now,
                          "metadata": {"fixture": "SIMULATED"}},
            )
        self.stdout.write(self.style.SUCCESS(
            "Loaded SIMULATED surveillance and capacity examples for KE and NG. These are not real records."
        ))
