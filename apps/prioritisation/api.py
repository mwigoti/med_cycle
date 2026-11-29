import json
import uuid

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
from apps.geography.models import AdministrativeArea, Country
from apps.identity.scopes import scope_sensitive_queryset
from apps.inventory.models import Commodity
from apps.surveillance.models import ReportingPeriod
from common.exceptions import StockInputError
from common.permissions import PRIORITISATION_READ_ROLES, PrioritisationScopePermission
from engines.prioritisation import DEFAULT_WEIGHTS
from engines.prioritisation.scoring import validate_thresholds, validate_weights

from .models import PriorityRun, PriorityScore
from .serializers import PriorityRunCreateSerializer, PriorityRunSerializer, PriorityScoreSerializer
from .services import area_descendant_ids, fail_priority_run
from .tasks import run_priority_scoring_task


def scoped_runs(user, queryset=None):
    queryset = queryset if queryset is not None else PriorityRun.objects.all()
    area_scoped = scope_sensitive_queryset(user, queryset, country_field="country_id",
                                           area_field="administrative_area_scope_id",
                                           allowed_roles=PRIORITISATION_READ_ROLES)
    if user.is_superuser:
        return area_scoped
    visible_score_run_ids = scoped_scores(user).values("run_id")
    return queryset.filter(Q(pk__in=area_scoped.values("pk")) | Q(pk__in=visible_score_run_ids)).distinct()


def scoped_scores(user):
    base = PriorityScore.objects.select_related("run__country", "run__commodity", "run__reporting_period",
                                                "facility", "facility__administrative_area", "administrative_area")
    facility_rows = scope_sensitive_queryset(
        user, base.filter(target_type=PriorityScore.TargetType.FACILITY), country_field="run__country_id",
        area_field="facility__administrative_area_id", allowed_roles=PRIORITISATION_READ_ROLES,
    )
    area_rows = scope_sensitive_queryset(
        user, base.filter(target_type=PriorityScore.TargetType.ADMIN_AREA), country_field="run__country_id",
        area_field="administrative_area_id", allowed_roles=PRIORITISATION_READ_ROLES,
    )
    return base.filter(pk__in=facility_rows.values("pk").union(area_rows.values("pk")))


def _uuid_filter(queryset, params, public_name, field_name):
    value = params.get(public_name)
    if not value:
        return queryset
    try:
        parsed = uuid.UUID(value)
    except (ValueError, TypeError, AttributeError) as exc:
        raise StockInputError(f"{public_name} must be a UUID.") from exc
    return queryset.filter(**{field_name: parsed})


