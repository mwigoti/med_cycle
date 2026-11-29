from rest_framework import serializers

from .models import OptimisationRun, Recommendation


class OptimisationRunCreateSerializer(serializers.Serializer):
    countryCode = serializers.CharField(min_length=2, max_length=2)
    commodityId = serializers.UUIDField()
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    asOf = serializers.DateField(required=False)
    planningHorizonDays = serializers.IntegerField(min_value=1, max_value=365, default=30)


class RecommendationSerializer(serializers.ModelSerializer):
    runId = serializers.UUIDField(source="run_id", read_only=True)
    countryCode = serializers.CharField(source="country.code", read_only=True)
    sourceFacilityId = serializers.UUIDField(source="source_facility_id", read_only=True)
    sourceFacilityName = serializers.CharField(source="source_facility.name", read_only=True)
    destinationFacilityId = serializers.UUIDField(source="destination_facility_id", read_only=True)
    destinationFacilityName = serializers.CharField(source="destination_facility.name", read_only=True)
    commodityId = serializers.UUIDField(source="commodity_id", read_only=True)
    commodityCode = serializers.CharField(source="commodity.code", read_only=True)
    batchId = serializers.UUIDField(source="batch_id", read_only=True)
    batchNumber = serializers.CharField(source="batch.lot_number", read_only=True)
    recommendedQuantity = serializers.DecimalField(source="recommended_quantity", max_digits=18,
                                                    decimal_places=3, read_only=True)
    sourceSurplus = serializers.DecimalField(source="source_surplus", max_digits=18, decimal_places=3,
                                             read_only=True)
    destinationDemand = serializers.DecimalField(source="destination_demand", max_digits=18, decimal_places=3,
                                                read_only=True)
    travelDistanceKm = serializers.DecimalField(source="travel_distance_km", max_digits=12, decimal_places=3,
                                                read_only=True)
    estimatedTravelTimeMinutes = serializers.IntegerField(source="travel_time_minutes", read_only=True)
    estimatedTransportCost = serializers.DecimalField(source="estimated_transport_cost", max_digits=18,
                                                      decimal_places=4, allow_null=True, read_only=True)
    currencyCode = serializers.CharField(source="currency_code", read_only=True)
    daysUntilExpiry = serializers.IntegerField(source="days_until_expiry", allow_null=True, read_only=True)
    expiryAssessment = serializers.CharField(source="expiry_assessment", read_only=True)
    storageCompatibility = serializers.CharField(source="storage_assessment", read_only=True)
    coldChainAssessment = serializers.CharField(source="cold_chain_assessment", read_only=True)
    constraintsPassed = serializers.JSONField(source="constraints_passed", read_only=True)
    constraintsFailed = serializers.JSONField(source="constraints_failed", read_only=True)
    expectedShortageCoverage = serializers.DecimalField(source="expected_shortage_coverage", max_digits=18,
                                                        decimal_places=3, read_only=True)
    explanation = serializers.CharField(read_only=True)
    routeEstimateId = serializers.UUIDField(source="route_estimate_id", read_only=True)
    modelVersion = serializers.CharField(source="model_version", read_only=True)
    approvalRequired = serializers.SerializerMethodField()
    advisoryOnly = serializers.BooleanField(source="advisory_only", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Recommendation
        fields = ("id", "runId", "countryCode", "sourceFacilityId", "sourceFacilityName",
                  "destinationFacilityId", "destinationFacilityName", "commodityId", "commodityCode", "batchId",
                  "batchNumber", "recommendedQuantity", "unit", "sourceSurplus", "destinationDemand",
                  "travelDistanceKm", "estimatedTravelTimeMinutes", "estimatedTransportCost", "currencyCode",
                  "daysUntilExpiry", "expiryAssessment", "storageCompatibility", "coldChainAssessment",
                  "constraintsPassed", "constraintsFailed", "expectedShortageCoverage", "explanation",
                  "routeEstimateId", "modelVersion", "advisoryOnly", "approvalRequired", "createdAt")

    def get_approvalRequired(self, obj) -> bool:
        return True


class OptimisationRunSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    commodityId = serializers.UUIDField(source="commodity_id", read_only=True)
    commodityCode = serializers.CharField(source="commodity.code", read_only=True)
    commodityName = serializers.CharField(source="commodity.name", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="administrative_area_scope_id", allow_null=True,
                                                  read_only=True)
    asOf = serializers.DateField(source="as_of", read_only=True)
    planningHorizonDays = serializers.IntegerField(source="planning_horizon_days", read_only=True)
    modelVersion = serializers.CharField(source="model_version", read_only=True)
    objectiveMethod = serializers.CharField(source="objective_method", read_only=True)
    inputSummary = serializers.JSONField(source="input_summary", read_only=True)
    solverStatus = serializers.CharField(source="solver_status", read_only=True)
    generatedAt = serializers.DateTimeField(source="generated_at", allow_null=True, read_only=True)
    completedAt = serializers.DateTimeField(source="completed_at", allow_null=True, read_only=True)
    taskId = serializers.CharField(source="task_id", read_only=True)
    errorCode = serializers.CharField(source="error_code", read_only=True)
    errorMessage = serializers.CharField(source="error_message", read_only=True)
    recommendations = serializers.SerializerMethodField()
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = OptimisationRun
        fields = ("id", "countryCode", "commodityId", "commodityCode", "commodityName", "administrativeAreaId",
                  "asOf", "planningHorizonDays", "status", "solverStatus", "modelVersion", "objectiveMethod",
                  "assumptions", "inputSummary", "metrics", "comparison", "warnings", "taskId", "generatedAt",
                  "completedAt", "errorCode", "errorMessage", "recommendations", "createdAt")

    def get_recommendations(self, obj) -> list[dict]:
        queryset = getattr(obj, "_scoped_recommendations", obj.recommendations.all())
        return RecommendationSerializer(queryset, many=True).data
