from rest_framework import serializers

from .models import FacilityCapacity, FacilityServiceCapability, StorageCapacity


class FacilityCapacitySerializer(serializers.ModelSerializer):
    facilityId = serializers.UUIDField(source="facility_id", read_only=True)
    facilityName = serializers.CharField(source="facility.name", read_only=True)
    countryCode = serializers.CharField(source="facility.country.code", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="facility.administrative_area_id", allow_null=True,
                                                  read_only=True)
    reportingPeriodId = serializers.UUIDField(source="reporting_period_id", read_only=True)
    bedCapacity = serializers.IntegerField(source="bed_capacity", allow_null=True, read_only=True)
    occupiedBeds = serializers.IntegerField(source="occupied_beds", allow_null=True, read_only=True)
    availableBeds = serializers.IntegerField(source="available_beds", allow_null=True, read_only=True)
    staffAvailableCount = serializers.IntegerField(source="staff_available_count", allow_null=True, read_only=True)
    criticalCareCapable = serializers.BooleanField(source="critical_care_capable", allow_null=True, read_only=True)
    laboratoryCapable = serializers.BooleanField(source="laboratory_capable", allow_null=True, read_only=True)
    coldChainCapacity = serializers.DecimalField(source="cold_chain_capacity", max_digits=16, decimal_places=3,
                                                  allow_null=True, read_only=True)
    coldChainUnit = serializers.CharField(source="cold_chain_unit", read_only=True)
    lastUpdatedAt = serializers.DateTimeField(source="last_updated_at", read_only=True)
    staffMetadata = serializers.JSONField(source="staff_metadata", read_only=True)
    provenanceId = serializers.UUIDField(source="provenance_id", read_only=True)

    class Meta:
        model = FacilityCapacity
        fields = ("id", "facilityId", "facilityName", "countryCode", "administrativeAreaId", "reportingPeriodId",
                  "bedCapacity", "occupiedBeds", "availableBeds", "staffAvailableCount", "staffMetadata",
                  "criticalCareCapable", "laboratoryCapable", "coldChainCapacity", "coldChainUnit", "provenanceId",
                  "lastUpdatedAt")


class StorageCapacitySerializer(serializers.ModelSerializer):
    facilityId = serializers.UUIDField(source="facility_id", read_only=True)
    reportingPeriodId = serializers.UUIDField(source="reporting_period_id", read_only=True)
    storageType = serializers.CharField(source="storage_type", read_only=True)
    capacityQuantity = serializers.DecimalField(source="capacity_quantity", max_digits=16, decimal_places=3,
                                                 allow_null=True, read_only=True)
    occupiedQuantity = serializers.DecimalField(source="occupied_quantity", max_digits=16, decimal_places=3,
                                                 allow_null=True, read_only=True)
    temperatureMinC = serializers.DecimalField(source="temperature_min_c", max_digits=5, decimal_places=2,
                                                 allow_null=True, read_only=True)
    temperatureMaxC = serializers.DecimalField(source="temperature_max_c", max_digits=5, decimal_places=2,
                                                 allow_null=True, read_only=True)
    provenanceId = serializers.UUIDField(source="provenance_id", read_only=True)
    lastUpdatedAt = serializers.DateTimeField(source="last_updated_at", read_only=True)

    class Meta:
        model = StorageCapacity
        fields = ("id", "facilityId", "reportingPeriodId", "storageType", "capacityQuantity", "occupiedQuantity",
                  "unit", "temperatureMinC", "temperatureMaxC", "provenanceId", "lastUpdatedAt")


class FacilityServiceCapabilitySerializer(serializers.ModelSerializer):
    facilityId = serializers.UUIDField(source="facility_id", read_only=True)
    reportingPeriodId = serializers.UUIDField(source="reporting_period_id", read_only=True)
    isAvailable = serializers.BooleanField(source="is_available", allow_null=True, read_only=True)
    capacityCount = serializers.IntegerField(source="capacity_count", allow_null=True, read_only=True)
    provenanceId = serializers.UUIDField(source="provenance_id", read_only=True)
    lastUpdatedAt = serializers.DateTimeField(source="last_updated_at", read_only=True)

    class Meta:
        model = FacilityServiceCapability
        fields = ("id", "facilityId", "reportingPeriodId", "code", "name", "isAvailable", "capacityCount",
                  "metadata", "provenanceId", "lastUpdatedAt")


class FacilityReadinessRowSerializer(serializers.Serializer):
    facilityId = serializers.UUIDField()
    facilityName = serializers.CharField()
    countryCode = serializers.CharField()
    administrativeAreaId = serializers.UUIDField(allow_null=True)
    reportingPeriodId = serializers.UUIDField()
    readinessStatus = serializers.CharField()
    bedCapacity = serializers.IntegerField(allow_null=True)
    occupiedBeds = serializers.IntegerField(allow_null=True)
    availableBeds = serializers.IntegerField(allow_null=True)
    bedUtilizationPercent = serializers.FloatField(allow_null=True)
    staffAvailableCount = serializers.IntegerField(allow_null=True)
    criticalCareCapable = serializers.BooleanField(allow_null=True)
    laboratoryCapable = serializers.BooleanField(allow_null=True)
    coldChainCapacity = serializers.DecimalField(max_digits=16, decimal_places=3, allow_null=True)
    coldChainUnit = serializers.CharField(allow_blank=True)
    storage = serializers.ListField(child=serializers.DictField(child=serializers.JSONField()))
    services = serializers.ListField(child=serializers.DictField(child=serializers.JSONField()))
    lastUpdatedAt = serializers.DateTimeField()


class FacilityReadinessResponseSerializer(serializers.Serializer):
    facilityId = serializers.UUIDField()
    readinessStatus = serializers.CharField()
    results = FacilityReadinessRowSerializer(many=True)
    asOf = serializers.DateTimeField()


class PaginatedFacilityReadinessSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = FacilityReadinessRowSerializer(many=True)
    asOf = serializers.DateTimeField()
