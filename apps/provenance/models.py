from django.db import models

from common.models import UUIDTimestampedModel


class DataSource(UUIDTimestampedModel):
    class SourceType(models.TextChoices):
        SYNTHETIC = "SYNTHETIC", "Synthetic"
        PUBLIC = "PUBLIC", "Public source"
        PARTNER = "PARTNER", "Partner"
        INTERNAL = "INTERNAL", "Internal"

    name = models.CharField(max_length=180)
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    owner = models.CharField(max_length=180, blank=True)
    licence = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class ProvenanceRecord(UUIDTimestampedModel):
    class Origin(models.TextChoices):
        SIMULATED = "SIMULATED", "Simulated"
        ESTIMATED = "ESTIMATED", "Estimated"
        VERIFIED = "VERIFIED", "Verified"
        PUBLIC_SOURCE = "PUBLIC_SOURCE", "Public source"

    origin = models.CharField(max_length=20, choices=Origin.choices)
    source = models.ForeignKey(
        DataSource, null=True, blank=True, on_delete=models.PROTECT, related_name="provenance_records"
    )
    source_record_id = models.CharField(max_length=180, blank=True)
    dataset_version = models.CharField(max_length=100, blank=True)
    observed_at = models.DateTimeField(null=True, blank=True)
    quality = models.CharField(max_length=40, default="unknown")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("origin", "source", "observed_at"))]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.origin == self.Origin.SIMULATED and self.source_id:
            if self.source.source_type != DataSource.SourceType.SYNTHETIC:
                raise ValidationError({"source": "Simulated provenance must use a synthetic data source."})

    def __str__(self):
        return f"{self.origin}: {self.source_record_id or self.pk}"
