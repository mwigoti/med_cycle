from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field

from .models import Disease, DiseaseSignal, ReportingPeriod, SurveillanceReport, SurveillanceSource


class DiseaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Disease
        fields = ("id", "code", "name", "description")


class ReportingPeriodSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    startDate = serializers.DateField(source="start_date", read_only=True)
    endDate = serializers.DateField(source="end_date", read_only=True)
    periodType = serializers.CharField(source="period_type", read_only=True)

    class Meta:
        model = ReportingPeriod
        fields = ("id", "countryCode", "periodType", "startDate", "endDate", "label")


class DiseaseSignalSerializer(serializers.ModelSerializer):
    disease = DiseaseSerializer(read_only=True)
    countryCode = serializers.CharField(source="country.code", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="administrative_area_id", allow_null=True, read_only=True)
    administrativeAreaName = serializers.CharField(source="administrative_area.name", allow_null=True, read_only=True)
    reportingPeriod = ReportingPeriodSerializer(source="reporting_period", read_only=True)
    casesReported = serializers.IntegerField(source="cases_reported", allow_null=True, read_only=True)
    casesConfirmed = serializers.IntegerField(source="cases_confirmed", allow_null=True, read_only=True)
    hospitalisations = serializers.IntegerField(allow_null=True, read_only=True)
    deaths = serializers.IntegerField(allow_null=True, read_only=True)
    reportingStatus = serializers.CharField(source="reporting_status", read_only=True)
    verificationStatus = serializers.CharField(source="verification_status", read_only=True)
    signalClassification = serializers.CharField(source="classification", read_only=True)
    sourceName = serializers.CharField(source="source.name", read_only=True)
    provenance = serializers.SerializerMethodField()
    qualityMetadata = serializers.JSONField(source="quality_metadata", read_only=True)
    lastUpdatedAt = serializers.DateTimeField(source="last_updated_at", read_only=True)

    class Meta:
        model = DiseaseSignal
        fields = ("id", "disease", "countryCode", "administrativeAreaId", "administrativeAreaName",
                  "reportingPeriod", "casesReported", "casesConfirmed", "hospitalisations", "deaths",
                  "reportingStatus", "verificationStatus", "signalClassification", "sourceName", "provenance",
                  "confidence", "qualityMetadata", "lastUpdatedAt", "notes")

    @extend_schema_field(serializers.DictField(child=serializers.JSONField()))
    def get_provenance(self, obj):
        record = obj.provenance
        return {"id": str(record.pk), "origin": record.origin, "quality": record.quality,
                "datasetVersion": record.dataset_version, "observedAt": record.observed_at}


class SurveillanceReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = SurveillanceReport
        fields = ("id", "country", "administrative_area", "reporting_period", "source", "external_id",
                  "submitted_at", "status")


class DiseaseTrendRowSerializer(serializers.Serializer):
    reportingPeriodId = serializers.UUIDField()
    label = serializers.CharField(allow_blank=True)
    periodType = serializers.CharField()
    startDate = serializers.DateField()
    endDate = serializers.DateField()
    signalCount = serializers.IntegerField()
    casesReported = serializers.IntegerField(allow_null=True)
    casesConfirmed = serializers.IntegerField(allow_null=True)
    hospitalisations = serializers.IntegerField(allow_null=True)
    deaths = serializers.IntegerField(allow_null=True)
    meanConfidence = serializers.DecimalField(max_digits=5, decimal_places=4, allow_null=True)


class DiseaseTrendResponseSerializer(serializers.Serializer):
    diseaseId = serializers.UUIDField()
    results = DiseaseTrendRowSerializer(many=True)
    asOf = serializers.DateTimeField()


class GeographicSummaryRowSerializer(serializers.Serializer):
    countryCode = serializers.CharField()
    administrativeAreaId = serializers.UUIDField(allow_null=True)
    administrativeAreaName = serializers.CharField(allow_null=True)
    diseaseId = serializers.UUIDField()
    diseaseCode = serializers.CharField()
    diseaseName = serializers.CharField()
    reportingPeriodId = serializers.UUIDField()
    periodStartDate = serializers.DateField()
    periodEndDate = serializers.DateField()
    signalCount = serializers.IntegerField()
    casesReported = serializers.IntegerField(allow_null=True)
    casesConfirmed = serializers.IntegerField(allow_null=True)
    hospitalisations = serializers.IntegerField(allow_null=True)
    deaths = serializers.IntegerField(allow_null=True)


class PaginatedGeographicSummarySerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = GeographicSummaryRowSerializer(many=True)
    asOf = serializers.DateTimeField()


class ReportingCoverageRowSerializer(serializers.Serializer):
    countryCode = serializers.CharField()
    reportingPeriodId = serializers.UUIDField()
    periodStartDate = serializers.DateField()
    levelCode = serializers.CharField()
    reportingAreas = serializers.IntegerField()
    mappedAreas = serializers.IntegerField()
    coveragePercent = serializers.FloatField(allow_null=True)


class ReportingCoverageResponseSerializer(serializers.Serializer):
    results = ReportingCoverageRowSerializer(many=True)
    asOf = serializers.DateTimeField()


class VerificationSummaryRowSerializer(serializers.Serializer):
    countryCode = serializers.CharField()
    verificationStatus = serializers.CharField()
    classification = serializers.CharField()
    signalCount = serializers.IntegerField()


class VerificationSummaryResponseSerializer(serializers.Serializer):
    results = VerificationSummaryRowSerializer(many=True)
    asOf = serializers.DateTimeField()
