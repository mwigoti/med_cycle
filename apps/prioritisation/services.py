from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.capacity.models import FacilityCapacity
from apps.facilities.models import Facility
from apps.forecasting.models import PopulationContext, SupplierLeadTime
from apps.geography.models import AdministrativeArea
from apps.inventory.models import ConsumptionObservation, InventoryBatch, StockSnapshot
from apps.prioritisation.models import (DiseaseCommodityRelevance, PopulationVulnerability, PriorityRun,
                                        PriorityScore)
from apps.surveillance.models import DiseaseSignal
from engines.demand.forecast import calculate_demand_forecast
from engines.prioritisation import DEFAULT_WEIGHTS, MODEL_VERSION
from engines.prioritisation.scoring import score_targets, validate_thresholds, validate_weights


def area_descendant_ids(area_id):
    if not area_id:
        return []
    result, frontier = [area_id], [area_id]
    while frontier:
        children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        result.extend(children)
        frontier = children
    return result


def _quality_confidence(provenance, verification=None):
    if provenance is None:
        return 0.25
    quality = (provenance.quality or "UNKNOWN").upper()
    confidence = {"HIGH": 0.9, "MEDIUM": 0.75, "LOW": 0.5, "UNKNOWN": 0.35, "SYNTHETIC": 0.2}.get(quality, 0.35)
    if provenance.origin == "SIMULATED":
        confidence = min(confidence, 0.2)
    if verification == DiseaseSignal.VerificationStatus.VERIFIED:
        confidence = min(1.0, confidence + 0.05)
    elif verification in (DiseaseSignal.VerificationStatus.PENDING, DiseaseSignal.VerificationStatus.NOT_ASSESSED):
        confidence *= 0.8
    return confidence


