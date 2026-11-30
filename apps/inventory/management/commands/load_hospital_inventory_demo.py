from datetime import timedelta
from decimal import Decimal
import uuid

from django.conf import settings
from django.core.management import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.facilities.models import Facility
from apps.geography.models import Country
from apps.inventory.models import (
    Commodity, CommodityCategory, ConsumptionObservation, InventoryBatch, InventoryPolicy,
)
from apps.inventory.services import record_stock_movement
from apps.provenance.models import DataSource, ProvenanceRecord


NAMESPACE = uuid.UUID("a3697b88-99a4-4dcc-94c7-a557c61ba2ec")
CATALOG = (
    ("DEMO-KE-ORS", "Oral rehydration sachets", "sachet", Commodity.CommodityType.MEDICINE, 30, 181),
    ("DEMO-KE-GLOVES", "Examination gloves", "pair", Commodity.CommodityType.SUPPLY, 60, 365),
    ("DEMO-KE-RDT", "Rapid diagnostic kits", "kit", Commodity.CommodityType.DIAGNOSTIC, 18, 60),
    ("DEMO-KE-DRESSING", "Wound dressing packs", "pack", Commodity.CommodityType.SUPPLY, 24, 240),
    ("DEMO-KE-AMOX", "Amoxicillin 500 mg capsules", "capsule", Commodity.CommodityType.MEDICINE, 420, 270),
    ("DEMO-KE-ZINC", "Zinc sulfate 20 mg tablets", "tablet", Commodity.CommodityType.MEDICINE, 780, 300),
    ("DEMO-KE-PARA", "Paracetamol 500 mg tablets", "tablet", Commodity.CommodityType.MEDICINE, 1350, 240),
    ("DEMO-KE-IVF", "Sodium chloride 0.9% 500 ml", "bag", Commodity.CommodityType.MEDICINE, 210, 150),
    ("DEMO-KE-OXY", "Oxytocin 10 IU injection", "vial", Commodity.CommodityType.MEDICINE, 96, 120),
)


