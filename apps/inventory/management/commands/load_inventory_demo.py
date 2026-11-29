from datetime import date, timedelta
from decimal import Decimal
import uuid

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.provenance.models import DataSource, ProvenanceRecord
from apps.inventory.models import (
    Commodity,
    CommodityCategory,
    InventoryBatch,
    InventoryPolicy,
)
from apps.inventory.services import record_stock_movement


NAMESPACE = uuid.UUID("37ec0cc7-a037-4b53-a74f-5cb8aa268561")


class Command(BaseCommand):
    help = "Load clearly labeled, synthetic Kenya and Nigeria inventory examples for local development."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Synthetic inventory data is restricted to DEBUG environments.")

        source, _ = DataSource.objects.get_or_create(
            name="MedCycle local synthetic demo generator",
            defaults={"source_type": DataSource.SourceType.SYNTHETIC, "owner": "MedCycle demo", "licence": "Synthetic"},
        )
        provenance, _ = ProvenanceRecord.objects.get_or_create(
            origin=ProvenanceRecord.Origin.SIMULATED,
            source=source,
            source_record_id="inventory-demo-v1",
            defaults={"dataset_version": "1", "quality": "synthetic", "notes": "Synthetic test/demo records; not operational data."},
        )
        category, _ = CommodityCategory.objects.get_or_create(
            code="DEMO-SYNTHETIC", defaults={"name": "Synthetic demonstration commodities", "description": "Demo-only catalog."}
        )
        commodities = []
        for code, name, unit in (
            ("DEMO-COM-001", "Synthetic medicine pack A", "pack"),
            ("DEMO-COM-002", "Synthetic diagnostic kit B", "kit"),
        ):
            commodity, _ = Commodity.objects.get_or_create(
                code=code,
                defaults={"sku": code, "name": name, "category": category, "unit_of_measure": unit,
                          "commodity_type": Commodity.CommodityType.OTHER, "storage_conditions": "Synthetic demo storage description"},
            )
            commodities.append(commodity)

        for country_code, country_name, currency, time_zone, levels in (
            ("KE", "Kenya", "KES", "Africa/Nairobi", (("county", "Simulated County 01"),
             ("sub_county", "Simulated Sub-county 01"), ("ward", "Simulated Ward 01"))),
            ("NG", "Nigeria", "NGN", "Africa/Lagos", (("state", "Simulated State 01"),
             ("lga", "Simulated LGA 01"), ("ward", "Simulated Ward 01"))),
        ):
            country, _ = Country.objects.get_or_create(
                code=country_code,
                defaults={"name": country_name, "currency_code": currency, "time_zone": time_zone},
            )
            parent = None
            for index, (level_code, label) in enumerate(levels, start=1):
                external_id = f"SYN-{country_code}-{index:02d}"
                parent, _ = AdministrativeArea.objects.get_or_create(
                    country=country, source_namespace="MEDCYCLE_SYNTHETIC", external_id=external_id,
                    defaults={"parent": parent, "level_code": level_code, "name": label},
                )
            facility, _ = Facility.objects.get_or_create(
                country=country, external_namespace="MEDCYCLE_SYNTHETIC", external_id=f"SYN-{country_code}-FAC-01",
                defaults={"administrative_area": parent, "name": f"Simulated Facility {country_code}-01",
                          "facility_type_code": "SYNTHETIC"},
            )

            for index, commodity in enumerate(commodities, start=1):
                policy, _ = InventoryPolicy.objects.get_or_create(
                    country=country, commodity=commodity,
                    defaults={"expiry_risk_window_days": 60, "critical_days_of_stock": 14,
                              "watch_days_of_stock": 30, "provenance": provenance},
                )
                lot = f"SYN-{country_code}-{index:02d}-LOT-01"
                batch, created = InventoryBatch.objects.get_or_create(
                    facility=facility,
                    commodity=commodity,
                    lot_number=lot,
                    defaults={"quantity_received": Decimal("0"), "on_hand_quantity": Decimal("0"),
                              "reserved_quantity": Decimal("0"), "unit": commodity.unit_of_measure,
                              "expiry_date": date.today() + timedelta(days=45 if index == 1 else 150),
                              "storage_condition": InventoryBatch.StorageCondition.COMPLIANT,
                              "supplier_reference": "SYNTHETIC-SUPPLIER", "provenance": provenance,
                              "source": source, "received_at": timezone.now(), "last_verified_at": timezone.now()},
                )
                if created:
                    record_stock_movement(
                        batch_id=batch.pk, movement_type="RECEIPT", quantity=Decimal("120"),
                        provenance=provenance, source=source, occurred_at=timezone.now(),
                        reason="Synthetic demo initial balance",
                        idempotency_key=uuid.uuid5(NAMESPACE, f"{country_code}:{commodity.code}:receipt"),
                    )
                    if index == 1:
                        record_stock_movement(
                            batch_id=batch.pk, movement_type="RESERVATION", quantity=Decimal("15"),
                            provenance=provenance, source=source, occurred_at=timezone.now(),
                            reason="Synthetic demo reservation",
                            idempotency_key=uuid.uuid5(NAMESPACE, f"{country_code}:{commodity.code}:reserve"),
                        )

        self.stdout.write(self.style.SUCCESS(
            "Loaded synthetic-only KE/NG demo catalog and inventory. Every created inventory row uses SIMULATED provenance."
        ))
