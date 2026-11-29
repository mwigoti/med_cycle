from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from common.models import UUIDTimestampedModel


class Disease(UUIDTimestampedModel):
    code = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class SurveillanceSource(UUIDTimestampedModel):
    class SourceType(models.TextChoices):
        SYNTHETIC = "SYNTHETIC", "Synthetic"
        NATIONAL = "NATIONAL", "National reporting system"
        FACILITY = "FACILITY", "Facility report"
        PUBLIC = "PUBLIC", "Public source"
        PARTNER = "PARTNER", "Partner"
        MODEL = "MODEL", "Model output"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=180)
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    country = models.ForeignKey("geography.Country", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="surveillance_sources")
    organization = models.CharField(max_length=180, blank=True)
    reference_url = models.URLField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class ReportingPeriod(UUIDTimestampedModel):
    class PeriodType(models.TextChoices):
        WEEK = "WEEK", "Week"
        MONTH = "MONTH", "Month"
        QUARTER = "QUARTER", "Quarter"
        CUSTOM = "CUSTOM", "Custom"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="reporting_periods")
    period_type = models.CharField(max_length=12, choices=PeriodType.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    label = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ("-start_date", "country__code")
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="report_period_dates_ordered"),
            models.UniqueConstraint(fields=("country", "period_type", "start_date", "end_date"),
                                    name="uniq_reporting_period_country_dates"),
        ]

    def clean(self):
        if self.end_date and self.start_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date must be on or after start date."})

    def __str__(self):
        return self.label or f"{self.start_date} – {self.end_date}"


class SurveillanceReport(UUIDTimestampedModel):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Submitted"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="surveillance_reports")
    administrative_area = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                             on_delete=models.PROTECT, related_name="surveillance_reports")
    reporting_period = models.ForeignKey(ReportingPeriod, on_delete=models.PROTECT, related_name="reports")
    source = models.ForeignKey(SurveillanceSource, on_delete=models.PROTECT, related_name="reports")
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="surveillance_reports")
    external_id = models.CharField(max_length=180, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.SUBMITTED)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-reporting_period__start_date", "-created_at")
        constraints = [models.UniqueConstraint(fields=("source", "external_id"), condition=~Q(external_id=""),
                                                name="uniq_surveillance_report_source_external")]

    def clean(self):
        errors = {}
        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            errors["administrative_area"] = "Area must belong to the report country."
        if self.reporting_period_id and self.reporting_period.country_id != self.country_id:
            errors["reporting_period"] = "Reporting period must belong to the report country."
        if self.source_id and self.source.country_id and self.source.country_id != self.country_id:
            errors["source"] = "Source country must match report country."
        if errors:
            raise ValidationError(errors)


class DiseaseSignal(UUIDTimestampedModel):
    class Classification(models.TextChoices):
        REPORTED = "REPORTED", "Reported"
        VERIFIED = "VERIFIED", "Verified"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        REJECTED = "REJECTED", "Rejected"
        MODELLED_RISK = "MODELLED_RISK", "Modelled risk indicator"

    class ReportingStatus(models.TextChoices):
        COMPLETE = "COMPLETE", "Complete"
        PARTIAL = "PARTIAL", "Partial"
        ZERO_REPORT = "ZERO_REPORT", "Zero report"
        UNKNOWN = "UNKNOWN", "Unknown"

    class VerificationStatus(models.TextChoices):
        NOT_ASSESSED = "NOT_ASSESSED", "Not assessed"
        PENDING = "PENDING", "Pending"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    disease = models.ForeignKey(Disease, on_delete=models.PROTECT, related_name="signals")
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="disease_signals")
    administrative_area = models.ForeignKey("geography.AdministrativeArea", null=True, blank=True,
                                             on_delete=models.PROTECT, related_name="disease_signals")
    reporting_period = models.ForeignKey(ReportingPeriod, on_delete=models.PROTECT, related_name="signals")
    report = models.ForeignKey(SurveillanceReport, null=True, blank=True, on_delete=models.PROTECT,
                               related_name="signals")
    source = models.ForeignKey(SurveillanceSource, on_delete=models.PROTECT, related_name="signals")
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="disease_signals")
    cases_reported = models.PositiveIntegerField(null=True, blank=True)
    cases_confirmed = models.PositiveIntegerField(null=True, blank=True)
    hospitalisations = models.PositiveIntegerField(null=True, blank=True)
    deaths = models.PositiveIntegerField(null=True, blank=True)
    reporting_status = models.CharField(max_length=16, choices=ReportingStatus.choices, default=ReportingStatus.UNKNOWN)
    classification = models.CharField(max_length=16, choices=Classification.choices, default=Classification.REPORTED)
    verification_status = models.CharField(max_length=16, choices=VerificationStatus.choices,
                                           default=VerificationStatus.NOT_ASSESSED)
    confidence = models.DecimalField(max_digits=5, decimal_places=4, null=True, blank=True)
    quality_metadata = models.JSONField(default=dict, blank=True)
    last_updated_at = models.DateTimeField()
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-reporting_period__start_date", "country__code", "disease__name")
        indexes = [models.Index(fields=("country", "disease", "reporting_period")),
                   models.Index(fields=("classification", "verification_status"))]
        constraints = [
            models.CheckConstraint(condition=Q(confidence__isnull=True) | (Q(confidence__gte=0) & Q(confidence__lte=1)),
                                   name="disease_signal_confidence_0_1"),
            models.UniqueConstraint(fields=("disease", "country", "administrative_area", "reporting_period", "source"),
                                    condition=Q(report__isnull=True), name="uniq_signal_no_report_area_period_source"),
        ]

    def clean(self):
        errors = {}
        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            errors["administrative_area"] = "Area must belong to the signal country."
        if self.reporting_period_id and self.reporting_period.country_id != self.country_id:
            errors["reporting_period"] = "Reporting period must belong to the signal country."
        if self.source_id and self.source.country_id and self.source.country_id != self.country_id:
            errors["source"] = "Source country must match signal country."
        if self.report_id and self.report.country_id != self.country_id:
            errors["report"] = "Report must belong to the signal country."
        if self.classification == self.Classification.MODELLED_RISK and any(
            value is not None for value in (self.cases_reported, self.cases_confirmed, self.hospitalisations, self.deaths)
        ):
            errors["classification"] = "Modelled risk indicators cannot be represented as observed case counts."
        if self.classification == self.Classification.VERIFIED and self.verification_status != self.VerificationStatus.VERIFIED:
            errors["verification_status"] = "Verified classification requires verified status."
        if self.classification == self.Classification.REJECTED and self.verification_status != self.VerificationStatus.REJECTED:
            errors["verification_status"] = "Rejected classification requires rejected status."
        if errors:
            raise ValidationError(errors)
