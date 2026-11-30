import json
import logging
import math
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, LineString, Point
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.inventory.models import InventoryBatch, StockMovement
from apps.inventory.services import record_stock_movement
from apps.optimisation.models import CountryTransferPolicy, Recommendation, RouteEstimate
from apps.optimisation.services import (_available_by_facility, _commitment_totals, _consumption_rate,
                                        _destination_storage, _effective_storage_requirement,
                                        effective_transfer_policy)
from apps.provenance.models import ProvenanceRecord
from common.exceptions import StockConflict, StockInputError
from engines.logistics.graph import rank_route_alternatives

from .models import (ApprovalRecord, RoadDisruption, RouteAssessment, RouteSegment, TransferEvent,
                     TransferItem, TransferOrder, TransportRoute)

logger = logging.getLogger(__name__)
_PROFILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class RouteProviderError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _parse_osrm_response(url):
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "MedCycle/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=settings.OSRM_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RouteProviderError("ROUTER_UNAVAILABLE", "The configured road-routing service is unavailable.") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise RouteProviderError("ROUTER_INVALID_RESPONSE", "The road-routing service returned invalid JSON.") from exc
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RouteProviderError(payload.get("code", "NO_ROUTE"), "The road-routing service found no route.")
    return payload


def _valid_coordinates(coordinates):
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return False
    return all(isinstance(pair, list) and len(pair) >= 2 and
               -180 <= float(pair[0]) <= 180 and -90 <= float(pair[1]) <= 90
               for pair in coordinates)


def _route_line(coordinates):
    if not _valid_coordinates(coordinates):
        raise RouteProviderError("INVALID_ROUTE_GEOMETRY", "The routing service returned invalid route coordinates.")
    return LineString(*[(float(pair[0]), float(pair[1])) for pair in coordinates], srid=4326)


def _active_disruptions(country_id, line, *, at=None):
    at = at or timezone.now()
    return list(RoadDisruption.objects.filter(country_id=country_id, is_active=True,
        verification=RoadDisruption.Verification.CONFIRMED, starts_at__lte=at, geometry__intersects=line)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gte=at)).exclude(
            kind=RoadDisruption.Kind.FLOOD_EXPOSURE).only("id", "kind", "title", "source_reference"))


def _hazard_exposures(country_id, line, *, at=None):
    at = at or timezone.now()
    return list(RoadDisruption.objects.filter(country_id=country_id, is_active=True,
        kind=RoadDisruption.Kind.FLOOD_EXPOSURE, starts_at__lte=at, geometry__intersects=line)
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gte=at)).only("id", "kind", "title", "verification"))


def _route_provenance(assessment, *, route_index, method, provider_version=""):
    return ProvenanceRecord.objects.create(
        origin=ProvenanceRecord.Origin.ESTIMATED,
        source_record_id=f"route-assessment:{assessment.pk}:alternative:{route_index}",
        dataset_version=provider_version,
        observed_at=timezone.now(),
        quality="APPROXIMATE" if method == RouteAssessment.Method.STRAIGHT_LINE else "PROVIDER_DERIVED",
        notes=("Direct geodesic approximation; road distance and travel time unavailable."
               if method == RouteAssessment.Method.STRAIGHT_LINE else
               f"Route geometry and metrics returned by configured OSRM-compatible provider: {provider_version or 'version unknown'}"),
    )


def _approximate_route(assessment):
    origin = assessment.origin.location
    destination = assessment.destination.location
    if not origin or not destination:
        raise RouteProviderError("FACILITY_LOCATION_MISSING", "Both facilities need validated coordinates for an approximation.")
    lon1, lat1, lon2, lat2 = map(math.radians, (origin.x, origin.y, destination.x, destination.y))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    haversine = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    distance_km = Decimal(str(2 * 6371.0088 * math.asin(min(1, math.sqrt(haversine))))).quantize(Decimal("0.001"))
    line = LineString((origin.x, origin.y), (destination.x, destination.y), srid=4326)
    at = timezone.now()
    blocked = _active_disruptions(assessment.country_id, line, at=at)
    exposures = _hazard_exposures(assessment.country_id, line, at=at)
    route = TransportRoute.objects.create(
        assessment=assessment, country=assessment.country, origin=assessment.origin,
        provenance=_route_provenance(assessment, route_index=1, method=RouteAssessment.Method.STRAIGHT_LINE),
        destination=assessment.destination, rank=1, profile=assessment.profile,
        geometry=line, distance_km=distance_km, estimated_travel_time_minutes=None,
        method=RouteAssessment.Method.STRAIGHT_LINE,
        accessibility=TransportRoute.Accessibility.BLOCKED if blocked else TransportRoute.Accessibility.UNKNOWN,
        is_selected=not blocked, network_weight=None, assessed_at=at,
        assessment_metadata={"distanceInterpretation": "STRAIGHT_LINE_APPROXIMATION",
                             "confirmedDisruptionIds": [str(row.pk) for row in blocked],
                             "hazardExposureIds": [str(row.pk) for row in exposures]},
    )
    if not blocked:
        assessment.selected_route = route
        assessment.save(update_fields=("selected_route", "updated_at"))
    RouteSegment.objects.create(route=route, sequence=1, geometry=line, distance_m=distance_km * Decimal("1000"),
                                duration_seconds=None, name="Approximate direct line",
                                metadata={"approximate": True})
    return route, bool(blocked), bool(exposures)


