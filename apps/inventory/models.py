from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from common.models import UUIDTimestampedModel


class CommodityCategory(UUIDTimestampedModel):
    code = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "commodity categories"

    def __str__(self):
        return self.name


class Commodity(UUIDTimestampedModel):
    class CommodityType(models.TextChoices):
        MEDICINE = "MEDICINE", "Medicine"
        VACCINE = "VACCINE", "Vaccine"
        DIAGNOSTIC = "DIAGNOSTIC", "Diagnostic"
        SUPPLY = "SUPPLY", "Supply"
        OTHER = "OTHER", "Other"

    code = models.CharField(max_length=80, unique=True)
    sku = models.CharField(max_length=100, blank=True)
    name = models.CharField(max_length=180)
    category = models.ForeignKey(CommodityCategory, on_delete=models.PROTECT, related_name="commodities")
    unit_of_measure = models.CharField(max_length=32)
    commodity_type = models.CharField(max_length=20, choices=CommodityType.choices, default=CommodityType.OTHER)
    temperature_min_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temperature_max_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    cold_chain_required = models.BooleanField(default=False)
    storage_conditions = models.TextField(blank=True)
    handling_notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.CheckConstraint(
                condition=Q(temperature_min_c__isnull=True)
                | Q(temperature_max_c__isnull=True)
                | Q(temperature_min_c__lte=F("temperature_max_c")),
                name="commodity_temperature_range_valid",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class CommodityCompatibility(UUIDTimestampedModel):
    commodity = models.ForeignKey(Commodity, on_delete=models.CASCADE, related_name="compatibilities")
    compatible_commodity = models.ForeignKey(
        Commodity, on_delete=models.CASCADE, related_name="compatible_with"
    )
    is_compatible = models.BooleanField(default=True)
    reason = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("commodity", "compatible_commodity"), name="uniq_commodity_compat_pair"
            ),
            models.CheckConstraint(
                condition=~Q(commodity=F("compatible_commodity")), name="commodity_not_compatible_with_self"
            ),
        ]

    def __str__(self):
        return f"{self.commodity} / {self.compatible_commodity}"


class StorageRequirement(UUIDTimestampedModel):
    commodity = models.ForeignKey(Commodity, on_delete=models.CASCADE, related_name="storage_requirements")
    temperature_min_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temperature_max_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    cold_chain_required = models.BooleanField(default=False)
    storage_conditions = models.TextField(blank=True)
    handling_notes = models.TextField(blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_to = models.DateField(null=True, blank=True)
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", null=True, blank=True, on_delete=models.PROTECT,
        related_name="storage_requirements",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("commodity", "-valid_from", "-created_at")
        constraints = [
            models.CheckConstraint(
                condition=Q(temperature_min_c__isnull=True)
                | Q(temperature_max_c__isnull=True)
                | Q(temperature_min_c__lte=F("temperature_max_c")),
                name="storage_temperature_range_valid",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_from__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="storage_requirement_dates_valid",
            ),
        ]


class InventoryPolicy(UUIDTimestampedModel):
    country = models.ForeignKey("geography.Country", on_delete=models.CASCADE, related_name="inventory_policies")
    commodity = models.ForeignKey(
        Commodity, null=True, blank=True, on_delete=models.CASCADE, related_name="inventory_policies"
    )
    expiry_risk_window_days = models.PositiveSmallIntegerField(null=True, blank=True)
    critical_days_of_stock = models.PositiveSmallIntegerField(null=True, blank=True)
    watch_days_of_stock = models.PositiveSmallIntegerField(null=True, blank=True)
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", null=True, blank=True, on_delete=models.PROTECT,
        related_name="inventory_policies",
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("country",), condition=Q(commodity__isnull=True),
                                    name="uniq_inventory_policy_country_default"),
            models.UniqueConstraint(fields=("country", "commodity"), condition=Q(commodity__isnull=False),
                                    name="uniq_inventory_policy_country_commodity"),
            models.CheckConstraint(
                condition=Q(watch_days_of_stock__isnull=True)
                | Q(critical_days_of_stock__isnull=True)
                | Q(watch_days_of_stock__gte=F("critical_days_of_stock")),
                name="inventory_policy_stock_thresholds_valid",
            ),
        ]


