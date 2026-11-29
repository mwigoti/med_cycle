from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from common.models import UUIDTimestampedModel
from engines.optimisation import MODEL_VERSION, OBJECTIVE_METHOD


class CountryTransferPolicy(UUIDTimestampedModel):
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="transfer_policies")
    commodity = models.ForeignKey("inventory.Commodity", null=True, blank=True, on_delete=models.PROTECT,
                                  related_name="transfer_policies")
    allow_in_country_transfers = models.BooleanField(default=False)
    allow_cross_admin_area = models.BooleanField(default=False)
    source_safety_stock_days = models.PositiveSmallIntegerField(default=30)
    destination_target_stock_days = models.PositiveSmallIntegerField(default=30)
    minimum_remaining_shelf_life_days = models.PositiveSmallIntegerField(default=30)
    expiry_risk_window_days = models.PositiveSmallIntegerField(default=90)
    receiving_capacity_max_age_days = models.PositiveSmallIntegerField(default=90)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("country__code", "commodity__code")
        constraints = [
            models.UniqueConstraint(fields=("country",), condition=Q(commodity__isnull=True),
                                    name="uniq_transfer_policy_country_default"),
            models.UniqueConstraint(fields=("country", "commodity"), condition=Q(commodity__isnull=False),
                                    name="uniq_transfer_policy_country_commodity"),
        ]

    def clean(self):
        if self.commodity_id and self.commodity.transfer_policies.filter(country_id=self.country_id).exclude(
            pk=self.pk
        ).exists():
            raise ValidationError({"commodity": "A country can have only one policy per commodity."})


class RouteEstimate(UUIDTimestampedModel):
    """Sourced route estimate; no synthetic distance is inferred by the optimizer."""

    origin = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="routes_from")
    destination = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="routes_to")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="route_estimates")
    distance_km = models.DecimalField(max_digits=12, decimal_places=3)
    travel_time_minutes = models.PositiveIntegerField()
    transport_cost_per_unit = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    currency_code = models.CharField(max_length=3, blank=True)
    transport_capacity = models.DecimalField(max_digits=18, decimal_places=3)
    capacity_unit = models.CharField(max_length=32)
    supports_cold_chain = models.BooleanField(default=False)
    supports_frozen = models.BooleanField(default=False)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    method = models.CharField(max_length=80)
    network_version = models.CharField(max_length=100, blank=True)
    travel_time_method = models.CharField(max_length=80, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="route_estimates")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("origin", "destination", "-valid_from", "-created_at")
        indexes = [models.Index(fields=("origin", "destination", "commodity", "valid_from", "valid_to"))]
        constraints = [
            models.CheckConstraint(condition=~Q(origin_id=models.F("destination_id")),
                                   name="route_origin_differs_destination"),
            models.CheckConstraint(condition=Q(distance_km__gte=0), name="route_distance_nonnegative"),
            models.CheckConstraint(condition=Q(transport_capacity__gt=0), name="route_capacity_positive"),
            models.CheckConstraint(condition=Q(transport_cost_per_unit__isnull=True) |
                                   Q(transport_cost_per_unit__gte=0), name="route_cost_nonnegative"),
            models.CheckConstraint(condition=Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                                   name="route_valid_dates_ordered"),
        ]

    def clean(self):
        errors = {}
        if self.origin_id and self.destination_id and self.origin.country_id != self.destination.country_id:
            errors["destination"] = "Transfers are restricted to facilities in the same country."
        if self.origin_id and self.commodity_id and self.capacity_unit != self.commodity.unit_of_measure:
            errors["capacity_unit"] = "Route capacity must use the commodity's base unit."
        if self.transport_cost_per_unit is not None and self.currency_code and self.origin.country_id:
            if self.currency_code != self.origin.country.currency_code:
                errors["currency_code"] = "Route cost currency must match the country currency."
        if self.transport_cost_per_unit is not None and not self.currency_code:
            errors["currency_code"] = "A route cost requires an explicit currency code."
        if errors:
            raise ValidationError(errors)


class InventoryCommitment(UUIDTimestampedModel):
    """Externally or operationally recorded stock commitments used to reduce free supply/need."""

    class Direction(models.TextChoices):
        OUTBOUND = "OUTBOUND", "Outbound"
        INBOUND = "INBOUND", "Inbound"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FULFILLED = "FULFILLED", "Fulfilled"
        CANCELLED = "CANCELLED", "Cancelled"

    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="stock_commitments")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="stock_commitments")
    batch = models.ForeignKey("inventory.InventoryBatch", null=True, blank=True, on_delete=models.PROTECT,
                              related_name="optimisation_commitments")
    direction = models.CharField(max_length=8, choices=Direction.choices)
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit = models.CharField(max_length=32)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    due_date = models.DateField(null=True, blank=True)
    reference = models.CharField(max_length=180, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="inventory_commitments")

    class Meta:
        indexes = [models.Index(fields=("facility", "commodity", "direction", "status"))]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="inventory_commitment_positive"),
            models.CheckConstraint(condition=Q(direction="INBOUND") | Q(batch__isnull=False),
                                   name="outbound_commitment_batch_required"),
        ]

    def clean(self):
        if self.unit and self.commodity_id and self.unit != self.commodity.unit_of_measure:
            raise ValidationError({"unit": "Commitment unit must match the commodity's base unit."})
        if self.batch_id and (self.batch.facility_id != self.facility_id or
                              self.batch.commodity_id != self.commodity_id):
            raise ValidationError({"batch": "Committed batch must match its facility and commodity."})


