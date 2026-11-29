from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from common.models import UUIDTimestampedModel
from engines.prioritisation import DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, MODEL_VERSION


def default_weight_configuration():
    return dict(DEFAULT_WEIGHTS)


def default_threshold_configuration():
    return dict(DEFAULT_THRESHOLDS)


class DiseaseCommodityRelevance(UUIDTimestampedModel):
    disease = models.ForeignKey("surveillance.Disease", on_delete=models.PROTECT, related_name="commodity_relevance")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="disease_relevance")
    relevance_weight = models.DecimalField(max_digits=5, decimal_places=4, default=1)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="disease_commodity_relevance")
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("disease", "commodity"), name="uniq_disease_commodity_relevance"),
            models.CheckConstraint(condition=Q(relevance_weight__gte=0) & Q(relevance_weight__lte=1),
                                   name="disease_commodity_relevance_0_1"),
        ]


class PopulationVulnerability(UUIDTimestampedModel):
    administrative_area = models.ForeignKey("geography.AdministrativeArea", on_delete=models.PROTECT,
                                             related_name="vulnerability_observations")
    observed_on = models.DateField()
    vulnerability_index = models.DecimalField(max_digits=5, decimal_places=4)
    confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="vulnerability_observations")
    quality_warnings = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ("-observed_on",)
        indexes = [models.Index(fields=("administrative_area", "observed_on"))]
        constraints = [
            models.CheckConstraint(condition=Q(vulnerability_index__gte=0) & Q(vulnerability_index__lte=1),
                                   name="population_vulnerability_0_1"),
            models.CheckConstraint(condition=Q(confidence__isnull=True) | (Q(confidence__gte=0) & Q(confidence__lte=1)),
                                   name="population_vulnerability_confidence_0_1"),
            models.UniqueConstraint(fields=("administrative_area", "observed_on", "provenance"),
                                    name="uniq_area_vulnerability_observed_source"),
        ]


class PriorityRun(UUIDTimestampedModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    class ScopeType(models.TextChoices):
        FACILITY = "FACILITY", "Facilities"
        ADMIN_AREA = "ADMIN_AREA", "Administrative areas"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="priority_runs")
    commodity = models.ForeignKey("inventory.Commodity", on_delete=models.PROTECT, related_name="priority_runs")
    reporting_period = models.ForeignKey("surveillance.ReportingPeriod", on_delete=models.PROTECT,
                                         related_name="priority_runs")
    scope_type = models.CharField(max_length=12, choices=ScopeType.choices, default=ScopeType.FACILITY)
    administrative_area_scope = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                                   on_delete=models.PROTECT, related_name="priority_runs")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="priority_runs")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    model_version = models.CharField(max_length=80, default=MODEL_VERSION)
    methodology = models.CharField(max_length=120, default="PROVISIONAL_GHRPI_V1")
    weight_configuration = models.JSONField(default=default_weight_configuration)
    classification_thresholds = models.JSONField(default=default_threshold_configuration)
    provisional_weights = models.BooleanField(default=True)
    normalisation_method = models.CharField(max_length=80, default="P10_P90_COUNTRY_COMMODITY_COHORT_CLAMP_0_1")
    generated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    task_id = models.CharField(max_length=180, blank=True)
    input_summary = models.JSONField(default=dict, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    error_code = models.CharField(max_length=80, blank=True)
    error_message = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "commodity", "reporting_period", "scope_type", "status"))]

    def clean(self):
        errors = {}
        if self.reporting_period_id and self.reporting_period.country_id != self.country_id:
            errors["reporting_period"] = "Reporting period must belong to the priority run country."
        if self.administrative_area_scope_id and self.administrative_area_scope.country_id != self.country_id:
            errors["administrative_area_scope"] = "Area scope must belong to the priority run country."
        if errors:
            raise ValidationError(errors)


class PriorityScore(UUIDTimestampedModel):
    class TargetType(models.TextChoices):
        FACILITY = "FACILITY", "Facility"
        ADMIN_AREA = "ADMIN_AREA", "Administrative area"

    class Classification(models.TextChoices):
        HIGH = "HIGH", "High"
        ELEVATED = "ELEVATED", "Elevated"
        MODERATE = "MODERATE", "Moderate"
        LOW = "LOW", "Low"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    run = models.ForeignKey(PriorityRun, on_delete=models.CASCADE, related_name="scores")
    target_type = models.CharField(max_length=12, choices=TargetType.choices)
    facility = models.ForeignKey("facilities.Facility", null=True, blank=True, on_delete=models.PROTECT,
                                 related_name="priority_scores")
    administrative_area = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                             on_delete=models.PROTECT, related_name="priority_scores")
    priority_score = models.DecimalField(max_digits=7, decimal_places=6, null=True, blank=True)
    classification = models.CharField(max_length=12, choices=Classification.choices)
    indicator_contributions = models.JSONField(default=dict)
    data_completeness = models.DecimalField(max_digits=5, decimal_places=4)
    confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    confidence_method = models.CharField(max_length=100, blank=True)
    context = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField()

    class Meta:
        ordering = ("-priority_score", "facility__name", "administrative_area__name")
        indexes = [models.Index(fields=("run", "classification", "priority_score"))]
        constraints = [
            models.CheckConstraint(condition=Q(priority_score__isnull=True) |
                                   (Q(priority_score__gte=0) & Q(priority_score__lte=1)),
                                   name="priority_score_0_1"),
            models.CheckConstraint(condition=Q(data_completeness__gte=0) & Q(data_completeness__lte=1),
                                   name="priority_completeness_0_1"),
            models.CheckConstraint(condition=Q(confidence__isnull=True) |
                                   (Q(confidence__gte=0) & Q(confidence__lte=1)),
                                   name="priority_confidence_0_1"),
            models.CheckConstraint(
                condition=(Q(target_type="FACILITY", facility__isnull=False, administrative_area__isnull=True)
                           | Q(target_type="ADMIN_AREA", facility__isnull=True, administrative_area__isnull=False)),
                name="priority_score_target_matches_type",
            ),
            models.UniqueConstraint(fields=("run", "facility"), condition=Q(facility__isnull=False),
                                    name="uniq_priority_run_facility"),
            models.UniqueConstraint(fields=("run", "administrative_area"),
                                    condition=Q(administrative_area__isnull=False),
                                    name="uniq_priority_run_area"),
        ]
