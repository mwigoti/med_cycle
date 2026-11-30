from datetime import date, timedelta
from decimal import Decimal
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import LineString, Point
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.facilities.models import Facility
from apps.inventory.models import InventoryBatch, StockMovement
from apps.logistics.models import (ApprovalRecord, RoadDisruption, RouteAssessment, TransferOrder, TransportRoute)
from tests.inventory_factories import grant_inventory_access, make_inventory
from tests.optimisation_factories import make_optimisation_case

pytestmark = pytest.mark.django_db


def _client(country, role, *, username=None):
    user = get_user_model().objects.create_user(username=username or f"logistics-{uuid.uuid4().hex[:10]}")
    grant_inventory_access(user, country, role=role)
    client = APIClient()
    client.force_authenticate(user)
    return client


def _osrm_payload(routes):
    return {"code": "Ok", "data_version": "synthetic-test-network-v1", "routes": routes}


def _geo_route(coordinates, *, distance=1200, duration=600):
    return {"distance": distance, "duration": duration,
            "geometry": {"type": "LineString", "coordinates": coordinates}, "legs": []}


def _make_route_case():
    source = make_inventory(lot=f"ROUTE-{uuid.uuid4().hex[:5]}")
    source["facility"].location = Point(36.0, -1.0, srid=4326)
    source["facility"].save(update_fields=("location", "updated_at"))
    destination = Facility.objects.create(country=source["country"], administrative_area=source["area"],
        name=f"Synthetic route destination {uuid.uuid4().hex[:5]}", location=Point(36.1, -1.1, srid=4326))
    return source, destination


def test_route_assessment_uses_osrm_alternatives_and_emits_maplibre_geojson(monkeypatch, settings):
    source, destination = _make_route_case()
    client = _client(source["country"], "logistics_operator")
    payload = _osrm_payload([
        _geo_route([[36.0, -1.0], [36.05, -1.05], [36.1, -1.1]], distance=1200, duration=900),
        _geo_route([[36.0, -1.0], [36.04, -1.0], [36.08, -1.04], [36.1, -1.1]], distance=1500, duration=600),
    ])
    monkeypatch.setattr("apps.logistics.services._parse_osrm_response", lambda url: payload)
    settings.OSRM_BASE_URL = "https://osrm.synthetic.test"
    response = client.post(reverse("v1:route-assessment-create"), {
        "originFacilityId": str(source["facility"].pk), "destinationFacilityId": str(destination.pk),
        "alternatives": 2,
    }, format="json")
    assert response.status_code == 202, response.data
    assert response.data["status"] == "COMPLETED"
    assert response.data["method"] == "OSRM"
    assert response.data["selectedRoute"]
    routes = response.data["alternativeRoutes"]
    assert len(routes) == 2
    assert next(route for route in routes if route["is_selected"])["estimated_travel_time_minutes"] == "10.00"
    geojson = client.get(reverse("v1:route-geojson", args=[response.data["selectedRoute"]]))
    assert geojson.status_code == 200
    assert geojson.data["type"] == "FeatureCollection"
    assert geojson.data["features"][0]["geometry"]["type"] == "LineString"
    assert geojson.data["features"][0]["properties"]["approximate"] is False


def test_hazard_exposure_is_separate_from_confirmed_road_closure(monkeypatch, settings):
    source, destination = _make_route_case()
    hazard = RoadDisruption.objects.create(country=source["country"], administrative_area=source["area"],
        kind=RoadDisruption.Kind.FLOOD_EXPOSURE, verification=RoadDisruption.Verification.CONFIRMED,
        geometry=Point(36.05, -1.05, srid=4326), title="Synthetic flood exposure",
        starts_at=timezone.now() - timedelta(hours=1), reported_at=timezone.now(), provenance=source["provenance"])
    closure = RoadDisruption.objects.create(country=source["country"], administrative_area=source["area"],
        kind=RoadDisruption.Kind.ROAD_CLOSURE, verification=RoadDisruption.Verification.CONFIRMED,
        geometry=Point(36.05, -1.05, srid=4326), title="Synthetic confirmed closure",
        starts_at=timezone.now() - timedelta(hours=1), reported_at=timezone.now(), provenance=source["provenance"])
    payload = _osrm_payload([
        _geo_route([[36.0, -1.0], [36.05, -1.05], [36.1, -1.1]], duration=300),
        _geo_route([[36.0, -1.0], [36.04, -1.0], [36.08, -1.04], [36.1, -1.1]], distance=1600, duration=600),
    ])
    monkeypatch.setattr("apps.logistics.services._parse_osrm_response", lambda url: payload)
    settings.OSRM_BASE_URL = "https://osrm.synthetic.test"
    response = _client(source["country"], "logistics_operator").post(reverse("v1:route-assessment-create"), {
        "originFacilityId": str(source["facility"].pk), "destinationFacilityId": str(destination.pk),
    }, format="json")
    assert response.status_code == 202, response.data
    routes = response.data["alternativeRoutes"]
    direct = next(route for route in routes if route["distance_km"] == "1.200")
    bypass = next(route for route in routes if route["distance_km"] == "1.600")
    assert direct["accessibility"] == "BLOCKED"
    assert direct["assessment_metadata"]["confirmedDisruptionIds"] == [str(closure.pk)]
    assert direct["assessment_metadata"]["hazardExposureIds"] == [str(hazard.pk)]
    assert bypass["accessibility"] == "ACCESSIBLE"
    assert response.data["selectedRoute"] == bypass["id"]


