import json
import uuid

from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from kombu.exceptions import OperationalError
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import ApiPagination
from apps.facilities.models import Facility
from apps.geography.models import Country
from apps.identity.scopes import scope_sensitive_queryset
from apps.optimisation.models import Recommendation
from common.exceptions import StockConflict
from common.permissions import (DISRUPTION_VERIFY_ROLES, DISRUPTION_WRITE_ROLES, LOGISTICS_READ_ROLES, LOGISTICS_ROUTE_ROLES,
                                TRANSFER_APPROVAL_ROLES, TRANSFER_CREATE_ROLES, TRANSFER_EXECUTION_ROLES,
                                LogisticsScopePermission)
from common.throttles import SensitiveRateThrottle

from .models import (ApprovalRecord, RoadDisruption, RoadDisruptionReviewRecord, RouteAssessment, TransferEvent, TransferOrder,
                     TransportRoute)
from .serializers import (ApprovalRecordSerializer, ReceiptSerializer, RoadDisruptionCreateSerializer,
                          RoadDisruptionSerializer, DisruptionReviewSerializer, ReviewSerializer, RouteAssessmentCreateSerializer,
                          RouteAssessmentSerializer, TransferCreateSerializer, TransferEventSerializer,
                          TransferOrderSerializer, TransferTimelineSerializer)
from .services import (cancel_transfer, create_transfer, decide_transfer, dispatch_transfer,
                       prepare_transfer, receive_transfer, submit_transfer)
from .tasks import assess_route_task


def scoped_facilities(user, roles):
    return scope_sensitive_queryset(user, Facility.objects.filter(is_active=True),
        country_field="country_id", area_field="administrative_area_id", allowed_roles=roles)


def scoped_route_assessments(user, queryset=None, roles=LOGISTICS_READ_ROLES):
    queryset = queryset if queryset is not None else RouteAssessment.objects.all()
    visible = scoped_facilities(user, roles)
    origin = queryset.filter(origin_id__in=visible.values("pk"))
    destination = queryset.filter(destination_id__in=visible.values("pk"))
    return queryset.filter(pk__in=origin.values("pk").intersection(destination.values("pk")))


def scoped_transfer_orders(user, queryset=None, roles=LOGISTICS_READ_ROLES):
    queryset = queryset if queryset is not None else TransferOrder.objects.all()
    visible = scoped_facilities(user, roles)
    source = queryset.filter(origin_id__in=visible.values("pk"))
    destination = queryset.filter(destination_id__in=visible.values("pk"))
    return queryset.filter(pk__in=source.values("pk").intersection(destination.values("pk")))


def scoped_recommendations(user):
    visible = scoped_facilities(user, TRANSFER_CREATE_ROLES)
    source = Recommendation.objects.filter(source_facility_id__in=visible.values("pk"))
    destination = Recommendation.objects.filter(destination_facility_id__in=visible.values("pk"))
    return Recommendation.objects.filter(pk__in=source.values("pk").intersection(destination.values("pk")))


