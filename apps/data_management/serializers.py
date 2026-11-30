from django.conf import settings
from rest_framework import serializers

from apps.provenance.models import DataSource

from .models import DataImport, DataImportRecord, DataLineage, DataQualityIssue


class DataSourceSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    sourceType = serializers.CharField(source="source_type", read_only=True)
    adapterCode = serializers.CharField(source="adapter_code", read_only=True)
    sourceUrl = serializers.CharField(source="source_url", read_only=True)
    sourceReference = serializers.CharField(source="source_reference", read_only=True)

    class Meta:
        model = DataSource
        fields = ("id", "name", "sourceType", "countryCode", "dataset", "adapterCode", "sourceUrl",
                  "sourceReference", "owner", "licence", "is_active")


class DataImportCreateSerializer(serializers.Serializer):
    sourceId = serializers.UUIDField()
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    dataset = serializers.CharField(max_length=120)
    fileFormat = serializers.ChoiceField(choices=DataImport.FileFormat.choices)
    reportingPeriodStart = serializers.DateField(required=False, allow_null=True)
    reportingPeriodEnd = serializers.DateField(required=False, allow_null=True)
    sourceReference = serializers.CharField(required=False, allow_blank=True, max_length=500)
    sourceLayer = serializers.CharField(required=False, allow_blank=True, max_length=120)
    file = serializers.FileField()

    def validate(self, attrs):
        if attrs["file"].size > settings.DATA_IMPORT_MAX_BYTES:
            raise serializers.ValidationError({"file": "File exceeds the configured import size limit."})
        if attrs.get("reportingPeriodStart") and attrs.get("reportingPeriodEnd") and (
            attrs["reportingPeriodEnd"] < attrs["reportingPeriodStart"]
        ):
            raise serializers.ValidationError({"reportingPeriodEnd": "Must not precede reportingPeriodStart."})
        extension = attrs["file"].name.lower().rsplit(".", 1)[-1] if "." in attrs["file"].name else ""
        extensions = {"JSON": {"json"}, "CSV": {"csv"}, "GEOJSON": {"geojson", "json"},
                      "GEOPACKAGE": {"gpkg"}}
        if extension not in extensions[attrs["fileFormat"]]:
            raise serializers.ValidationError({"file": "File extension does not match fileFormat."})
        return attrs


class DataImportSerializer(serializers.ModelSerializer):
    sourceName = serializers.CharField(source="source.name", read_only=True)
    countryCode = serializers.CharField(source="country.code", read_only=True)
    administrativeAreaScopeId = serializers.UUIDField(source="administrative_area_scope_id", read_only=True)
    importedAt = serializers.DateTimeField(source="imported_at", read_only=True)
    reportingPeriodStart = serializers.DateField(source="reporting_period_start", read_only=True)
    reportingPeriodEnd = serializers.DateField(source="reporting_period_end", read_only=True)
    fileFormat = serializers.CharField(source="file_format", read_only=True)
    recordCount = serializers.IntegerField(source="record_count", read_only=True)
    successfulRecords = serializers.IntegerField(source="successful_records", read_only=True)
    rejectedRecords = serializers.IntegerField(source="rejected_records", read_only=True)
    qualityScore = serializers.FloatField(source="quality_score", read_only=True)
    fileSha256 = serializers.CharField(source="file_sha256", read_only=True)

    class Meta:
        model = DataImport
        fields = ("id", "sourceName", "countryCode", "dataset", "importedAt",
                  "administrativeAreaScopeId", "reportingPeriodStart", "reportingPeriodEnd", "fileFormat", "source_crs", "target_crs",
                  "recordCount", "successfulRecords", "rejectedRecords", "qualityScore", "fileSha256",
                  "status", "started_at", "completed_at")


class DataImportRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataImportRecord
        # Raw source rows may contain personal or sensitive health information.
        fields = ("id", "record_number", "status")


class DataQualityIssueSerializer(serializers.ModelSerializer):
    importId = serializers.UUIDField(source="data_import_id", read_only=True)
    recordNumber = serializers.IntegerField(source="import_record.record_number", read_only=True, allow_null=True)

    class Meta:
        model = DataQualityIssue
        fields = ("id", "importId", "recordNumber", "code", "field_path", "severity",
                  "status", "created_at")


class DataLineageSerializer(serializers.ModelSerializer):
    sourceName = serializers.CharField(source="data_import.source.name", read_only=True)
    dataset = serializers.CharField(source="data_import.dataset", read_only=True)
    importId = serializers.UUIDField(source="data_import_id", read_only=True)
    sourceRecordId = serializers.CharField(source="import_record.external_record_id", read_only=True, allow_null=True)

    class Meta:
        model = DataLineage
        fields = ("id", "sourceName", "dataset", "importId", "target_model",
                  "target_record_id", "transformation", "metadata", "provenance_id", "created_at")