class OptimisationRun(UUIDTimestampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="optimisation_runs")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="optimisation_runs")
    administrative_area_scope = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                                   on_delete=models.PROTECT, related_name="optimisation_runs")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="optimisation_runs")
    as_of = models.DateField()
    planning_horizon_days = models.PositiveSmallIntegerField(default=30)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    solver_status = models.CharField(max_length=20, blank=True)
    model_version = models.CharField(max_length=80, default=MODEL_VERSION)
    objective_method = models.CharField(max_length=240, default=OBJECTIVE_METHOD)
    assumptions = models.JSONField(default=dict, blank=True)
    input_snapshot = models.JSONField(default=dict, blank=True)
    input_summary = models.JSONField(default=dict, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    comparison = models.JSONField(default=dict, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    task_id = models.CharField(max_length=180, blank=True)
    generated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "commodity", "status", "as_of"))]
        constraints = [models.CheckConstraint(condition=Q(planning_horizon_days__gte=1) &
                                               Q(planning_horizon_days__lte=365),
                                               name="optimisation_horizon_1_365")]

    def clean(self):
        errors = {}
        if self.administrative_area_scope_id and self.administrative_area_scope.country_id != self.country_id:
            errors["administrative_area_scope"] = "Area scope must belong to the run country."
        if errors:
            raise ValidationError(errors)


class Recommendation(UUIDTimestampedModel):
    """Immutable advisory candidate. This model has no approval or execution transition."""

    run = models.ForeignKey(OptimisationRun, on_delete=models.CASCADE, related_name="recommendations")
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="recommendations")
    source_facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT,
                                        related_name="outbound_recommendations")
    destination_facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT,
                                             related_name="inbound_recommendations")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="recommendations")
    batch = models.ForeignKey("inventory.InventoryBatch", on_delete=models.PROTECT, related_name="recommendations")
    route_estimate = models.ForeignKey(RouteEstimate, on_delete=models.PROTECT, related_name="recommendations")
    recommended_quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit = models.CharField(max_length=32)
    source_surplus = models.DecimalField(max_digits=18, decimal_places=3)
    destination_demand = models.DecimalField(max_digits=18, decimal_places=3)
    travel_distance_km = models.DecimalField(max_digits=12, decimal_places=3)
    travel_time_minutes = models.PositiveIntegerField()
    estimated_transport_cost = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    currency_code = models.CharField(max_length=3, blank=True)
    days_until_expiry = models.IntegerField(null=True, blank=True)
    expiry_assessment = models.CharField(max_length=40)
    storage_assessment = models.CharField(max_length=40)
    cold_chain_assessment = models.CharField(max_length=40)
    constraints_passed = models.JSONField(default=list)
    constraints_failed = models.JSONField(default=list)
    expected_shortage_coverage = models.DecimalField(max_digits=18, decimal_places=3)
    explanation = models.TextField()
    model_version = models.CharField(max_length=80, default=MODEL_VERSION)
    advisory_only = models.BooleanField(default=True, editable=False)

    class Meta:
        ordering = ("-expected_shortage_coverage", "travel_distance_km")
        indexes = [models.Index(fields=("country", "commodity", "source_facility", "destination_facility"))]
        constraints = [
            models.CheckConstraint(condition=Q(recommended_quantity__gt=0), name="recommendation_quantity_positive"),
            models.CheckConstraint(condition=Q(source_surplus__gte=0), name="recommendation_surplus_nonnegative"),
            models.CheckConstraint(condition=Q(destination_demand__gte=0), name="recommendation_demand_nonnegative"),
            models.UniqueConstraint(fields=("run", "batch", "destination_facility"),
                                    name="uniq_run_batch_destination_recommendation"),
        ]

    def clean(self):
        if not self.advisory_only:
            raise ValidationError({"advisory_only": "Optimisation recommendations must remain advisory."})
        if self.constraints_failed:
            raise ValidationError({"constraints_failed": "Recommendations cannot include failed hard constraints."})
        if self.source_facility_id and self.destination_facility_id:
            if self.source_facility.country_id != self.destination_facility.country_id:
                raise ValidationError("Recommendation facilities must be in the same country.")