@transaction.atomic
def assess_route(assessment_id):
    """Call configured OSRM and persist road routes. No route metrics are fabricated."""
    assessment = RouteAssessment.objects.select_for_update().select_related(
        "country", "origin", "destination").get(pk=assessment_id)
    if assessment.status == RouteAssessment.Status.COMPLETED:
        return assessment
    assessment.status = RouteAssessment.Status.RUNNING
    assessment.started_at = timezone.now()
    assessment.save(update_fields=("status", "started_at", "updated_at"))
    if not assessment.origin.location or not assessment.destination.location:
        raise RouteProviderError("FACILITY_LOCATION_MISSING", "Both facilities must have validated coordinates.")

    profile = assessment.profile or getattr(settings, "OSRM_PROFILE", "driving")
    if not _PROFILE_RE.fullmatch(profile):
        raise RouteProviderError("INVALID_ROUTE_PROFILE", "The routing profile is invalid.")
    base_url = getattr(settings, "OSRM_BASE_URL", "").rstrip("/")
    if not base_url:
        if not assessment.allow_straight_line_approximation:
            raise RouteProviderError("ROUTER_NOT_CONFIGURED", "No road-routing service is configured.")
        route, blocked, exposed = _approximate_route(assessment)
        assessment.method = RouteAssessment.Method.STRAIGHT_LINE
        assessment.profile = profile
        assessment.status = RouteAssessment.Status.COMPLETED
        assessment.isolation_risk = (RouteAssessment.IsolationRisk.POTENTIAL if blocked
                                     else RouteAssessment.IsolationRisk.NOT_ASSESSED)
        assessment.warnings = ["STRAIGHT_LINE_DISTANCE_IS_APPROXIMATE", "TRAVEL_TIME_UNAVAILABLE"]
        if blocked:
            assessment.warnings.extend(["CONFIRMED_DISRUPTION_INTERSECTS_APPROXIMATE_ROUTE",
                                        "POTENTIAL_ISOLATION_ONLY_NO_ALTERNATIVE_ROADS_ASSESSED"])
        if exposed:
            assessment.warnings.append("HAZARD_EXPOSURE_INTERSECTS_APPROXIMATE_ROUTE")
        assessment.completed_at = timezone.now()
        assessment.save(update_fields=("method", "profile", "isolation_risk", "status", "warnings",
                                       "completed_at", "updated_at"))
        return assessment

    coordinates = f"{assessment.origin.location.x},{assessment.origin.location.y};{assessment.destination.location.x},{assessment.destination.location.y}"
    query = urllib.parse.urlencode({"alternatives": assessment.alternative_count, "steps": "true",
                                    "geometries": "geojson", "overview": "full"})
    url = f"{base_url}/route/v1/{urllib.parse.quote(profile)}/{coordinates}?{query}"
    try:
        payload = _parse_osrm_response(url)
    except RouteProviderError:
        if not assessment.allow_straight_line_approximation:
            raise
        route, blocked, exposed = _approximate_route(assessment)
        assessment.method = RouteAssessment.Method.STRAIGHT_LINE
        assessment.profile = profile
        assessment.status = RouteAssessment.Status.COMPLETED
        assessment.isolation_risk = (RouteAssessment.IsolationRisk.POTENTIAL if blocked
                                     else RouteAssessment.IsolationRisk.NOT_ASSESSED)
        assessment.warnings = ["ROAD_ROUTING_UNAVAILABLE_STRAIGHT_LINE_APPROXIMATION", "TRAVEL_TIME_UNAVAILABLE"]
        if blocked:
            assessment.warnings.extend(["CONFIRMED_DISRUPTION_INTERSECTS_APPROXIMATE_ROUTE",
                                        "POTENTIAL_ISOLATION_ONLY_NO_ALTERNATIVE_ROADS_ASSESSED"])
        if exposed:
            assessment.warnings.append("HAZARD_EXPOSURE_INTERSECTS_APPROXIMATE_ROUTE")
        assessment.completed_at = timezone.now()
        assessment.save(update_fields=("method", "profile", "isolation_risk", "status", "warnings",
                                       "completed_at", "updated_at"))
        return assessment

    candidates = []
    route_features = payload["routes"][:assessment.alternative_count + 1]
    for item in route_features:
        geometry = item.get("geometry", {})
        line = _route_line(geometry.get("coordinates")) if isinstance(geometry, dict) else None
        if line is None:
            raise RouteProviderError("INVALID_ROUTE_GEOMETRY", "The road-routing service omitted route geometry.")
        disruptions = _active_disruptions(assessment.country_id, line)
        exposures = _hazard_exposures(assessment.country_id, line)
        candidates.append({"line": line, "distanceM": float(item["distance"]), "durationS": float(item["duration"]),
                           "blocked": bool(disruptions), "disruptions": disruptions, "exposures": exposures,
                           "raw": item})
    graph = rank_route_alternatives(candidates, primary_weight="duration")
    created_routes = []
    at = timezone.now()
    for index, candidate in enumerate(candidates):
        if index in graph["rankByIndex"]:
            rank = graph["rankByIndex"][index]
        else:
            blocked_before = sum(1 for previous in candidates[:index] if previous["blocked"])
            rank = len(graph["rankByIndex"]) + blocked_before + 1
        selected = index == graph["selectedIndex"]
        route = TransportRoute.objects.create(
            assessment=assessment, country=assessment.country, origin=assessment.origin,
            provenance=_route_provenance(assessment, route_index=index + 1,
                                         method=RouteAssessment.Method.OSRM,
                                         provider_version=str(payload.get("data_version", "OSRM"))),
            destination=assessment.destination, rank=rank, profile=profile, geometry=candidate["line"],
            distance_km=(Decimal(str(candidate["distanceM"])) / Decimal("1000")).quantize(Decimal("0.001")),
            estimated_travel_time_minutes=(Decimal(str(candidate["durationS"])) / Decimal("60")).quantize(Decimal("0.01")),
            method=RouteAssessment.Method.OSRM,
            accessibility=(TransportRoute.Accessibility.BLOCKED if candidate["blocked"] else
                           TransportRoute.Accessibility.ACCESSIBLE),
            is_selected=selected, network_weight=Decimal(str(candidate["durationS"])),
            assessment_metadata={"disruptionAssessment": "CONFIRMED_ONLY",
                                 "confirmedDisruptionIds": [str(row.pk) for row in candidate["disruptions"]],
                                 "hazardExposureIds": [str(row.pk) for row in candidate["exposures"]],
                                 "graphModelVersion": graph["modelVersion"]},
            assessed_at=at,
        )
        created_routes.append(route)
        legs = candidate["raw"].get("legs", [])
        sequence = 1
        for leg in legs:
            for step in leg.get("steps", []):
                step_geo = step.get("geometry", {})
                coords = step_geo.get("coordinates") if isinstance(step_geo, dict) else None
                if not _valid_coordinates(coords):
                    continue
                RouteSegment.objects.create(
                    route=route, sequence=sequence, geometry=_route_line(coords),
                    distance_m=step.get("distance"), duration_seconds=step.get("duration"),
                    road_class=step.get("class", ""), name=step.get("name", ""),
                    metadata={"weight": step.get("weight"), "ref": step.get("ref", ""),
                              "mode": step.get("mode", "")},
                )
                sequence += 1
    assessment.method = RouteAssessment.Method.OSRM
    assessment.profile = profile
    assessment.status = RouteAssessment.Status.COMPLETED
    assessment.provider_version = str(payload.get("data_version", "OSRM"))
    assessment.selected_route = next((route for route in created_routes if route.is_selected), None)
    assessment.warnings = []
    if assessment.selected_route is None:
        assessment.warnings.append("NO_ALTERNATIVE_ROUTE_PASSED_CONFIRMED_DISRUPTION_CHECK")
        assessment.warnings.append("POTENTIAL_ISOLATION_ONLY_NO_ALTERNATIVE_ROADS_ASSESSED")
        assessment.isolation_risk = RouteAssessment.IsolationRisk.POTENTIAL
    else:
        assessment.isolation_risk = RouteAssessment.IsolationRisk.NOT_INDICATED
    if any(route.assessment_metadata.get("hazardExposureIds") for route in created_routes):
        assessment.warnings.append("HAZARD_EXPOSURE_IS_CONTEXT_ONLY_NOT_CONFIRMED_CLOSURE")
    assessment.completed_at = timezone.now()
    assessment.save(update_fields=("method", "profile", "isolation_risk", "status", "provider_version", "selected_route", "warnings",
                                   "completed_at", "updated_at"))
    return assessment