def filtered_scores(user, params):
    scores = scoped_scores(user).filter(run__status=PriorityRun.Status.COMPLETED)
    if params.get("countryCode"):
        scores = scores.filter(run__country__code=params["countryCode"].upper())
    scores = _uuid_filter(scores, params, "commodityId", "run__commodity_id")
    scores = _uuid_filter(scores, params, "periodId", "run__reporting_period_id")
    scores = _uuid_filter(scores, params, "runId", "run_id")
    area_id = params.get("administrativeAreaId")
    if area_id:
        try:
            area_id = uuid.UUID(area_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise StockInputError("administrativeAreaId must be a UUID.") from exc
        descendants = area_descendant_ids(area_id)
        scores = scores.filter(Q(administrative_area_id__in=descendants) |
                               Q(facility__administrative_area_id__in=descendants))
    return scores


class PriorityRunCreateView(APIView):
    permission_classes = (PrioritisationScopePermission,)

    @extend_schema(request=PriorityRunCreateSerializer, responses={202: PriorityRunSerializer})
    def post(self, request):
        serializer = PriorityRunCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        country = get_object_or_404(Country, code=data["countryCode"].upper(), is_active=True)
        period = get_object_or_404(ReportingPeriod, pk=data["periodId"], country=country)
        commodity = get_object_or_404(Commodity, pk=data["commodityId"], is_active=True)

        permitted_facilities = scope_sensitive_queryset(
            request.user, Facility.objects.filter(country=country, is_active=True), country_field="country_id",
            area_field="administrative_area_id", allowed_roles=PRIORITISATION_READ_ROLES,
        )
        permitted_areas = scope_sensitive_queryset(
            request.user, AdministrativeArea.objects.filter(country=country), country_field="country_id",
            area_field="id", allowed_roles=PRIORITISATION_READ_ROLES,
        )
        area_id = data.get("administrativeAreaId")
        if area_id:
            get_object_or_404(permitted_areas, pk=area_id)
        if not request.user.is_superuser and not permitted_facilities.exists() and not permitted_areas.exists():
            from django.http import Http404
            raise Http404("No prioritisation scope is available for this country.")
        try:
            weights = validate_weights(data.get("weights") or DEFAULT_WEIGHTS)
            thresholds = validate_thresholds(data.get("thresholds"))
        except (TypeError, ValueError) as exc:
            raise StockInputError(str(exc)) from exc

        run = PriorityRun.objects.create(
            country=country, commodity=commodity, reporting_period=period,
            scope_type=data["scopeType"], administrative_area_scope_id=area_id,
            requested_by=request.user, weight_configuration=weights,
            classification_thresholds=thresholds,
        )
        task_id = str(uuid.uuid4())
        run.task_id = task_id
        run.save(update_fields=("task_id", "updated_at"))
        try:
            run_priority_scoring_task.apply_async(args=[str(run.pk)], task_id=task_id)
        except OperationalError:
            fail_priority_run(str(run.pk), error_code="QUEUE_UNAVAILABLE",
                              message="Prioritisation queue is temporarily unavailable.")
            return Response({"error": {"code": "dependency_unavailable",
                                        "message": "Prioritisation queue is temporarily unavailable.",
                                        "details": None, "requestId": getattr(request, "request_id", None)}},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        run.refresh_from_db()
        return Response(PriorityRunSerializer(run).data, status=status.HTTP_202_ACCEPTED)


class PriorityRunDetailView(generics.RetrieveAPIView):
    serializer_class = PriorityRunSerializer
    permission_classes = (PrioritisationScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PriorityRun.objects.none()
        return scoped_runs(self.request.user).select_related("country", "commodity", "reporting_period").prefetch_related("scores")

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        visible_ids = scoped_scores(request.user).filter(run=instance).values("pk")
        instance._visible_priority_scores = instance.scores.filter(pk__in=visible_ids).select_related(
            "facility", "administrative_area")
        return Response(self.get_serializer(instance).data)


@extend_schema(parameters=[OpenApiParameter("countryCode", str), OpenApiParameter("commodityId", str),
                           OpenApiParameter("administrativeAreaId", str), OpenApiParameter("periodId", str),
                           OpenApiParameter("runId", str)])
class PriorityScoresView(generics.ListAPIView):
    serializer_class = PriorityScoreSerializer
    permission_classes = (PrioritisationScopePermission,)
    pagination_class = ApiPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return PriorityScore.objects.none()
        return filtered_scores(self.request.user, self.request.query_params).order_by("-priority_score", "id")


class PriorityRankingsView(PriorityScoresView):
    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        rows = list(page if page is not None else queryset)
        compare_id = request.query_params.get("compareToRunId")
        previous = {}
        if compare_id:
            if not request.query_params.get("runId"):
                raise StockInputError("runId is required when compareToRunId is provided.")
            try:
                parsed_id = uuid.UUID(compare_id)
            except (ValueError, TypeError, AttributeError) as exc:
                raise StockInputError("compareToRunId must be a UUID.") from exc
            current_run = rows[0].run if rows else None
            prior_run = get_object_or_404(scoped_runs(request.user), pk=parsed_id,
                                           status=PriorityRun.Status.COMPLETED)
            if current_run and (prior_run.commodity_id != current_run.commodity_id or
                                prior_run.scope_type != current_run.scope_type or
                                prior_run.country_id != current_run.country_id):
                raise StockInputError("Comparison run must use the same commodity and target scope.")
            previous = {str(score.facility_id or score.administrative_area_id): score.priority_score
                        for score in scoped_scores(request.user).filter(run=prior_run)}
        data = []
        for row in rows:
            item = PriorityScoreSerializer(row).data
            earlier = previous.get(str(row.facility_id or row.administrative_area_id))
            item["previousPriorityScore"] = earlier
            item["scoreDelta"] = (float(row.priority_score - earlier)
                                  if row.priority_score is not None and earlier is not None else None)
            data.append(item)
        if page is not None:
            response = self.get_paginated_response(data)
            response.data["asOf"] = timezone.now()
            return response
        return Response({"results": data, "asOf": timezone.now()})


class PriorityMapView(PriorityScoresView):
    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        features = []
        for row in rows:
            geometry = json.loads(row.facility.location.geojson) if row.facility_id and row.facility.location else None
            properties = PriorityScoreSerializer(row).data
            properties["geometryAvailability"] = "AVAILABLE" if geometry else "NOT_LOADED"
            features.append({"type": "Feature", "id": str(row.pk), "geometry": geometry, "properties": properties})
        return Response({"type": "FeatureCollection", "features": features, "asOf": timezone.now()})
