from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.geography.models import AdministrativeArea
from apps.inventory.models import ConsumptionObservation, InventoryBatch
from apps.capacity.models import FacilityCapacity
from apps.surveillance.models import DiseaseSignal
from engines.demand.forecast import calculate_demand_forecast

from .models import ForecastPoint, ForecastRun, PopulationContext, StockoutPeriod, SupplierLeadTime


def _area_descendants(area_id):
    if not area_id:
        return []
    ids = [area_id]
    frontier = [area_id]
    while frontier:
        children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        ids.extend(children)
        frontier = children
    return ids


def run_demand_forecast(run_id):
    with transaction.atomic():
        run = ForecastRun.objects.select_related(
            "country", "facility", "facility__administrative_area", "commodity"
        ).select_for_update(of=("self",)).get(pk=run_id)
        if run.status in (ForecastRun.Status.COMPLETED, ForecastRun.Status.RUNNING):
            return run
        run.status = ForecastRun.Status.RUNNING
        run.error_code = ""
        run.error_message = ""
        run.save(update_fields=("status", "error_code", "error_message", "updated_at"))

    as_of = timezone.localdate()
    history_cutoff = as_of - timedelta(days=730)
    observations_qs = ConsumptionObservation.objects.filter(
        facility=run.facility, commodity=run.commodity,
        interval_start__gte=history_cutoff, interval_end__lte=as_of,
    ).order_by("interval_start", "interval_end")
    observations = [{"interval_start": row.interval_start, "interval_end": row.interval_end,
                    "quantity": row.quantity_consumed} for row in observations_qs]
    stockout_qs = StockoutPeriod.objects.filter(
        facility=run.facility, commodity=run.commodity, starts_on__lte=as_of,
    ).filter(Q(ends_on__isnull=True) | Q(ends_on__gt=history_cutoff))
    stockouts = [{"start_date": row.starts_on, "end_date": row.ends_on or (as_of + timedelta(days=1))}
                 for row in stockout_qs]

    inventory_batches = list(InventoryBatch.objects.filter(
        facility=run.facility, commodity=run.commodity,
    ).filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=as_of)))
    eligible_batches = [row for row in inventory_batches
                        if row.storage_condition == InventoryBatch.StorageCondition.COMPLIANT]
    current_stock = (sum((row.available_quantity for row in eligible_batches), Decimal("0"))
                     if inventory_batches else None)

    area_ids = _area_descendants(run.facility.administrative_area_id)
    recent_from = as_of - timedelta(days=90)
    disease_signal_count = 0
    if area_ids:
        disease_signal_count = DiseaseSignal.objects.filter(
            country=run.country, administrative_area_id__in=area_ids,
            reporting_period__end_date__gte=recent_from, reporting_period__end_date__lte=as_of,
            classification__in=(DiseaseSignal.Classification.REPORTED,
                                DiseaseSignal.Classification.VERIFIED,
                                DiseaseSignal.Classification.UNDER_REVIEW),
        ).count()
    population = None
    if run.facility.administrative_area_id:
        population = PopulationContext.objects.filter(
            administrative_area_id=run.facility.administrative_area_id, observed_on__lte=as_of,
        ).select_related("provenance").first()
    lead_time = SupplierLeadTime.objects.filter(
        facility=run.facility, commodity=run.commodity, observed_on__lte=as_of,
    ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)).select_related("provenance").first()
    facility_capacity = FacilityCapacity.objects.filter(
        facility=run.facility, reporting_period__end_date__lte=as_of,
    ).select_related("provenance").order_by("-reporting_period__end_date").first()

    generated_at = timezone.now()
    result = calculate_demand_forecast(
        observations=observations,
        horizon_days=run.horizon_days,
        as_of=as_of,
        current_stock=current_stock,
        stockout_periods=stockouts,
        method=run.requested_method,
        generated_at=generated_at,
    )
    warnings = list(result.warnings)
    if disease_signal_count:
        warnings.append("DISEASE_SURVEILLANCE_CONTEXT_CAPTURED_NOT_APPLIED_TO_BASELINE")
    if population:
        warnings.append("POPULATION_CONTEXT_CAPTURED_NOT_APPLIED_TO_BASELINE")
    if lead_time:
        warnings.append("SUPPLIER_LEAD_TIME_CAPTURED_NOT_APPLIED_TO_DEMAND_VALUES")
    if facility_capacity or run.facility.facility_type_code:
        warnings.append("FACILITY_CHARACTERISTICS_CAPTURED_NOT_USED_FOR_SCALING")
    if inventory_batches and not eligible_batches:
        warnings.append("NO_COMPLIANT_UNEXPIRED_INVENTORY_INCLUDED")

    input_summary = {
        "consumptionObservationCount": len(observations),
        "stockoutPeriodCount": len(stockouts),
        "surveillanceSignalCount": disease_signal_count,
        "populationContextId": str(population.pk) if population else None,
        "population": population.population if population else None,
        "populationObservedOn": population.observed_on.isoformat() if population else None,
        "supplierLeadTimeDays": lead_time.lead_time_days if lead_time else None,
        "facilityTypeCode": run.facility.facility_type_code or None,
        "facilityCapacityId": str(facility_capacity.pk) if facility_capacity else None,
        "currentAvailableInventory": str(current_stock) if current_stock is not None else None,
        "inventoryDataStatus": ("MISSING" if current_stock is None else
                                "NO_ELIGIBLE_STOCK" if not eligible_batches else "REPORTED"),
        "stockoutAdjusted": bool(stockouts),
    }
    unit = run.commodity.unit_of_measure
    quant = Decimal("0.001")
    with transaction.atomic():
        run = ForecastRun.objects.select_for_update().get(pk=run_id)
        run.points.all().delete()
        ForecastPoint.objects.bulk_create([
            ForecastPoint(
                run=run, target_date=point["target_date"], unit=unit,
                forecast_quantity=point["forecast_quantity"].quantize(quant, rounding=ROUND_HALF_UP),
                lower_bound=point["lower_bound"].quantize(quant, rounding=ROUND_HALF_UP)
                if point["lower_bound"] is not None else None,
                upper_bound=point["upper_bound"].quantize(quant, rounding=ROUND_HALF_UP)
                if point["upper_bound"] is not None else None,
                uncertainty_method=result.uncertainty_method or "",
            ) for point in result.points
        ])
        run.status = ForecastRun.Status.COMPLETED
        run.method = result.method
        run.model_version = result.model_version
        run.input_start_date = result.input_start_date
        run.input_end_date = result.input_end_date
        run.generated_at = result.generated_at
        run.completed_at = timezone.now()
        run.input_summary = input_summary
        run.quality_warnings = list(dict.fromkeys(warnings))
        run.save(update_fields=("status", "method", "model_version", "input_start_date", "input_end_date",
                                "generated_at", "completed_at", "input_summary", "quality_warnings", "updated_at"))
        return run


def fail_forecast_run(run_id, *, error_code="FORECAST_FAILED", message="Forecast calculation failed."):
    ForecastRun.objects.filter(pk=run_id, status__in=(ForecastRun.Status.PENDING, ForecastRun.Status.RUNNING)).update(
        status=ForecastRun.Status.FAILED, error_code=error_code, error_message=message,
        completed_at=timezone.now(),
    )