def _json_safe(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {key: _json_safe(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(child) for child in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _population_for_area(area_id, as_of):
    return PopulationContext.objects.filter(
        administrative_area_id=area_id, observed_on__lte=as_of,
    ).select_related("provenance").first()


def _vulnerability_for_area(area_id, as_of):
    if not area_id:
        return None
    return PopulationVulnerability.objects.filter(
        administrative_area_id=area_id, observed_on__lte=as_of,
    ).select_related("provenance").first()


def _epidemiological_indicator(*, area_id, country, commodity_id, period, relevance_map):
    if not relevance_map:
        return {"value": None, "confidence": None, "missing_reason": "NO_DISEASE_COMMODITY_RELEVANCE_CONFIGURED"}
    if not area_id:
        return {"value": None, "confidence": None, "missing_reason": "NO_ADMINISTRATIVE_AREA"}
    signals = DiseaseSignal.objects.filter(
        country=country, administrative_area_id=area_id, reporting_period=period,
        disease_id__in=relevance_map,
        classification__in=(DiseaseSignal.Classification.REPORTED, DiseaseSignal.Classification.VERIFIED,
                            DiseaseSignal.Classification.UNDER_REVIEW),
    ).select_related("provenance")
    weighted_cases = Decimal("0")
    valid_count = 0
    confidences = []
    provenance_origins = []
    for signal in signals:
        case_count = signal.cases_reported if signal.cases_reported is not None else signal.cases_confirmed
        if case_count is None:
            continue
        weighted_cases += Decimal(case_count) * relevance_map[signal.disease_id]
        valid_count += 1
        confidences.append(_quality_confidence(signal.provenance, signal.verification_status))
        provenance_origins.append(signal.provenance.origin)
    if not valid_count:
        return {"value": None, "confidence": None, "missing_reason": "NO_CASE_COUNTS_REPORTED_FOR_PERIOD"}
    population = _population_for_area(area_id, period.end_date)
    if population is None or population.population <= 0:
        return {"value": None, "confidence": None, "missing_reason": "POPULATION_DENOMINATOR_NOT_REPORTED"}
    confidence = sum(confidences) / len(confidences) * _quality_confidence(population.provenance)
    return {"value": float(weighted_cases * Decimal(100000) / Decimal(population.population)),
            "confidence": confidence, "missing_reason": None,
            "context": {"signalCount": valid_count, "populationContextId": str(population.pk),
                        "population": population.population},
            "provenance_origins": provenance_origins + [population.provenance.origin]}


def _consumption_indicator(*, facility, commodity, as_of):
    start = as_of - timedelta(days=90)
    rows = list(ConsumptionObservation.objects.filter(
        facility=facility, commodity=commodity, interval_start__gte=start, interval_end__lte=as_of,
    ).select_related("provenance").order_by("interval_start", "interval_end"))
    stockouts = list(facility.stockout_periods.filter(
        commodity=commodity, starts_on__lte=as_of,
    ).filter(Q(ends_on__isnull=True) | Q(ends_on__gt=start)))
    stockout_intervals = [(row.starts_on, row.ends_on or (as_of + timedelta(days=1))) for row in stockouts]
    result = calculate_demand_forecast(
        observations=[{"interval_start": row.interval_start, "interval_end": row.interval_end,
                       "quantity": row.quantity_consumed} for row in rows],
        stockout_periods=[{"start_date": left, "end_date": right} for left, right in stockout_intervals],
        horizon_days=1, as_of=as_of, method="MOVING_AVERAGE", min_observed_days=7,
    )
    eligible = [row for row in rows if not any(row.interval_start < end and row.interval_end > start
                                               for start, end in stockout_intervals)]
    if result.daily_rate is None:
        reason = ("STOCKOUT_CENSORED_CONSUMPTION_INSUFFICIENT" if stockouts
                  else "INSUFFICIENT_NON_STOCKOUT_CONSUMPTION_HISTORY")
        return {"value": None, "confidence": None, "missing_reason": reason,
                "observedDays": result.observed_days, "warnings": list(result.warnings),
                "provenance_origins": [row.provenance.origin for row in rows]}
    source_confidence = (sum(_quality_confidence(row.provenance) for row in eligible) / len(eligible)
                         if eligible else 0.25)
    coverage = min(1.0, result.observed_days / 28)
    return {"value": float(result.daily_rate), "confidence": source_confidence * coverage,
            "missing_reason": None, "observedDays": result.observed_days,
            "warnings": list(result.warnings),
            "provenance_origins": [row.provenance.origin for row in eligible]}


def _inventory_available(*, facility, commodity, as_of):
    batches = list(InventoryBatch.objects.filter(
        facility=facility, commodity=commodity, created_at__date__lte=as_of,
    ).filter(Q(expiry_date__isnull=True) | Q(expiry_date__gte=as_of)))
    if not batches:
        return {"value": None, "confidence": None, "missing_reason": "NO_INVENTORY_BATCH_RECORDS",
                "provenance_origins": []}
    current = as_of >= timezone.localdate()
    snapshots = {}
    if not current:
        snapshot_rows = StockSnapshot.objects.filter(batch__in=batches, captured_at__date__lte=as_of).order_by(
            "batch_id", "-captured_at"
        )
        for snapshot in snapshot_rows:
            snapshots.setdefault(snapshot.batch_id, snapshot)
        if any(batch.pk not in snapshots for batch in batches):
            return {"value": None, "confidence": None, "missing_reason": "HISTORICAL_STOCK_SNAPSHOT_INCOMPLETE"}
    available = Decimal("0")
    confidence_values = []
    eligible_count = 0
    for batch in batches:
        if batch.storage_condition != InventoryBatch.StorageCondition.COMPLIANT:
            continue
        if current:
            on_hand, reserved, unit = batch.on_hand_quantity, batch.reserved_quantity, batch.unit
        else:
            snapshot = snapshots[batch.pk]
            on_hand, reserved, unit = snapshot.on_hand_quantity, snapshot.reserved_quantity, snapshot.unit
        if unit != commodity.unit_of_measure:
            continue
        available += max(Decimal("0"), on_hand - reserved)
        eligible_count += 1
        confidence_values.append(_quality_confidence(batch.provenance))
    if not eligible_count:
        return {"value": Decimal("0"), "confidence": 0.2, "missing_reason": None,
                "provenance_origins": [batch.provenance.origin for batch in batches],
                "warnings": ["NO_COMPLIANT_STOCK_INCLUDED"]}
    return {"value": available, "confidence": sum(confidence_values) / len(confidence_values),
            "missing_reason": None, "eligibleBatchCount": eligible_count,
            "provenance_origins": [batch.provenance.origin for batch in batches]}


def _capacity_indicator(facility, commodity, as_of):
    capacity = FacilityCapacity.objects.filter(
        facility=facility, reporting_period__end_date__lte=as_of,
    ).select_related("provenance").order_by("-reporting_period__end_date").first()
    if capacity is None:
        return {"value": None, "confidence": None, "missing_reason": "FACILITY_CAPACITY_NOT_REPORTED",
                "provenance_origins": []}
    deficits = []
    if capacity.bed_capacity is not None and capacity.available_beds is not None:
        if capacity.bed_capacity == 0:
            deficits.append(1.0)
        else:
            deficits.append(float(1 - Decimal(capacity.available_beds) / Decimal(capacity.bed_capacity)))
    if commodity.cold_chain_required:
        if capacity.cold_chain_capacity is not None:
            deficits.append(1.0 if capacity.cold_chain_capacity <= 0 else 0.0)
    if not deficits:
        missing = "COLD_CHAIN_CAPACITY_NOT_REPORTED" if commodity.cold_chain_required else "BED_CAPACITY_NOT_REPORTED"
        return {"value": None, "confidence": None, "missing_reason": missing,
                "provenance_origins": [capacity.provenance.origin]}
    return {"value": sum(deficits) / len(deficits), "confidence": _quality_confidence(capacity.provenance),
            "missing_reason": None, "context": {"facilityCapacityId": str(capacity.pk)},
            "provenance_origins": [capacity.provenance.origin]}


def _shortage_indicator(*, facility, commodity, as_of, consumption, inventory):
    if inventory["value"] is None:
        return {"value": None, "confidence": None, "missing_reason": inventory["missing_reason"]}
    if consumption["value"] is None:
        return {"value": None, "confidence": None, "missing_reason": "CONSUMPTION_RATE_REQUIRED_FOR_SHORTAGE_COVERAGE"}
    lead_time = SupplierLeadTime.objects.filter(
        facility=facility, commodity=commodity, observed_on__lte=as_of,
    ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=as_of)).select_related("provenance").first()
    target_days = max(30, lead_time.lead_time_days) if lead_time else 30
    daily_rate = Decimal(str(consumption["value"]))
    required = daily_rate * target_days
    severity = Decimal("0") if required <= 0 else max(Decimal("0"), min(
        Decimal("1"), Decimal("1") - Decimal(inventory["value"]) / required,
    ))
    confidence = min(consumption["confidence"] or 0.2, inventory["confidence"] or 0.2)
    warnings = [] if lead_time else ["SUPPLIER_LEAD_TIME_MISSING_DEFAULT_30_DAY_BUFFER_USED"]
    return {"value": float(severity), "confidence": confidence, "missing_reason": None,
            "context": {"targetCoverageDays": target_days,
                        "supplierLeadTimeDays": lead_time.lead_time_days if lead_time else None},
            "warnings": warnings,
            "provenance_origins": inventory.get("provenance_origins", []) + consumption.get("provenance_origins", [])}


def _facility_raw_record(facility, *, run, relevance_map):
    as_of = run.reporting_period.end_date
    area_id = facility.administrative_area_id
    epidemiological = _epidemiological_indicator(
        area_id=area_id, country=run.country, commodity_id=run.commodity_id,
        period=run.reporting_period, relevance_map=relevance_map,
    )
    consumption = _consumption_indicator(facility=facility, commodity=run.commodity, as_of=as_of)
    inventory = _inventory_available(facility=facility, commodity=run.commodity, as_of=as_of)
    capacity = _capacity_indicator(facility, run.commodity, as_of)
    shortage = _shortage_indicator(facility=facility, commodity=run.commodity, as_of=as_of,
                                   consumption=consumption, inventory=inventory)
    vulnerability = _vulnerability_for_area(area_id, as_of)
    v_indicator = ({"value": float(vulnerability.vulnerability_index),
                    "confidence": float(vulnerability.confidence) if vulnerability.confidence is not None
                    else _quality_confidence(vulnerability.provenance), "missing_reason": None,
                    "provenance_origins": [vulnerability.provenance.origin]}
                   if vulnerability else {"value": None, "confidence": None,
                                          "missing_reason": "POPULATION_VULNERABILITY_NOT_REPORTED"})
    indicators = {
        "E": epidemiological,
        "D": consumption,
        "V": v_indicator,
        "C": capacity,
        "S": shortage,
    }
    context = {
        "facilityName": facility.name,
        "facilityTypeCode": facility.facility_type_code or None,
        "administrativeAreaId": str(area_id) if area_id else None,
        "accessibilityTreatment": "EXCLUDED_FROM_PRIORITY_SCORE_LOGISTICS_CONSTRAINT_ONLY",
        "provenanceOrigins": list(dict.fromkeys(origin for indicator in indicators.values()
                                                for origin in indicator.get("provenance_origins", []))),
        "indicatorWarnings": list(dict.fromkeys(
            warning for data in (consumption, inventory, shortage) for warning in data.get("warnings", [])
        )),
    }
    return {"target_id": facility.pk, "target_type": "FACILITY", "facility": facility,
            "area_id": area_id, "indicators": indicators, "context": context}


def _mean_indicator(rows, key, *, strict=False):
    present = [row["indicators"][key] for row in rows if row["indicators"][key]["value"] is not None]
    if not present or (strict and len(present) != len(rows)):
        return {"value": None, "confidence": None,
                "missing_reason": "AREA_COMPONENT_DATA_INCOMPLETE" if present else "NO_AREA_COMPONENT_DATA"}
    return {"value": sum(float(row["value"]) for row in present) / len(present),
            "confidence": sum(float(row["confidence"] or 0.2) for row in present) / len(present),
            "missing_reason": None,
            "provenance_origins": list(dict.fromkeys(
                origin for row in rows for origin in row["indicators"][key].get("provenance_origins", []))) }


def _area_raw_record(area, facility_rows, *, run, relevance_map):
    descendants = set(area_descendant_ids(area.pk))
    rows = [row for row in facility_rows if row["area_id"] in descendants]
    epi = _epidemiological_indicator(area_id=area.pk, country=run.country, commodity_id=run.commodity_id,
                                     period=run.reporting_period, relevance_map=relevance_map)
    demand = _mean_indicator(rows, "D", strict=True)
    capacity = _mean_indicator(rows, "C")
    # Area shortage is recomputed from summed usable stock and consumption only when every facility
    # has complete evidence; missing facilities are never silently treated as zero stock/demand.
    if rows and all(row["indicators"]["S"]["value"] is not None for row in rows):
        shortage = _mean_indicator(rows, "S")
    else:
        shortage = {"value": None, "confidence": None,
                    "missing_reason": "AREA_INVENTORY_OR_CONSUMPTION_DATA_INCOMPLETE"}
    vulnerability = _vulnerability_for_area(area.pk, run.reporting_period.end_date)
    vulnerability_indicator = ({"value": float(vulnerability.vulnerability_index),
                                "confidence": float(vulnerability.confidence) if vulnerability.confidence is not None
                                else _quality_confidence(vulnerability.provenance), "missing_reason": None,
                                "provenance_origins": [vulnerability.provenance.origin]}
                               if vulnerability else {"value": None, "confidence": None,
                                                      "missing_reason": "POPULATION_VULNERABILITY_NOT_REPORTED"})
    context = {
        "administrativeAreaId": str(area.pk), "administrativeAreaName": area.name,
        "levelCode": area.level_code, "facilityCount": len(rows),
        "geometryAvailability": "NOT_LOADED",
        "accessibilityTreatment": "EXCLUDED_FROM_PRIORITY_SCORE_LOGISTICS_CONSTRAINT_ONLY",
        "provenanceOrigins": list(dict.fromkeys(origin for indicator in (epi, demand, capacity, shortage,
                                                    vulnerability_indicator)
                                                for origin in indicator.get("provenance_origins", []))),
    }
    return {"target_id": area.pk, "target_type": "ADMIN_AREA", "area": area,
            "indicators": {"E": epi, "D": demand, "V": vulnerability_indicator, "C": capacity, "S": shortage},
            "context": context}


def run_priority_scoring(run_id):
    with transaction.atomic():
        run = PriorityRun.objects.select_related("country", "commodity", "reporting_period",
                                                 "administrative_area_scope").select_for_update(of=("self",)).get(pk=run_id)
        if run.status in (PriorityRun.Status.COMPLETED, PriorityRun.Status.RUNNING):
            return run
        run.status = PriorityRun.Status.RUNNING
        run.error_code = ""
        run.error_message = ""
        run.save(update_fields=("status", "error_code", "error_message", "updated_at"))

    weights = validate_weights(run.weight_configuration)
    thresholds = validate_thresholds(run.classification_thresholds)
    facilities = Facility.objects.filter(country=run.country, is_active=True).select_related(
        "administrative_area", "country",
    )
    if run.administrative_area_scope_id:
        facilities = facilities.filter(administrative_area_id__in=area_descendant_ids(run.administrative_area_scope_id))
    facility_rows = list(facilities.order_by("name"))
    relevance_map = {row.disease_id: Decimal(str(row.relevance_weight)) for row in DiseaseCommodityRelevance.objects.filter(
        commodity=run.commodity, is_active=True,
    )}
    raw_records = [_facility_raw_record(facility, run=run, relevance_map=relevance_map) for facility in facility_rows]
    if run.scope_type == PriorityRun.ScopeType.ADMIN_AREA:
        if run.administrative_area_scope_id:
            areas = AdministrativeArea.objects.filter(pk=run.administrative_area_scope_id, country=run.country)
        else:
            area_ids = {row["area_id"] for row in facility_rows if row["area_id"]}
            areas = AdministrativeArea.objects.filter(pk__in=area_ids, country=run.country)
        raw_records = [_area_raw_record(area, facility_rows, run=run, relevance_map=relevance_map)
                       for area in areas.order_by("level_code", "name")]
    scored = score_targets(raw_records, weights=weights, thresholds=thresholds, model_version=run.model_version)
    generated_at = timezone.now()
    record_by_id = {str(row["target_id"]): row for row in raw_records}
    score_rows = []
    missing_counts = defaultdict(int)
    warnings = []
    for result in scored:
        source = record_by_id[result["targetId"]]
        for key, factor in result["indicatorContributions"].items():
            if factor["normalizedValue"] is None:
                missing_counts[key] += 1
        warnings.extend(source["context"].get("indicatorWarnings", []))
        if "SIMULATED" in source["context"].get("provenanceOrigins", []):
            warnings.append("SIMULATED_INPUTS_INCLUDED_NOT_OPERATIONAL_PRIORITY")
        score_rows.append(PriorityScore(
            run=run,
            target_type=result["targetType"],
            facility=source.get("facility"),
            administrative_area=source.get("area"),
            priority_score=Decimal(str(result["priorityScore"])).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
            if result["priorityScore"] is not None else None,
            classification=result["priorityClassification"],
            indicator_contributions=_json_safe(result["indicatorContributions"]),
            data_completeness=Decimal(str(result["dataCompleteness"])).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP),
            confidence=Decimal(str(result["confidence"])).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            if result["confidence"] is not None else None,
            confidence_method=result["confidenceMethod"] or "",
            context={**_json_safe(source["context"]),
                     "normalisationMethod": result["normalisationMethod"],
                     "normalisationBounds": result["normalisationBounds"],
                     "weightConfiguration": result["weightConfiguration"],
                     "modelVersion": result["modelVersion"],
                     "provisionalWeights": run.provisional_weights},
            generated_at=generated_at,
        ))
    with transaction.atomic():
        run = PriorityRun.objects.select_for_update().get(pk=run_id)
        run.scores.all().delete()
        PriorityScore.objects.bulk_create(score_rows)
        run.status = PriorityRun.Status.COMPLETED
        run.generated_at = generated_at
        run.completed_at = timezone.now()
        run.input_summary = {
            "facilityCount": len(facility_rows), "scoreCount": len(score_rows),
            "targetType": run.scope_type,
            "periodId": str(run.reporting_period_id), "periodEnd": run.reporting_period.end_date.isoformat(),
            "commodityId": str(run.commodity_id), "missingIndicatorCounts": dict(missing_counts),
            "normalisationBounds": scored[0]["normalisationBounds"] if scored else {},
            "accessibilityIncludedInScore": False,
        }
        run.warnings = list(dict.fromkeys(warnings + [
            "PROVISIONAL_GHRPI_WEIGHTS_PENDING_EXPERT_VALIDATION",
            "ACCESSIBILITY_EXCLUDED_FROM_SCORE_REVIEW_AS_LOGISTICS_CONSTRAINT",
            "COLD_CHAIN_CAPACITY_PRESENCE_NOT_VOLUME_MATCHED",
        ]))
        run.save(update_fields=("status", "generated_at", "completed_at", "input_summary", "warnings", "updated_at"))
    return run


def fail_priority_run(run_id, *, error_code="PRIORITISATION_FAILED", message="Priority scoring failed."):
    PriorityRun.objects.filter(pk=run_id, status__in=(PriorityRun.Status.PENDING, PriorityRun.Status.RUNNING)).update(
        status=PriorityRun.Status.FAILED, error_code=error_code, error_message=message, completed_at=timezone.now(),
    )
