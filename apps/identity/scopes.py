from django.db.models import Q
from django.utils import timezone

from apps.geography.models import AdministrativeArea

from .models import RoleGrant


INVENTORY_READ_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.ANALYST,
    RoleGrant.Role.PLANNER,
    RoleGrant.Role.TRANSFER_APPROVER,
    RoleGrant.Role.LOGISTICS_OPERATOR,
    RoleGrant.Role.VIEWER,
    RoleGrant.Role.AUDITOR,
}
INVENTORY_WRITE_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.LOGISTICS_OPERATOR,
}


def active_inventory_grants(user, *, write=False):
    now = timezone.now()
    allowed_roles = INVENTORY_WRITE_ROLES if write else INVENTORY_READ_ROLES
    return RoleGrant.objects.filter(
        membership__user=user,
        membership__is_active=True,
        membership__organization__is_active=True,
        membership__starts_at__lte=now,
        role__in=allowed_roles,
        starts_at__lte=now,
    ).filter(
        Q(membership__ends_at__isnull=True) | Q(membership__ends_at__gte=now),
        Q(ends_at__isnull=True) | Q(ends_at__gte=now),
    ).select_related("country", "administrative_area")


def scope_inventory_queryset(user, queryset):
    """Narrow batch rows to explicit active grants; a query parameter cannot widen scope."""
    if user.is_superuser:
        return queryset
    grants = list(active_inventory_grants(user))
    if any(grant.role == RoleGrant.Role.PLATFORM_ADMIN for grant in grants):
        return queryset
    countries = set()
    unrestricted_countries = set()
    scoped_area_ids = set()
    for grant in grants:
        if not grant.country_id:
            continue
        countries.add(grant.country_id)
        if grant.administrative_area_id:
            frontier = [grant.administrative_area_id]
            scoped_area_ids.add(grant.administrative_area_id)
            while frontier:
                children = list(
                    AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True)
                )
                scoped_area_ids.update(children)
                frontier = children
        else:
            unrestricted_countries.add(grant.country_id)
    condition = Q(facility__country_id__in=unrestricted_countries)
    if scoped_area_ids:
        condition |= Q(facility__country_id__in=countries, facility__administrative_area_id__in=scoped_area_ids)
    if not unrestricted_countries and not scoped_area_ids:
        return queryset.none()
    return queryset.filter(condition)


SENSITIVE_READ_ROLES = {
    RoleGrant.Role.PLATFORM_ADMIN,
    RoleGrant.Role.COUNTRY_ADMIN,
    RoleGrant.Role.DATA_STEWARD,
    RoleGrant.Role.ANALYST,
    RoleGrant.Role.AUDITOR,
}
CAPACITY_READ_ROLES = SENSITIVE_READ_ROLES | {
    RoleGrant.Role.PLANNER,
    RoleGrant.Role.LOGISTICS_OPERATOR,
    RoleGrant.Role.TRANSFER_APPROVER,
}


def scope_sensitive_queryset(user, queryset, *, country_field="country_id", area_field="administrative_area_id",
                             facility_prefix="", allowed_roles=SENSITIVE_READ_ROLES):
    """Apply country and descendant-area scopes to surveillance or operational records."""
    if user.is_superuser:
        return queryset
    now = timezone.now()
    grants = list(RoleGrant.objects.filter(
        membership__user=user,
        membership__is_active=True,
        membership__organization__is_active=True,
        membership__starts_at__lte=now,
        role__in=allowed_roles,
        starts_at__lte=now,
    ).filter(
        Q(membership__ends_at__isnull=True) | Q(membership__ends_at__gte=now),
        Q(ends_at__isnull=True) | Q(ends_at__gte=now),
    ).select_related("country", "administrative_area"))
    if any(grant.role == RoleGrant.Role.PLATFORM_ADMIN for grant in grants):
        return queryset
    country_ids = set()
    country_wide_ids = set()
    area_ids = set()
    for grant in grants:
        if not grant.country_id:
            continue
        country_ids.add(grant.country_id)
        if not grant.administrative_area_id:
            country_wide_ids.add(grant.country_id)
            continue
        frontier = [grant.administrative_area_id]
        area_ids.add(grant.administrative_area_id)
        while frontier:
            children = list(AdministrativeArea.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            area_ids.update(children)
            frontier = children
    prefix = f"{facility_prefix}__" if facility_prefix else ""
    country_lookup = f"{prefix}{country_field}__in"
    area_lookup = f"{prefix}{area_field}__in"
    condition = Q(**{country_lookup: country_wide_ids})
    if area_ids:
        condition |= Q(**{country_lookup: country_ids, area_lookup: area_ids})
    if not country_wide_ids and not area_ids:
        return queryset.none()
    return queryset.filter(condition)
