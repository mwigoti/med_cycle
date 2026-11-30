from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.geography.models import AdministrativeArea, Country
from apps.facilities.models import Facility
from apps.identity.scopes import scope_sensitive_queryset
from common.permissions import OptimisationScopePermission
from common.permissions import OPTIMISATION_READ_ROLES

from .services import calculate_sustainability, sustainability_trends


class SustainabilityBaseView(APIView):
    permission_classes = (OptimisationScopePermission,)

    def filters(self, request):
        country = None
        area = None
        country_code = request.query_params.get("countryCode")
        if country_code:
            country = get_object_or_404(Country, code=country_code.upper(), is_active=True)
            permitted_facilities = scope_sensitive_queryset(request.user,
                Facility.objects.filter(country=country), country_field="country_id", area_field="administrative_area_id",
                allowed_roles=OPTIMISATION_READ_ROLES)
            if not permitted_facilities.exists():
                from django.http import Http404
                raise Http404
        area_id = request.query_params.get("administrativeAreaId")
        if area_id:
            areas = scope_sensitive_queryset(request.user, AdministrativeArea.objects.all(),
                country_field="country_id", area_field="id", allowed_roles=OPTIMISATION_READ_ROLES)
            area = get_object_or_404(areas, pk=area_id)
            if country and area.country_id != country.pk:
                get_object_or_404(AdministrativeArea.objects.none(), pk=area_id)
            country = country or area.country
        return country, area


class SustainabilitySummaryView(SustainabilityBaseView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        country, area = self.filters(request)
        result = calculate_sustainability(request.user, country, area)
        return Response({"summary": result, "labels": {
            "identified_opportunity": "Potential opportunity only",
            "modelled_estimate": "Illustrative modelled estimate",
            "approved_transfer": "Approved, not necessarily dispatched",
            "completed_transfer": "Received transfer quantity",
            "verified_waste_prevented": "Evidence-backed verification only",
        }})


class SustainabilityMetricsView(SustainabilityBaseView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        country, area = self.filters(request)
        return Response(calculate_sustainability(request.user, country, area))


class SustainabilityTrendsView(SustainabilityBaseView):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        country, area = self.filters(request)
        return Response({"trends": sustainability_trends(request.user, country, area),
                         "illustrative_estimates": True})