class InventoryBatch(UUIDTimestampedModel):
    class StorageCondition(models.TextChoices):
        COMPLIANT = "COMPLIANT", "Compliant"
        COMPROMISED = "COMPROMISED", "Compromised"
        UNKNOWN = "UNKNOWN", "Unknown"

    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="inventory_batches")
    commodity = models.ForeignKey(Commodity, on_delete=models.PROTECT, related_name="inventory_batches")
    lot_number = models.CharField(max_length=120)
    quantity_received = models.DecimalField(max_digits=18, decimal_places=3, default=Decimal("0"))
    on_hand_quantity = models.DecimalField(max_digits=18, decimal_places=3, default=Decimal("0"))
    reserved_quantity = models.DecimalField(max_digits=18, decimal_places=3, default=Decimal("0"))
    unit = models.CharField(max_length=32)
    manufacturing_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    storage_condition = models.CharField(
        max_length=16, choices=StorageCondition.choices, default=StorageCondition.UNKNOWN
    )
    storage_requirement = models.ForeignKey(
        StorageRequirement, null=True, blank=True, on_delete=models.PROTECT, related_name="inventory_batches"
    )
    supplier_reference = models.CharField(max_length=180, blank=True)
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", on_delete=models.PROTECT, related_name="inventory_batches"
    )
    source = models.ForeignKey(
        "provenance.DataSource", null=True, blank=True, on_delete=models.PROTECT, related_name="inventory_batches"
    )
    last_verified_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("expiry_date", "created_at")
        indexes = [
            models.Index(fields=("facility", "commodity", "expiry_date")),
            models.Index(fields=("storage_condition", "expiry_date")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("facility", "commodity", "lot_number"), name="uniq_inventory_facility_commodity_lot"
            ),
            models.CheckConstraint(condition=Q(quantity_received__gte=0), name="inventory_received_nonnegative"),
            models.CheckConstraint(condition=Q(on_hand_quantity__gte=0), name="inventory_on_hand_nonnegative"),
            models.CheckConstraint(condition=Q(reserved_quantity__gte=0), name="inventory_reserved_nonnegative"),
            models.CheckConstraint(
                condition=Q(reserved_quantity__lte=F("on_hand_quantity")), name="inventory_reserved_lte_on_hand"
            ),
            models.CheckConstraint(
                condition=Q(expiry_date__isnull=True)
                | Q(manufacturing_date__isnull=True)
                | Q(expiry_date__gte=F("manufacturing_date")),
                name="inventory_batch_dates_valid",
            ),
        ]

    @property
    def available_quantity(self):
        return self.on_hand_quantity - self.reserved_quantity

    def clean(self):
        super().clean()
        errors = {}
        if self.reserved_quantity > self.on_hand_quantity:
            errors["reserved_quantity"] = "Reserved quantity cannot exceed on-hand quantity."
        if self.facility_id and self.facility.administrative_area_id:
            if self.facility.administrative_area.country_id != self.facility.country_id:
                errors["facility"] = "Facility administrative area must belong to the facility country."
        if self.source_id and self.provenance_id and self.provenance.source_id:
            if self.source_id != self.provenance.source_id:
                errors["source"] = "Source must match the provenance source when both are provided."
        if self.storage_requirement_id and self.storage_requirement.commodity_id != self.commodity_id:
            errors["storage_requirement"] = "Storage requirement must belong to this commodity."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.facility} / {self.commodity} / {self.lot_number}"


