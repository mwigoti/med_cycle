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
        NATIONAL_HEALTH_ADMIN = "national_health_admin", "National health administrator"
        COUNTY_STATE_HEALTH_OFFICER = "county_state_health_officer", "County/state health officer"
        FACILITY_MANAGER = "facility_manager", "Facility manager"
        SUPPLY_CHAIN_OFFICER = "supply_chain_officer", "Supply chain / pharmacist officer"
        PUBLIC_HEALTH_ANALYST = "public_health_analyst", "Public health analyst"
        READ_ONLY_OBSERVER = "read_only_observer", "Read-only observer"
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
        if self.role == self.Role.COUNTY_STATE_HEALTH_OFFICER and not self.administrative_area_id:
            raise ValidationError({"administrative_area": "County/state health officers require an administrative area."})
        if self.administrative_area_id and self.administrative_area.country_id != self.country_id:
            raise ValidationError({"administrative_area": "Administrative area must belong to the grant country."})


class FacilityAssignment(models.Model):
    """Explicit facility-level assignment; country role grants remain the upper scope boundary."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    membership = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="facility_assignments")
    facility = models.ForeignKey("facilities.Facility", on_delete=models.CASCADE, related_name="user_assignments")
    role = models.CharField(max_length=32, choices=[
        (RoleGrant.Role.FACILITY_MANAGER, "Facility manager"),
        (RoleGrant.Role.SUPPLY_CHAIN_OFFICER, "Supply chain / pharmacist officer"),
    ])
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("membership", "facility", "role"),
                                                name="uniq_membership_facility_role")]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.ends_at and self.ends_at < self.starts_at:
            raise ValidationError({"ends_at": "Assignment end must not precede its start."})
        if not self.membership_id or not self.facility_id:
            return
        country_id = self.facility.country_id
        if not self.membership.role_grants.filter(role=self.role, country_id=country_id).exists():
            raise ValidationError("A matching country-scoped role grant is required for this facility assignment.")
        grant = self.membership.role_grants.filter(role=self.role, country_id=country_id).first()
        area_id = self.facility.administrative_area_id
        if grant and grant.administrative_area_id:
            area = self.facility.administrative_area
            while area:
                if area.pk == grant.administrative_area_id:
                    break
                area = area.parent
            else:
                raise ValidationError("Facility is outside the role grant's administrative area.")
