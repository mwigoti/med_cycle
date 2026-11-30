from django.db import models
from django.db.models import Q

from common.models import UUIDTimestampedModel


class SimulationRun(UUIDTimestampedModel):
    class ScenarioType(models.TextChoices):
        DISEASE_DEMAND = "DISEASE_DEMAND", "Disease demand increase"
        ROUTE_INACCESSIBLE = "ROUTE_INACCESSIBLE", "Main transport route inaccessible"
        SUPPLIER_DELAY = "SUPPLIER_DELAY", "Supplier delivery delayed"
        COLD_CHAIN_FAILURE = "COLD_CHAIN_FAILURE", "Cold-chain capacity failure"
        UNEXPECTED_DEPLETION = "UNEXPECTED_DEPLETION", "Unexpected facility stock depletion"
        COMBINED = "COMBINED", "Combined disruptions"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="simulation_runs")
    administrative_area_scope = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                                   on_delete=models.PROTECT, related_name="simulation_runs")
    baseline_start = models.DateField()
    baseline_end = models.DateField()
    scenario_type = models.CharField(max_length=32, choices=ScenarioType.choices)
    scenario_parameters = models.JSONField(default=dict, blank=True)
    assumptions = models.JSONField(default=dict, blank=True)
    model_version = models.CharField(max_length=80, default="medcycle-simulation-v1")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="simulation_runs")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    input_snapshot = models.JSONField(default=dict, blank=True)
    results = models.JSONField(default=dict, blank=True)
    task_id = models.CharField(max_length=180, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("country", "status", "created_at"))]
        constraints = [models.CheckConstraint(condition=Q(baseline_end__gte=models.F("baseline_start")),
                                              name="simulation_baseline_dates_valid")]

    def clean(self):
        if self.administrative_area_scope_id and self.administrative_area_scope.country_id != self.country_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({"administrative_area_scope": "Area scope must belong to the run country."})
