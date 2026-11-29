import uuid
from datetime import date

from django.db.models import Q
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
from apps.geography.models import AdministrativeArea, Country
from apps.identity.scopes import scope_sensitive_queryset
from apps.inventory.models import Commodity
from common.exceptions import StockInputError
from common.permissions import (OPTIMISATION_READ_ROLES, OptimisationScopePermission)

from .models import OptimisationRun, Recommendation
from .serializers import (OptimisationRunCreateSerializer, OptimisationRunSerializer,
                          RecommendationSerializer)
from .services import compare_run, descendant_area_ids, fail_optimisation_run
from .tasks import run_optimisation_task


def scoped_recommendations(user, queryset=None):
    queryset = queryset if queryset is not None else Recommendation.objects.all()
    source = scope_sensitive_queryset(
        user, queryset, country_field="country_id", area_field="administrative_area_id",
        facility_prefix="source_facility", allowed_roles=OPTIMISATION_READ_ROLES,
    )
    destination = scope_sensitive_queryset(
        user, queryset, country_field="country_id", area_field="administrative_area_id",
        facility_prefix="destination_facility", allowed_roles=OPTIMISATION_READ_ROLES,
    )
    return queryset.filter(pk__in=source.values("pk").intersection(destination.values("pk")))


def scoped_runs(user, queryset=None):
    queryset = queryset if queryset is not None else OptimisationRun.objects.all()
    area_runs = scope_sensitive_queryset(user, queryset, country_field="country_id",
                                         area_field="administrative_area_scope_id",
                                         allowed_roles=OPTIMISATION_READ_ROLES)
    if user.is_superuser:
        return area_runs
    visible_run_ids = scoped_recommendations(user).values("run_id")
    return queryset.filter(Q(pk__in=area_runs.values("pk")) | Q(pk__in=visible_run_ids)).distinct()


def filtered_recommendations(user, params):
    queryset = scoped_recommendations(user).select_related(
        "run", "country", "source_facility", "source_facility__administrative_area", "destination_facility",
        "destination_facility__administrative_area", "commodity", "batch", "route_estimate",
    )
    if params.get("countryCode"):
        queryset = queryset.filter(country__code=params["countryCode"].upper())
    for public, field in (("commodityId", "commodity_id"), ("runId", "run_id")):
        value = params.get(public)
        if value:
            try:
                value = uuid.UUID(value)
            except (ValueError, TypeError, AttributeError) as exc:
                raise StockInputError(f"{public} must be a UUID.") from exc
            queryset = queryset.filter(**{field: value})
    area = params.get("administrativeAreaId")
    if area:
        try:
            area = uuid.UUID(area)
        except (ValueError, TypeError, AttributeError) as exc:
            raise StockInputError("administrativeAreaId must be a UUID.") from exc
        area_ids = descendant_area_ids(area)
        queryset = queryset.filter(
            Q(source_facility__administrative_area_id__in=area_ids) |
            Q(destination_facility__administrative_area_id__in=area_ids)
        )
    as_of = params.get("asOf")
    if as_of:
        try:
            as_of = date.fromisoformat(as_of)
        except ValueError as exc:
            raise StockInputError("asOf must use YYYY-MM-DD format.") from exc
        queryset = queryset.filter(run__as_of=as_of)
    return queryset


class OptimisationRunCreateView(APIView):
    permission_classes = (OptimisationScopePermission,)

    @extend_schema(request=OptimisationRunCreateSerializer, responses={202: OptimisationRunSerializer})
    def post(self, request):
        serializer = OptimisationRunCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        country = get_object_or_404(Country, code=data["countryCode"].upper(), is_active=True)
        commodity = get_object_or_404(Commodity, pk=data["commodityId"], is_active=True)
        as_of = data.get("asOf", timezone.localdate())
        if as_of != timezone.localdate():
            raise StockInputError("asOf must be today until historical stock and commitment snapshots are available.")

        permitted_facilities = scope_sensitive_queryset(
            request.user, Facility.objects.filter(country=country, is_active=True), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=OPTIMISATION_READ_ROLES,
        )
        permitted_areas = scope_sensitive_queryset(
            request.user, AdministrativeArea.objects.filter(country=country), country_field="country_id",
            area_field="id", allowed_roles=OPTIMISATION_READ_ROLES,
        )
        area_id = data.get("administrativeAreaId")
        if area_id:
            get_object_or_404(permitted_areas, pk=area_id)
        if not request.user.is_superuser and not permitted_facilities.exists() and not permitted_areas.exists():
            raise Http404("No optimisation scope is available for this country.")

        run = OptimisationRun.objects.create(
            country=country, commodity=commodity, administrative_area_scope_id=area_id,
            requested_by=request.user, as_of=as_of,
            planning_horizon_days=data["planningHorizonDays"],
            assumptions={"planningHorizonDays": data["planningHorizonDays"],
                         "asOf": as_of.isoformat(), "approvalRequired": True, "automaticExecution": False},
        )
        task_id = str(uuid.uuid4())
        run.task_id = task_id
        run.save(update_fields=("task_id", "updated_at"))
        try:
            run_optimisation_task.apply_async(args=[str(run.pk)], task_id=task_id)
        except OperationalError:
            fail_optimisation_run(str(run.pk), error_code="QUEUE_UNAVAILABLE",
                                  message="Optimisation queue is temporarily unavailable.")
            return Response({"error": {"code": "dependency_unavailable",
                                        "message": "Optimisation queue is temporarily unavailable.",
                                        "details": None, "requestId": getattr(request, "request_id", None)}},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        run.refresh_from_db()
        run._scoped_recommendations = scoped_recommendations(request.user).filter(run=run).select_related(
            "source_facility", "destination_facility", "commodity", "batch", "route_estimate", "country")
        return Response(OptimisationRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class OptimisationRunDetailView(generics.RetrieveAPIView):
    serializer_class = OptimisationRunSerializer
    permission_classes = (OptimisationScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return OptimisationRun.objects.none()
        return scoped_runs(self.request.user).select_related("country", "commodity")

    def retrieve(self, request, *args, **kwargs):
        run = self.get_object()
        run._scoped_recommendations = scoped_recommendations(request.user).filter(run=run).select_related(
            "source_facility", "destination_facility", "commodity", "batch", "route_estimate", "country")
        return Response(self.get_serializer(run).data)


@extend_schema(parameters=[OpenApiParameter("countryCode", str), OpenApiParameter("commodityId", str),
                           OpenApiParameter("administrativeAreaId", str), OpenApiParameter("asOf", str),
                           OpenApiParameter("runId", str)])
class RecommendationListView(generics.ListAPIView):
    serializer_class = RecommendationSerializer
    permission_classes = (OptimisationScopePermission,)
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Recommendation.objects.none()
        return filtered_recommendations(self.request.user, self.request.query_params).order_by(
            "-expected_shortage_coverage", "travel_distance_km")


class RecommendationDetailView(generics.RetrieveAPIView):
    serializer_class = RecommendationSerializer
    permission_classes = (OptimisationScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Recommendation.objects.none()
        return scoped_recommendations(self.request.user).select_related(
            "run", "country", "source_facility", "destination_facility", "commodity", "batch", "route_estimate")


class RecommendationCompareView(APIView):
    permission_classes = (OptimisationScopePermission,)

    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        recommendation = get_object_or_404(scoped_recommendations(request.user), pk=pk)
        run = get_object_or_404(scoped_runs(request.user), pk=recommendation.run_id,
                                status=OptimisationRun.Status.COMPLETED)
        return Response(compare_run(run))
