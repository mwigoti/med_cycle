from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from common.models import UUIDTimestampedModel


class ForecastRun(UUIDTimestampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    class RequestedMethod(models.TextChoices):
        AUTO = "AUTO", "Automatic baseline/seasonal selection"
        MOVING_AVERAGE = "MOVING_AVERAGE", "Moving average"
        SEASONAL = "SEASONAL", "Optional seasonal baseline"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="forecast_runs")
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="forecast_runs")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="forecast_runs")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="forecast_runs")
    requested_method = models.CharField(max_length=20, choices=RequestedMethod.choices, default=RequestedMethod.AUTO)
    method = models.CharField(max_length=40, blank=True)
    model_version = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    horizon_days = models.PositiveSmallIntegerField()
    input_start_date = models.DateField(null=True, blank=True)
    input_end_date = models.DateField(null=True, blank=True)
    generated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    task_id = models.CharField(max_length=180, blank=True)
    input_summary = models.JSONField(default=dict, blank=True)
    quality_warnings = models.JSONField(default=list, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "facility", "commodity", "status", "created_at"))]
        constraints = [models.CheckConstraint(condition=Q(horizon_days__gte=1) & Q(horizon_days__lte=365),
                                              name="forecast_horizon_1_365")]

    def clean(self):
        errors = {}
        if self.facility_id and self.facility.country_id != self.country_id:
            errors["facility"] = "Facility must belong to the forecast country."
        if self.input_start_date and self.input_end_date and self.input_end_date < self.input_start_date:
            errors["input_end_date"] = "Input period end must not precede its start."
        if errors:
            raise ValidationError(errors)


class ForecastPoint(UUIDTimestampedModel):
    run = models.ForeignKey(ForecastRun, on_delete=models.CASCADE, related_name="points")
    target_date = models.DateField()
    forecast_quantity = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    lower_bound = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    upper_bound = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    unit = models.CharField(max_length=32)
    uncertainty_method = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ("target_date",)
        constraints = [
            models.UniqueConstraint(fields=("run", "target_date"), name="uniq_forecast_point_run_date"),
            models.CheckConstraint(condition=Q(forecast_quantity__isnull=True) | Q(forecast_quantity__gte=0),
                                   name="forecast_quantity_nonnegative"),
            models.CheckConstraint(condition=Q(lower_bound__isnull=True) | Q(lower_bound__gte=0),
                                   name="forecast_lower_nonnegative"),
            models.CheckConstraint(condition=Q(lower_bound__isnull=True) | Q(upper_bound__isnull=True) |
                                   Q(lower_bound__lte=F("upper_bound")), name="forecast_bounds_ordered"),
        ]


class StockoutPeriod(UUIDTimestampedModel):
    """Known stockout interval; `ends_on` is exclusive and null means ongoing."""
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="stockout_periods")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="stockout_periods")
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="stockout_periods")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("starts_on",)
        indexes = [models.Index(fields=("facility", "commodity", "starts_on", "ends_on"))]
        constraints = [models.CheckConstraint(condition=Q(ends_on__isnull=True) | Q(ends_on__gt=F("starts_on")),
                                              name="stockout_period_dates_valid")]


class PopulationContext(UUIDTimestampedModel):
    administrative_area = models.ForeignKey("geography.AdministrativeArea", on_delete=models.PROTECT,
                                             related_name="population_contexts")
    population = models.PositiveBigIntegerField()
    unit = models.CharField(max_length=32, default="people")
    observed_on = models.DateField()
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="population_contexts")
    quality = models.CharField(max_length=32, default="UNKNOWN")

    class Meta:
        ordering = ("-observed_on",)
        indexes = [models.Index(fields=("administrative_area", "observed_on"))]


class SupplierLeadTime(UUIDTimestampedModel):
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="supplier_lead_times")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="supplier_lead_times")
    supplier_reference = models.CharField(max_length=180, blank=True)
    lead_time_days = models.PositiveSmallIntegerField()
    observed_on = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="supplier_lead_times")

    class Meta:
        ordering = ("-observed_on",)
        indexes = [models.Index(fields=("facility", "commodity", "observed_on"))]
        constraints = [models.CheckConstraint(condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("observed_on")),
                                              name="supplier_lead_time_dates_valid")]


class CommodityPriceObservation(UUIDTimestampedModel):
    class VerificationStatus(models.TextChoices):
        VERIFIED = "VERIFIED", "Verified"
        UNVERIFIED = "UNVERIFIED", "Unverified"
        REJECTED = "REJECTED", "Rejected"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="commodity_prices")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="price_observations")
    unit_price = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=32)
    currency_code = models.CharField(max_length=3)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    verification_status = models.CharField(max_length=12, choices=VerificationStatus.choices,
                                           default=VerificationStatus.UNVERIFIED)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="commodity_price_observations")

    class Meta:
        ordering = ("-valid_from",)
        indexes = [models.Index(fields=("country", "commodity", "valid_from", "valid_to"))]
        constraints = [
            models.CheckConstraint(condition=Q(unit_price__gt=0), name="commodity_price_positive"),
            models.CheckConstraint(condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                                   name="commodity_price_dates_valid"),
        ]

    def clean(self):
        errors = {}
        if self.country_id and self.currency_code and self.country.currency_code != self.currency_code:
            errors["currency_code"] = "Price currency must match the configured country currency."
        if self.commodity_id and self.unit and self.commodity.unit_of_measure != self.unit:
            errors["unit"] = "Price unit must match the commodity base unit."
        if errors:
            raise ValidationError(errors)
