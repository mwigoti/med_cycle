from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, Q, Sum
from django.utils import timezone

from common.exceptions import StockConflict, StockInputError

from .models import (
    ConsumptionObservation,
    InventoryBatch,
    InventoryPolicy,
    StockMovement,
    StockSnapshot,
)


@dataclass(frozen=True)
class ConsumptionRate:
    status: str
    quantity_per_day: Decimal | None
    observed_days: int
    from_date: date | None
    to_date: date | None


def consumption_rates(pairs, *, as_of=None, lookback_days=90, minimum_observed_days=7):
    """Return one consumption state per (facility UUID, commodity UUID).

    Missing observations and observed zero consumption remain separate states.
    Rates only use fully bounded observations in the lookback window.
    """
    as_of = as_of or timezone.localdate()
    cutoff = as_of - timedelta(days=lookback_days)
    pairs = set(pairs)
    if not pairs:
        return {}
    facility_ids = {pair[0] for pair in pairs}
    commodity_ids = {pair[1] for pair in pairs}
    rows = ConsumptionObservation.objects.filter(
        facility_id__in=facility_ids,
        commodity_id__in=commodity_ids,
        interval_start__gte=cutoff,
        interval_end__lte=as_of,
    ).order_by("facility_id", "commodity_id", "interval_start", "interval_end")
    totals = defaultdict(lambda: {"quantity": Decimal("0"), "days": 0, "from": None, "to": None})
    for row in rows:
        key = (row.facility_id, row.commodity_id)
        if key not in pairs:
            continue
        duration = (row.interval_end - row.interval_start).days
        values = totals[key]
        values["quantity"] += row.quantity_consumed
        values["days"] += duration
        values["from"] = row.interval_start if values["from"] is None else min(values["from"], row.interval_start)
        values["to"] = row.interval_end if values["to"] is None else max(values["to"], row.interval_end)

    results = {}
    for pair in pairs:
        values = totals.get(pair)
        if values is None or values["days"] < minimum_observed_days:
            results[pair] = ConsumptionRate("MISSING", None, values["days"] if values else 0,
                                            values["from"] if values else None,
                                            values["to"] if values else None)
        elif values["quantity"] == 0:
            results[pair] = ConsumptionRate("ZERO", Decimal("0"), values["days"], values["from"], values["to"])
        else:
            results[pair] = ConsumptionRate(
                "AVAILABLE", values["quantity"] / Decimal(values["days"]), values["days"],
                values["from"], values["to"],
            )
    return results


def policy_for(country_id, commodity_id):
    policy = InventoryPolicy.objects.filter(country_id=country_id, commodity_id=commodity_id, is_active=True).first()
    if policy:
        return policy
    return InventoryPolicy.objects.filter(country_id=country_id, commodity__isnull=True, is_active=True).first()


def batch_expiry_status(batch, *, as_of=None, expiry_window_days=None):
    as_of = as_of or timezone.localdate()
    if batch.expiry_date is None:
        return "UNKNOWN"
    days_until_expiry = (batch.expiry_date - as_of).days
    if days_until_expiry < 0:
        return "EXPIRED"
    if expiry_window_days is None:
        policy = policy_for(batch.facility.country_id, batch.commodity_id)
        expiry_window_days = policy.expiry_risk_window_days if policy else None
    if expiry_window_days is not None and days_until_expiry <= expiry_window_days:
        return "EXPIRING"
    return "IN_DATE"


def days_of_stock(available_quantity, consumption_rate):
    if consumption_rate.status != "AVAILABLE" or not consumption_rate.quantity_per_day:
        return None
    return available_quantity / consumption_rate.quantity_per_day


def batch_stock_status(batch, rate, *, as_of=None, expiry_window_days=None, facility_available=None):
    as_of = as_of or timezone.localdate()
    expiry = batch_expiry_status(batch, as_of=as_of, expiry_window_days=expiry_window_days)
    if expiry == "EXPIRED":
        return "EXPIRED"
    if batch.storage_condition == InventoryBatch.StorageCondition.COMPROMISED:
        return "COMPROMISED"
    if batch.available_quantity <= 0:
        return "OUT_OF_STOCK"
    if expiry == "EXPIRING":
        return "EXPIRING"
    remaining = days_of_stock(
        facility_available if facility_available is not None else batch.available_quantity, rate
    )
    if remaining is None:
        return "UNKNOWN"
    policy = policy_for(batch.facility.country_id, batch.commodity_id)
    if not policy or policy.critical_days_of_stock is None:
        return "UNKNOWN"
    if remaining <= policy.critical_days_of_stock:
        return "CRITICAL"
    if policy.watch_days_of_stock is not None and remaining <= policy.watch_days_of_stock:
        return "WATCH"
    return "HEALTHY"