class Command(BaseCommand):
    help = "Create clearly labelled, synthetic inventory batches for mapped Kenya hospitals."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Synthetic demo inventory is restricted to DEBUG environments.")

        country_code = "KE"
        country = Country.objects.filter(code=country_code, is_active=True).first()
        if country is None:
            raise CommandError(f"Active country {country_code!r} was not found.")

        source, _ = DataSource.objects.get_or_create(
            name=f"MedCycle synthetic hospital inventory demo ({country_code})",
            defaults={
                "source_type": DataSource.SourceType.SYNTHETIC,
                "owner": "MedCycle demo",
                "licence": "Synthetic; demonstration only",
                "country": country,
                "dataset": "demo_inventory",
                "source_reference": "Deterministic synthetic batches; not clinical or operational stock",
            },
        )
        provenance, _ = ProvenanceRecord.objects.get_or_create(
            origin=ProvenanceRecord.Origin.SIMULATED,
            source=source,
            source_record_id=f"hospital-inventory-demo-{country_code.lower()}-v1",
            defaults={
                "dataset_version": "1",
                "quality": "synthetic",
                "observed_at": timezone.now(),
                "notes": "Synthetic illustrative inventory only. Not verified, purchasable, or suitable for patient care.",
            },
        )
        if provenance.dataset_version != "2":
            provenance.dataset_version = "2"
            provenance.notes = "Synthetic illustrative inventory and consumption series, version 2. Not verified or suitable for patient care."
            provenance.save(update_fields=("dataset_version", "notes", "updated_at"))
        category, _ = CommodityCategory.objects.get_or_create(
            code=f"DEMO-{country_code}-HOSPITAL",
            defaults={
                "name": f"{country.name} hospital supply catalog",
                "description": "Illustrative inventory catalog; verify product specifications before operational use.",
            },
        )
        commodities = []
        for code, name, unit, commodity_type, _quantity, _shelf_life in CATALOG:
            commodity, _ = Commodity.objects.get_or_create(
                code=code,
                defaults={
                    "sku": code,
                    "name": name,
                    "category": category,
                    "unit_of_measure": unit,
                    "commodity_type": commodity_type,
                    "storage_conditions": "Confirm the product label and national guidance before storage.",
                    "handling_notes": "Illustrative inventory record. Verify all product and handling details before use.",
                },
            )
            changed_fields = []
            for field, value in (("name", name), ("sku", code),
                                 ("storage_conditions", "Confirm the product label and national guidance before storage."),
                                 ("handling_notes", "Illustrative inventory record. Verify all product and handling details before use.")):
                if getattr(commodity, field) != value:
                    setattr(commodity, field, value)
                    changed_fields.append(field)
            if changed_fields:
                commodity.save(update_fields=(*changed_fields, "updated_at"))
            commodities.append((commodity, unit))

        facilities = list(Facility.objects.filter(
            country=country,
            is_active=True,
            location__isnull=False,
            facility_type_code__iexact="hospital",
        ).order_by("pk"))
        facility_count = len(facilities)
        if facility_count == 0:
            raise CommandError(f"No active, mapped hospitals found for {country_code}.")

        created_batches = 0
        created_receipts = 0
        created_observations = 0
        today = timezone.localdate()
        interval_end = provenance.created_at.date() - timedelta(days=1)
        interval_start = interval_end - timedelta(days=30)
        existing_observations = {
            (row.facility_id, row.commodity_id): row for row in ConsumptionObservation.objects.filter(
            provenance=provenance, facility__in=facilities, commodity__in=[item[0] for item in commodities],
            interval_start=interval_start, interval_end=interval_end,
            )
        }
        pending_observations = []
        observations_to_update = []
        for commodity, unit in commodities:
            InventoryPolicy.objects.get_or_create(
                country=country,
                commodity=commodity,
                defaults={"expiry_risk_window_days": 90, "critical_days_of_stock": 7,
                          "watch_days_of_stock": 14, "provenance": provenance},
            )

        for facility in facilities:
            stable_number = int.from_bytes(facility.pk.bytes[:4], "big")
            for index, (commodity, unit) in enumerate(commodities):
                _code, _name, _unit, _commodity_type, base_quantity, shelf_life = CATALOG[index]
                # Stable facility/commodity-specific stock levels and consumption rates make
                # repeatable forecasts differ across both sites and commodities.
                quantity = Decimal(str(base_quantity + (stable_number + index * 37) % (base_quantity + 1)))
                target_days = 4 + (stable_number + index * 17) % 55
                lot = f"DEMO-{country_code}-{facility.pk.hex[:12]}-{commodity.code}"
                batch, created = InventoryBatch.objects.get_or_create(
                    facility=facility,
                    commodity=commodity,
                    lot_number=lot,
                    defaults={
                        "quantity_received": Decimal("0"),
                        "on_hand_quantity": Decimal("0"),
                        "reserved_quantity": Decimal("0"),
                        "unit": unit,
                        "expiry_date": today + timedelta(days=shelf_life),
                        "storage_condition": InventoryBatch.StorageCondition.COMPLIANT,
                        "supplier_reference": "SYNTHETIC-DEMO",
                        "provenance": provenance,
                        "source": source,
                        "received_at": timezone.now(),
                        "last_verified_at": timezone.now(),
                    },
                )
                # Keep the expiry window current for records created by this generator.
                if batch.provenance_id == provenance.pk and batch.expiry_date != today + timedelta(days=shelf_life):
                    batch.expiry_date = today + timedelta(days=shelf_life)
                    batch.last_verified_at = timezone.now()
                    batch.save(update_fields=("expiry_date", "last_verified_at", "updated_at"))
                created_batches += int(created)
                movement, movement_created = record_stock_movement(
                    batch_id=batch.pk,
                    movement_type="RECEIPT",
                    quantity=quantity,
                    provenance=provenance,
                    source=source,
                    occurred_at=batch.received_at or timezone.now(),
                    reason="Synthetic hospital inventory for demonstration only",
                    reference_type="DEMO_SEED",
                    reference_id=uuid.uuid5(NAMESPACE, f"{country_code}:{facility.pk}:{commodity.code}"),
                    idempotency_key=uuid.uuid5(NAMESPACE, f"receipt:{country_code}:{facility.pk}:{commodity.code}"),
                )
                created_receipts += int(movement_created)
                consumed = (quantity * Decimal(30) / Decimal(target_days)).quantize(Decimal("0.001"))
                existing_observation = existing_observations.get((facility.pk, commodity.pk))
                if existing_observation:
                    if existing_observation.quantity_consumed != consumed:
                        existing_observation.quantity_consumed = consumed
                        observations_to_update.append(existing_observation)
                else:
                    pending_observations.append(ConsumptionObservation(
                        facility=facility,
                        commodity=commodity,
                        interval_start=interval_start,
                        interval_end=interval_end,
                        quantity_consumed=consumed,
                        unit=unit,
                        provenance=provenance,
                    ))
        if observations_to_update:
            ConsumptionObservation.objects.bulk_update(observations_to_update, ("quantity_consumed",), batch_size=500)
        if pending_observations:
            ConsumptionObservation.objects.bulk_create(pending_observations, batch_size=500)
            created_observations = len(pending_observations)

        self.stdout.write(self.style.SUCCESS(
            f"Demo inventory loaded for {facility_count} mapped {country.name} hospitals: "
            f"{created_batches} new batches, {created_receipts} new receipt movements, "
            f"{created_observations} new and {len(observations_to_update)} updated consumption observations. "
            "All quantities are synthetic and labelled DEMO; existing inventory was not overwritten."
        ))