def fail_route_assessment(assessment_id, *, error_code="ROUTE_ASSESSMENT_FAILED", message="Route assessment failed."):
    fields = dict(
        status=RouteAssessment.Status.FAILED, error_code=error_code, error_message=message[:400],
        completed_at=timezone.now(), updated_at=timezone.now())
    if error_code in {"NoRoute", "NoSegment"}:
        fields["isolation_risk"] = RouteAssessment.IsolationRisk.POTENTIAL
        fields["warnings"] = ["NO_PROVIDER_ROUTE_FOUND_FOR_FACILITY_PAIR",
                              "POTENTIAL_ISOLATION_ONLY_NOT_A_COMPLETE_NETWORK_ASSESSMENT"]
    RouteAssessment.objects.filter(pk=assessment_id).update(**fields)


def _event(order, *, actor, event_type, from_status="", to_status="", reason="", metadata=None,
           request_id="", idempotency_key=None):
    return TransferEvent.objects.create(order=order, actor=actor, event_type=event_type,
        from_status=from_status, to_status=to_status, reason=reason, metadata=metadata or {},
        request_id=request_id, idempotency_key=idempotency_key)


def _locked_transfer(order_id):
    order = TransferOrder.objects.select_for_update(of=("self",)).select_related(
        "country", "recommendation", "origin", "destination", "created_by", "route").get(pk=order_id)
    item = TransferItem.objects.select_for_update(of=("self",)).select_related(
        "batch", "commodity", "recommendation").get(order=order)
    return order, item


