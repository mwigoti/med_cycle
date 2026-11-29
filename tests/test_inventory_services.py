from datetime import date, timedelta
from decimal import Decimal
import uuid

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import override_settings

from apps.inventory.models import InventoryBatch, StockMovement, StockSnapshot
from apps.inventory.models import ConsumptionObservation
from apps.inventory.services import (
    batch_expiry_status,
    fefo_batches,
    issue_fefo_stock,
    record_stock_movement,
    stock_status_by_batch,
)
from common.exceptions import StockConflict
from tests.inventory_factories import make_inventory


pytestmark = pytest.mark.django_db


def test_expiry_status_uses_policy_window_and_flags_expired():
    sample = make_inventory(expiry_days=30)
    expired = make_inventory(lot="LOT-EXPIRED", expiry_days=-1)

    assert batch_expiry_status(sample["batch"], as_of=date.today()) == "EXPIRING"
    assert batch_expiry_status(sample["batch"], as_of=date.today(), expiry_window_days=7) == "IN_DATE"
    assert batch_expiry_status(expired["batch"], as_of=date.today()) == "EXPIRED"


def test_fefo_excludes_expired_reserved_and_compromised_stock():
    fixture = make_inventory(lot="LOT-LATE", expiry_days=90, on_hand="20")
    early = make_inventory(lot="LOT-EARLY", expiry_days=20, on_hand="20")
    make_inventory(lot="LOT-EXPIRED", expiry_days=-1, on_hand="50")
    make_inventory(lot="LOT-COMPROMISED", expiry_days=10, on_hand="50",
                   storage_condition=InventoryBatch.StorageCondition.COMPROMISED)
    reserved_out = make_inventory(lot="LOT-RESERVED", expiry_days=5, on_hand="10", reserved="10")

    ordered = list(fefo_batches(facility_id=fixture["facility"].pk,
                                commodity_id=fixture["commodity"].pk, as_of=date.today()))

    assert [batch.pk for batch in ordered] == [early["batch"].pk, fixture["batch"].pk]
    assert reserved_out["batch"].available_quantity == Decimal("0")


def test_reservation_reduces_available_and_issue_cannot_consume_reserved_stock():
    fixture = make_inventory(on_hand="10")
    batch = fixture["batch"]
    key = uuid.uuid4()
    movement, created = record_stock_movement(
        batch_id=batch.pk, movement_type="RESERVATION", quantity="4", provenance=fixture["provenance"],
        source=fixture["source"], idempotency_key=key,
    )
    batch.refresh_from_db()
    assert created is True
    assert movement.reserved_delta == Decimal("4")
    assert batch.available_quantity == Decimal("6")

    with pytest.raises(StockConflict):
        record_stock_movement(batch_id=batch.pk, movement_type="ISSUE", quantity="7",
                              provenance=fixture["provenance"], source=fixture["source"])
    batch.refresh_from_db()
    assert batch.on_hand_quantity == Decimal("10")
    assert batch.reserved_quantity == Decimal("4")


def test_fefo_issue_consumes_earliest_lots_first_atomically_and_is_idempotent():
    early = make_inventory(lot="LOT-EXPIRING-FIRST", expiry_days=15, on_hand="5")
    late = make_inventory(lot="LOT-EXPIRING-SECOND", expiry_days=90, on_hand="10")
    idempotency_key = uuid.uuid4()

    movements, created = issue_fefo_stock(
        facility_id=early["facility"].pk, commodity_id=early["commodity"].pk,
        quantity="12", provenance=early["provenance"], source=early["source"],
        idempotency_key=idempotency_key,
    )
    replay, replay_created = issue_fefo_stock(
        facility_id=early["facility"].pk, commodity_id=early["commodity"].pk,
        quantity="12", provenance=early["provenance"], source=early["source"],
        idempotency_key=idempotency_key,
    )
    early["batch"].refresh_from_db()
    late["batch"].refresh_from_db()

    assert created is True
    assert replay_created is False
    assert [movement.batch_id for movement in movements] == [early["batch"].pk, late["batch"].pk]
    assert len(replay) == 2
    assert early["batch"].on_hand_quantity == Decimal("0")
    assert late["batch"].on_hand_quantity == Decimal("3")


