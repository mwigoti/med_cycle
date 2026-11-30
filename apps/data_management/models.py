import hashlib

from django.core.exceptions import ValidationError
from django.db import models

from common.models import UUIDTimestampedModel


class DataImport(UUIDTimestampedModel):
    class FileFormat(models.TextChoices):
        JSON = "JSON", "JSON"
        CSV = "CSV", "CSV"
        GEOJSON = "GEOJSON", "GeoJSON"
        GEOPACKAGE = "GEOPACKAGE", "GeoPackage"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS", "Completed with errors"
        FAILED = "FAILED", "Failed"

    source = models.ForeignKey("provenance.DataSource", on_delete=models.PROTECT, related_name="imports")
    provenance = models.ForeignKey("provenance.ProvenanceRecord", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="data_imports")
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="data_imports")
    administrative_area_scope = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
        on_delete=models.PROTECT, related_name="data_imports")
    requested_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="data_imports")
    dataset = models.CharField(max_length=120)
    source_reference = models.CharField(max_length=500, blank=True)
    imported_at = models.DateTimeField(auto_now_add=True)
    reporting_period_start = models.DateField(null=True, blank=True)
    reporting_period_end = models.DateField(null=True, blank=True)
    file_format = models.CharField(max_length=12, choices=FileFormat.choices)
    source_file = models.FileField(upload_to="data-imports/%Y/%m/", null=True, blank=True)
    file_sha256 = models.CharField(max_length=64, blank=True)
    source_crs = models.TextField(blank=True)
    target_crs = models.CharField(max_length=32, default="EPSG:4326")
    source_layer = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.PENDING)
    record_count = models.PositiveIntegerField(default=0)
    successful_records = models.PositiveIntegerField(default=0)
    rejected_records = models.PositiveIntegerField(default=0)
    validation_errors = models.JSONField(default=list, blank=True)
    task_id = models.CharField(max_length=180, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_message = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-imported_at",)
        indexes = [models.Index(fields=("country", "dataset", "status", "imported_at"))]

    def clean(self):
        if self.source_id and self.country_id and self.source.country_id not in (None, self.country_id):
            raise ValidationError({"country": "Import country must match the configured data source."})
        if self.reporting_period_start and self.reporting_period_end and self.reporting_period_end < self.reporting_period_start:
            raise ValidationError({"reporting_period_end": "Reporting period end must not precede its start."})
        if self.target_crs != "EPSG:4326":
            raise ValidationError({"target_crs": "MedCycle geographic storage uses EPSG:4326."})
        if self.administrative_area_scope_id and self.administrative_area_scope.country_id != self.country_id:
            raise ValidationError({"administrative_area_scope": "Import scope must belong to the import country."})

    @property
    def quality_score(self):
        if not self.record_count:
            return 0.0
        return round(100 * self.successful_records / self.record_count, 2)

    def save(self, *args, **kwargs):
        self.full_clean(exclude=("source_file",))
        return super().save(*args, **kwargs)


class DataImportRecord(UUIDTimestampedModel):
    class Status(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    data_import = models.ForeignKey(DataImport, on_delete=models.CASCADE, related_name="records")
    record_number = models.PositiveIntegerField()
    external_record_id = models.CharField(max_length=180, blank=True)
    record_hash = models.CharField(max_length=64)
    original_payload = models.JSONField()
    normalized_payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices)
    validation_errors = models.JSONField(default=list, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", null=True, blank=True, on_delete=models.PROTECT,
                                   related_name="import_records")

    class Meta:
        ordering = ("record_number",)
        constraints = [models.UniqueConstraint(fields=("data_import", "record_number"),
                                                name="uniq_data_import_record_number")]
        indexes = [models.Index(fields=("data_import", "status")),
                   models.Index(fields=("data_import", "record_hash"))]

    @staticmethod
    def payload_hash(payload):
        import json
        return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


class DataQualityIssue(UUIDTimestampedModel):
    class Severity(models.TextChoices):
        INFO = "INFO", "Informational"
        WARNING = "WARNING", "Warning"
        ERROR = "ERROR", "Error"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        RESOLVED = "RESOLVED", "Resolved"

    data_import = models.ForeignKey(DataImport, on_delete=models.CASCADE, related_name="quality_issues")
    import_record = models.ForeignKey(DataImportRecord, null=True, blank=True, on_delete=models.CASCADE,
                                      related_name="quality_issues")
    code = models.CharField(max_length=80)
    field_path = models.CharField(max_length=180, blank=True)
    severity = models.CharField(max_length=12, choices=Severity.choices, default=Severity.ERROR)
    message = models.CharField(max_length=500)
    details = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    reviewed_by = models.ForeignKey("identity.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="reviewed_quality_issues")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("data_import", "severity", "status")),
                   models.Index(fields=("code", "created_at"))]


class DataValidationRule(UUIDTimestampedModel):
    class RuleType(models.TextChoices):
        REQUIRED = "REQUIRED", "Required field"
        NONNEGATIVE = "NONNEGATIVE", "Nonnegative number"
        DATE = "DATE", "Valid date"
        UNIT_MATCH = "UNIT_MATCH", "Consistent unit"
        ENUM = "ENUM", "Allowed value"
        REGEX = "REGEX", "Regular expression"

    country = models.ForeignKey("geography.Country", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="data_validation_rules")
    dataset = models.CharField(max_length=120, blank=True)
    code = models.CharField(max_length=80)
    field_path = models.CharField(max_length=180)
    rule_type = models.CharField(max_length=20, choices=RuleType.choices)
    parameters = models.JSONField(default=dict, blank=True)
    severity = models.CharField(max_length=12, choices=DataQualityIssue.Severity.choices,
                                default=DataQualityIssue.Severity.ERROR)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("country__code", "dataset", "code")
        constraints = [models.UniqueConstraint(fields=("country", "dataset", "code"),
                                                name="uniq_validation_rule_scope_code")]

    def clean(self):
        if self.rule_type == self.RuleType.REGEX:
            import re
            pattern = self.parameters.get("pattern")
            if not isinstance(pattern, str) or not pattern:
                raise ValidationError({"parameters": "Regex rules require a non-empty pattern."})
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValidationError({"parameters": f"Invalid regular expression: {exc}."}) from exc
        if self.rule_type == self.RuleType.ENUM and not isinstance(self.parameters.get("allowed"), list):
            raise ValidationError({"parameters": "Enum rules require an allowed array."})
        if self.rule_type == self.RuleType.UNIT_MATCH and not self.parameters.get("expected"):
            raise ValidationError({"parameters": "Unit-match rules require an expected unit."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class DataLineage(UUIDTimestampedModel):
    data_import = models.ForeignKey(DataImport, on_delete=models.PROTECT, related_name="lineage")
    import_record = models.ForeignKey(DataImportRecord, null=True, blank=True, on_delete=models.PROTECT,
                                     related_name="lineage")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT,
                               related_name="derived_records")
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="data_lineage")
    target_model = models.CharField(max_length=120, blank=True)
    target_record_id = models.CharField(max_length=180, blank=True)
    transformation = models.CharField(max_length=240, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=("target_model", "target_record_id")),
                   models.Index(fields=("data_import", "import_record"))]
