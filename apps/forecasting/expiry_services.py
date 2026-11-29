from datetime import timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.inventory.models import ConsumptionObservation, InventoryBatch
from apps.inventory.services import expiry_risk_queryset, resolve_expiry_window
from apps.provenance.models import ProvenanceRecord
from engines.demand.expiry import assess_expiry
from engines.demand.forecast import calculate_demand_forecast

from .models import CommodityPriceObservation, StockoutPeriod


def _consumption_assessments(batches, *, as_of):
    pairs = {(batch.facility_id, batch.commodity_id) for batch in batches}
    result = {}
    for facility_id, commodity_id in pairs:
        cutoff = as_of - timedelta(days=90)
        observations = ConsumptionObservation.objects.filter(
            facility_id=facility_id, commodity_id=commodity_id,
            interval_start__gte=cutoff, interval_end__lte=as_of,
        ).order_by("interval_start", "interval_end")
        stockout_rows = StockoutPeriod.objects.filter(
            facility_id=facility_id, commodity_id=commodity_id, starts_on__lte=as_of,
        ).filter(Q(ends_on__isnull=True) | Q(ends_on__gt=cutoff))
        forecast = calculate_demand_forecast(
            observations=[{"interval_start": row.interval_start, "interval_end": row.interval_end,
                           "quantity": row.quantity_consumed} for row in observations],
            stockout_periods=[{"start_date": row.starts_on,
                               "end_date": row.ends_on or (as_of + timedelta(days=1))} for row in stockout_rows],
            horizon_days=1, as_of=as_of, method="MOVING_AVERAGE",
        )
        status = "MISSING" if forecast.daily_rate is None else "ZERO" if forecast.daily_rate == 0 else "AVAILABLE"
        result[(facility_id, commodity_id)] = {"rate": forecast.daily_rate, "status": status,
                                               "warnings": list(forecast.warnings)}
    return result


def _reliable_price(batch, *, as_of):
    return CommodityPriceObservation.objects.filter(
        country_id=batch.facility.country_id,
        commodity_id=batch.commodity_id,
        unit=batch.unit,
        currency_code=batch.facility.country.currency_code,
        verification_status=CommodityPriceObservation.VerificationStatus.VERIFIED,
        valid_from__lte=as_of,
    ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)).filter(
        provenance__origin__in=(ProvenanceRecord.Origin.VERIFIED, ProvenanceRecord.Origin.PUBLIC_SOURCE),
        provenance__quality__in=("HIGH", "MEDIUM"),
        provenance__source__source_type__in=("PUBLIC", "PARTNER", "INTERNAL"),
    ).order_by("-valid_from").first()


def expiry_risk_assessments(queryset, *, expiry_window_days=None, as_of=None):
    """Return batch-level risk facts and potential review flags; never create recommendations."""
    as_of = as_of or timezone.localdate()
    candidates = expiry_risk_queryset(
        queryset, as_of=as_of, expiry_window_days=resolve_expiry_window(expiry_window_days),
    )
    rates = _consumption_assessments(candidates, as_of=as_of)
    results = []
    for batch in candidates:
        pair = (batch.facility_id, batch.commodity_id)
        consumption = rates[pair]
        price = _reliable_price(batch, as_of=as_of)
        assessment = assess_expiry(
            expiry_date=batch.expiry_date,
            as_of=as_of,
            available_quantity=batch.available_quantity,
            daily_consumption=consumption["rate"],
            consumption_status=consumption["status"],
            unit_price=price.unit_price if price else None,
            redistribution_allowed=(batch.storage_condition == InventoryBatch.StorageCondition.COMPLIANT),
            storage_compliant=(batch.storage_condition == InventoryBatch.StorageCondition.COMPLIANT),
        )
        results.append({
            "id": str(batch.pk),
            "batchId": str(batch.pk),
            "facilityId": str(batch.facility_id),
            "facilityName": batch.facility.name,
            "countryCode": batch.facility.country.code,
            "administrativeAreaId": str(batch.facility.administrative_area_id)
            if batch.facility.administrative_area_id else None,
            "commodityId": str(batch.commodity_id),
            "commodityCode": batch.commodity.code,
            "commodityName": batch.commodity.name,
            "batchIdentifier": batch.lot_number,
            "expiryDate": batch.expiry_date,
            "asOf": as_of,
            "daysUntilExpiry": assessment.days_until_expiry,
            "availableQuantityAtRisk": assessment.available_quantity_at_risk,
            "unit": batch.unit,
            "estimatedDailyConsumption": consumption["rate"],
            "consumptionDataStatus": assessment.consumption_status,
            "estimatedDemandBeforeExpiry": assessment.estimated_demand_before_expiry,
            "estimatedUnconsumedQuantity": assessment.estimated_unconsumed_quantity,
            "estimatedValueAtRisk": assessment.estimated_value_at_risk,
            "valueCurrency": price.currency_code if price else None,
            "priceProvenanceId": str(price.provenance_id) if price else None,
            "redistributionEligibility": assessment.redistribution_eligibility,
            "redistributionIsRecommendation": False,
            "qualityWarnings": consumption["warnings"],
            "provenanceOrigin": batch.provenance.origin,
        })
    return sorted(results, key=lambda row: (row["daysUntilExpiry"], row["expiryDate"], row["batchId"]))
