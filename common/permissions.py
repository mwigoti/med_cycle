from rest_framework.permissions import BasePermission
from django.db.models import Q
from django.utils import timezone

from apps.identity.scopes import (CAPACITY_READ_ROLES, SENSITIVE_READ_ROLES, active_inventory_grants)
from apps.identity.models import RoleGrant


class IsAuthenticatedActiveUser(BasePermission):
    """Require an authenticated, active account for protected API views."""

    message = "Authentication is required."
    code = "authentication_required"

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active)


class InventoryScopePermission(BasePermission):
    """Require an active country/area role grant for inventory reads and writes."""

    message = "An active inventory role grant is required."
    code = "permission_denied"

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.is_superuser:
            return True
        write = bool(getattr(view, "inventory_write", False))
        grants = active_inventory_grants(user, write=write)
        return grants.exists()


class _ScopedReadPermission(BasePermission):
    allowed_roles = frozenset()
    message = "An active role grant with access to this sensitive data is required."
    code = "sensitive_data_permission_denied"

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if user.is_superuser:
            return True
        now = timezone.now()
        return RoleGrant.objects.filter(
            membership__user=user,
            membership__is_active=True,
            membership__organization__is_active=True,
            membership__starts_at__lte=now,
            role__in=self.allowed_roles,
            starts_at__lte=now,
        ).filter(
            Q(membership__ends_at__isnull=True) | Q(membership__ends_at__gte=now),
            Q(ends_at__isnull=True) | Q(ends_at__gte=now),
        ).exists()


class SurveillanceScopePermission(_ScopedReadPermission):
    allowed_roles = SENSITIVE_READ_ROLES


class CapacityScopePermission(_ScopedReadPermission):
    allowed_roles = CAPACITY_READ_ROLES


FORECAST_READ_ROLES = SENSITIVE_READ_ROLES | {RoleGrant.Role.PLANNER}
FORECAST_RUN_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.ANALYST,
    RoleGrant.Role.PLANNER,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
    RoleGrant.Role.PUBLIC_HEALTH_ANALYST,
}


class ForecastingScopePermission(_ScopedReadPermission):
    allowed_roles = FORECAST_READ_ROLES

    def has_permission(self, request, view):
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            self.allowed_roles = FORECAST_READ_ROLES
        else:
            self.allowed_roles = FORECAST_RUN_ROLES
        return super().has_permission(request, view)


PRIORITISATION_READ_ROLES = SENSITIVE_READ_ROLES | {RoleGrant.Role.PLANNER}
PRIORITISATION_RUN_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.ANALYST,
    RoleGrant.Role.PLANNER,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
    RoleGrant.Role.PUBLIC_HEALTH_ANALYST,
}


class PrioritisationScopePermission(_ScopedReadPermission):
    allowed_roles = PRIORITISATION_READ_ROLES

    def has_permission(self, request, view):
        self.allowed_roles = (PRIORITISATION_RUN_ROLES if request.method in ("POST", "PUT", "PATCH", "DELETE")
                              else PRIORITISATION_READ_ROLES)
        return super().has_permission(request, view)


OPTIMISATION_READ_ROLES = CAPACITY_READ_ROLES | {RoleGrant.Role.PLANNER, RoleGrant.Role.VIEWER}
OPTIMISATION_RUN_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.ANALYST,
    RoleGrant.Role.PLANNER,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
    RoleGrant.Role.PUBLIC_HEALTH_ANALYST,
}


class OptimisationScopePermission(_ScopedReadPermission):
    allowed_roles = OPTIMISATION_READ_ROLES

    def has_permission(self, request, view):
        self.allowed_roles = (OPTIMISATION_RUN_ROLES if request.method in ("POST", "PUT", "PATCH", "DELETE")
                              else OPTIMISATION_READ_ROLES)
        return super().has_permission(request, view)


DATA_MANAGEMENT_READ_ROLES = SENSITIVE_READ_ROLES | {RoleGrant.Role.PLANNER}
DATA_MANAGEMENT_WRITE_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.COUNTRY_ADMIN, RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
}


class DataManagementPermission(_ScopedReadPermission):
    allowed_roles = DATA_MANAGEMENT_READ_ROLES

    def has_permission(self, request, view):
        self.allowed_roles = (DATA_MANAGEMENT_WRITE_ROLES if request.method in ("POST", "PUT", "PATCH", "DELETE")
                              else DATA_MANAGEMENT_READ_ROLES)
        return super().has_permission(request, view)


LOGISTICS_READ_ROLES = CAPACITY_READ_ROLES | {RoleGrant.Role.PLANNER, RoleGrant.Role.VIEWER}
LOGISTICS_ROUTE_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.COUNTRY_ADMIN, RoleGrant.Role.PLANNER,
    RoleGrant.Role.LOGISTICS_OPERATOR,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN, RoleGrant.Role.COUNTY_STATE_HEALTH_OFFICER,
    RoleGrant.Role.SUPPLY_CHAIN_OFFICER,
}
DISRUPTION_WRITE_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.COUNTRY_ADMIN, RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.LOGISTICS_OPERATOR,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN, RoleGrant.Role.COUNTY_STATE_HEALTH_OFFICER,
    RoleGrant.Role.SUPPLY_CHAIN_OFFICER,
}
DISRUPTION_VERIFY_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.COUNTRY_ADMIN, RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
}
TRANSFER_CREATE_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN, RoleGrant.Role.COUNTRY_ADMIN, RoleGrant.Role.PLANNER,
    RoleGrant.Role.LOGISTICS_OPERATOR,
    RoleGrant.Role.NATIONAL_HEALTH_ADMIN, RoleGrant.Role.COUNTY_STATE_HEALTH_OFFICER,
    RoleGrant.Role.SUPPLY_CHAIN_OFFICER,
}
TRANSFER_APPROVAL_ROLES = {RoleGrant.Role.TRANSFER_APPROVER, RoleGrant.Role.NATIONAL_HEALTH_ADMIN,
                           RoleGrant.Role.COUNTY_STATE_HEALTH_OFFICER}
TRANSFER_EXECUTION_ROLES = {RoleGrant.Role.LOGISTICS_OPERATOR, RoleGrant.Role.SUPPLY_CHAIN_OFFICER}


class LogisticsScopePermission(_ScopedReadPermission):
    """The action view declares the minimum role; object scope is enforced in scoped querysets."""

    allowed_roles = LOGISTICS_READ_ROLES

    def has_permission(self, request, view):
        self.allowed_roles = getattr(view, "required_roles", LOGISTICS_READ_ROLES)
        return super().has_permission(request, view)