def test_expired_stock_cannot_be_issued_even_if_a_batch_uuid_is_known():
    expired = make_inventory(lot="LOT-PAST", expiry_days=-1, on_hand="3")
    with pytest.raises(StockConflict, match="Expired stock"):
        record_stock_movement(batch_id=expired["batch"].pk, movement_type="ISSUE", quantity="1",
                              provenance=expired["provenance"], source=expired["source"])


def test_movements_are_atomic_append_only_and_snapshot_the_new_balance():
    fixture = make_inventory(on_hand="10")
    movement, _ = record_stock_movement(
        batch_id=fixture["batch"].pk, movement_type="ISSUE", quantity="3",
        provenance=fixture["provenance"], source=fixture["source"],
    )
    fixture["batch"].refresh_from_db()
    snapshot = StockSnapshot.objects.get(batch=fixture["batch"])

    assert fixture["batch"].on_hand_quantity == Decimal("7")
    assert snapshot.on_hand_quantity == Decimal("7")
    assert snapshot.reserved_quantity == Decimal("0")
    movement.reason = "tampered"
    with pytest.raises(ValidationError):
        movement.save()
    with pytest.raises(ValidationError):
        movement.delete()


def test_negative_balances_are_blocked_by_service_and_database_constraints():
    fixture = make_inventory(on_hand="3")
    with pytest.raises(StockConflict):
        record_stock_movement(batch_id=fixture["batch"].pk, movement_type="ISSUE", quantity="4",
                              provenance=fixture["provenance"], source=fixture["source"])
    assert StockMovement.objects.filter(batch=fixture["batch"]).count() == 0
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            InventoryBatch.objects.filter(pk=fixture["batch"].pk).update(on_hand_quantity=Decimal("-1"))


def test_missing_and_zero_consumption_are_distinct_and_days_use_facility_total():
    fixture = make_inventory(on_hand="100")
    second = make_inventory(lot="LOT-SECOND", on_hand="20")
    missing = stock_status_by_batch([fixture["batch"]])[fixture["batch"].pk]
    assert missing["consumption"].status == "MISSING"
    assert missing["daysOfStock"] is None

    ConsumptionObservation.objects.create(
        facility=fixture["facility"], commodity=fixture["commodity"],
        interval_start=date.today() - timedelta(days=7), interval_end=date.today(),
        quantity_consumed=Decimal("0"), unit="unit", provenance=fixture["provenance"],
    )
    zero = stock_status_by_batch([fixture["batch"], second["batch"]])
    assert zero[fixture["batch"].pk]["consumption"].status == "ZERO"
    assert zero[fixture["batch"].pk]["daysOfStock"] is None

    ConsumptionObservation.objects.filter(facility=fixture["facility"]).update(quantity_consumed=Decimal("21"))
    with_consumption = stock_status_by_batch([fixture["batch"], second["batch"]])
    assert with_consumption[fixture["batch"].pk]["daysOfStock"] == Decimal("40")
    assert with_consumption[second["batch"].pk]["daysOfStock"] == Decimal("40")


def test_opt_in_demo_command_creates_only_synthetic_kenya_and_nigeria_inventory():
    with override_settings(DEBUG=True):
        call_command("load_inventory_demo")

    batches = InventoryBatch.objects.select_related("provenance", "facility__country")
    assert {batch.facility.country.code for batch in batches} == {"KE", "NG"}
    assert all(batch.provenance.origin == "SIMULATED" for batch in batches)


def test_demo_command_refuses_non_debug_settings():
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="restricted to DEBUG"):
            call_command("load_inventory_demo")
