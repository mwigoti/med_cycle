from rest_framework import serializers

from .models import ForecastPoint, ForecastRun


class ForecastCreateSerializer(serializers.Serializer):
    countryCode = serializers.CharField(min_length=2, max_length=2)
    facilityId = serializers.UUIDField()
    commodityId = serializers.UUIDField()
    horizonDays = serializers.IntegerField(min_value=1, max_value=365)
    method = serializers.ChoiceField(choices=ForecastRun.RequestedMethod.choices, default="AUTO")


class ForecastPointSerializer(serializers.ModelSerializer):
    targetDate = serializers.DateField(source="target_date", read_only=True)
    forecastQuantity = serializers.DecimalField(source="forecast_quantity", max_digits=18, decimal_places=3,
                                                 allow_null=True, read_only=True)
    lowerBound = serializers.DecimalField(source="lower_bound", max_digits=18, decimal_places=3,
                                          allow_null=True, read_only=True)
    upperBound = serializers.DecimalField(source="upper_bound", max_digits=18, decimal_places=3,
                                          allow_null=True, read_only=True)
    uncertaintyMethod = serializers.CharField(source="uncertainty_method", read_only=True)

    class Meta:
        model = ForecastPoint
        fields = ("targetDate", "forecastQuantity", "lowerBound", "upperBound", "unit", "uncertaintyMethod")


class ForecastRunSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    facilityId = serializers.UUIDField(source="facility_id", read_only=True)
    facilityName = serializers.CharField(source="facility.name", read_only=True)
    commodityId = serializers.UUIDField(source="commodity_id", read_only=True)
    commodityCode = serializers.CharField(source="commodity.code", read_only=True)
    commodityName = serializers.CharField(source="commodity.name", read_only=True)
    horizonDays = serializers.IntegerField(source="horizon_days", read_only=True)
    requestedMethod = serializers.CharField(source="requested_method", read_only=True)
    inputStartDate = serializers.DateField(source="input_start_date", allow_null=True, read_only=True)
    inputEndDate = serializers.DateField(source="input_end_date", allow_null=True, read_only=True)
    generatedAt = serializers.DateTimeField(source="generated_at", allow_null=True, read_only=True)
    completedAt = serializers.DateTimeField(source="completed_at", allow_null=True, read_only=True)
    inputSummary = serializers.JSONField(source="input_summary", read_only=True)
    qualityWarnings = serializers.ListField(child=serializers.CharField(), source="quality_warnings", read_only=True)
    errorCode = serializers.CharField(source="error_code", read_only=True)
    errorMessage = serializers.CharField(source="error_message", read_only=True)
    taskId = serializers.CharField(source="task_id", read_only=True)
    values = ForecastPointSerializer(source="points", many=True, read_only=True)
    modelVersion = serializers.CharField(source="model_version", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = ForecastRun
        fields = ("id", "countryCode", "facilityId", "facilityName", "commodityId", "commodityCode",
                  "commodityName", "status", "horizonDays", "requestedMethod", "method", "modelVersion",
                  "inputStartDate", "inputEndDate", "generatedAt", "completedAt", "inputSummary",
                  "qualityWarnings", "errorCode", "errorMessage", "taskId", "values", "createdAt")


class ExpiryRiskSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    batchId = serializers.UUIDField()
    facilityId = serializers.UUIDField()
    facilityName = serializers.CharField()
    countryCode = serializers.CharField()
    administrativeAreaId = serializers.UUIDField(allow_null=True)
    commodityId = serializers.UUIDField()
    commodityCode = serializers.CharField()
    commodityName = serializers.CharField()
    batchIdentifier = serializers.CharField()
    expiryDate = serializers.DateField()
    asOf = serializers.DateField()
    daysUntilExpiry = serializers.IntegerField()
    availableQuantityAtRisk = serializers.DecimalField(max_digits=18, decimal_places=3)
    unit = serializers.CharField()
    estimatedDailyConsumption = serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True)
    consumptionDataStatus = serializers.ChoiceField(choices=("MISSING", "ZERO", "AVAILABLE"))
    estimatedDemandBeforeExpiry = serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True)
    estimatedUnconsumedQuantity = serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True)
    estimatedValueAtRisk = serializers.DecimalField(max_digits=18, decimal_places=4, allow_null=True)
    valueCurrency = serializers.CharField(allow_null=True)
    priceProvenanceId = serializers.UUIDField(allow_null=True)
    redistributionEligibility = serializers.ChoiceField(choices=("NOT_ELIGIBLE", "UNKNOWN", "POTENTIAL_REVIEW",
                                                                  "NOT_INDICATED"))
    redistributionIsRecommendation = serializers.BooleanField()
    qualityWarnings = serializers.ListField(child=serializers.CharField())
    provenanceOrigin = serializers.CharField()


class PaginatedExpiryRiskSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ExpiryRiskSerializer(many=True)
    asOf = serializers.DateTimeField()
