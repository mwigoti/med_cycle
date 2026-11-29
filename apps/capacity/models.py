from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from common.models import UUIDTimestampedModel


class FacilityCapacity(UUIDTimestampedModel):
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="capacity_records")
    reporting_period = models.ForeignKey("surveillance.ReportingPeriod", on_delete=models.PROTECT,
                                         related_name="facility_capacities")
    bed_capacity = models.PositiveIntegerField(null=True, blank=True)
    occupied_beds = models.PositiveIntegerField(null=True, blank=True)
    available_beds = models.PositiveIntegerField(null=True, blank=True)
    staff_available_count = models.PositiveIntegerField(null=True, blank=True)
    staff_metadata = models.JSONField(default=dict, blank=True)
    critical_care_capable = models.BooleanField(null=True, blank=True)
    laboratory_capable = models.BooleanField(null=True, blank=True)
    cold_chain_capacity = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    cold_chain_unit = models.CharField(max_length=40, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="facility_capacity_records")
    last_updated_at = models.DateTimeField()

    class Meta:
        ordering = ("facility__name", "-reporting_period__start_date")
        constraints = [
            models.UniqueConstraint(fields=("facility", "reporting_period"), name="uniq_facility_capacity_period"),
            models.CheckConstraint(condition=Q(occupied_beds__isnull=True) | Q(bed_capacity__isnull=True) |
                                   Q(occupied_beds__lte=F("bed_capacity")), name="capacity_occupied_le_beds"),
            models.CheckConstraint(condition=Q(available_beds__isnull=True) | Q(bed_capacity__isnull=True) |
                                   Q(available_beds__lte=F("bed_capacity")), name="capacity_available_le_beds"),
            models.CheckConstraint(condition=Q(occupied_beds__isnull=True) | Q(available_beds__isnull=True) |
                                   Q(bed_capacity__isnull=True) |
                                   Q(occupied_beds__lte=F("bed_capacity") - F("available_beds")),
                                   name="capacity_occupied_available_le_beds"),
            models.CheckConstraint(condition=Q(cold_chain_capacity__isnull=True) | Q(cold_chain_capacity__gte=0),
                                   name="capacity_cold_chain_nonnegative"),
        ]

    def clean(self):
        errors = {}
        if self.reporting_period_id and self.reporting_period.country_id != self.facility.country_id:
            errors["reporting_period"] = "Reporting period must match the facility country."
        if self.bed_capacity is not None and self.occupied_beds is not None and self.available_beds is not None:
            if self.occupied_beds + self.available_beds > self.bed_capacity:
                errors["available_beds"] = "Occupied and available beds cannot exceed capacity."
        if errors:
            raise ValidationError(errors)


class StorageCapacity(UUIDTimestampedModel):
    class StorageType(models.TextChoices):
        AMBIENT = "AMBIENT", "Ambient"
        COLD = "COLD", "Cold chain"
        FROZEN = "FROZEN", "Frozen"
        SECURE = "SECURE", "Secure"
        OTHER = "OTHER", "Other"

    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="storage_capacities")
    reporting_period = models.ForeignKey("surveillance.ReportingPeriod", on_delete=models.PROTECT,
                                         related_name="storage_capacities")
    storage_type = models.CharField(max_length=12, choices=StorageType.choices)
    capacity_quantity = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    occupied_quantity = models.DecimalField(max_digits=16, decimal_places=3, null=True, blank=True)
    unit = models.CharField(max_length=40)
    temperature_min_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temperature_max_c = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="storage_capacity_records")
    last_updated_at = models.DateTimeField()

    class Meta:
        ordering = ("facility__name", "storage_type")
        constraints = [
            models.UniqueConstraint(fields=("facility", "reporting_period", "storage_type", "unit"),
                                    name="uniq_storage_capacity_facility_period_type_unit"),
            models.CheckConstraint(condition=Q(occupied_quantity__isnull=True) | Q(capacity_quantity__isnull=True) |
                                   Q(occupied_quantity__lte=F("capacity_quantity")), name="storage_occupied_le_capacity"),
            models.CheckConstraint(condition=Q(capacity_quantity__isnull=True) | Q(capacity_quantity__gte=0),
                                   name="storage_capacity_nonnegative"),
            models.CheckConstraint(condition=Q(occupied_quantity__isnull=True) | Q(occupied_quantity__gte=0),
                                   name="storage_occupied_nonnegative"),
            models.CheckConstraint(condition=Q(temperature_min_c__isnull=True) | Q(temperature_max_c__isnull=True) |
                                   Q(temperature_min_c__lte=F("temperature_max_c")), name="storage_temperature_ordered"),
        ]

    def clean(self):
        if self.reporting_period_id and self.reporting_period.country_id != self.facility.country_id:
            raise ValidationError({"reporting_period": "Reporting period must match the facility country."})


class FacilityServiceCapability(UUIDTimestampedModel):
    facility = models.ForeignKey("facilities.Facility", on_delete=models.PROTECT, related_name="service_capabilities")
    reporting_period = models.ForeignKey("surveillance.ReportingPeriod", on_delete=models.PROTECT,
                                         related_name="facility_service_capabilities")
    code = models.CharField(max_length=80)
    name = models.CharField(max_length=180)
    is_available = models.BooleanField(null=True, blank=True)
    capacity_count = models.PositiveIntegerField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    provenance = models.ForeignKey("provenance.ProvenanceRecord", on_delete=models.PROTECT,
                                   related_name="facility_service_capabilities")
    last_updated_at = models.DateTimeField()

    class Meta:
        ordering = ("facility__name", "name")
        constraints = [models.UniqueConstraint(fields=("facility", "reporting_period", "code"),
                                                name="uniq_facility_service_period_code")]

    def clean(self):
        if self.reporting_period_id and self.reporting_period.country_id != self.facility.country_id:
            raise ValidationError({"reporting_period": "Reporting period must match the facility country."})