def _revalidate_transfer(order, item, *, today):
    """Recheck time-sensitive stock, transfer policy, route and receiving evidence at approval."""
    policy = effective_transfer_policy(order.country_id, item.commodity_id)
    if policy is None or not policy.allow_in_country_transfers:
        raise StockConflict("Current country policy does not permit this transfer.")
    if (order.origin.country_id != order.destination.country_id or
            (order.origin.administrative_area_id != order.destination.administrative_area_id and
             not policy.allow_cross_admin_area)):
        raise StockConflict("Current country policy does not permit transfer between these facilities.")
    batch = InventoryBatch.objects.select_for_update(of=("self",)).select_related(
        "commodity", "storage_requirement", "provenance").get(pk=item.batch_id)
    if batch.storage_condition != InventoryBatch.StorageCondition.COMPLIANT:
        raise StockConflict("Source batch storage is no longer verified as compliant.")
    if batch.expiry_date is None or (batch.expiry_date - today).days < policy.minimum_remaining_shelf_life_days:
        raise StockConflict("Source batch does not meet the current minimum remaining shelf-life policy.")
    route_estimate = RouteEstimate.objects.select_for_update(of=("self",)).get(
        pk=item.recommendation.route_estimate_id)
    if (not route_estimate.is_active or route_estimate.valid_from > today or
            (route_estimate.valid_to and route_estimate.valid_to < today)):
        raise StockConflict("The recommendation route evidence has expired or been deactivated.")
    if route_estimate.capacity_unit != item.unit or route_estimate.transport_capacity < item.requested_quantity:
        raise StockConflict("Current route transport capacity is insufficient or uses a different unit.")
    if order.route and order.route.accessibility != TransportRoute.Accessibility.ACCESSIBLE:
        raise StockConflict("The selected logistics route is no longer marked accessible.")
    if not order.route or order.route.method != RouteAssessment.Method.OSRM:
        raise StockConflict("Approximate straight-line geometry cannot satisfy road-route approval evidence.")
    if _active_disruptions(order.country_id, order.route.geometry, at=timezone.now()):
        raise StockConflict("A currently confirmed road disruption intersects the selected route.")

    facility_ids = [order.origin_id, order.destination_id]
    # Lock the eligible batch set before recomputing facility-level supply and demand.
    list(InventoryBatch.objects.select_for_update(of=("self",)).filter(
        facility_id__in=facility_ids, commodity_id=item.commodity_id).order_by("pk").values_list("pk", flat=True))
    rate_by_facility = {facility_id: _consumption_rate(facility_id, item.commodity_id, today)
                        for facility_id in facility_ids}
    if any(rate["dailyRate"] is None for rate in rate_by_facility.values()):
        raise StockConflict("Current consumption evidence is insufficient to revalidate transfer need and surplus.")
    horizon_end = today + timedelta(days=order.recommendation.run.planning_horizon_days)
    inbound, outbound, outbound_batch, _, _ = _commitment_totals(
        facility_ids, item.commodity_id, today, horizon_end)
    stock = _available_by_facility(facility_ids, item.commodity_id, today)
    source_rate = rate_by_facility[order.origin_id]["dailyRate"]
    destination_rate = rate_by_facility[order.destination_id]["dailyRate"]
    available_surplus = max(Decimal("0"), stock[order.origin_id] - outbound[order.origin_id] -
                           source_rate * policy.source_safety_stock_days)
    unmet_demand = max(Decimal("0"), destination_rate * policy.destination_target_stock_days -
                       stock[order.destination_id] - inbound[order.destination_id])
    active_transfer_statuses = (TransferOrder.Status.APPROVED, TransferOrder.Status.PREPARING,
                                TransferOrder.Status.IN_TRANSIT)
    if available_surplus < item.requested_quantity:
        raise StockConflict("Current source surplus is below the proposed transfer quantity.")

    active_route_items = TransferItem.objects.filter(
        recommendation__route_estimate_id=route_estimate.pk,
        order__status__in=active_transfer_statuses,
    ).aggregate(quantity=Sum("approved_quantity"))["quantity"] or Decimal("0")
    if active_route_items + item.requested_quantity > route_estimate.transport_capacity:
        raise StockConflict("Other active transfers have already reserved this route's transport capacity.")

    storage = _effective_storage_requirement(item.commodity, today, batch.storage_requirement)
    if storage["storageType"] is None:
        raise StockConflict("Destination storage requirements are not classified.")
    storage["unit"] = item.commodity.unit_of_measure
    receiving = _destination_storage(order.destination_id, storage, today, policy.receiving_capacity_max_age_days)
    # Receiving-capacity rows serialize concurrent approvals, so read outstanding orders
    # only after their lock has been obtained.
    inbound_transfer_items = list(TransferItem.objects.filter(
        order__destination_id=order.destination_id, order__status__in=active_transfer_statuses,
        commodity_id=item.commodity_id, received_quantity__isnull=True).select_related(
            "order", "commodity", "batch__storage_requirement"))
    outstanding_inbound = sum((row.approved_quantity or Decimal("0") for row in inbound_transfer_items),
                              Decimal("0"))
    unmet_demand = max(Decimal("0"), unmet_demand - outstanding_inbound)
    if unmet_demand < item.requested_quantity:
        raise StockConflict("Current destination need is below the proposed transfer quantity.")
    outstanding_storage = Decimal("0")
    for inbound_item in inbound_transfer_items:
        required = _effective_storage_requirement(inbound_item.commodity, today,
                                                  inbound_item.batch.storage_requirement)
        if (required["storageType"] == storage["storageType"] and inbound_item.unit == item.unit):
            outstanding_storage += inbound_item.approved_quantity or Decimal("0")
    if not receiving["compatible"] or receiving["capacity"] - outstanding_storage < item.requested_quantity:
        raise StockConflict("Current destination storage evidence does not support the requested quantity.")
    if storage["coldChain"]:
        transport_supports = (route_estimate.supports_frozen if storage["storageType"] == "FROZEN"
                              else route_estimate.supports_cold_chain)
        if not transport_supports:
            raise StockConflict("Current route evidence does not confirm the required cold-chain capability.")
    return batch


