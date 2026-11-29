from rest_framework import serializers

from .models import PriorityRun, PriorityScore


class PriorityRunCreateSerializer(serializers.Serializer):
    countryCode = serializers.CharField(min_length=2, max_length=2)
    commodityId = serializers.UUIDField()
    periodId = serializers.UUIDField()
    scopeType = serializers.ChoiceField(choices=PriorityRun.ScopeType.choices, default="FACILITY")
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    weights = serializers.DictField(child=serializers.FloatField(min_value=0), required=False)
    thresholds = serializers.DictField(child=serializers.FloatField(min_value=0, max_value=1), required=False)


class PriorityScoreSerializer(serializers.ModelSerializer):
    targetId = serializers.SerializerMethodField()
    targetName = serializers.SerializerMethodField()
    targetType = serializers.CharField(source="target_type", read_only=True)
    priorityScore = serializers.DecimalField(source="priority_score", max_digits=7, decimal_places=6,
                                             allow_null=True, read_only=True)
    priorityClassification = serializers.CharField(source="classification", read_only=True)
    indicatorContributions = serializers.JSONField(source="indicator_contributions", read_only=True)
    dataCompleteness = serializers.DecimalField(source="data_completeness", max_digits=5, decimal_places=4,
                                                read_only=True)
    confidenceMethod = serializers.CharField(source="confidence_method", read_only=True)
    modelVersion = serializers.CharField(source="context.modelVersion", read_only=True)
    weightConfiguration = serializers.JSONField(source="context.weightConfiguration", read_only=True)
    generatedAt = serializers.DateTimeField(source="generated_at", read_only=True)
    countryCode = serializers.CharField(source="run.country.code", read_only=True)
    commodityId = serializers.UUIDField(source="run.commodity_id", read_only=True)
    periodId = serializers.UUIDField(source="run.reporting_period_id", read_only=True)
    runId = serializers.UUIDField(source="run_id", read_only=True)

    class Meta:
        model = PriorityScore
        fields = ("id", "runId", "countryCode", "commodityId", "periodId", "targetId", "targetType", "targetName",
                  "priorityScore", "priorityClassification", "indicatorContributions", "dataCompleteness",
                  "confidence", "confidenceMethod", "modelVersion", "weightConfiguration", "generatedAt", "context")

    def get_targetId(self, obj) -> str:
        return str(obj.facility_id or obj.administrative_area_id)

    def get_targetName(self, obj) -> str:
        return obj.facility.name if obj.facility_id else obj.administrative_area.name


class PriorityRunSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    commodityId = serializers.UUIDField(source="commodity_id", read_only=True)
    commodityCode = serializers.CharField(source="commodity.code", read_only=True)
    commodityName = serializers.CharField(source="commodity.name", read_only=True)
    periodId = serializers.UUIDField(source="reporting_period_id", read_only=True)
    scopeType = serializers.CharField(source="scope_type", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="administrative_area_scope_id", read_only=True)
    modelVersion = serializers.CharField(source="model_version", read_only=True)
    weightConfiguration = serializers.JSONField(source="weight_configuration", read_only=True)
    classificationThresholds = serializers.JSONField(source="classification_thresholds", read_only=True)
    provisionalWeights = serializers.BooleanField(source="provisional_weights", read_only=True)
    generatedAt = serializers.DateTimeField(source="generated_at", allow_null=True, read_only=True)
    completedAt = serializers.DateTimeField(source="completed_at", allow_null=True, read_only=True)
    inputSummary = serializers.JSONField(source="input_summary", read_only=True)
    qualityWarnings = serializers.ListField(child=serializers.CharField(), source="warnings", read_only=True)
    errorCode = serializers.CharField(source="error_code", read_only=True)
    errorMessage = serializers.CharField(source="error_message", read_only=True)
    taskId = serializers.CharField(source="task_id", read_only=True)
    scores = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    def get_scores(self, obj) -> list[dict]:
        rows = getattr(obj, "_visible_priority_scores", obj.scores.all())
        return PriorityScoreSerializer(rows, many=True).data

    class Meta:
        model = PriorityRun
        fields = ("id", "countryCode", "commodityId", "commodityCode", "commodityName", "periodId", "scopeType",
                  "administrativeAreaId", "status", "modelVersion", "methodology", "weightConfiguration",
                  "classificationThresholds", "provisionalWeights", "generatedAt", "completedAt", "inputSummary",
                  "qualityWarnings", "errorCode", "errorMessage", "taskId", "scores", "createdAt")
