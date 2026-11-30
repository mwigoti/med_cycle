import uuid

from django.contrib.gis.db import models
from django.core.exceptions import ValidationError
from django.db.models import Q

from common.models import UUIDTimestampedModel


class RouteAssessment(UUIDTimestampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    class Method(models.TextChoices):
        OSRM = "OSRM", "Road network routing"
        STRAIGHT_LINE = "STRAIGHT_LINE_APPROX", "Straight-line approximation"

    class IsolationRisk(models.TextChoices):
        NOT_ASSESSED = "NOT_ASSESSED", "Not assessed"
        POTENTIAL = "POTENTIAL", "Potential isolation"
        NOT_INDICATED = "NOT_INDICATED", "Isolation not indicated by assessed alternatives"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="route_assessments")
    origin = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="route_assessments_from")
    destination = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT,
                                    related_name="route_assessments_to")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="route_assessments")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    method = models.CharField(max_length=32, choices=Method.choices, blank=True)
    isolation_risk = models.CharField(max_length=16, choices=IsolationRisk.choices,
                                      default=IsolationRisk.NOT_ASSESSED)
    profile = models.CharField(max_length=40, blank=True)
    alternative_count = models.PositiveSmallIntegerField(default=2)
    allow_straight_line_approximation = models.BooleanField(default=False)
    selected_route = models.ForeignKey("logistics.TransportRoute", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="selected_for_assessments")
    task_id = models.CharField(max_length=180, blank=True)
    provider_version = models.CharField(max_length=100, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.CharField(max_length=400, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "origin", "destination", "status"))]
        constraints = [
            models.CheckConstraint(condition=~Q(origin_id=models.F("destination_id")),
                                   name="route_assessment_distinct_facilities"),
            models.CheckConstraint(condition=Q(alternative_count__lte=5), name="route_alternatives_max_five"),
        ]

    def clean(self):
        if self.origin_id and self.destination_id:
            if self.origin.country_id != self.destination.country_id or self.country_id != self.origin.country_id:
                raise ValidationError("Origin, destination and assessment country must match.")


class TransportRoute(UUIDTimestampedModel):
    class Accessibility(models.TextChoices):
        ACCESSIBLE = "ACCESSIBLE", "Accessible"
        BLOCKED = "BLOCKED", "Blocked by confirmed disruption"
        UNKNOWN = "UNKNOWN", "Accessibility unknown"

    assessment = models.ForeignKey(RouteAssessment, on_delete=models.CASCADE, related_name="routes")
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="transport_routes")
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="transport_routes", null=True, blank=True)
    origin = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="transport_routes_from")
    destination = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT,
                                    related_name="transport_routes_to")
    rank = models.PositiveSmallIntegerField()
    profile = models.CharField(max_length=40, default="driving")
    transport_mode = models.CharField(max_length=40, default="ROAD")
    geometry = models.LineStringField(srid=4326, null=True, blank=True)
    distance_km = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    estimated_travel_time_minutes = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    method = models.CharField(max_length=32, choices=RouteAssessment.Method.choices)
    accessibility = models.CharField(max_length=16, choices=Accessibility.choices, default=Accessibility.UNKNOWN)
    is_selected = models.BooleanField(default=False)
    network_weight = models.DecimalField(max_digits=16, decimal_places=4, null=True, blank=True)
    assessment_metadata = models.JSONField(default=dict, blank=True)
    assessed_at = models.DateTimeField()

    class Meta:
        ordering = ("rank",)
        constraints = [
            models.UniqueConstraint(fields=("assessment", "rank"), name="uniq_assessment_route_rank"),
            models.CheckConstraint(condition=Q(distance_km__isnull=True) | Q(distance_km__gte=0),
                                   name="transport_route_distance_nonnegative"),
            models.CheckConstraint(condition=Q(estimated_travel_time_minutes__isnull=True) |
                                   Q(estimated_travel_time_minutes__gte=0), name="transport_route_time_nonnegative"),
        ]

    @property
    def is_approximate(self):
        return self.method == RouteAssessment.Method.STRAIGHT_LINE


