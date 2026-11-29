from datetime import date
import uuid

from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.api.pagination import ApiPagination
from apps.identity.scopes import scope_sensitive_queryset
from apps.geography.models import AdministrativeArea
from common.exceptions import StockInputError
from common.permissions import SurveillanceScopePermission

from .models import Disease, DiseaseSignal
from .serializers import (DiseaseSerializer, DiseaseSignalSerializer, DiseaseTrendResponseSerializer,
                          PaginatedGeographicSummarySerializer, ReportingCoverageResponseSerializer,
                          VerificationSummaryResponseSerializer)
from .services import disease_trends, geographic_disease_summary, reporting_coverage, verification_summary


def _uuid(value, key):
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise StockInputError(f"{key} must be a UUID.") from exc


def _date(value, key):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise StockInputError(f"{key} must use YYYY-MM-DD format.") from exc


def filtered_signals(params, user):
    queryset = DiseaseSignal.objects.select_related(
        "disease", "country", "administrative_area", "reporting_period", "source", "provenance"
    )
    queryset = scope_sensitive_queryset(user, queryset)
    country = params.get("countryCode")
    disease_id = _uuid(params.get("diseaseId"), "diseaseId")
    period_id = _uuid(params.get("reportingPeriodId"), "reportingPeriodId")
    area_id = _uuid(params.get("adminAreaId"), "adminAreaId")
    if country:
        queryset = queryset.filter(country__code=country.upper())
    if disease_id:
        queryset = queryset.filter(disease_id=disease_id)
    if period_id:
        queryset = queryset.filter(reporting_period_id=period_id)
    if area_id:
        try:
            area = AdministrativeArea.objects.get(pk=area_id)
        except (AdministrativeArea.DoesNotExist, ValueError) as exc:
            raise StockInputError("adminAreaId must identify an existing administrative area.") from exc
        ids = [area.pk]
        frontier = [area.pk]
        while frontier:
            children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids.extend(children)
            frontier = children
        queryset = queryset.filter(administrative_area_id__in=ids)
    classification = params.get("classification")
    if classification:
        if classification.upper() not in DiseaseSignal.Classification.values:
            raise StockInputError("classification is not supported.")
        queryset = queryset.filter(classification=classification.upper())
    verification = params.get("verificationStatus")
    if verification:
        if verification.upper() not in DiseaseSignal.VerificationStatus.values:
            raise StockInputError("verificationStatus is not supported.")
        queryset = queryset.filter(verification_status=verification.upper())
    status = params.get("reportingStatus")
    if status:
        if status.upper() not in DiseaseSignal.ReportingStatus.values:
            raise StockInputError("reportingStatus is not supported.")
        queryset = queryset.filter(reporting_status=status.upper())
    start = _date(params.get("startDate"), "startDate")
    end = _date(params.get("endDate"), "endDate")
    if start and end and start > end:
        raise StockInputError("startDate must be on or before endDate.")
    if start:
        queryset = queryset.filter(reporting_period__end_date__gte=start)
    if end:
        queryset = queryset.filter(reporting_period__start_date__lte=end)
    return queryset.order_by("-reporting_period__start_date", "disease__name")


SIGNAL_PARAMETERS = [
    OpenApiParameter("countryCode", str), OpenApiParameter("diseaseId", str),
    OpenApiParameter("reportingPeriodId", str), OpenApiParameter("adminAreaId", str),
    OpenApiParameter("classification", str, enum=DiseaseSignal.Classification.values),
    OpenApiParameter("verificationStatus", str, enum=DiseaseSignal.VerificationStatus.values),
    OpenApiParameter("reportingStatus", str, enum=DiseaseSignal.ReportingStatus.values),
    OpenApiParameter("startDate", str, description="Inclusive YYYY-MM-DD period overlap."),
    OpenApiParameter("endDate", str, description="Inclusive YYYY-MM-DD period overlap."),
]


class DiseaseListView(generics.ListAPIView):
    serializer_class = DiseaseSerializer
    permission_classes = (SurveillanceScopePermission,)
    queryset = Disease.objects.filter(is_active=True)
    search_fields = ("name", "code")
    ordering_fields = ("name", "code")


@extend_schema(parameters=SIGNAL_PARAMETERS)
class DiseaseSignalListView(generics.ListAPIView):
    serializer_class = DiseaseSignalSerializer
    permission_classes = (SurveillanceScopePermission,)
    search_fields = ("disease__name", "disease__code", "administrative_area__name", "source__name")
    ordering_fields = ("reporting_period__start_date", "last_updated_at", "confidence")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DiseaseSignal.objects.none()
        return filtered_signals(self.request.query_params, self.request.user)


class DiseaseTrendView(APIView):
    permission_classes = (SurveillanceScopePermission,)

    @extend_schema(parameters=SIGNAL_PARAMETERS, responses=DiseaseTrendResponseSerializer)
    def get(self, request, disease_id):
        queryset = filtered_signals(request.query_params, request.user).filter(disease_id=disease_id)
        if not Disease.objects.filter(pk=disease_id).exists():
            get_object_or_404(Disease, pk=disease_id)
        return Response({"diseaseId": str(disease_id), "results": disease_trends(queryset), "asOf": timezone.now()})


class GeographicDiseaseSummaryView(APIView):
    permission_classes = (SurveillanceScopePermission,)

    @extend_schema(parameters=SIGNAL_PARAMETERS, responses=PaginatedGeographicSummarySerializer)
    def get(self, request):
        results = geographic_disease_summary(filtered_signals(request.query_params, request.user))
        paginator = ApiPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        payload = paginator.get_paginated_response(page).data
        payload["asOf"] = timezone.now()
        return Response(payload)


class ReportingCoverageView(APIView):
    permission_classes = (SurveillanceScopePermission,)

    @extend_schema(parameters=SIGNAL_PARAMETERS, responses=ReportingCoverageResponseSerializer)
    def get(self, request):
        return Response({"results": reporting_coverage(filtered_signals(request.query_params, request.user)),
                         "asOf": timezone.now()})


class VerificationStatusView(APIView):
    permission_classes = (SurveillanceScopePermission,)

    @extend_schema(parameters=SIGNAL_PARAMETERS, responses=VerificationSummaryResponseSerializer)
    def get(self, request):
        queryset = filtered_signals(request.query_params, request.user)
        return Response({"results": verification_summary(queryset), "asOf": timezone.now()})