@transaction.atomic
def create_transfer(*, recommendation_id, actor, idempotency_key, route=None, request_id=""):
    recommendation = Recommendation.objects.select_for_update().select_related(
        "country", "source_facility", "destination_facility", "commodity", "batch", "route_estimate").get(
            pk=recommendation_id)
    if not recommendation.advisory_only or recommendation.constraints_failed:
        raise StockConflict("Only eligible advisory recommendations can become transfer orders.")
    if recommendation.source_facility.country_id != recommendation.destination_facility.country_id:
        raise StockConflict("Cross-country transfer recommendations are not eligible.")
    if route and (route.origin_id != recommendation.source_facility_id or
                  route.destination_id != recommendation.destination_facility_id):
        raise StockInputError("routeId must match the recommendation facilities.")
    if (route is None or route.method != RouteAssessment.Method.OSRM or
            route.accessibility != TransportRoute.Accessibility.ACCESSIBLE):
        raise StockConflict("A selected, accessible road-network route assessment is required for transfer approval.")
    existing = TransferOrder.objects.filter(created_by=actor, idempotency_key=idempotency_key).first()
    if existing:
        if existing.recommendation_id == recommendation.pk:
            return existing, False
        raise StockConflict("Idempotency key was already used for a different transfer order.")
    existing = TransferOrder.objects.filter(recommendation=recommendation).first()
    if existing:
        return existing, False
    order = TransferOrder.objects.create(
        country=recommendation.country, recommendation=recommendation, route=route,
        origin=recommendation.source_facility, destination=recommendation.destination_facility,
        created_by=actor, idempotency_key=idempotency_key,
        assumptions_snapshot={"recommendationId": str(recommendation.pk),
                              "routeEstimateId": str(recommendation.route_estimate_id),
                              "routeAssessmentId": str(route.assessment_id) if route else None,
                              "modelVersion": recommendation.model_version,
                              "sourceFacilityId": str(recommendation.source_facility_id),
                              "destinationFacilityId": str(recommendation.destination_facility_id),
                              "commodityId": str(recommendation.commodity_id),
                              "batchId": str(recommendation.batch_id),
                              "quantity": str(recommendation.recommended_quantity),
                              "unit": recommendation.unit,
                              "routeDistanceKm": str(recommendation.travel_distance_km),
                              "routeTravelTimeMinutes": recommendation.travel_time_minutes,
                              "routeCost": str(recommendation.estimated_transport_cost)
                              if recommendation.estimated_transport_cost is not None else None,
                              "routeCurrency": recommendation.currency_code,
                              "expiryDate": recommendation.batch.expiry_date.isoformat()
                              if recommendation.batch.expiry_date else None,
                              "advisoryOnly": True, "physicalTransferExecuted": False},
    )
    TransferItem.objects.create(order=order, recommendation=recommendation, batch=recommendation.batch,
        commodity=recommendation.commodity, requested_quantity=recommendation.recommended_quantity,
        unit=recommendation.unit)
    _event(order, actor=actor, event_type="CREATED", to_status=TransferOrder.Status.DRAFT,
           metadata={"recommendationId": str(recommendation.pk)}, request_id=request_id,
           idempotency_key=uuid.uuid5(order.pk, "created"))
    from apps.audit.services import record_audit
    record_audit(action="TRANSFER_CREATED", entity=order, actor=actor, request_id=request_id,
                 after={"status": order.status, "origin": str(order.origin_id),
                        "destination": str(order.destination_id), "recommendation": str(recommendation.pk)})
    return order, True


