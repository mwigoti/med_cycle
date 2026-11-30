from datetime import timedelta
from decimal import Decimal

import json

from django.contrib.gis.geos import GEOSGeometry
from django.db.models import Count, F, Sum
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.identity.scopes import scope_inventory_queryset, scope_sensitive_queryset
from apps.inventory.models import InventoryBatch, StockMovement, StockSnapshot
from apps.inventory.services import stock_status_by_batch
from apps.logistics.models import RoadDisruption, TransferEvent, TransferOrder, TransportRoute
from apps.optimisation.models import Recommendation
from apps.prioritisation.models import PriorityRun, PriorityScore
from apps.surveillance.models import DiseaseSignal
from apps.sustainability.services import calculate_sustainability
from common.permissions import CAPACITY_READ_ROLES, OPTIMISATION_READ_ROLES


def _descendant_ids(area):
    ids, frontier = {area.pk}, [area.pk]
    while frontier:
        children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("pk", flat=True))
        ids.update(children)
        frontier = children
    return ids


def scoped_facilities(user, *, country=None, area=None):
    facilities = Facility.objects.filter(is_active=True).select_related("country", "administrative_area")
    if country:
        facilities = facilities.filter(country=country)
    if area:
        facilities = facilities.filter(administrative_area_id__in=_descendant_ids(area))
    return scope_sensitive_queryset(user, facilities, country_field="country_id", area_field="administrative_area_id",
                                   allowed_roles=CAPACITY_READ_ROLES)


def visible_country(user, code):
    country = Country.objects.filter(code=code.upper(), is_active=True).first()
    if country and scoped_facilities(user, country=country).exists():
        return country
    return None


def _batch_queryset(user, facilities, *, commodity=None):
    queryset = scope_inventory_queryset(user, InventoryBatch.objects.filter(facility__in=facilities).select_related(
        "facility", "facility__country", "facility__administrative_area", "commodity", "commodity__category"))
    if commodity:
        queryset = queryset.filter(commodity_id=commodity)
    return queryset


def _latest_updated(*querysets):
    values = []
    for qs in querysets:
        row = qs.order_by("-updated_at").values_list("updated_at", flat=True).first()
        if row:
            values.append(row)
    return max(values).isoformat() if values else None


def _recent_activity(facilities, limit=8):
    facility_ids = facilities.values_list("pk", flat=True)
    movements = StockMovement.objects.filter(batch__facility_id__in=facility_ids).select_related(
        "batch__facility", "batch__commodity").order_by("-occurred_at")[:limit]
    transfers = TransferEvent.objects.filter(order__origin_id__in=facility_ids,
        order__destination_id__in=facility_ids).select_related(
        "order", "order__origin", "order__destination").order_by("-created_at")[:limit]
    events = [{"id": str(m.pk), "type": "inventory", "action": m.movement_type.replace("_", " ").title(),
               "description": f"{m.batch.commodity.name} · {m.batch.facility.name}",
               "timestamp": m.occurred_at.isoformat(), "provenance": m.provenance.origin}
              for m in movements]
    events += [{"id": str(e.pk), "type": "transfer", "action": e.event_type.replace("_", " ").title(),
                "description": f"{e.order.origin.name} → {e.order.destination.name}",
                "timestamp": e.created_at.isoformat(), "provenance": "OPERATIONAL_RECORD"}
               for e in transfers]
    return sorted(events, key=lambda event: event["timestamp"], reverse=True)[:limit]