class RouteAssessmentCreateView(APIView):
    required_roles = LOGISTICS_ROUTE_ROLES
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=RouteAssessmentCreateSerializer, responses={202: RouteAssessmentSerializer})
    def post(self, request):
        serializer = RouteAssessmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        visible = scoped_facilities(request.user, LOGISTICS_ROUTE_ROLES)
        origin = get_object_or_404(visible.select_related("country"), pk=data["originFacilityId"])
        destination = get_object_or_404(visible, pk=data["destinationFacilityId"])
        if origin.country_id != destination.country_id:
            raise Http404("Cross-country routes are not available.")
        if origin.pk == destination.pk:
            return Response({"error": {"code": "validation_error", "message": "Origin and destination must differ.",
                                        "details": None, "requestId": getattr(request, "request_id", None)}},
                            status=status.HTTP_400_BAD_REQUEST)
        assessment = RouteAssessment.objects.create(
            country=origin.country, origin=origin, destination=destination, requested_by=request.user,
            profile=data.get("profile", ""), alternative_count=data["alternatives"],
            allow_straight_line_approximation=data["allowApproximation"],
        )
        task_id = str(uuid.uuid4())
        assessment.task_id = task_id
        assessment.save(update_fields=("task_id", "updated_at"))
        try:
            assess_route_task.apply_async(args=[str(assessment.pk)], task_id=task_id)
        except OperationalError:
            assessment.status = RouteAssessment.Status.FAILED
            assessment.error_code = "QUEUE_UNAVAILABLE"
            assessment.error_message = "The routing queue is temporarily unavailable."
            assessment.completed_at = timezone.now()
            assessment.save(update_fields=("status", "error_code", "error_message", "completed_at", "updated_at"))
            return Response({"error": {"code": "dependency_unavailable",
                                        "message": "The routing queue is temporarily unavailable.",
                                        "details": None, "requestId": getattr(request, "request_id", None)}},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        assessment.refresh_from_db()
        return Response(RouteAssessmentSerializer(assessment).data, status=status.HTTP_202_ACCEPTED)


class RouteAssessmentDetailView(generics.RetrieveAPIView):
    serializer_class = RouteAssessmentSerializer
    permission_classes = (LogisticsScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return RouteAssessment.objects.none()
        return scoped_route_assessments(self.request.user).select_related(
            "country", "origin", "destination", "selected_route").prefetch_related("routes")


class RouteGeoJSONView(APIView):
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(responses={200: dict})
    def get(self, request, pk):
        route = get_object_or_404(TransportRoute.objects.select_related("assessment", "country"),
                                  pk=pk, assessment__in=scoped_route_assessments(request.user))
        geometry = json.loads(route.geometry.geojson) if route.geometry else None
        return Response({"type": "FeatureCollection", "features": [{
            "type": "Feature", "geometry": geometry,
            "properties": {"id": str(route.pk), "assessmentId": str(route.assessment_id),
                           "countryCode": route.country.code, "rank": route.rank, "selected": route.is_selected,
                           "method": route.method, "approximate": route.is_approximate,
                           "provenanceId": str(route.provenance_id),
                           "accessibility": route.accessibility, "distanceKm": str(route.distance_km)
                           if route.distance_km is not None else None,
                           "estimatedTravelTimeMinutes": str(route.estimated_travel_time_minutes)
                           if route.estimated_travel_time_minutes is not None else None,
                           "assessmentMetadata": route.assessment_metadata},
        }]})


class RoadDisruptionListCreateView(generics.ListAPIView):
    serializer_class = RoadDisruptionSerializer
    permission_classes = (LogisticsScopePermission,)
    pagination_class = ApiPagination
    required_roles = LOGISTICS_READ_ROLES

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return RoadDisruption.objects.none()
        queryset = scope_sensitive_queryset(self.request.user, RoadDisruption.objects.all(), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=LOGISTICS_READ_ROLES)
        country_code = self.request.query_params.get("countryCode")
        if country_code:
            queryset = queryset.filter(country__code=country_code.upper())
        kind = self.request.query_params.get("kind")
        if kind:
            queryset = queryset.filter(kind=kind)
        verification = self.request.query_params.get("verification")
        if verification:
            queryset = queryset.filter(verification=verification)
        return queryset.select_related("country", "administrative_area", "provenance")


class RoadDisruptionCreateView(APIView):
    required_roles = DISRUPTION_WRITE_ROLES
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=RoadDisruptionCreateSerializer, responses={201: RoadDisruptionSerializer})
    def post(self, request):
        serializer = RoadDisruptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        country = data["country"]
        area = data["administrative_area"]
        visible_areas = scope_sensitive_queryset(request.user, country.administrative_areas.all(),
            country_field="country_id", area_field="id", allowed_roles=DISRUPTION_WRITE_ROLES)
        if area and not visible_areas.filter(pk=area.pk).exists():
            raise Http404("Area is outside the authorized scope.")
        if not area and not request.user.is_superuser:
            country_wide = scope_sensitive_queryset(request.user, Country.objects.filter(pk=country.pk),
                country_field="id", area_field="id", allowed_roles=DISRUPTION_WRITE_ROLES).exists()
            if not country_wide:
                return Response({"error": {"code": "permission_denied", "message": "Country-wide disruptions require country-wide authority.",
                                            "details": None, "requestId": getattr(request, "request_id", None)}},
                                status=status.HTTP_403_FORBIDDEN)
        disruption = RoadDisruption.objects.create(
            country=country, administrative_area=area, kind=data["kind"],
            verification=RoadDisruption.Verification.REPORTED,
            geometry=data["geometry"], title=data["title"], description=data.get("description", ""),
            starts_at=data["startsAt"], ends_at=data.get("endsAt"), reported_at=timezone.now(),
            source_reference=data.get("sourceReference", ""), provenance=data["provenance"],
            reported_by=request.user,
        )
        return Response(RoadDisruptionSerializer(disruption).data, status=status.HTTP_201_CREATED)


class RoadDisruptionReviewView(APIView):
    required_roles = DISRUPTION_VERIFY_ROLES
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=DisruptionReviewSerializer, responses={200: RoadDisruptionSerializer})
    @transaction.atomic
    def post(self, request, pk):
        queryset = scope_sensitive_queryset(request.user, RoadDisruption.objects.all(), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=DISRUPTION_VERIFY_ROLES)
        disruption = get_object_or_404(queryset.select_for_update(of=("self",)), pk=pk)
        data = DisruptionReviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        if disruption.verification != RoadDisruption.Verification.REPORTED:
            raise StockConflict("Only reported disruptions can be reviewed once.")
        old_status = disruption.verification
        disruption.verification = data.validated_data["verification"]
        disruption.save(update_fields=("verification", "updated_at"))
        RoadDisruptionReviewRecord.objects.create(disruption=disruption, actor=request.user,
            previous_verification=old_status, new_verification=disruption.verification,
            reason=data.validated_data["reason"].strip())
        return Response(RoadDisruptionSerializer(disruption).data)


