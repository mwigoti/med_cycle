from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import (
    Commodity,
    CommodityCategory,
    InventoryBatch,
    StockMovement,
)


class CommodityCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = CommodityCategory
        fields = ("id", "code", "name", "description")


class CommoditySerializer(serializers.ModelSerializer):
    category = CommodityCategorySerializer(read_only=True)
    temperatureMinC = serializers.DecimalField(source="temperature_min_c", max_digits=5, decimal_places=2,
                                                allow_null=True, read_only=True)
    temperatureMaxC = serializers.DecimalField(source="temperature_max_c", max_digits=5, decimal_places=2,
                                                allow_null=True, read_only=True)
    coldChainRequired = serializers.BooleanField(source="cold_chain_required", read_only=True)
    unitOfMeasure = serializers.CharField(source="unit_of_measure", read_only=True)
    commodityType = serializers.CharField(source="commodity_type", read_only=True)
    storageConditions = serializers.CharField(source="storage_conditions", read_only=True)
    handlingNotes = serializers.CharField(source="handling_notes", read_only=True)
    isActive = serializers.BooleanField(source="is_active", read_only=True)

    class Meta:
        model = Commodity
        fields = (
            "id", "code", "sku", "name", "category", "unitOfMeasure", "commodityType",
            "temperatureMinC", "temperatureMaxC", "coldChainRequired", "storageConditions",
            "handlingNotes", "isActive",
        )


class InventoryBatchSerializer(serializers.ModelSerializer):
    facilityId = serializers.UUIDField(source="facility_id", read_only=True)
    facilityName = serializers.CharField(source="facility.name", read_only=True)
    countryCode = serializers.CharField(source="facility.country.code", read_only=True)
    administrativeAreaId = serializers.UUIDField(source="facility.administrative_area_id", allow_null=True,
                                                  read_only=True)
    administrativeAreaName = serializers.CharField(source="facility.administrative_area.name", allow_null=True,
                                                     read_only=True)
    commodity = CommoditySerializer(read_only=True)
    batchIdentifier = serializers.CharField(source="lot_number", read_only=True)
    quantityOnHand = serializers.DecimalField(source="on_hand_quantity", max_digits=18, decimal_places=3,
                                               read_only=True)
    quantityReserved = serializers.DecimalField(source="reserved_quantity", max_digits=18, decimal_places=3,
                                                 read_only=True)
    quantityAvailable = serializers.SerializerMethodField()
    quantityReceived = serializers.DecimalField(source="quantity_received", max_digits=18, decimal_places=3,
                                                 read_only=True)
    expiryDate = serializers.DateField(source="expiry_date", allow_null=True, read_only=True)
    manufacturingDate = serializers.DateField(source="manufacturing_date", allow_null=True, read_only=True)
    storageCondition = serializers.CharField(source="storage_condition", read_only=True)
    lastVerifiedAt = serializers.DateTimeField(source="last_verified_at", allow_null=True, read_only=True)
    receivedAt = serializers.DateTimeField(source="received_at", allow_null=True, read_only=True)
    daysOfStock = serializers.SerializerMethodField()
    stockStatus = serializers.SerializerMethodField()
    expiryStatus = serializers.SerializerMethodField()
    consumptionDataStatus = serializers.SerializerMethodField()
    consumptionWindowDays = serializers.SerializerMethodField()
    provenance = serializers.SerializerMethodField()
    asOf = serializers.DateTimeField(source="last_verified_at", allow_null=True, read_only=True)
    supplierReference = serializers.CharField(source="supplier_reference", read_only=True)

    class Meta:
        model = InventoryBatch
        fields = (
            "id", "facilityId", "facilityName", "countryCode", "administrativeAreaId", "administrativeAreaName",
            "commodity", "batchIdentifier", "quantityReceived", "quantityOnHand", "quantityReserved",
            "quantityAvailable", "unit", "manufacturingDate", "expiryDate", "storageCondition",
            "supplierReference", "lastVerifiedAt", "receivedAt", "daysOfStock", "stockStatus", "expiryStatus",
            "consumptionDataStatus", "consumptionWindowDays", "asOf", "provenance",
        )

    @extend_schema_field(serializers.DecimalField(max_digits=18, decimal_places=3))
    def get_quantityAvailable(self, obj):
        return obj.available_quantity

    @extend_schema_field(serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True))
    def get_daysOfStock(self, obj):
        status = self.context.get("stock_status", {}).get(obj.pk)
        return status["daysOfStock"] if status else None

    @extend_schema_field(serializers.CharField())
    def get_stockStatus(self, obj):
        status = self.context.get("stock_status", {}).get(obj.pk)
        return status["status"] if status else "UNKNOWN"

    @extend_schema_field(serializers.CharField())
    def get_expiryStatus(self, obj):
        status = self.context.get("stock_status", {}).get(obj.pk)
        return status["expiryStatus"] if status else "UNKNOWN"

    @extend_schema_field(serializers.ChoiceField(choices=("MISSING", "ZERO", "AVAILABLE")))
    def get_consumptionDataStatus(self, obj):
        status = self.context.get("stock_status", {}).get(obj.pk)
        return status["consumption"].status if status else "MISSING"

    @extend_schema_field(serializers.IntegerField())
    def get_consumptionWindowDays(self, obj):
        status = self.context.get("stock_status", {}).get(obj.pk)
        return status["consumption"].observed_days if status else 0

    @extend_schema_field(serializers.DictField(child=serializers.JSONField()))
    def get_provenance(self, obj):
        record = obj.provenance
        return {
            "origin": record.origin,
            "sourceId": str(record.source_id) if record.source_id else None,
            "observedAt": record.observed_at,
            "quality": record.quality,
        }