def stock_status_by_batch(batches, *, as_of=None, expiry_window_days=None):
    batches = list(batches)
    pairs = {(batch.facility_id, batch.commodity_id) for batch in batches}
    rates = consumption_rates(pairs, as_of=as_of)
    available_by_pair = defaultdict(lambda: Decimal("0"))
    if pairs:
        facility_ids = {pair[0] for pair in pairs}
        commodity_ids = {pair[1] for pair in pairs}
        balances = InventoryBatch.objects.filter(
            facility_id__in=facility_ids,
            commodity_id__in=commodity_ids,
        ).exclude(
            storage_condition=InventoryBatch.StorageCondition.COMPROMISED
        ).filter(
            Q(expiry_date__isnull=True) | Q(expiry_date__gte=as_of or timezone.localdate())
        ).values("facility_id", "commodity_id").annotate(
            on_hand=Sum("on_hand_quantity"), reserved=Sum("reserved_quantity")
        )
        for balance in balances:
            available_by_pair[(balance["facility_id"], balance["commodity_id"])] = (
                balance["on_hand"] or Decimal("0")
            ) - (balance["reserved"] or Decimal("0"))
    result = {}
    for batch in batches:
        rate = rates[(batch.facility_id, batch.commodity_id)]
        facility_available = available_by_pair[(batch.facility_id, batch.commodity_id)]
        result[batch.pk] = {
            "status": batch_stock_status(batch, rate, as_of=as_of, expiry_window_days=expiry_window_days,
                                          facility_available=facility_available),
            "daysOfStock": days_of_stock(facility_available, rate),
            "consumption": rate,
            "expiryStatus": batch_expiry_status(batch, as_of=as_of, expiry_window_days=expiry_window_days),
        }
    return result


def fefo_batches(*, facility_id, commodity_id, as_of=None):
    """Return stock eligible for issue in FEFO order, excluding expired or unsafe stock."""
    as_of = as_of or timezone.localdate()
    return InventoryBatch.objects.filter(
        facility_id=facility_id,
        commodity_id=commodity_id,
        expiry_date__isnull=False,
        expiry_date__gte=as_of,
        storage_condition=InventoryBatch.StorageCondition.COMPLIANT,
        on_hand_quantity__gt=0,
    ).exclude(on_hand_quantity__lte=F("reserved_quantity")).order_by("expiry_date", "received_at", "created_at")


@transaction.atomic
def issue_fefo_stock(*, facility_id, commodity_id, quantity, provenance, actor=None, source=None,
                     occurred_at=None, reason="", idempotency_key=None):
    """Issue stock across locked, eligible batches in first-expiry-first-out order."""
    try:
        requested = Decimal(str(quantity))
    except Exception as exc:
        raise StockInputError("Quantity must be a decimal value.") from exc
    if not requested.is_finite() or requested <= 0:
        raise StockInputError("Quantity must be greater than zero.")

    operation_type = "FEFO_ISSUE"
    if idempotency_key:
        prior = list(StockMovement.objects.filter(
            reference_type=operation_type, reference_id=idempotency_key,
        ).order_by("occurred_at", "created_at"))
        if prior:
            issued = sum((-movement.on_hand_delta for movement in prior), Decimal("0"))
            if issued == requested and all(movement.movement_type == StockMovement.MovementType.ISSUE for movement in prior):
                return prior, False
            raise StockConflict("Idempotency key was already used for a different FEFO issue.")

    candidates = list(fefo_batches(facility_id=facility_id, commodity_id=commodity_id).select_for_update())
    if not candidates:
        raise StockConflict("No eligible unreserved stock is available for FEFO issue.")
    total_available = sum((batch.available_quantity for batch in candidates), Decimal("0"))
    if total_available < requested:
        raise StockConflict("Insufficient eligible stock for the requested FEFO issue.")

    remaining = requested
    movements = []
    for batch in candidates:
        take = min(batch.available_quantity, remaining)
        if take <= 0:
            continue
        movement_key = uuid.uuid5(idempotency_key, str(batch.pk)) if idempotency_key else None
        movement, _ = record_stock_movement(
            batch_id=batch.pk,
            movement_type=StockMovement.MovementType.ISSUE,
            quantity=take,
            provenance=provenance,
            actor=actor,
            source=source,
            occurred_at=occurred_at,
            reason=reason,
            reference_type=operation_type,
            reference_id=idempotency_key,
            idempotency_key=movement_key,
        )
        movements.append(movement)
        remaining -= take
        if remaining == 0:
            break
    return movements, True


