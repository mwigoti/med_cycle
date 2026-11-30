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
    country = models.ForeignKey("geography.Country", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="data_sources")
    dataset = models.CharField(max_length=120, blank=True)
    adapter_code = models.CharField(max_length=100, blank=True)
    source_url = models.URLField(max_length=500, blank=True)
    source_reference = models.CharField(max_length=240, blank=True)
    connection_config = models.JSONField(default=dict, blank=True,
                                         help_text="Non-secret settings; store environment variable names, never credentials.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def clean(self):
        from django.core.exceptions import ValidationError
        from urllib.parse import parse_qsl, urlsplit

        if not isinstance(self.connection_config, dict):
            raise ValidationError({"connection_config": "Connection configuration must be a JSON object."})
        def check_config(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    lower = str(key).lower()
                    credential_key = any(token in lower for token in ("token", "password", "secret", "api_key"))
                    if credential_key and (not lower.endswith(("_env", "_env_var")) or
                                           not isinstance(child, str) or not child.strip()):
                        raise ValidationError({"connection_config": "Store credential environment variable names, never secret values."})
                    check_config(child)
            elif isinstance(value, (list, tuple)):
                for child in value:
                    check_config(child)
        check_config(self.connection_config)
        if self.source_url:
            parsed = urlsplit(self.source_url)
            query_keys = {key.lower() for key, _ in parse_qsl(parsed.query, keep_blank_values=True)}
            if parsed.username or parsed.password or any(
                any(secret_word in key for secret_word in ("token", "password", "secret", "api_key", "access_key"))
                for key in query_keys
            ):
                raise ValidationError({"source_url": "Do not store credentials in source URLs; use environment variables."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class ProvenanceRecord(UUIDTimestampedModel):
    class Origin(models.TextChoices):
        SIMULATED = "SIMULATED", "Simulated"
        ESTIMATED = "ESTIMATED", "Estimated"
        VERIFIED = "VERIFIED", "Verified"
        PUBLIC_SOURCE = "PUBLIC_SOURCE", "Public source"
        PARTNER = "PARTNER", "Partner source"
        INTERNAL = "INTERNAL", "Internal source"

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
