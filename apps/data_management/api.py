from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from kombu.exceptions import OperationalError
from rest_framework import generics, status
from rest_framework.parsers import JSONParser, MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.geography.models import AdministrativeArea, Country
from apps.identity.models import RoleGrant
from apps.identity.scopes import active_inventory_grants, scope_sensitive_queryset
from apps.provenance.models import DataSource
from common.permissions import DataManagementPermission, DATA_MANAGEMENT_READ_ROLES
from common.throttles import SensitiveRateThrottle
from apps.api.pagination import ApiPagination
from engines.ingestion.adapters import source_catalog

from .models import DataImport, DataImportRecord, DataLineage, DataQualityIssue
from .serializers import (DataImportCreateSerializer, DataImportRecordSerializer, DataImportSerializer,
                          DataLineageSerializer, DataQualityIssueSerializer, DataSourceSerializer)
from .tasks import process_data_import_task


def _country_ids_for_user(user):
    if user.is_superuser:
        countries = set(Country.objects.values_list("id", flat=True))
        return countries, countries
    grants = active_inventory_grants(user).filter(role__in=DATA_MANAGEMENT_READ_ROLES)
    if grants.filter(role=RoleGrant.Role.PLATFORM_ADMIN).exists():
        countries = set(Country.objects.values_list("id", flat=True))
        return countries, countries
    rows = list(grants.values_list("country_id", "administrative_area_id"))
    return ({country_id for country_id, _ in rows if country_id},
            {country_id for country_id, area_id in rows if country_id and area_id is None})


def _scoped_imports(user, queryset=None):
    queryset = (DataImport.objects.all() if queryset is None else queryset).select_related(
        "source", "country", "administrative_area_scope", "provenance")
    return scope_sensitive_queryset(user, queryset, country_field="country_id",
        area_field="administrative_area_scope_id", allowed_roles=DATA_MANAGEMENT_READ_ROLES)


def _scoped_issues(user, queryset=None):
    queryset = DataQualityIssue.objects.all() if queryset is None else queryset
    return scope_sensitive_queryset(user, queryset, country_field="country_id", area_field="administrative_area_scope_id",
        facility_prefix="data_import", allowed_roles=DATA_MANAGEMENT_READ_ROLES)


class DataSourceListView(APIView):
    permission_classes = (DataManagementPermission,)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        country_ids, _ = _country_ids_for_user(request.user)
        sources = DataSource.objects.filter(is_active=True, country_id__in=country_ids).select_related("country")
        country_code = request.query_params.get("countryCode")
        if country_code:
            country = get_object_or_404(Country, code=country_code.upper(), pk__in=country_ids)
            sources = sources.filter(country__code=country_code.upper())
            catalog = source_catalog(country_code)
        else:
            catalog = [item for country_id in country_ids for country in Country.objects.filter(pk=country_id)
                       for item in source_catalog(country.code)]
        return Response({"configuredSources": DataSourceSerializer(sources, many=True).data,
                         "adapterCatalog": catalog})


