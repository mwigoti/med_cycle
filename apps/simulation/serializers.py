from rest_framework import serializers
from django.utils import timezone

from .models import SimulationRun


class SimulationCreateSerializer(serializers.Serializer):
    countryCode = serializers.CharField(max_length=2)
    administrativeAreaId = serializers.UUIDField(required=False, allow_null=True)
    baselineStart = serializers.DateField()
    baselineEnd = serializers.DateField()
    scenarioType = serializers.ChoiceField(choices=SimulationRun.ScenarioType.choices)
    scenarioParameters = serializers.JSONField(required=False, default=dict)
    assumptions = serializers.JSONField(required=False, default=dict)

    def validate(self, attrs):
        if attrs["baselineEnd"] < attrs["baselineStart"]:
            raise serializers.ValidationError({"baselineEnd": "Must not precede baselineStart."})
        if attrs["baselineEnd"] > timezone.localdate():
            raise serializers.ValidationError({"baselineEnd": "Must not be in the future."})
        if (attrs["baselineEnd"] - attrs["baselineStart"]).days > 365:
            raise serializers.ValidationError({"baselineEnd": "Baseline period cannot exceed 366 days."})
        parameters = attrs["scenarioParameters"]
        if not isinstance(parameters, dict):
            raise serializers.ValidationError({"scenarioParameters": "Must be an object."})
        allowed = {"demand_increase_percent", "delay_days", "cold_chain_loss_percent", "depletion_percent",
                   "facilityIds", "disruptions"}
        if set(parameters) - allowed:
            raise serializers.ValidationError({"scenarioParameters": "Contains unsupported parameters."})
        for key in ("demand_increase_percent", "cold_chain_loss_percent", "depletion_percent"):
            if key in parameters and (not isinstance(parameters[key], (int, float)) or
                                      isinstance(parameters[key], bool) or parameters[key] < 0 or parameters[key] > 1000):
                raise serializers.ValidationError({"scenarioParameters": f"{key} must be between 0 and 1000."})
        if "delay_days" in parameters and (not isinstance(parameters["delay_days"], int) or
                                            isinstance(parameters["delay_days"], bool) or
                                            not 0 <= parameters["delay_days"] <= 365):
            raise serializers.ValidationError({"scenarioParameters": "delay_days must be between 0 and 365."})
        if "facilityIds" in parameters and (not isinstance(parameters["facilityIds"], list) or
                                             any(not isinstance(value, str) for value in parameters["facilityIds"])):
            raise serializers.ValidationError({"scenarioParameters": "facilityIds must be an array of UUID strings."})
        if "disruptions" in parameters:
            allowed_disruptions = {"DISEASE_DEMAND", "ROUTE_INACCESSIBLE", "SUPPLIER_DELAY",
                                   "COLD_CHAIN_FAILURE", "UNEXPECTED_DEPLETION"}
            if (not isinstance(parameters["disruptions"], list) or not parameters["disruptions"] or
                    set(parameters["disruptions"]) - allowed_disruptions):
                raise serializers.ValidationError({"scenarioParameters": "disruptions must list one or more supported disruption types."})
        if attrs["scenarioType"] == "COMBINED" and not parameters.get("disruptions"):
            raise serializers.ValidationError({"scenarioParameters": "Combined scenarios require a disruptions array."})
        if attrs["scenarioType"] != "COMBINED" and "disruptions" in parameters:
            raise serializers.ValidationError({"scenarioParameters": "disruptions is supported only for COMBINED scenarios."})
        return attrs


class SimulationRunSerializer(serializers.ModelSerializer):
    countryCode = serializers.CharField(source="country.code", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="administrative_area_scope_id", read_only=True)
    baselineStart = serializers.DateField(source="baseline_start", read_only=True)
    baselineEnd = serializers.DateField(source="baseline_end", read_only=True)
    scenarioType = serializers.CharField(source="scenario_type", read_only=True)
    scenarioParameters = serializers.JSONField(source="scenario_parameters", read_only=True)
    modelVersion = serializers.CharField(source="model_version", read_only=True)
    createdAt = serializers.DateTimeField(source="created_at", read_only=True)
    completedAt = serializers.DateTimeField(source="completed_at", read_only=True)

    class Meta:
        model = SimulationRun
        fields = ("id", "countryCode", "administrativeAreaId", "baselineStart", "baselineEnd", "scenarioType",
                  "scenarioParameters", "assumptions", "modelVersion", "createdAt", "status", "completedAt",
                  "error_message")