@transaction.atomic
def submit_transfer(*, order_id, actor, request_id=""):
    order = TransferOrder.objects.select_for_update().get(pk=order_id)
    if order.status != TransferOrder.Status.DRAFT:
        raise StockConflict("Only draft transfers can be submitted for approval.")
    order.status = TransferOrder.Status.PENDING_APPROVAL
    order.save(update_fields=("status", "updated_at"))
    _event(order, actor=actor, event_type="SUBMITTED", from_status=TransferOrder.Status.DRAFT,
           to_status=order.status, request_id=request_id)
    return order


@transaction.atomic
def decide_transfer(*, order_id, actor, decision, reason, request_id=""):
    if decision not in ApprovalRecord.Decision.values:
        raise StockInputError("decision must be APPROVED or REJECTED.")
    order, item = _locked_transfer(order_id)
    if order.status != TransferOrder.Status.PENDING_APPROVAL:
        raise StockConflict("Transfer is not waiting for an approval decision.")
    if order.created_by_id == actor.pk:
        raise StockConflict("The transfer creator cannot approve or reject their own transfer.")
    if not reason.strip():
        raise StockInputError("A review reason is required.")
    old_status = order.status
    ApprovalRecord.objects.create(order=order, decision=decision, actor=actor, reason=reason.strip(),
                                  reviewed_assumptions=order.assumptions_snapshot, request_id=request_id)
    if decision == ApprovalRecord.Decision.APPROVED:
        if item.batch.facility_id != order.origin_id or item.batch.commodity_id != item.commodity_id:
            raise StockConflict("The source batch no longer matches this transfer.")
        batch = _revalidate_transfer(order, item, today=timezone.localdate())
        reservation_key = uuid.uuid5(order.pk, "approval-reservation")
        record_stock_movement(batch_id=item.batch_id, movement_type=StockMovement.MovementType.RESERVATION,
            quantity=item.requested_quantity, provenance=batch.provenance, actor=actor,
            occurred_at=timezone.now(), reason=f"Reservation for approved transfer {order.pk}",
            reference_type="TRANSFER_ORDER", reference_id=order.pk, idempotency_key=reservation_key)
        item.approved_quantity = item.requested_quantity
        item.save(update_fields=("approved_quantity", "updated_at"))
        order.status = TransferOrder.Status.APPROVED
        order.approved_at = timezone.now()
    else:
        order.status = TransferOrder.Status.REJECTED
    order.save(update_fields=("status", "approved_at", "updated_at"))
    _event(order, actor=actor, event_type=f"{decision}", from_status=old_status, to_status=order.status,
           reason=reason.strip(), request_id=request_id)
    from apps.audit.services import record_audit
    record_audit(action="TRANSFER_" + decision, entity=order, actor=actor, request_id=request_id,
                 before={"status": old_status}, after={"status": order.status}, reason=reason.strip(),
                 approval_reference=str(order.pk))
    return order


