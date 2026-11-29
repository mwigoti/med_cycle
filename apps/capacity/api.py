import uuid

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import ApiPagination
from apps.facilities.models import Facility
from apps.identity.scopes import CAPACITY_READ_ROLES, scope_sensitive_queryset
from common.exceptions import StockInputError
from common.permissions import CapacityScopePermission

from .models import FacilityCapacity, FacilityServiceCapability, StorageCapacity
from .serializers import (FacilityCapacitySerializer, FacilityServiceCapabilitySerializer,
                          FacilityReadinessResponseSerializer, PaginatedFacilityReadinessSerializer,
                          StorageCapacitySerializer)
from .services import facility_readiness


CAPACITY_PARAMETERS = [
    OpenApiParameter("countryCode", str), OpenApiParameter("facilityId", str),
    OpenApiParameter("adminAreaId", str), OpenApiParameter("reportingPeriodId", str),
]


def _id(value, name):
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise StockInputError(f"{name} must be a UUID.") from exc


def _filters(request, queryset, *, facility_field="facility"):
    country = request.query_params.get("countryCode")
    facility_id = _id(request.query_params.get("facilityId"), "facilityId")
    area_id = _id(request.query_params.get("adminAreaId"), "adminAreaId")
    period_id = _id(request.query_params.get("reportingPeriodId"), "reportingPeriodId")
    if country:
        queryset = queryset.filter(**{f"{facility_field}__country__code": country.upper()})
    if facility_id:
        queryset = queryset.filter(**{f"{facility_field}_id": facility_id})
    if area_id:
        queryset = queryset.filter(**{f"{facility_field}__administrative_area_id": area_id})
    if period_id:
        queryset = queryset.filter(reporting_period_id=period_id)
    return queryset


def _scoped(request, queryset):
    return scope_sensitive_queryset(request.user, queryset, country_field="country_id",
                                    area_field="administrative_area_id", facility_prefix="facility",
                                    allowed_roles=CAPACITY_READ_ROLES)


class FacilityCapacityListView(generics.ListAPIView):
    serializer_class = FacilityCapacitySerializer
    permission_classes = (CapacityScopePermission,)
    search_fields = ("facility__name", "facility__external_id")
    ordering_fields = ("last_updated_at", "facility__name", "reporting_period__start_date")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FacilityCapacity.objects.none()
        queryset = FacilityCapacity.objects.select_related("facility", "facility__country", "facility__administrative_area",
                                                          "reporting_period", "provenance")
        return _filters(self.request, _scoped(self.request, queryset))


class FacilityCapacitySummaryView(APIView):
    permission_classes = (CapacityScopePermission,)

    @extend_schema(parameters=CAPACITY_PARAMETERS, responses=PaginatedFacilityReadinessSerializer)
    def get(self, request):
        capacities = list(_filters(request, _scoped(request, FacilityCapacity.objects.select_related(
            "facility", "facility__country", "facility__administrative_area", "reporting_period", "provenance"))))
        facility_ids = [row.facility_id for row in capacities]
        storage = _filters(request, _scoped(request, StorageCapacity.objects.select_related("facility", "reporting_period")))
        services = _filters(request, _scoped(request, FacilityServiceCapability.objects.select_related(
            "facility", "reporting_period")))
        storage_map, service_map = {}, {}
        for row in storage.filter(facility_id__in=facility_ids):
            storage_map.setdefault((row.facility_id, row.reporting_period_id), []).append(StorageCapacitySerializer(row).data)
        for row in services.filter(facility_id__in=facility_ids):
            service_map.setdefault((row.facility_id, row.reporting_period_id), []).append(FacilityServiceCapabilitySerializer(row).data)
        results = facility_readiness(capacities, storage_map, service_map)
        paginator = ApiPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        payload = paginator.get_paginated_response(page).data
        payload["asOf"] = timezone.now()
        return Response(payload)


class FacilityReadinessView(APIView):
    permission_classes = (CapacityScopePermission,)

    @extend_schema(parameters=CAPACITY_PARAMETERS, responses=FacilityReadinessResponseSerializer)
    def get(self, request):
        facility_id = _id(request.query_params.get("facilityId"), "facilityId")
        if not facility_id:
            raise StockInputError("facilityId is required for facility readiness.")
        scoped_facilities = scope_sensitive_queryset(request.user, Facility.objects.all(),
            country_field="country_id", area_field="administrative_area_id", allowed_roles=CAPACITY_READ_ROLES)
        get_object_or_404(scoped_facilities, pk=facility_id)
        capacities = _filters(request, _scoped(request, FacilityCapacity.objects.select_related(
            "facility", "facility__country", "facility__administrative_area", "reporting_period"))).filter(
                facility_id=facility_id)
        if not capacities.exists():
            get_object_or_404(Facility, pk=facility_id)
            return Response({"facilityId": str(facility_id), "readinessStatus": "NOT_REPORTED", "results": [],
                             "asOf": timezone.now()})
        storage = _filters(request, _scoped(request, StorageCapacity.objects.select_related(
            "facility", "reporting_period"))).filter(facility_id=facility_id)
        services = _filters(request, _scoped(request, FacilityServiceCapability.objects.select_related(
            "facility", "reporting_period"))).filter(facility_id=facility_id)
        storage_map, service_map = {}, {}
        for row in storage:
            storage_map.setdefault((row.facility_id, row.reporting_period_id), []).append(StorageCapacitySerializer(row).data)
        for row in services:
            service_map.setdefault((row.facility_id, row.reporting_period_id), []).append(FacilityServiceCapabilitySerializer(row).data)
        results = facility_readiness(list(capacities), storage_map, service_map)
        return Response({"facilityId": str(facility_id), "readinessStatus": results[0]["readinessStatus"],
                         "results": results, "asOf": timezone.now()})


class StorageCapacityListView(generics.ListAPIView):
    serializer_class = StorageCapacitySerializer
    permission_classes = (CapacityScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StorageCapacity.objects.none()
        return _filters(self.request, _scoped(self.request, StorageCapacity.objects.select_related(
            "facility", "reporting_period", "provenance")))


class FacilityServiceCapabilityListView(generics.ListAPIView):
    serializer_class = FacilityServiceCapabilitySerializer
    permission_classes = (CapacityScopePermission,)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return FacilityServiceCapability.objects.none()
        return _filters(self.request, _scoped(self.request, FacilityServiceCapability.objects.select_related(
            "facility", "reporting_period", "provenance")))