def test_straight_line_fallback_is_explicit_and_has_no_invented_travel_time(settings):
    source, destination = _make_route_case()
    settings.OSRM_BASE_URL = ""
    client = _client(source["country"], "logistics_operator")
    response = client.post(reverse("v1:route-assessment-create"), {
        "originFacilityId": str(source["facility"].pk), "destinationFacilityId": str(destination.pk),
        "allowApproximation": True,
    }, format="json")
    assert response.status_code == 202, response.data
    route = response.data["alternativeRoutes"][0]
    assert response.data["method"] == "STRAIGHT_LINE_APPROX"
    assert route["isApproximate"] is True
    assert route["distance_km"] is not None
    assert route["estimated_travel_time_minutes"] is None
    assert "STRAIGHT_LINE_DISTANCE_IS_APPROXIMATE" in response.data["warnings"]


def test_missing_router_fails_without_fabricating_route(settings):
    source, destination = _make_route_case()
    settings.OSRM_BASE_URL = ""
    response = _client(source["country"], "logistics_operator").post(reverse("v1:route-assessment-create"), {
        "originFacilityId": str(source["facility"].pk), "destinationFacilityId": str(destination.pk),
    }, format="json")
    assert response.status_code == 202
    assert response.data["status"] == "FAILED"
    assert response.data["error_code"] == "ROUTER_NOT_CONFIGURED"
    assert response.data["alternativeRoutes"] == []


def test_disruption_is_reported_on_creation_and_requires_authorized_review():
    source, _ = _make_route_case()
    reporter = _client(source["country"], "logistics_operator")
    response = reporter.post(reverse("v1:road-disruption-create"), {
        "countryCode": source["country"].code, "administrativeAreaId": str(source["area"].pk),
        "kind": "ROAD_CLOSURE", "verification": "CONFIRMED",
        "geometry": {"type": "Point", "coordinates": [36.05, -1.05]}, "title": "Synthetic road report",
        "startsAt": timezone.now().isoformat(), "provenanceId": str(source["provenance"].pk),
    }, format="json")
    assert response.status_code == 201, response.data
    assert response.data["verification"] == "REPORTED"
    assert reporter.post(reverse("v1:road-disruption-review", args=[response.data["id"]]), {
        "verification": "CONFIRMED", "reason": "Confirm report",
    }, format="json").status_code == 403
    reviewer = _client(source["country"], "country_admin")
    reviewed = reviewer.post(reverse("v1:road-disruption-review", args=[response.data["id"]]), {
        "verification": "CONFIRMED", "reason": "Verified with local operator",
    }, format="json")
    assert reviewed.status_code == 200 and reviewed.data["verification"] == "CONFIRMED"
    duplicate = reviewer.post(reverse("v1:road-disruption-review", args=[response.data["id"]]), {
        "verification": "REJECTED", "reason": "Second decision",
    }, format="json")
    assert duplicate.status_code == 409


def _recommendation_for_transfer(case, planner):
    response = APIClient()
    response.force_authenticate(planner)
    run = response.post(reverse("v1:optimisation-run-create"), {
        "countryCode": case["country"].code, "commodityId": str(case["commodity"].pk),
        "administrativeAreaId": str(case["area"].pk), "asOf": date.today().isoformat(),
    }, format="json")
    assert run.status_code == 202, run.data
    return run.data["recommendations"][0]


def _make_transfer_route(case):
    source, destination = case["facility"], case["destination"]
    source.location = Point(36.0, -1.0, srid=4326)
    source.save(update_fields=("location", "updated_at"))
    destination.location = Point(36.1, -1.1, srid=4326)
    destination.save(update_fields=("location", "updated_at"))
    assessment = RouteAssessment.objects.create(
        country=case["country"], origin=source, destination=destination, status=RouteAssessment.Status.COMPLETED,
        method=RouteAssessment.Method.OSRM, profile="driving", provider_version="SIMULATED_TEST_ROUTER",
        completed_at=timezone.now(),
    )
    route = TransportRoute.objects.create(
        assessment=assessment, country=case["country"], provenance=case["provenance"], origin=source,
        destination=destination, rank=1, profile="driving",
        geometry=LineString((36.0, -1.0), (36.1, -1.1), srid=4326), distance_km=Decimal("12.500"),
        estimated_travel_time_minutes=Decimal("75"), method=RouteAssessment.Method.OSRM,
        accessibility=TransportRoute.Accessibility.ACCESSIBLE, is_selected=True,
        network_weight=Decimal("4500"), assessed_at=timezone.now(),
        assessment_metadata={"fixture": "SIMULATED"},
    )
    assessment.selected_route = route
    assessment.save(update_fields=("selected_route", "updated_at"))
    return route