def dashboard_summary(user, *, country, area=None, start_date=None, end_date=None, commodity=None):
    facilities = scoped_facilities(user, country=country, area=area)
    batches = _batch_queryset(user, facilities, commodity=commodity)
    batch_rows = list(batches[:10000])
    statuses = stock_status_by_batch(batch_rows, as_of=end_date or timezone.localdate()) if batch_rows else {}
    critical_facility_ids = {row.facility_id for row in batch_rows
                             if statuses[row.pk]["status"] in {"CRITICAL", "OUT_OF_STOCK"}}
    today = end_date or timezone.localdate()
    expiry = batches.filter(on_hand_quantity__gt=0, expiry_date__gte=today,
                            expiry_date__lte=today + timedelta(days=90))
    facility_ids = facilities.values_list("pk", flat=True)
    recs = Recommendation.objects.filter(source_facility_id__in=facility_ids,
        destination_facility_id__in=facility_ids, advisory_only=True, constraints_failed=[])
    if commodity:
        recs = recs.filter(commodity_id=commodity)
    transfers = TransferOrder.objects.filter(country=country, origin_id__in=facility_ids,
        destination_id__in=facility_ids)
    if start_date:
        transfers = transfers.filter(created_at__date__gte=start_date)
    if end_date:
        transfers = transfers.filter(created_at__date__lte=end_date)
    completed_transfers = transfers.filter(status=TransferOrder.Status.RECEIVED)
    latest_priority_runs = PriorityRun.objects.filter(country=country, status=PriorityRun.Status.COMPLETED)
    if area:
        latest_priority_runs = latest_priority_runs.filter(administrative_area_scope__in=_descendant_ids(area))
    latest_run = latest_priority_runs.order_by("-completed_at").first()
    priority = PriorityScore.objects.none()
    if latest_run:
        priority = PriorityScore.objects.filter(run=latest_run, facility_id__in=facility_ids,
            classification__in=(PriorityScore.Classification.HIGH, PriorityScore.Classification.ELEVATED))
    if commodity and latest_run and latest_run.commodity_id != commodity:
        priority = PriorityScore.objects.none()

    snapshot_qs = StockSnapshot.objects.filter(batch__facility_id__in=facility_ids)
    if commodity:
        snapshot_qs = snapshot_qs.filter(batch__commodity_id=commodity)
    if start_date:
        snapshot_qs = snapshot_qs.filter(captured_at__date__gte=start_date)
    if end_date:
        snapshot_qs = snapshot_qs.filter(captured_at__date__lte=end_date)
    snapshots = list(snapshot_qs.select_related("batch__commodity").order_by("captured_at")[:5000])
    trend_map = {}
    for snap in snapshots:
        key = snap.captured_at.date().isoformat()
        grouped_key = (key, snap.unit)
        row = trend_map.setdefault(grouped_key, {"period": key, "quantity": 0.0, "unit": snap.unit,
                                                 "observations": 0})
        row["quantity"] += float(snap.on_hand_quantity - snap.reserved_quantity)
        row["observations"] += 1

    disease_qs = scope_sensitive_queryset(user, DiseaseSignal.objects.filter(country=country),
        country_field="country_id", area_field="administrative_area_id", allowed_roles=OPTIMISATION_READ_ROLES)
    if area:
        disease_qs = disease_qs.filter(administrative_area_id__in=_descendant_ids(area))
    if start_date:
        disease_qs = disease_qs.filter(reporting_period__end_date__gte=start_date)
    if end_date:
        disease_qs = disease_qs.filter(reporting_period__start_date__lte=end_date)
    disease_trends = list(disease_qs.values("reporting_period__label", "reporting_period__start_date")
        .annotate(signals=Count("id"), reported_cases=Sum("cases_reported"))
        .order_by("reporting_period__start_date")[:26])
    sustainability = calculate_sustainability(user, country, area)
    estimated = country.facilities.filter(pk__in=facility_ids).count()
    data = {
        "facilitiesMonitored": estimated,
        "criticalShortageFacilities": len(critical_facility_ids),
        "expiryRiskBatches": expiry.count(),
        "expiryRiskQuantity": float(expiry.aggregate(quantity=Sum(
            F("on_hand_quantity") - F("reserved_quantity")))["quantity"] or Decimal("0")),
        "eligibleRedistributionOpportunities": recs.count(),
        "completedTransfers": completed_transfers.count(),
        "priorityFacilities": priority.count(),
        "inventoryTrend": sorted(trend_map.values(), key=lambda row: (row["period"], row["unit"])),
        "diseaseTrend": [{"period": row["reporting_period__label"] or str(row["reporting_period__start_date"]),
                          "signals": row["signals"], "reportedCases": row["reported_cases"] or 0}
                         for row in disease_trends],
        "sustainability": sustainability["metrics"],
        "recentActivity": _recent_activity(facilities),
    }
    return {"data": data, "metadata": {
        "countryCode": country.code, "administrativeAreaId": str(area.pk) if area else None,
        "provenance": "Operational records with source provenance; sustainability values may be illustrative estimates.",
        "lastUpdated": _latest_updated(facilities, batches, transfers, disease_qs, snapshot_qs),
        "illustrativeEstimates": True,
        "truncation": {"inventoryBatchLimit": 10000, "snapshotLimit": 5000},
    }}


