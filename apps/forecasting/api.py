import uuid
from datetime import date

from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from kombu.exceptions import OperationalError
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import ApiPagination
from apps.facilities.models import Facility
from apps.identity.scopes import scope_sensitive_queryset
from apps.inventory.models import Commodity
from common.permissions import FORECAST_READ_ROLES, ForecastingScopePermission

from .models import ForecastPoint, ForecastRun
from .serializers import ForecastCreateSerializer, ForecastPointSerializer, ForecastRunSerializer
from .tasks import run_demand_forecast_task
from .services import fail_forecast_run


def scoped_runs(user, queryset=None):
    queryset = queryset if queryset is not None else ForecastRun.objects.all()
    return scope_sensitive_queryset(user, queryset, country_field="country_id",
                                    area_field="facility__administrative_area_id",
                                    allowed_roles=FORECAST_READ_ROLES)


class ForecastRunCreateView(APIView):
    permission_classes = (ForecastingScopePermission,)

    @extend_schema(request=ForecastCreateSerializer, responses={202: ForecastRunSerializer})
    def post(self, request):
        serializer = ForecastCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        country_code = data["countryCode"].upper()
        permitted_facilities = scope_sensitive_queryset(
            request.user, Facility.objects.select_related("country", "administrative_area"),
            country_field="country_id", area_field="administrative_area_id", allowed_roles=FORECAST_READ_ROLES,
        )
        facility = get_object_or_404(permitted_facilities, pk=data["facilityId"], country__code=country_code)
        commodity = get_object_or_404(Commodity, pk=data["commodityId"], is_active=True)
        run = ForecastRun.objects.create(
            country=facility.country, facility=facility, commodity=commodity,
            requested_by=request.user, horizon_days=data["horizonDays"], requested_method=data["method"],
        )
        task_id = str(uuid.uuid4())
        run.task_id = task_id
        run.save(update_fields=("task_id", "updated_at"))
        try:
            run_demand_forecast_task.apply_async(args=[str(run.pk)], task_id=task_id)
        except OperationalError:
            fail_forecast_run(str(run.pk), error_code="QUEUE_UNAVAILABLE",
                              message="Forecast queue is temporarily unavailable.")
            return Response({"error": {"code": "dependency_unavailable",
                                        "message": "Forecast queue is temporarily unavailable.",
                                        "details": None, "requestId": getattr(request, "request_id", None)}},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        run.refresh_from_db()
        return Response(ForecastRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class ForecastRunDetailView(generics.RetrieveAPIView):
    serializer_class = ForecastRunSerializer
    permission_classes = (ForecastingScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ForecastRun.objects.none()
        return scoped_runs(self.request.user).select_related("country", "facility", "commodity").prefetch_related("points")


@extend_schema(parameters=[
    OpenApiParameter("countryCode", str), OpenApiParameter("facilityId", str),
    OpenApiParameter("commodityId", str), OpenApiParameter("runId", str),
    OpenApiParameter("targetFrom", str, description="Inclusive target date YYYY-MM-DD."),
    OpenApiParameter("targetTo", str, description="Inclusive target date YYYY-MM-DD."),
])
class DemandForecastListView(generics.ListAPIView):
    serializer_class = ForecastPointSerializer
    permission_classes = (ForecastingScopePermission,)
    pagination_class = ApiPagination
    ordering_fields = ("target_date", "run__generated_at")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ForecastPoint.objects.none()
        runs = scoped_runs(self.request.user).filter(status=ForecastRun.Status.COMPLETED)
        params = self.request.query_params
        country_code = params.get("countryCode")
        if country_code:
            runs = runs.filter(country__code=country_code.upper())
        for key, field in (("facilityId", "facility_id"), ("commodityId", "commodity_id"), ("runId", "id")):
            value = params.get(key)
            if value:
                try:
                    parsed = uuid.UUID(value)
                except (ValueError, TypeError, AttributeError):
                    from common.exceptions import StockInputError
                    raise StockInputError(f"{key} must be a UUID.")
                runs = runs.filter(**{field: parsed})
        queryset = ForecastPoint.objects.filter(run__in=runs).select_related("run")
        target_from = params.get("targetFrom")
        target_to = params.get("targetTo")
        if target_from:
            try:
                target_from = date.fromisoformat(target_from)
            except ValueError as exc:
                from common.exceptions import StockInputError
                raise StockInputError("targetFrom must use YYYY-MM-DD format.") from exc
            queryset = queryset.filter(target_date__gte=target_from)
        if target_to:
            try:
                target_to = date.fromisoformat(target_to)
            except ValueError as exc:
                from common.exceptions import StockInputError
                raise StockInputError("targetTo must use YYYY-MM-DD format.") from exc
            queryset = queryset.filter(target_date__lte=target_to)
        if target_from and target_to and target_from > target_to:
            from common.exceptions import StockInputError
            raise StockInputError("targetFrom must be on or before targetTo.")
        return queryset.order_by("target_date", "run__created_at")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data["asOf"] = timezone.now()
        return response