class TransferOrderCreateView(APIView):
    required_roles = TRANSFER_CREATE_ROLES
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=TransferCreateSerializer, responses={201: TransferOrderSerializer})
    def post(self, request):
        serializer = TransferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        recommendation = get_object_or_404(scoped_recommendations(request.user), pk=data["recommendationId"])
        route = get_object_or_404(TransportRoute.objects.filter(
            assessment__in=scoped_route_assessments(request.user),
            accessibility=TransportRoute.Accessibility.ACCESSIBLE,
            method=RouteAssessment.Method.OSRM), pk=data["routeId"])
        order, created = create_transfer(recommendation_id=recommendation.pk, actor=request.user,
            idempotency_key=data["idempotencyKey"], route=route,
            request_id=getattr(request, "request_id", ""))
        order = scoped_transfer_orders(request.user).select_related("country", "origin", "destination", "route")\
            .prefetch_related("items__batch", "items__commodity").get(pk=order.pk)
        return Response(TransferOrderSerializer(order).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class TransferOrderListView(generics.ListAPIView):
    serializer_class = TransferOrderSerializer
    permission_classes = (LogisticsScopePermission,)
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TransferOrder.objects.none()
        queryset = scoped_transfer_orders(self.request.user).select_related(
            "country", "origin", "destination", "recommendation", "route").prefetch_related("items__batch",
                                                                                             "items__commodity")
        if self.request.query_params.get("countryCode"):
            queryset = queryset.filter(country__code=self.request.query_params["countryCode"].upper())
        if self.request.query_params.get("status"):
            queryset = queryset.filter(status=self.request.query_params["status"])
        return queryset


class TransferOrderDetailView(generics.RetrieveAPIView):
    serializer_class = TransferOrderSerializer
    permission_classes = (LogisticsScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return TransferOrder.objects.none()
        return scoped_transfer_orders(self.request.user).select_related(
            "country", "origin", "destination", "recommendation", "route").prefetch_related("items__batch",
                                                                                             "items__commodity")


class TransferActionView(APIView):
    service = None
    required_roles = TRANSFER_CREATE_ROLES
    serializer_class = TransferOrderSerializer
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=None, responses={200: TransferOrderSerializer})
    def post(self, request, pk):
        order = get_object_or_404(scoped_transfer_orders(request.user, roles=type(self).required_roles), pk=pk)
        service = type(self).service
        if service in {submit_transfer, cancel_transfer} and order.created_by_id != request.user.pk:
            if not request.user.is_superuser:
                raise Http404("Transfer not found.")
        kwargs = {"order_id": order.pk, "actor": request.user,
                  "request_id": getattr(request, "request_id", "")}
        if service in {decide_transfer, cancel_transfer}:
            data = ReviewSerializer(data=request.data)
            data.is_valid(raise_exception=True)
            kwargs["reason"] = data.validated_data["reason"]
        result = service(**kwargs)
        result = scoped_transfer_orders(request.user).select_related("country", "origin", "destination")\
            .prefetch_related("items__batch", "items__commodity").get(pk=result.pk)
        return Response(TransferOrderSerializer(result).data)


class SubmitTransferView(TransferActionView):
    service = submit_transfer
    required_roles = TRANSFER_CREATE_ROLES


class ApproveTransferView(TransferActionView):
    service = decide_transfer
    required_roles = TRANSFER_APPROVAL_ROLES
    throttle_classes = (SensitiveRateThrottle,)

    @extend_schema(request=ReviewSerializer, responses={200: TransferOrderSerializer})
    def post(self, request, pk):
        return self._decide(request, pk, "APPROVED")

    def _decide(self, request, pk, decision):
        order = get_object_or_404(scoped_transfer_orders(request.user, roles=type(self).required_roles), pk=pk)
        data = ReviewSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = decide_transfer(order_id=order.pk, actor=request.user, decision=decision,
            reason=data.validated_data["reason"], request_id=getattr(request, "request_id", ""))
        result = scoped_transfer_orders(request.user, roles=type(self).required_roles).select_related("country", "origin", "destination")\
            .prefetch_related("items__batch", "items__commodity").get(pk=result.pk)
        return Response(TransferOrderSerializer(result).data)


class RejectTransferView(ApproveTransferView):
    @extend_schema(request=ReviewSerializer, responses={200: TransferOrderSerializer})
    def post(self, request, pk):
        return self._decide(request, pk, "REJECTED")


class PrepareTransferView(TransferActionView):
    service = prepare_transfer
    required_roles = TRANSFER_EXECUTION_ROLES


class DispatchTransferView(TransferActionView):
    service = dispatch_transfer
    required_roles = TRANSFER_EXECUTION_ROLES


class ReceiveTransferView(APIView):
    required_roles = TRANSFER_EXECUTION_ROLES
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(request=ReceiptSerializer, responses={200: TransferOrderSerializer})
    def post(self, request, pk):
        order = get_object_or_404(scoped_transfer_orders(request.user, roles=type(self).required_roles), pk=pk)
        # Receipt is recorded by an operator in the destination facility scope.
        visible = scoped_facilities(request.user, TRANSFER_EXECUTION_ROLES)
        if not visible.filter(pk=order.destination_id).exists():
            raise Http404("Transfer not found.")
        data = ReceiptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        result = receive_transfer(order_id=order.pk, actor=request.user,
            received_quantity=data.validated_data["receivedQuantity"], reason=data.validated_data.get("reason", ""),
            request_id=getattr(request, "request_id", ""))
        result = scoped_transfer_orders(request.user).select_related("country", "origin", "destination")\
            .prefetch_related("items__batch", "items__commodity").get(pk=result.pk)
        return Response(TransferOrderSerializer(result).data)


class CancelTransferView(TransferActionView):
    service = cancel_transfer
    required_roles = TRANSFER_CREATE_ROLES | TRANSFER_EXECUTION_ROLES

    @extend_schema(request=ReviewSerializer, responses={200: TransferOrderSerializer})
    def post(self, request, pk):
        return super().post(request, pk)


class TransferTimelineView(APIView):
    permission_classes = (LogisticsScopePermission,)

    @extend_schema(responses={200: TransferTimelineSerializer})
    def get(self, request, pk):
        order = get_object_or_404(scoped_transfer_orders(request.user), pk=pk)
        return Response({"transferId": str(order.pk),
                         "events": TransferEventSerializer(order.events.select_related("actor"), many=True).data,
                         "approvals": ApprovalRecordSerializer(order.approval_records.select_related("actor"),
                                                                many=True).data})