class RouteSegment(UUIDTimestampedModel):
    route = models.ForeignKey(TransportRoute, on_delete=models.CASCADE, related_name="segments")
    sequence = models.PositiveIntegerField()
    geometry = models.LineStringField(srid=4326)
    distance_m = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    duration_seconds = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    road_class = models.CharField(max_length=60, blank=True)
    name = models.CharField(max_length=180, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("sequence",)
        constraints = [models.UniqueConstraint(fields=("route", "sequence"), name="uniq_route_segment_sequence")]


class RoadDisruption(UUIDTimestampedModel):
    class Kind(models.TextChoices):
        ROAD_CLOSURE = "ROAD_CLOSURE", "Road closure"
        BRIDGE_INACCESSIBLE = "BRIDGE_INACCESSIBLE", "Inaccessible bridge"
        WEATHER_DISRUPTION = "WEATHER_DISRUPTION", "Weather-related disruption"
        FLOOD_EXPOSURE = "FLOOD_EXPOSURE", "Flood exposure"
        FLOOD_DISRUPTION = "FLOOD_DISRUPTION", "Flood-related road disruption"
        OTHER = "OTHER", "Other"

    class Verification(models.TextChoices):
        REPORTED = "REPORTED", "Reported"
        CONFIRMED = "CONFIRMED", "Confirmed"
        REJECTED = "REJECTED", "Rejected"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="road_disruptions")
    administrative_area = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                            on_delete=models.PROTECT, related_name="road_disruptions")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    verification = models.CharField(max_length=12, choices=Verification.choices, default=Verification.REPORTED)
    geometry = models.GeometryField(srid=4326)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    reported_at = models.DateTimeField()
    source_reference = models.CharField(max_length=180, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="road_disruptions")
    reported_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="road_disruptions")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("-starts_at",)
        indexes = [models.Index(fields=("country", "kind", "verification", "is_active")),
                   models.Index(fields=("starts_at", "ends_at"))]

    @property
    def is_hazard_exposure(self):
        return self.kind == self.Kind.FLOOD_EXPOSURE

    @property
    def is_confirmed_disruption(self):
        return (self.verification == self.Verification.CONFIRMED and
                self.kind != self.Kind.FLOOD_EXPOSURE)

    def clean(self):
        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            raise ValidationError({"administrative_area": "Area must belong to the disruption country."})
        if self.ends_at and self.ends_at < self.starts_at:
            raise ValidationError({"ends_at": "Disruption end must not precede its start."})


class RoadDisruptionReviewRecord(UUIDTimestampedModel):
    disruption = models.ForeignKey(RoadDisruption, on_delete=models.PROTECT, related_name="reviews")
    actor = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="road_disruption_reviews")
    previous_verification = models.CharField(max_length=12, choices=RoadDisruption.Verification.choices)
    new_verification = models.CharField(max_length=12, choices=RoadDisruption.Verification.choices)
    reason = models.TextField()

    class Meta:
        ordering = ("created_at",)

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Road disruption review history is append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Road disruption review history is append-only.")


class TransportCapacity(UUIDTimestampedModel):
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="transport_capacities")
    organization = models.ForeignKey("identity.Organization", null=True, blank=True,
                                     on_delete=models.PROTECT, related_name="transport_capacities")
    transport_mode = models.CharField(max_length=40, default="ROAD")
    vehicle_type = models.CharField(max_length=80)
    capacity_quantity = models.DecimalField(max_digits=16, decimal_places=3)
    capacity_unit = models.CharField(max_length=32)
    vehicle_count = models.PositiveSmallIntegerField(default=1)
    supports_cold_chain = models.BooleanField(default=False)
    supports_frozen = models.BooleanField(default=False)
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField(null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="transport_capacities")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("country__code", "vehicle_type")
        constraints = [
            models.CheckConstraint(condition=Q(capacity_quantity__gt=0), name="transport_capacity_positive"),
            models.CheckConstraint(condition=Q(vehicle_count__gt=0), name="transport_vehicle_count_positive"),
            models.CheckConstraint(condition=Q(valid_to__isnull=True) | Q(valid_to__gte=models.F("valid_from")),
                                   name="transport_capacity_dates_valid"),
        ]


class LogisticsConstraint(UUIDTimestampedModel):
    class Kind(models.TextChoices):
        TRANSFER_PERMISSION = "TRANSFER_PERMISSION", "Country transfer permission"
        BORDER_RESTRICTION = "BORDER_RESTRICTION", "Border restriction"
        STORAGE = "STORAGE", "Storage constraint"
        COLD_CHAIN = "COLD_CHAIN", "Cold-chain constraint"
        VEHICLE_CAPACITY = "VEHICLE_CAPACITY", "Vehicle capacity constraint"
        OPERATIONAL_WINDOW = "OPERATIONAL_WINDOW", "Operational time window"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="logistics_constraints")
    kind = models.CharField(max_length=32, choices=Kind.choices)
    code = models.CharField(max_length=80)
    description = models.CharField(max_length=300)
    applies_to = models.JSONField(default=dict, blank=True)
    effective_from = models.DateTimeField()
    effective_to = models.DateTimeField(null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="logistics_constraints")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("country__code", "kind", "code")
        constraints = [
            models.UniqueConstraint(fields=("country", "code", "effective_from"),
                                    name="uniq_logistics_constraint_effective"),
            models.CheckConstraint(condition=Q(effective_to__isnull=True) |
                                   Q(effective_to__gte=models.F("effective_from")),
                                   name="logistics_constraint_dates_valid"),
        ]


