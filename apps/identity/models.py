import uuid
from django.utils import timezone

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Foundation user with opaque UUID primary key; memberships/roles come later."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        ordering = ("username",)


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=180)
    organization_type = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Membership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="memberships")
    is_active = models.BooleanField(default=True)
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("user", "organization"), name="uniq_user_organization_membership")]


class RoleGrant(models.Model):
    class Role(models.TextChoices):
        PLATFORM_ADMIN = "platform_admin", "Platform administrator"
        COUNTRY_ADMIN = "country_admin", "Country administrator"
        DATA_STEWARD = "data_steward", "Data steward"
        ANALYST = "analyst", "Analyst"
        PLANNER = "planner", "Planner"
        TRANSFER_APPROVER = "transfer_approver", "Transfer approver"
        LOGISTICS_OPERATOR = "logistics_operator", "Logistics operator"
        VIEWER = "viewer", "Viewer"
        AUDITOR = "auditor", "Auditor"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="role_grants")
    role = models.CharField(max_length=32, choices=Role.choices)
    country = models.ForeignKey(
        "geography.Country", null=True, blank=True, on_delete=models.PROTECT, related_name="role_grants"
    )
    administrative_area = models.ForeignKey(
        "geography.AdministrativeArea", null=True, blank=True, on_delete=models.PROTECT,
        related_name="role_grants",
    )
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=("role", "country", "administrative_area"))]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.role == self.Role.PLATFORM_ADMIN:
            if self.country_id or self.administrative_area_id:
                raise ValidationError("Platform administrator grants are global and must not include an area scope.")
        elif not self.country_id:
            raise ValidationError({"country": "A country-scoped role grant requires a country."})
        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            raise ValidationError({"administrative_area": "Administrative area must belong to the grant country."})