@transaction.atomic
def prepare_transfer(*, order_id, actor, request_id=""):
    order = TransferOrder.objects.select_for_update().get(pk=order_id)
    if order.status != TransferOrder.Status.APPROVED:
        raise StockConflict("Only approved transfers can be prepared.")
    order.status = TransferOrder.Status.PREPARING
    order.save(update_fields=("status", "updated_at"))
    _event(order, actor=actor, event_type="PREPARATION_STARTED", from_status=TransferOrder.Status.APPROVED,
           to_status=order.status, request_id=request_id)
    return order


@transaction.atomic
def dispatch_transfer(*, order_id, actor, request_id=""):
    order, item = _locked_transfer(order_id)
    if order.status != TransferOrder.Status.PREPARING:
        raise StockConflict("Only prepared transfers can be dispatched.")
    if (not order.route or order.route.method != RouteAssessment.Method.OSRM or
            order.route.accessibility != TransportRoute.Accessibility.ACCESSIBLE):
        raise StockConflict("A straight-line approximate route cannot be used as dispatch route evidence.")
    if _active_disruptions(order.country_id, order.route.geometry, at=timezone.now()):
        raise StockConflict("A currently confirmed road disruption intersects the selected route.")
    batch = InventoryBatch.objects.select_for_update().get(pk=item.batch_id)
    if batch.reserved_quantity < item.approved_quantity:
        raise StockConflict("The approved quantity is no longer fully reserved.")
    now = timezone.now()
    record_stock_movement(batch_id=batch.pk, movement_type=StockMovement.MovementType.RELEASE,
        quantity=item.approved_quantity, provenance=batch.provenance, actor=actor, occurred_at=now,
        reason=f"Release reservation for dispatch {order.pk}", reference_type="TRANSFER_ORDER",
        reference_id=order.pk, idempotency_key=uuid.uuid5(order.pk, "dispatch-release"))
    record_stock_movement(batch_id=batch.pk, movement_type=StockMovement.MovementType.TRANSFER_OUT,
        quantity=item.approved_quantity, provenance=batch.provenance, actor=actor, occurred_at=now,
        reason=f"Dispatch transfer {order.pk}", reference_type="TRANSFER_ORDER", reference_id=order.pk,
        idempotency_key=uuid.uuid5(order.pk, "dispatch-out"))
    item.dispatched_quantity = item.approved_quantity
    item.save(update_fields=("dispatched_quantity", "updated_at"))
    order.status = TransferOrder.Status.IN_TRANSIT
    order.dispatched_at = now
    order.save(update_fields=("status", "dispatched_at", "updated_at"))
    _event(order, actor=actor, event_type="DISPATCHED", from_status=TransferOrder.Status.PREPARING,
           to_status=order.status, metadata={"dispatchedQuantity": str(item.dispatched_quantity), "unit": item.unit},
           request_id=request_id)
    from apps.audit.services import record_audit
    record_audit(action="TRANSFER_DISPATCHED", entity=order, actor=actor, request_id=request_id,
                 before={"status": TransferOrder.Status.PREPARING},
                 after={"status": order.status, "quantity": str(item.dispatched_quantity), "unit": item.unit},
                 approval_reference=str(order.pk))
    return order