class StockMovementSerializer(serializers.ModelSerializer):
    batchId = serializers.UUIDField(source="batch_id", read_only=True)
    movementType = serializers.CharField(source="movement_type", read_only=True)
    onHandDelta = serializers.DecimalField(source="on_hand_delta", max_digits=18, decimal_places=3, read_only=True)
    reservedDelta = serializers.DecimalField(source="reserved_delta", max_digits=18, decimal_places=3, read_only=True)
    occurredAt = serializers.DateTimeField(source="occurred_at", read_only=True)
    actorId = serializers.UUIDField(source="actor_id", allow_null=True, read_only=True)
    provenanceId = serializers.UUIDField(source="provenance_id", read_only=True)
    sourceId = serializers.UUIDField(source="source_id", allow_null=True, read_only=True)
    recordedAt = serializers.DateTimeField(source="recorded_at", read_only=True)
    referenceType = serializers.CharField(source="reference_type", read_only=True)
    referenceId = serializers.UUIDField(source="reference_id", allow_null=True, read_only=True)
    idempotencyKey = serializers.UUIDField(source="idempotency_key", allow_null=True, read_only=True)

    class Meta:
        model = StockMovement
        fields = (
            "id", "batchId", "movementType", "onHandDelta", "reservedDelta", "unit", "occurredAt",
            "recordedAt", "referenceType", "referenceId", "reason", "actorId", "sourceId", "provenanceId",
            "idempotencyKey",
        )


class StockMovementCreateSerializer(serializers.Serializer):
    batchId = serializers.UUIDField()
    movementType = serializers.ChoiceField(choices=StockMovement.MovementType.choices)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    direction = serializers.ChoiceField(choices=("INCREASE", "DECREASE"), required=False)
    provenanceId = serializers.UUIDField()
    sourceId = serializers.UUIDField(required=False, allow_null=True)
    occurredAt = serializers.DateTimeField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=240)
    referenceType = serializers.CharField(required=False, allow_blank=True, max_length=80)
    referenceId = serializers.UUIDField(required=False, allow_null=True)
    idempotencyKey = serializers.UUIDField(required=False, allow_null=True)

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class FefoIssueCreateSerializer(serializers.Serializer):
    facilityId = serializers.UUIDField()
    commodityId = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0)
    provenanceId = serializers.UUIDField()
    sourceId = serializers.UUIDField(required=False, allow_null=True)
    occurredAt = serializers.DateTimeField(required=False)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=240)
    idempotencyKey = serializers.UUIDField(required=False, allow_null=True)

    def validate_quantity(self, value):
        if value <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return value


class InventorySummaryResponseSerializer(serializers.Serializer):
    groupBy = serializers.ChoiceField(choices=("commodity", "facility", "adminArea"))
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = serializers.ListField(child=serializers.DictField(child=serializers.JSONField()))
    asOf = serializers.DateTimeField()


class InventoryAreaSummaryResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = serializers.ListField(child=serializers.DictField(child=serializers.JSONField()))
    asOf = serializers.DateTimeField()