def inventory_summary(*, queryset, group_by="commodity"):
    """Aggregate batch balances once in the database and serialize stable groups."""
    keys = {
        "commodity": ("commodity_id", "commodity__code", "commodity__name", "unit"),
        "facility": ("facility_id", "facility__name", "facility__country__code", "unit"),
        "adminArea": ("facility__administrative_area_id", "facility__administrative_area__name",
                      "facility__country__code", "commodity_id", "commodity__code", "commodity__name", "unit"),
    }
    if group_by not in keys:
        raise StockInputError("groupBy must be commodity, facility, or adminArea.")
    fields = keys[group_by]
    groups = queryset.values(*fields).annotate(
        batch_count=Count("id"),
        on_hand=Sum("on_hand_quantity"),
        reserved=Sum("reserved_quantity"),
        last_verified=Max("last_verified_at"),
    ).order_by(*fields)
    results = []
    for group in groups:
        on_hand = group["on_hand"] or Decimal("0")
        reserved = group["reserved"] or Decimal("0")
        if group_by == "commodity":
            group_identity = {"commodityId": str(group["commodity_id"]), "code": group["commodity__code"],
                              "name": group["commodity__name"]}
        elif group_by == "facility":
            group_identity = {"facilityId": str(group["facility_id"]), "name": group["facility__name"],
                              "countryCode": group["facility__country__code"]}
        else:
            group_identity = {"administrativeAreaId": str(group["facility__administrative_area_id"])
                              if group["facility__administrative_area_id"] else None,
                              "name": group["facility__administrative_area__name"],
                              "countryCode": group["facility__country__code"],
                              "commodityId": str(group["commodity_id"]), "commodityCode": group["commodity__code"],
                              "commodityName": group["commodity__name"]}
        results.append({
            **group_identity,
            "batchCount": group["batch_count"],
            "quantityOnHand": on_hand,
            "quantityReserved": reserved,
            "quantityAvailable": on_hand - reserved,
            "unit": group["unit"],
            "lastVerifiedAt": group["last_verified"],
        })
    return results


@transaction.atomic
def record_stock_movement(*, batch_id, movement_type, quantity, provenance, actor=None,
                          source=None, occurred_at=None, reason="", reference_type="", reference_id=None,
                          idempotency_key=None, adjustment_direction=None, request_id=""):
    """Lock the batch, record immutable movement evidence and update balance atomically."""
    try:
        quantity = Decimal(str(quantity))
    except Exception as exc:
        raise StockInputError("Quantity must be a decimal value.") from exc
    if not quantity.is_finite() or quantity <= 0:
        raise StockInputError("Quantity must be greater than zero.")

    if idempotency_key:
        existing = StockMovement.objects.filter(batch_id=batch_id, idempotency_key=idempotency_key).first()
        if existing:
            expected_on_hand, expected_reserved = _movement_deltas(movement_type, quantity, adjustment_direction)
            if (existing.movement_type == movement_type and existing.on_hand_delta == expected_on_hand
                    and existing.reserved_delta == expected_reserved):
                return existing, False
            raise StockConflict("Idempotency key was already used for a different movement.")

    try:
        batch = InventoryBatch.objects.select_for_update().select_related("facility", "commodity").get(pk=batch_id)
    except InventoryBatch.DoesNotExist as exc:
        raise StockInputError("Inventory batch was not found.") from exc

    if idempotency_key:
        existing = StockMovement.objects.filter(batch=batch, idempotency_key=idempotency_key).first()
        if existing:
            expected_on_hand, expected_reserved = _movement_deltas(movement_type, quantity, adjustment_direction)
            if (existing.movement_type == movement_type and existing.on_hand_delta == expected_on_hand
                    and existing.reserved_delta == expected_reserved):
                return existing, False
            raise StockConflict("Idempotency key was already used for a different movement.")

    previous = {"onHand": str(batch.on_hand_quantity), "reserved": str(batch.reserved_quantity)}
    on_hand_delta, reserved_delta = _movement_deltas(movement_type, quantity, adjustment_direction)
    next_on_hand = batch.on_hand_quantity + on_hand_delta
    next_reserved = batch.reserved_quantity + reserved_delta
    if next_on_hand < 0 or next_reserved < 0 or next_reserved > next_on_hand:
        raise StockConflict("Movement would make stock negative or consume reserved stock.")

    if movement_type in (StockMovement.MovementType.ISSUE, StockMovement.MovementType.TRANSFER_OUT):
        if batch.storage_condition != InventoryBatch.StorageCondition.COMPLIANT:
            raise StockConflict("Issue or transfer-out requires compliant storage condition.")
        if batch.expiry_date is not None and batch.expiry_date < timezone.localdate():
            raise StockConflict("Expired stock cannot be issued or transferred out.")
        if batch.available_quantity < quantity:
            raise StockConflict("Insufficient unreserved stock for this movement.")
    elif movement_type == StockMovement.MovementType.RESERVATION and batch.available_quantity < quantity:
        raise StockConflict("Insufficient unreserved stock to reserve this quantity.")
    elif movement_type == StockMovement.MovementType.RELEASE and batch.reserved_quantity < quantity:
        raise StockConflict("Release quantity exceeds reserved stock.")

    if source and provenance.source_id and source.pk != provenance.source_id:
        raise StockInputError("Source must match the provenance source.")
    if batch.unit != batch.commodity.unit_of_measure:
        raise StockInputError("Batch unit must match the commodity unit of measure.")

    try:
        movement = StockMovement.objects.create(
            batch=batch,
            movement_type=movement_type,
            on_hand_delta=on_hand_delta,
            reserved_delta=reserved_delta,
            unit=batch.unit,
            occurred_at=occurred_at or timezone.now(),
            reference_type=reference_type,
            reference_id=reference_id,
            reason=reason,
            actor=actor,
            source=source,
            provenance=provenance,
            idempotency_key=idempotency_key,
        )
    except IntegrityError as exc:
        raise StockConflict("A movement with this idempotency key already exists.") from exc

    batch.on_hand_quantity = next_on_hand
    batch.reserved_quantity = next_reserved
    if movement_type in (StockMovement.MovementType.RECEIPT, StockMovement.MovementType.TRANSFER_IN):
        batch.quantity_received += quantity
    batch.save(update_fields=("on_hand_quantity", "reserved_quantity", "quantity_received", "updated_at"))
    StockSnapshot.objects.create(
        batch=batch,
        on_hand_quantity=next_on_hand,
        reserved_quantity=next_reserved,
        unit=batch.unit,
        captured_at=movement.occurred_at,
        source=source,
        provenance=provenance,
    )
    if movement_type == StockMovement.MovementType.ADJUSTMENT:
        from apps.audit.services import record_audit
        record_audit(action="INVENTORY_ADJUSTMENT", entity=batch, actor=actor,
                     before=previous,
                     after={"onHand": str(next_on_hand), "reserved": str(next_reserved),
                            "movementId": str(movement.pk), "quantity": str(quantity),
                            "direction": adjustment_direction}, reason=reason,
                     request_id=request_id)
    return movement, True