@transaction.atomic
def receive_transfer(*, order_id, actor, received_quantity, reason="", request_id=""):
    try:
        received = Decimal(str(received_quantity))
    except Exception as exc:
        raise StockInputError("receivedQuantity must be a decimal value.") from exc
    if not received.is_finite() or received < 0:
        raise StockInputError("receivedQuantity must be zero or greater.")
    order, item = _locked_transfer(order_id)
    if order.status != TransferOrder.Status.IN_TRANSIT:
        raise StockConflict("Only in-transit transfers can be received.")
    if received > item.dispatched_quantity:
        raise StockConflict("Received quantity cannot exceed the dispatched quantity.")
    if received != item.dispatched_quantity and not reason.strip():
        raise StockInputError("A discrepancy reason is required when received and dispatched quantities differ.")
    source_batch = item.batch
    destination_batch, _ = InventoryBatch.objects.select_for_update().get_or_create(
        facility=order.destination, commodity=item.commodity, lot_number=source_batch.lot_number,
        defaults={"quantity_received": Decimal("0"), "on_hand_quantity": Decimal("0"),
                  "reserved_quantity": Decimal("0"), "unit": item.unit,
                  "manufacturing_date": source_batch.manufacturing_date, "expiry_date": source_batch.expiry_date,
                  "storage_condition": (InventoryBatch.StorageCondition.COMPROMISED
                      if source_batch.expiry_date and source_batch.expiry_date < timezone.localdate()
                      else source_batch.storage_condition),
                  "storage_requirement": source_batch.storage_requirement,
                  "supplier_reference": source_batch.supplier_reference,
                  "provenance": source_batch.provenance, "source": source_batch.source,
                  "last_verified_at": timezone.now(), "received_at": timezone.now()})
    if received:
        record_stock_movement(batch_id=destination_batch.pk, movement_type=StockMovement.MovementType.TRANSFER_IN,
            quantity=received, provenance=source_batch.provenance, source=source_batch.source, actor=actor,
            occurred_at=timezone.now(), reason=f"Receipt for transfer {order.pk}", reference_type="TRANSFER_ORDER",
            reference_id=order.pk, idempotency_key=uuid.uuid5(order.pk, "receipt-in"))
    item.received_quantity = received
    item.discrepancy_quantity = item.dispatched_quantity - received
    item.save(update_fields=("received_quantity", "discrepancy_quantity", "updated_at"))
    order.status = TransferOrder.Status.RECEIVED
    order.received_at = timezone.now()
    order.save(update_fields=("status", "received_at", "updated_at"))
    _event(order, actor=actor, event_type="RECEIVED", from_status=TransferOrder.Status.IN_TRANSIT,
           to_status=order.status, reason=reason.strip(),
           metadata={"dispatchedQuantity": str(item.dispatched_quantity), "receivedQuantity": str(received),
                     "discrepancyQuantity": str(item.discrepancy_quantity), "unit": item.unit},
           request_id=request_id)
    from apps.audit.services import record_audit
    record_audit(action="TRANSFER_RECEIVED", entity=order, actor=actor, request_id=request_id,
                 before={"status": TransferOrder.Status.IN_TRANSIT},
                 after={"status": order.status, "dispatched": str(item.dispatched_quantity),
                        "received": str(received), "unit": item.unit}, reason=reason.strip(),
                 approval_reference=str(order.pk))
    return order


@transaction.atomic
def cancel_transfer(*, order_id, actor, reason, request_id=""):
    order, item = _locked_transfer(order_id)
    cancellable = {TransferOrder.Status.DRAFT, TransferOrder.Status.PENDING_APPROVAL,
                   TransferOrder.Status.APPROVED, TransferOrder.Status.PREPARING}
    if order.status not in cancellable:
        raise StockConflict("This transfer can no longer be cancelled.")
    if not reason.strip():
        raise StockInputError("A cancellation reason is required.")
    old_status = order.status
    if old_status in {TransferOrder.Status.APPROVED, TransferOrder.Status.PREPARING}:
        batch = InventoryBatch.objects.select_for_update().get(pk=item.batch_id)
        if item.approved_quantity and batch.reserved_quantity >= item.approved_quantity:
            record_stock_movement(batch_id=batch.pk, movement_type=StockMovement.MovementType.RELEASE,
                quantity=item.approved_quantity, provenance=batch.provenance, actor=actor,
                reason=f"Release reservation on cancellation {order.pk}", reference_type="TRANSFER_ORDER",
                reference_id=order.pk, idempotency_key=uuid.uuid5(order.pk, "cancel-release"))
    order.status = TransferOrder.Status.CANCELLED
    order.cancelled_at = timezone.now()
    order.save(update_fields=("status", "cancelled_at", "updated_at"))
    _event(order, actor=actor, event_type="CANCELLED", from_status=old_status, to_status=order.status,
           reason=reason.strip(), request_id=request_id)
    return order
