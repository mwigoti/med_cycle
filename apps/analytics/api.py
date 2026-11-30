from datetime import date
from uuid import UUID

from django.db.models import Q
from django.utils import timezone
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.geography.models import AdministrativeArea, Country
from apps.identity.models import RoleGrant
from apps.identity.scopes import scope_sensitive_queryset
from common.permissions import CAPACITY_READ_ROLES
from .services import dashboard_summary, geographic_features, public_facility_features, visible_country


class AnalyticsPermission(BasePermission):
    message = "An active analytical or operational read grant is required."

    def has_permission(self, request, view):
        # Public facility locations are intended for the map. Operational layers
        # (stock, shortages, routes, surveillance) continue to require a grant.
        if request.method == "GET" and getattr(view, "kwargs", {}).get("layer") == "facilities":
            return True
        if not request.user or not request.user.is_authenticated or not request.user.is_active:
            return False
        if request.user.is_superuser:
            return True
        now = timezone.now()
        return RoleGrant.objects.filter(membership__user=request.user, membership__is_active=True,
            membership__organization__is_active=True, membership__starts_at__lte=now,
            starts_at__lte=now, role__in=CAPACITY_READ_ROLES).filter(
                Q(membership__ends_at__isnull=True) | Q(membership__ends_at__gte=now),
                Q(ends_at__isnull=True) | Q(ends_at__gte=now)).exists()


class AnalyticsEnvelopeSerializer(serializers.Serializer):
    data = serializers.JSONField(required=False)
    type = serializers.CharField(required=False)
    features = serializers.ListField(child=serializers.JSONField(), required=False)
    pagination = serializers.JSONField(required=False)
    metadata = serializers.JSONField()


def _date_param(params, name):
    value = params.get(name)
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({name: "Use YYYY-MM-DD."}) from exc


def _country_and_area(request):
    code = request.query_params.get("countryCode")
    if not code:
        raise ValidationError({"countryCode": "This query parameter is required."})
    country = visible_country(request.user, code)
    if country is None:
        raise Http404("Country is outside your permitted scope.")
    area = None
    area_id = request.query_params.get("administrativeAreaId") or request.query_params.get("adminAreaId")
    if area_id:
        try:
            UUID(area_id)
        except ValueError as exc:
            raise ValidationError({"administrativeAreaId": "Must be a UUID."}) from exc
        areas = scope_sensitive_queryset(request.user, AdministrativeArea.objects.filter(country=country),
            country_field="country_id", area_field="id", allowed_roles=CAPACITY_READ_ROLES)
        area = areas.filter(pk=area_id).first()
        if area is None:
            raise Http404("Administrative area is outside your permitted scope.")
    return country, area


class DashboardSummaryView(APIView):
    permission_classes = (AnalyticsPermission,)

    @extend_schema(responses=AnalyticsEnvelopeSerializer)
    def get(self, request):
        country, area = _country_and_area(request)
        start = _date_param(request.query_params, "startDate")
        end = _date_param(request.query_params, "endDate")
        if start and end and end < start:
            raise ValidationError({"endDate": "Must be on or after startDate."})
        commodity = request.query_params.get("commodityId") or None
        if commodity:
            try:
                UUID(commodity)
            except ValueError as exc:
                raise ValidationError({"commodityId": "Must be a UUID."}) from exc
        return Response(dashboard_summary(request.user, country=country, area=area, start_date=start,
                                           end_date=end, commodity=commodity))


class GeographicLayerView(APIView):
    permission_classes = (AnalyticsPermission,)
    layers = {"facilities", "facility-stock", "shortage-clusters", "surplus", "expiry-risk", "priority",
              "disease-signals", "flood-exposure", "route-assessments"}

    @extend_schema(responses=AnalyticsEnvelopeSerializer)
    def get(self, request, layer):
        if layer not in self.layers:
            raise Http404("Geographic layer was not found.")
        is_public_facilities = layer == "facilities" and not request.user.is_authenticated
        if is_public_facilities:
            code = request.query_params.get("countryCode")
            if not code:
                raise ValidationError({"countryCode": "This query parameter is required."})
            country = Country.objects.filter(code=code.upper(), is_active=True).first()
            if country is None:
                raise Http404("Country was not found.")
            area = None
            area_id = request.query_params.get("administrativeAreaId") or request.query_params.get("adminAreaId")
            if area_id:
                area = get_object_or_404(AdministrativeArea, pk=area_id, country=country)
        else:
            country, area = _country_and_area(request)
        start = _date_param(request.query_params, "startDate")
        end = _date_param(request.query_params, "endDate")
        if start and end and end < start:
            raise ValidationError({"endDate": "Must be on or after startDate."})
        commodity = request.query_params.get("commodityId") or None
        if commodity:
            try:
                UUID(commodity)
            except ValueError as exc:
                raise ValidationError({"commodityId": "Must be a UUID."}) from exc
        bbox = request.query_params.get("bbox")
        if bbox:
            try:
                values = [float(value) for value in bbox.split(",")]
            except ValueError as exc:
                raise ValidationError({"bbox": "Use west,south,east,north coordinates."}) from exc
            if len(values) != 4 or not (-180 <= values[0] < values[2] <= 180 and -90 <= values[1] < values[3] <= 90):
                raise ValidationError({"bbox": "Bounding box must be valid WGS84 west,south,east,north coordinates."})
        page = request.query_params.get("page", 1)
        limit = request.query_params.get("limit", 500)
        if is_public_facilities:
            result = public_facility_features(country=country, area=area, bbox=bbox, page=page, limit=limit)
        else:
            result = geographic_features(request.user, layer=layer, country=country, area=area, bbox=bbox,
                start_date=start, end_date=end, commodity=commodity, status_filter=request.query_params.get("status"),
                page=page, limit=limit)
        result["metadata"]["administrativeAreaId"] = str(area.pk) if area else None
        return Response(result)
