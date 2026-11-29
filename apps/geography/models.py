from django.db import models
from django.db.models import Q

from common.models import UUIDTimestampedModel


class Country(UUIDTimestampedModel):
    code = models.CharField(max_length=2, unique=True)
    name = models.CharField(max_length=120)
    currency_code = models.CharField(max_length=3)
    time_zone = models.CharField(max_length=64)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.code})"


class AdministrativeArea(UUIDTimestampedModel):
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="administrative_areas")
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    level_code = models.CharField(max_length=40)
    name = models.CharField(max_length=180)
    source_namespace = models.CharField(max_length=100, blank=True)
    external_id = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ("country__code", "level_code", "name")
        indexes = [models.Index(fields=("country", "parent", "level_code"))]
        constraints = [
            models.UniqueConstraint(
                fields=("country", "source_namespace", "external_id"),
                condition=~Q(external_id=""),
                name="uniq_admin_area_source_external_id",
            )
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.parent_id and self.parent.country_id != self.country_id:
            raise ValidationError({"parent": "Parent area must belong to the same country."})

    def __str__(self):
        return self.name
