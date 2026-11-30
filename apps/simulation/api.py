from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from kombu.exceptions import OperationalError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.identity.scopes import scope_sensitive_queryset
from common.exceptions import StockInputError
from common.permissions import OptimisationScopePermission, OPTIMISATION_READ_ROLES

from .models import SimulationRun
from .serializers import SimulationCreateSerializer, SimulationRunSerializer
from .services import descendant_area_ids
from .tasks import run_simulation_task


def scoped_simulations(user):
    queryset = SimulationRun.objects.select_related("country", "administrative_area_scope")
    visible = scope_sensitive_queryset(user, queryset, country_field="country_id",
        area_field="administrative_area_scope_id", allowed_roles=OPTIMISATION_READ_ROLES)
    if user.is_superuser:
        return visible
    # An area-scoped run is readable when any facility in its scope is visible to the caller.
    return queryset.filter(Q(pk__in=visible.values("pk")) | Q(
        administrative_area_scope__isnull=True, pk__in=scope_sensitive_queryset(
            user, queryset.filter(administrative_area_scope__isnull=True), country_field="country_id",
            area_field="administrative_area_scope_id", allowed_roles=OPTIMISATION_READ_ROLES).values("pk"))).distinct()


class SimulationCreateView(APIView):
    permission_classes = (OptimisationScopePermission,)

    @extend_schema(request=SimulationCreateSerializer, responses={202: SimulationRunSerializer})
    def post(self, request):
        serializer = SimulationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        country = get_object_or_404(Country, code=data["countryCode"].upper(), is_active=True)
        areas = scope_sensitive_queryset(request.user, AdministrativeArea.objects.filter(country=country),
            country_field="country_id", area_field="id", allowed_roles=OPTIMISATION_READ_ROLES)
        facilities = scope_sensitive_queryset(request.user, Facility.objects.filter(country=country, is_active=True),
            country_field="country_id", area_field="administrative_area_id", allowed_roles=OPTIMISATION_READ_ROLES)
        area_id = data.get("administrativeAreaId")
        if area_id:
            area = get_object_or_404(areas, pk=area_id)
            facilities = facilities.filter(administrative_area_id__in=descendant_area_ids(area))
        if not facilities.exists():
            raise Http404("No facility scope is available for this country and area.")
        run = SimulationRun.objects.create(country=country, administrative_area_scope_id=area_id,
            baseline_start=data["baselineStart"], baseline_end=data["baselineEnd"],
            scenario_type=data["scenarioType"], scenario_parameters=data["scenarioParameters"],
            assumptions=data["assumptions"], requested_by=request.user)
        # Preserve the requester's authorized facility scope; the worker freezes all detailed inputs.
        permitted_ids = {str(f.pk) for f in facilities}
        run.input_snapshot = {"permitted_facility_ids": sorted(permitted_ids)}
        run.save(update_fields=("input_snapshot", "updated_at"))
        try:
            task = run_simulation_task.delay(str(run.pk))
        except OperationalError as exc:
            run.delete()
            raise StockInputError("Simulation queue is unavailable; retry the request.") from exc
        run.task_id = task.id or ""
        run.save(update_fields=("task_id", "updated_at"))
        return Response(SimulationRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class _SimulationDetailBase(APIView):
    permission_classes = (OptimisationScopePermission,)

    def get_run(self, request, pk):
        return get_object_or_404(scoped_simulations(request.user), pk=pk)


class SimulationDetailView(_SimulationDetailBase):
    @extend_schema(responses=SimulationRunSerializer)
    def get(self, request, pk):
        return Response(SimulationRunSerializer(self.get_run(request, pk)).data)


class SimulationResultsView(_SimulationDetailBase):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        run = self.get_run(request, pk)
        return Response({"simulationId": str(run.pk), "status": run.status,
                         "results": run.results if run.status == SimulationRun.Status.COMPLETED else None})