class DataImportCreateView(APIView):
    permission_classes = (DataManagementPermission,)
    throttle_classes = (SensitiveRateThrottle,)
    parser_classes = (MultiPartParser, FormParser, JSONParser)

    @extend_schema(request=DataImportCreateSerializer, responses={202: DataImportSerializer})
    def post(self, request):
        serializer = DataImportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        source = get_object_or_404(DataSource.objects.select_related("country"), pk=data["sourceId"],
                                   is_active=True, country__is_active=True)
        country_ids, country_wide_ids = _country_ids_for_user(request.user)
        if source.country_id not in country_ids:
            raise Http404
        if not source.country_id:
            raise Http404("A data source must be configured for a country before importing.")
        if source.dataset and source.dataset != data["dataset"]:
            raise Http404("Requested dataset does not match the configured data source.")
        if source.adapter_code:
            source_spec = next((item for item in source_catalog(source.country.code)
                                if item["code"] == source.adapter_code), None)
            if source_spec and (data["dataset"] != source_spec["dataset"] or
                                data["fileFormat"] not in source_spec["formats"]):
                raise Http404("Dataset or file format is not supported by the configured source adapter.")
        if source.country_id not in country_wide_ids:
            area_id = data.get("administrativeAreaId")
            if not area_id:
                raise Http404("An administrativeAreaId is required for an area-scoped user.")
        else:
            area_id = data.get("administrativeAreaId")
        if area_id:
            visible_areas = scope_sensitive_queryset(request.user, AdministrativeArea.objects.filter(country=source.country),
                country_field="country_id", area_field="id", allowed_roles=DATA_MANAGEMENT_READ_ROLES)
            area = get_object_or_404(visible_areas, pk=area_id)
            if area.country_id != source.country_id:
                raise Http404
        else:
            area = None
        data_import = DataImport.objects.create(source=source, country=source.country,
            administrative_area_scope=area, requested_by=request.user, dataset=data["dataset"],
            source_reference=data.get("sourceReference") or source.source_reference,
            reporting_period_start=data.get("reportingPeriodStart"), reporting_period_end=data.get("reportingPeriodEnd"),
            file_format=data["fileFormat"], source_file=data["file"], source_layer=data.get("sourceLayer", ""))
        from apps.audit.services import record_audit
        record_audit(action="DATA_IMPORT_REQUESTED", entity=data_import, actor=request.user,
                     request_id=getattr(request, "request_id", ""),
                     after={"source": str(source.pk), "dataset": data_import.dataset,
                            "country": source.country.code, "status": data_import.status})
        try:
            task = process_data_import_task.delay(str(data_import.pk))
        except OperationalError as exc:
            data_import.status = DataImport.Status.FAILED
            data_import.error_message = "Import queue is unavailable; retry the request."
            data_import.completed_at = timezone.now()
            data_import.save(update_fields=("status", "error_message", "completed_at", "updated_at"))
            DataQualityIssue.objects.create(data_import=data_import, code="IMPORT_QUEUE_UNAVAILABLE",
                severity=DataQualityIssue.Severity.ERROR, message=data_import.error_message)
            return Response(DataImportSerializer(data_import).data, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        data_import.task_id = task.id or ""
        data_import.save(update_fields=("task_id", "updated_at"))
        return Response(DataImportSerializer(data_import).data, status=status.HTTP_202_ACCEPTED)


class DataImportDetailView(generics.RetrieveAPIView):
    permission_classes = (DataManagementPermission,)
    serializer_class = DataImportSerializer
    lookup_url_kwarg = "pk"

    def get_queryset(self):
        return _scoped_imports(self.request.user)


class DataImportValidationView(APIView):
    permission_classes = (DataManagementPermission,)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        data_import = get_object_or_404(_scoped_imports(request.user), pk=pk)
        records = data_import.records.exclude(validation_errors=[]).order_by("record_number")
        issues = data_import.quality_issues.all()
        paginator = ApiPagination()
        page = paginator.paginate_queryset(records, request, view=self)
        return Response({"importId": str(data_import.pk), "status": data_import.status,
                         "recordCount": data_import.record_count, "successfulRecords": data_import.successful_records,
                         "rejectedRecords": data_import.rejected_records, "qualityScore": data_import.quality_score,
                         "records": DataImportRecordSerializer(page, many=True).data,
                         "recordsPagination": {"page": paginator.page.number, "pages": paginator.page.paginator.num_pages,
                                               "pageSize": paginator.page_size},
                         "issueCount": issues.count(), "issuesByCode": list(issues.values("code").annotate(
                             count=Count("id")).order_by("code"))})


class DataQualitySummaryView(APIView):
    permission_classes = (DataManagementPermission,)

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        imports = _scoped_imports(request.user)
        country_code = request.query_params.get("countryCode")
        dataset = request.query_params.get("dataset")
        if country_code:
            imports = imports.filter(country__code=country_code.upper())
        if dataset:
            imports = imports.filter(dataset=dataset)
        issue_rows = _scoped_issues(request.user).filter(data_import__in=imports)
        by_code = list(issue_rows.values("code").annotate(count=Count("id")).order_by("code"))
        count_records = sum(item.record_count for item in imports)
        successful_records = sum(item.successful_records for item in imports)
        return Response({"importCount": imports.count(), "recordCount": count_records,
                         "successfulRecords": successful_records,
                         "rejectedRecords": sum(item.rejected_records for item in imports),
                         "issueCount": issue_rows.count(), "issuesByCode": by_code,
                         "qualityScore": round(100 * successful_records / count_records, 2) if count_records else 0.0,
                         "qualityScoreMethod": "successful records divided by total records; import-level issues are reported separately."})


class DataQualityIssueListView(generics.ListAPIView):
    permission_classes = (DataManagementPermission,)
    serializer_class = DataQualityIssueSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DataQualityIssue.objects.none()
        queryset = _scoped_issues(self.request.user).select_related("data_import", "import_record")
        import_id = self.request.query_params.get("importId")
        if import_id:
            queryset = queryset.filter(data_import_id=import_id)
        severity = self.request.query_params.get("severity")
        if severity:
            queryset = queryset.filter(severity=severity.upper())
        code = self.request.query_params.get("code")
        if code:
            queryset = queryset.filter(code=code)
        return queryset


class DatasetProvenanceView(generics.ListAPIView):
    permission_classes = (DataManagementPermission,)
    serializer_class = DataLineageSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DataLineage.objects.none()
        imports = _scoped_imports(self.request.user)
        dataset = self.request.query_params.get("dataset")
        source_id = self.request.query_params.get("sourceId")
        if dataset:
            imports = imports.filter(dataset=dataset)
        if source_id:
            imports = imports.filter(source_id=source_id)
        return DataLineage.objects.filter(data_import__in=imports).select_related(
            "data_import", "data_import__source", "import_record", "provenance").order_by("created_at")