class StockMovement(UUIDTimestampedModel):
    class MovementType(models.TextChoices):
        RECEIPT = "RECEIPT", "Receipt"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        ISSUE = "ISSUE", "Issue"
        RESERVATION = "RESERVATION", "Reservation"
        RELEASE = "RELEASE", "Reservation release"
        TRANSFER_IN = "TRANSFER_IN", "Transfer in"
        TRANSFER_OUT = "TRANSFER_OUT", "Transfer out"

    batch = models.ForeignKey(InventoryBatch, on_delete=models.PROTECT, related_name="movements")
    movement_type = models.CharField(max_length=16, choices=MovementType.choices)
    on_hand_delta = models.DecimalField(max_digits=18, decimal_places=3)
    reserved_delta = models.DecimalField(max_digits=18, decimal_places=3, default=Decimal("0"))
    unit = models.CharField(max_length=32)
    occurred_at = models.DateTimeField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    reference_type = models.CharField(max_length=80, blank=True)
    reference_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=240, blank=True)
    actor = models.ForeignKey(
        "identity.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="stock_movements"
    )
    source = models.ForeignKey(
        "provenance.DataSource", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_movements"
    )
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", on_delete=models.PROTECT, related_name="stock_movements"
    )
    idempotency_key = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ("-occurred_at", "-created_at")
        indexes = [models.Index(fields=("batch", "occurred_at"))]
        constraints = [
            models.UniqueConstraint(
                fields=("batch", "idempotency_key"),
                condition=Q(idempotency_key__isnull=False),
                name="uniq_movement_batch_idempotency_key",
            ),
            models.CheckConstraint(
                condition=~(Q(on_hand_delta=0) & Q(reserved_delta=0)), name="stock_movement_has_delta"
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Stock movement history is append-only; record a correcting movement instead.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Stock movement history is append-only.")


class StockSnapshot(UUIDTimestampedModel):
    batch = models.ForeignKey(InventoryBatch, on_delete=models.PROTECT, related_name="snapshots")
    on_hand_quantity = models.DecimalField(max_digits=18, decimal_places=3)
    reserved_quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit = models.CharField(max_length=32)
    captured_at = models.DateTimeField()
    source = models.ForeignKey(
        "provenance.DataSource", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_snapshots"
    )
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", on_delete=models.PROTECT, related_name="stock_snapshots"
    )

    class Meta:
        ordering = ("-captured_at",)
        indexes = [models.Index(fields=("batch", "captured_at"))]
        constraints = [
            models.CheckConstraint(condition=Q(on_hand_quantity__gte=0), name="snapshot_on_hand_nonnegative"),
            models.CheckConstraint(condition=Q(reserved_quantity__gte=0), name="snapshot_reserved_nonnegative"),
            models.CheckConstraint(
                condition=Q(reserved_quantity__lte=F("on_hand_quantity")), name="snapshot_reserved_lte_on_hand"
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Stock snapshots are immutable; create a new snapshot instead.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Stock snapshots are immutable.")


class ConsumptionObservation(UUIDTimestampedModel):
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="consumption_observations")
    commodity = models.ForeignKey(Commodity, on_delete=models.PROTECT, related_name="consumption_observations")
    interval_start = models.DateField()
    interval_end = models.DateField()
    quantity_consumed = models.DecimalField(max_digits=18, decimal_places=3)
    unit = models.CharField(max_length=32)
    provenance = models.ForeignKey(
        "provenance.ProvenanceRecord", on_delete=models.PROTECT, related_name="consumption_observations"
    )

    class Meta:
        ordering = ("interval_start",)
        indexes = [models.Index(fields=("facility", "commodity", "interval_start", "interval_end"))]
        constraints = [
            models.CheckConstraint(condition=Q(interval_end__gt=F("interval_start")), name="consumption_interval_valid"),
            models.CheckConstraint(condition=Q(quantity_consumed__gte=0), name="consumption_nonnegative"),
        ]

    def clean(self):
        if self.facility_id and self.commodity_id and self.unit and self.unit != self.commodity.unit_of_measure:
            raise ValidationError({"unit": "Consumption unit must match the commodity base unit."})