def _bbox_queryset(queryset, field_name, bbox):
    if not bbox:
        return queryset
    try:
        west, south, east, north = [float(v) for v in bbox.split(",")]
    except (TypeError, ValueError):
        return queryset.none()
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return queryset.none()
    bounds = {"type": "Polygon", "coordinates": [[
        [west, south], [east, south], [east, north], [west, north], [west, south]]]} 
    polygon = GEOSGeometry(json.dumps(bounds), srid=4326)
    return queryset.filter(**{f"{field_name}__intersects": polygon})


def _feature(geometry, properties):
    return {"type": "Feature", "geometry": json.loads(geometry.geojson) if geometry else None,
            "properties": properties}


def public_facility_features(*, country, area=None, bbox=None, page=1, limit=500):
    """Return map-safe facility locations without inventory or personal data."""
    facilities = Facility.objects.filter(country=country, is_active=True, location__isnull=False)
    if area:
        facilities = facilities.filter(administrative_area_id__in=_descendant_ids(area))
    facilities = _bbox_queryset(facilities, "location", bbox).select_related("administrative_area")
    features = [_feature(facility.location, {
        "id": str(facility.pk),
        "name": facility.name,
        "countryCode": country.code,
        "area": facility.administrative_area.name if facility.administrative_area_id else "",
        "facilityType": facility.facility_type_code,
        "dataSource": facility.external_namespace,
    }) for facility in facilities.order_by("name", "pk")[:10000]]
    try:
        page = max(1, int(page))
        limit = min(1000, max(1, int(limit)))
    except (TypeError, ValueError):
        page, limit = 1, 500
    total = len(features)
    offset = (page - 1) * limit
    return {
        "type": "FeatureCollection",
        "features": features[offset:offset + limit],
        "pagination": {"page": page, "pageSize": limit, "total": total,
                       "pages": (total + limit - 1) // limit},
        "metadata": {
            "countryCode": country.code,
            "layer": "facilities",
            "lastUpdated": _latest_updated(facilities),
            "provenance": "Public facility location records; operational inventory and health data are excluded.",
            "illustrativeEstimates": False,
            "clusterReady": True,
        },
    }


def geographic_features(user, *, layer, country, area=None, bbox=None, start_date=None, end_date=None,
                        commodity=None, status_filter=None, page=1, limit=500):
    facilities = scoped_facilities(user, country=country, area=area)
    features = []
    last_updated = None
    if layer in {"facilities", "facility-stock", "shortage-clusters"}:
        facilities = _bbox_queryset(facilities, "location", bbox).filter(location__isnull=False)
        verified_batches = _batch_queryset(user, facilities, commodity=commodity)
        if start_date:
            verified_batches = verified_batches.filter(last_verified_at__date__gte=start_date)
        if end_date:
            verified_batches = verified_batches.filter(last_verified_at__date__lte=end_date)
        if start_date or end_date:
            facilities = facilities.filter(pk__in=verified_batches.values_list("facility_id", flat=True))
        batches = list(_batch_queryset(user, facilities, commodity=commodity)[:10000])
        batch_status = stock_status_by_batch(batches) if batches else {}
        by_facility = {}
        for batch in batches:
            current = by_facility.get(batch.facility_id)
            state = batch_status[batch.pk]["status"]
            rank = {"CRITICAL": 3, "OUT_OF_STOCK": 3, "EXPIRING": 2, "WATCH": 2, "HEALTHY": 1}.get(state, 0)
            if current is None or rank > current["rank"]:
                by_facility[batch.facility_id] = {"rank": rank, "status": state,
                    "commodity": batch.commodity.name, "daysOfStock": batch_status[batch.pk]["daysOfStock"]}
        for facility in facilities[:10000]:
            current = by_facility.get(facility.pk, {})
            state = current.get("status", "UNKNOWN")
            if layer == "shortage-clusters" and state not in {"CRITICAL", "OUT_OF_STOCK"}:
                continue
            if status_filter and state.lower() != status_filter.lower():
                continue
            features.append(_feature(facility.location, {"id": str(facility.pk), "name": facility.name,
                "countryCode": country.code, "area": facility.administrative_area.name if facility.administrative_area_id else "",
                "facilityType": facility.facility_type_code, "dataSource": facility.external_namespace,
                "status": state, "commodity": current.get("commodity", ""),
                "daysOfStock": current.get("daysOfStock"),
                "clusterGroup": str(facility.administrative_area_id or facility.country_id)}))
        last_updated = _latest_updated(facilities, InventoryBatch.objects.filter(pk__in=[b.pk for b in batches]))
    elif layer in {"surplus", "expiry-risk"}:
        batches_qs = _bbox_queryset(_batch_queryset(user, facilities, commodity=commodity), "facility__location", bbox)
        batches_qs = batches_qs.filter(facility__location__isnull=False, on_hand_quantity__gt=0)
        today = timezone.localdate()
        if layer == "expiry-risk":
            batches_qs = batches_qs.filter(expiry_date__gte=start_date or today,
                                            expiry_date__lte=end_date or (today + timedelta(days=90)))
        if status_filter:
            batches_qs = batches_qs.filter(storage_condition=status_filter.upper())
        batch_rows = list(batches_qs.select_related("facility", "facility__administrative_area", "commodity")[:10000])
        stock_states = stock_status_by_batch(batch_rows) if layer == "surplus" and batch_rows else {}
        for batch in batch_rows:
            if layer == "surplus":
                days = stock_states[batch.pk]["daysOfStock"]
                if days is None or days <= 30:
                    continue
            features.append(_feature(batch.facility.location, {"id": str(batch.pk), "facilityId": str(batch.facility_id),
                "facility": batch.facility.name, "area": batch.facility.administrative_area.name
                if batch.facility.administrative_area_id else "", "commodity": batch.commodity.name,
                "quantity": float(batch.on_hand_quantity - batch.reserved_quantity), "unit": batch.unit,
                "expiryDate": batch.expiry_date.isoformat() if batch.expiry_date else None,
                "daysOfStock": (stock_states[batch.pk]["daysOfStock"] if layer == "surplus" else None),
                "status": "EXPIRY_RISK" if layer == "expiry-risk" else "SURPLUS"}))
        last_updated = _latest_updated(batches_qs)
    elif layer == "priority":
        scores = PriorityScore.objects.filter(target_type=PriorityScore.TargetType.FACILITY,
            facility_id__in=facilities.values_list("pk", flat=True)).select_related("facility", "run")
        if commodity:
            scores = scores.filter(run__commodity_id=commodity)
        scores = scores.filter(run__status=PriorityRun.Status.COMPLETED)
        if start_date:
            scores = scores.filter(generated_at__date__gte=start_date)
        if end_date:
            scores = scores.filter(generated_at__date__lte=end_date)
        latest_by_facility = {}
        for score in scores.order_by("-generated_at")[:10000]:
            latest_by_facility.setdefault(score.facility_id, score)
        for score in latest_by_facility.values():
            if score.facility.location:
                if status_filter and score.classification.lower() != status_filter.lower():
                    continue
                features.append(_feature(score.facility.location, {"id": str(score.pk), "facilityId": str(score.facility_id),
                    "facility": score.facility.name, "classification": score.classification,
                    "priorityScore": float(score.priority_score) if score.priority_score is not None else None,
                    "status": score.classification}))
        last_updated = _latest_updated(scores)
    elif layer == "disease-signals":
        signals = scope_sensitive_queryset(user, DiseaseSignal.objects.filter(country=country), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=OPTIMISATION_READ_ROLES)
        if area:
            signals = signals.filter(administrative_area_id__in=_descendant_ids(area))
        if start_date:
            signals = signals.filter(reporting_period__end_date__gte=start_date)
        if end_date:
            signals = signals.filter(reporting_period__start_date__lte=end_date)
        if status_filter:
            signals = signals.filter(classification__iexact=status_filter)
        for signal in signals.select_related("disease", "administrative_area", "reporting_period")[:10000]:
            # Administrative boundaries are not stored in this project, so do not fabricate a point.
            features.append(_feature(None, {"id": str(signal.pk), "disease": signal.disease.name,
                "area": signal.administrative_area.name if signal.administrative_area_id else "",
                "areaId": str(signal.administrative_area_id) if signal.administrative_area_id else None,
                "period": signal.reporting_period.label, "classification": signal.classification,
                "verificationStatus": signal.verification_status, "reportedCases": signal.cases_reported,
                "status": signal.classification}))
        last_updated = _latest_updated(signals)
    elif layer == "flood-exposure":
        disruptions = scope_sensitive_queryset(user, RoadDisruption.objects.filter(country=country,
            kind=RoadDisruption.Kind.FLOOD_EXPOSURE, is_active=True), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=OPTIMISATION_READ_ROLES)
        if area:
            disruptions = disruptions.filter(administrative_area_id__in=_descendant_ids(area))
        disruptions = _bbox_queryset(disruptions, "geometry", bbox)
        if start_date:
            disruptions = disruptions.filter(ends_at__date__gte=start_date) | disruptions.filter(
                ends_at__isnull=True, starts_at__date__gte=start_date)
        if end_date:
            disruptions = disruptions.filter(starts_at__date__lte=end_date)
        if status_filter:
            disruptions = disruptions.filter(verification__iexact=status_filter)
        for disruption in disruptions.select_related("administrative_area")[:5000]:
            features.append(_feature(disruption.geometry, {"id": str(disruption.pk), "title": disruption.title,
                "area": disruption.administrative_area.name if disruption.administrative_area_id else "",
                "kind": disruption.kind, "verification": disruption.verification, "status": disruption.verification,
                "startsAt": disruption.starts_at.isoformat(), "endsAt": disruption.ends_at.isoformat()
                if disruption.ends_at else None}))
        last_updated = _latest_updated(disruptions)
    elif layer == "route-assessments":
        routes = TransportRoute.objects.filter(country=country,
            origin_id__in=facilities.values_list("pk", flat=True),
            destination_id__in=facilities.values_list("pk", flat=True), geometry__isnull=False)
        routes = _bbox_queryset(routes, "geometry", bbox)
        if start_date:
            routes = routes.filter(assessed_at__date__gte=start_date)
        if end_date:
            routes = routes.filter(assessed_at__date__lte=end_date)
        if status_filter:
            routes = routes.filter(accessibility__iexact=status_filter)
        for route in routes.select_related("origin", "destination")[:5000]:
            features.append(_feature(route.geometry, {"id": str(route.pk), "origin": route.origin.name,
                "destination": route.destination.name, "distanceKm": float(route.distance_km) if route.distance_km else None,
                "accessibility": route.accessibility, "method": route.method, "status": route.accessibility,
                "assessedAt": route.assessed_at.isoformat()}))
        last_updated = _latest_updated(routes)
    else:
        raise ValueError("Unsupported geographic layer.")

    # Stable pagination keeps GeoJSON payloads bounded; MapLibre can cluster the returned point features.
    try:
        page = max(1, int(page))
        limit = min(1000, max(1, int(limit)))
    except (TypeError, ValueError):
        page, limit = 1, 500
    total = len(features)
    offset = (page - 1) * limit
    return {"type": "FeatureCollection", "features": features[offset:offset + limit],
            "pagination": {"page": page, "pageSize": limit, "total": total,
                           "pages": (total + limit - 1) // limit},
            "metadata": {"countryCode": country.code, "layer": layer, "lastUpdated": last_updated,
                         "provenance": "Derived from scoped operational records and their source provenance.",
                         "illustrativeEstimates": layer in {"priority", "surplus", "shortage-clusters"},
                         "clusterReady": layer in {"facilities", "facility-stock", "shortage-clusters"}}}
