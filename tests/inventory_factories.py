from datetime import date, timedelta
from decimal import Decimal

from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.inventory.models import (
    Commodity,
    CommodityCategory,
    InventoryBatch,
    InventoryPolicy,
)
from apps.identity.models import Membership, Organization, RoleGrant
from apps.provenance.models import DataSource, ProvenanceRecord


def make_inventory(*, country_code="KE", lot="LOT-001", expiry_days=120, on_hand="100", reserved="0",
                   storage_condition=InventoryBatch.StorageCondition.COMPLIANT):
    country, _ = Country.objects.get_or_create(
        code=country_code,
        defaults={"name": f"{country_code} Test Country", "currency_code": "KES" if country_code == "KE" else "NGN",
                  "time_zone": "Africa/Nairobi" if country_code == "KE" else "Africa/Lagos"},
    )
    area, _ = AdministrativeArea.objects.get_or_create(
        country=country, level_code="ward", name=f"Synthetic {country_code} Test Ward",
    )
    facility, _ = Facility.objects.get_or_create(
        country=country, name=f"Synthetic {country_code} Test Facility",
        defaults={"administrative_area": area},
    )
    category, _ = CommodityCategory.objects.get_or_create(code="TEST", defaults={"name": "Test commodity category"})
    commodity, _ = Commodity.objects.get_or_create(
        code="TEST-COM", defaults={"name": "Test commodity", "category": category,
                                    "unit_of_measure": "unit", "cold_chain_required": False},
    )
    source, _ = DataSource.objects.get_or_create(
        name="Test synthetic source", defaults={"source_type": DataSource.SourceType.SYNTHETIC},
    )
    provenance, _ = ProvenanceRecord.objects.get_or_create(
        origin=ProvenanceRecord.Origin.SIMULATED, source=source, source_record_id="test-record",
        defaults={"quality": "synthetic"},
    )
    InventoryPolicy.objects.update_or_create(
        country=country, commodity=commodity,
        defaults={"expiry_risk_window_days": 60, "critical_days_of_stock": 14,
                  "watch_days_of_stock": 30, "provenance": provenance},
    )
    batch, _ = InventoryBatch.objects.get_or_create(
        facility=facility, commodity=commodity, lot_number=lot,
        defaults={"quantity_received": Decimal(on_hand), "on_hand_quantity": Decimal(on_hand),
                  "reserved_quantity": Decimal(reserved), "unit": "unit",
                  "expiry_date": date.today() + timedelta(days=expiry_days),
                  "storage_condition": storage_condition, "provenance": provenance,
                  "source": source},
    )
    return {"country": country, "area": area, "facility": facility, "commodity": commodity,
            "source": source, "provenance": provenance, "batch": batch}


def grant_inventory_access(user, country, *, role=RoleGrant.Role.VIEWER, administrative_area=None):
    organization, _ = Organization.objects.get_or_create(name="Synthetic test organization")
    membership, _ = Membership.objects.get_or_create(user=user, organization=organization)
    return RoleGrant.objects.create(membership=membership, role=role, country=country,
                                    administrative_area=administrative_area)