def _order_api(client, order_id, action, body=None):
    return client.post(reverse(f"v1:transfer-{action}", args=[order_id]), body or {}, format="json")


def test_transfer_approval_reserves_then_dispatch_and_receipt_are_auditable():
    case = make_optimisation_case(outbound_commitment="0")
    route = _make_transfer_route(case)
    planner = get_user_model().objects.create_user(username=f"planner-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(planner, case["country"], role="planner")
    recommendation = _recommendation_for_transfer(case, planner)
    client = APIClient()
    client.force_authenticate(planner)
    payload = {"recommendationId": recommendation["id"], "idempotencyKey": str(uuid.uuid4()),
               "routeId": str(route.pk)}
    before_available = case["batch"].available_quantity
    created = client.post(reverse("v1:transfer-create"), payload, format="json")
    repeated = client.post(reverse("v1:transfer-create"), payload, format="json")
    assert created.status_code == 201, created.data
    assert repeated.status_code == 200
    order_id = created.data["id"]
    case["batch"].refresh_from_db()
    assert case["batch"].available_quantity == before_available
    assert created.data["status"] == "DRAFT"

    submitted = _order_api(client, order_id, "submit")
    assert submitted.status_code == 200 and submitted.data["status"] == "PENDING_APPROVAL"
    approver = _client(case["country"], "transfer_approver")
    approved = _order_api(approver, order_id, "approve", {"reason": "Synthetic approval"})
    assert approved.status_code == 200, approved.data
    case["batch"].refresh_from_db()
    assert case["batch"].reserved_quantity == Decimal("45.000")
    assert StockMovement.objects.filter(batch=case["batch"], movement_type="RESERVATION").count() == 1
    assert _order_api(approver, order_id, "approve", {"reason": "Duplicate"}).status_code == 409

    operator = _client(case["country"], "logistics_operator")
    prepared = _order_api(operator, order_id, "prepare")
    assert prepared.status_code == 200 and prepared.data["status"] == "PREPARING"
    dispatched = _order_api(operator, order_id, "dispatch")
    assert dispatched.status_code == 200 and dispatched.data["status"] == "IN_TRANSIT"
    assert _order_api(operator, order_id, "dispatch").status_code == 409
    requested = Decimal(approved.data["items"][0]["approved_quantity"])
    received = requested - Decimal("1")
    received_response = _order_api(operator, order_id, "receive", {
        "receivedQuantity": str(received), "reason": "Synthetic quantity discrepancy",
    })
    assert received_response.status_code == 200, received_response.data
    assert received_response.data["status"] == "RECEIVED"
    assert received_response.data["items"][0]["discrepancy_quantity"] == "1.000"
    assert _order_api(operator, order_id, "receive", {"receivedQuantity": str(received)}).status_code == 409
    case["batch"].refresh_from_db()
    assert case["batch"].on_hand_quantity == Decimal("65.000")
    assert StockMovement.objects.filter(reference_id=uuid.UUID(order_id), movement_type="TRANSFER_OUT").count() == 1
    destination_batch = InventoryBatch.objects.get(facility=case["destination"], commodity=case["commodity"],
                                                   lot_number=case["batch"].lot_number)
    assert destination_batch.on_hand_quantity == received
    timeline = operator.get(reverse("v1:transfer-timeline", args=[order_id]))
    assert timeline.status_code == 200
    assert [event["event_type"] for event in timeline.data["events"]] == [
        "CREATED", "SUBMITTED", "APPROVED", "PREPARATION_STARTED", "DISPATCHED", "RECEIVED"]
    assert timeline.data["approvals"][0]["decision"] == "APPROVED"


def test_rejected_or_cancelled_transfer_does_not_execute_stock_movement():
    case = make_optimisation_case(outbound_commitment="0")
    route = _make_transfer_route(case)
    planner_user = get_user_model().objects.create_user(username=f"planner-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(planner_user, case["country"], role="planner")
    recommendation = _recommendation_for_transfer(case, planner_user)
    planner = APIClient()
    planner.force_authenticate(planner_user)
    created = planner.post(reverse("v1:transfer-create"), {
        "recommendationId": recommendation["id"], "idempotencyKey": str(uuid.uuid4()),
        "routeId": str(route.pk),
    }, format="json")
    order_id = created.data["id"]
    _order_api(planner, order_id, "submit")
    approver = _client(case["country"], "transfer_approver")
    rejected = _order_api(approver, order_id, "reject", {"reason": "Synthetic rejection"})
    assert rejected.status_code == 200 and rejected.data["status"] == "REJECTED"
    assert not StockMovement.objects.filter(batch=case["batch"], reference_id=uuid.UUID(order_id)).exists()

    second = make_optimisation_case(country_code="NG", outbound_commitment="0", route_capacity="10")
    second_route = _make_transfer_route(second)
    second_planner = get_user_model().objects.create_user(username=f"planner-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(second_planner, second["country"], role="planner")
    second_rec = _recommendation_for_transfer(second, second_planner)
    creator = APIClient()
    creator.force_authenticate(second_planner)
    new_order = creator.post(reverse("v1:transfer-create"), {
        "recommendationId": second_rec["id"], "idempotencyKey": str(uuid.uuid4()),
        "routeId": str(second_route.pk),
    }, format="json").data
    cancelled = _order_api(creator, new_order["id"], "cancel", {"reason": "Synthetic cancellation"})
    assert cancelled.status_code == 200 and cancelled.data["status"] == "CANCELLED"
    assert not StockMovement.objects.filter(batch=second["batch"], reference_id=uuid.UUID(new_order["id"])).exists()


def test_transfer_creation_and_approval_are_role_scoped_and_maker_checker():
    case = make_optimisation_case(outbound_commitment="0")
    route = _make_transfer_route(case)
    creator_user = get_user_model().objects.create_user(username=f"dual-role-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(creator_user, case["country"], role="planner")
    grant_inventory_access(creator_user, case["country"], role="transfer_approver")
    recommendation = _recommendation_for_transfer(case, creator_user)
    creator = APIClient()
    creator.force_authenticate(creator_user)
    response = creator.post(reverse("v1:transfer-create"), {
        "recommendationId": recommendation["id"], "idempotencyKey": str(uuid.uuid4()),
        "routeId": str(route.pk),
    }, format="json")
    order_id = response.data["id"]
    _order_api(creator, order_id, "submit")
    forbidden_self_approval = _order_api(creator, order_id, "approve", {"reason": "Self review"})
    assert forbidden_self_approval.status_code == 409

    analyst = _client(case["country"], "analyst")
    assert analyst.post(reverse("v1:transfer-create"), {
        "recommendationId": recommendation["id"], "idempotencyKey": str(uuid.uuid4()),
        "routeId": str(route.pk),
    }, format="json").status_code == 403


def test_new_confirmed_closure_blocks_approval_without_reserving_stock():
    case = make_optimisation_case(outbound_commitment="0")
    route = _make_transfer_route(case)
    planner = get_user_model().objects.create_user(username=f"planner-{uuid.uuid4().hex[:8]}")
    grant_inventory_access(planner, case["country"], role="planner")
    recommendation = _recommendation_for_transfer(case, planner)
    creator = APIClient()
    creator.force_authenticate(planner)
    created = creator.post(reverse("v1:transfer-create"), {
        "recommendationId": recommendation["id"], "idempotencyKey": str(uuid.uuid4()), "routeId": str(route.pk),
    }, format="json")
    assert created.status_code == 201, created.data
    order_id = created.data["id"]
    _order_api(creator, order_id, "submit")
    RoadDisruption.objects.create(
        country=case["country"], administrative_area=case["area"], kind=RoadDisruption.Kind.ROAD_CLOSURE,
        verification=RoadDisruption.Verification.CONFIRMED, geometry=route.geometry,
        title="Synthetic closure added after route assessment", starts_at=timezone.now() - timedelta(minutes=1),
        reported_at=timezone.now(), provenance=case["provenance"],
    )
    approver = _client(case["country"], "transfer_approver")
    response = _order_api(approver, order_id, "approve", {"reason": "Synthetic review"})
    assert response.status_code == 409
    case["batch"].refresh_from_db()
    assert case["batch"].reserved_quantity == Decimal("10.000")
    assert not ApprovalRecord.objects.filter(order_id=order_id).exists()


def test_cannot_create_route_assessment_across_authorized_countries():
    ke, destination = _make_route_case()
    ng = make_inventory(country_code="NG", lot=f"NG-{uuid.uuid4().hex[:5]}")
    ng["facility"].location = Point(3.4, 6.5, srid=4326)
    ng["facility"].save(update_fields=("location", "updated_at"))
    response = _client(ke["country"], "logistics_operator").post(reverse("v1:route-assessment-create"), {
        "originFacilityId": str(ke["facility"].pk), "destinationFacilityId": str(ng["facility"].pk),
    }, format="json")
    assert response.status_code == 404