def _movement_deltas(movement_type, quantity, adjustment_direction=None):
    positive_on_hand = {StockMovement.MovementType.RECEIPT, StockMovement.MovementType.TRANSFER_IN}
    negative_on_hand = {StockMovement.MovementType.ISSUE, StockMovement.MovementType.TRANSFER_OUT}
    if movement_type in positive_on_hand:
        return quantity, Decimal("0")
    if movement_type in negative_on_hand:
        return -quantity, Decimal("0")
    if movement_type == StockMovement.MovementType.RESERVATION:
        return Decimal("0"), quantity
    if movement_type == StockMovement.MovementType.RELEASE:
        return Decimal("0"), -quantity
    if movement_type == StockMovement.MovementType.ADJUSTMENT:
        if adjustment_direction == "INCREASE":
            return quantity, Decimal("0")
        if adjustment_direction == "DECREASE":
            return -quantity, Decimal("0")
        raise StockInputError("Adjustment requires direction INCREASE or DECREASE.")
    raise StockInputError("Unsupported stock movement type.")


def expiry_risk_queryset(queryset, *, as_of=None, expiry_window_days=None):
    """Return expired and configured expiring batches; omit unknown expiry dates."""
    as_of = as_of or timezone.localdate()
    candidates = list(queryset.filter(expiry_date__isnull=False).select_related("facility", "commodity"))
    risks = []
    for batch in candidates:
        window = expiry_window_days
        if window is None:
            policy = policy_for(batch.facility.country_id, batch.commodity_id)
            window = policy.expiry_risk_window_days if policy else None
        if batch.expiry_date < as_of or (window is not None and batch.expiry_date <= as_of + timedelta(days=window)):
            risks.append(batch)
    return risks


def resolve_expiry_window(value):
    if value in (None, ""):
        return None
    try:
        window = int(value)
    except (TypeError, ValueError) as exc:
        raise StockInputError("expiryPeriodDays must be an integer from 0 to 3650.") from exc
    if not 0 <= window <= 3650:
        raise StockInputError("expiryPeriodDays must be an integer from 0 to 3650.")
    return window