class TransferOrder(UUIDTimestampedModel):
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PENDING_APPROVAL = "PENDING_APPROVAL", "Pending approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        PREPARING = "PREPARING", "Preparing"
        IN_TRANSIT = "IN_TRANSIT", "In transit"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="transfer_orders")
    recommendation = models.OneToOneField("optimisation.Recommendation", on_delete=models.PROTECT,
                                          related_name="transfer_order")
    route = models.ForeignKey(TransportRoute, null=True, blank=True, on_delete=models.PROTECT,
                              related_name="transfer_orders")
    origin = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="transfer_orders_out")
    destination = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT,
                                    related_name="transfer_orders_in")
    created_by = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="created_transfer_orders")
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.DRAFT)
    idempotency_key = models.UUIDField(default=uuid.uuid4)
    assumptions_snapshot = models.JSONField(default=dict, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "status", "created_at"))]
        constraints = [models.UniqueConstraint(fields=("created_by", "idempotency_key"),
                                                name="uniq_transfer_creator_idempotency")]

    def clean(self):
        if self.origin_id and self.destination_id and self.origin.country_id != self.destination.country_id:
            raise ValidationError("Transfer facilities must belong to the same country.")
        if self.country_id and self.origin_id and self.origin.country_id != self.country_id:
            raise ValidationError("Transfer country must match its facilities.")
        if self.route_id and (self.route.origin_id != self.origin_id or self.route.destination_id != self.destination_id):
            raise ValidationError("Transfer route must match the order origin and destination.")


class TransferItem(UUIDTimestampedModel):
    order = models.ForeignKey(TransferOrder, on_delete=models.PROTECT, related_name="items")
    recommendation = models.ForeignKey("optimisation.Recommendation", on_delete=models.PROTECT,
                                       related_name="transfer_items")
    batch = models.ForeignKey("inventory.InventoryBatch", on_delete=models.PROTECT, related_name="transfer_items")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="transfer_items")
    requested_quantity = models.DecimalField(max_digits=18, decimal_places=3)
    approved_quantity = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    dispatched_quantity = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    received_quantity = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    discrepancy_quantity = models.DecimalField(max_digits=18, decimal_places=3, null=True, blank=True)
    unit = models.CharField(max_length=32)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("order", "recommendation"), name="uniq_transfer_recommendation_item"),
            models.CheckConstraint(condition=Q(requested_quantity__gt=0), name="transfer_item_requested_positive"),
            models.CheckConstraint(condition=Q(approved_quantity__isnull=True) | Q(approved_quantity__gt=0),
                                   name="transfer_item_approved_positive"),
            models.CheckConstraint(condition=Q(dispatched_quantity__isnull=True) | Q(dispatched_quantity__gt=0),
                                   name="transfer_item_dispatched_positive"),
            models.CheckConstraint(condition=Q(received_quantity__isnull=True) | Q(received_quantity__gte=0),
                                   name="transfer_item_received_nonnegative"),
        ]


class ApprovalRecord(UUIDTimestampedModel):
    class Decision(models.TextChoices):
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    order = models.ForeignKey(TransferOrder, on_delete=models.PROTECT, related_name="approval_records")
    decision = models.CharField(max_length=8, choices=Decision.choices)
    actor = models.ForeignKey("identity.User", on_delete=models.PROTECT, related_name="transfer_decisions")
    reason = models.TextField()
    reviewed_assumptions = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=80, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("order",), name="uniq_transfer_approval_decision")]


class TransferEvent(UUIDTimestampedModel):
    order = models.ForeignKey(TransferOrder, on_delete=models.PROTECT, related_name="events")
    actor = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="transfer_events")
    event_type = models.CharField(max_length=40)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=80, blank=True)
    idempotency_key = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(fields=("order", "idempotency_key"),
                                                condition=Q(idempotency_key__isnull=False),
                                                name="uniq_transfer_event_idempotency")]

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("Transfer events are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Transfer events are append-only.")
