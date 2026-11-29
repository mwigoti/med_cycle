from django.contrib.gis.db import models

from common.models import UUIDTimestampedModel


class Facility(UUIDTimestampedModel):
    country = models.ForeignKey("geography.Country", on_delete=models.PROTECT, related_name="facilities")
    administrative_area = models.ForeignKey(
        "geography.AdministrativeArea",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="facilities",
    )
    name = models.CharField(max_length=200)
    facility_type_code = models.CharField(max_length=60, blank=True)
    location = models.PointField(srid=4326, null=True, blank=True)
    external_namespace = models.CharField(max_length=100, blank=True)
    external_id = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("country__code", "name")
        indexes = [models.Index(fields=("country", "administrative_area", "is_active"))]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            raise ValidationError({"administrative_area": "Area must belong to the facility country."})

    def __str__(self):
        return self.name
