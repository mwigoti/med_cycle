from django.db.models.signals import post_save, pre_delete, pre_save
from django.dispatch import receiver

from .models import AuditLog
from .services import record_audit

_TRACKED = {
    "identity.User": "USER_CHANGED",
    "identity.Membership": "MEMBERSHIP_CHANGED",
    "identity.RoleGrant": "ROLE_GRANT_CHANGED",
    "identity.FacilityAssignment": "FACILITY_ASSIGNMENT_CHANGED",
    "identity.Organization": "ORGANIZATION_CHANGED",
    "provenance.DataSource": "DATA_SOURCE_CHANGED",
    "data_management.DataImport": "DATA_IMPORT_CHANGED",
}
_SAFE_FIELDS = {"username", "is_active", "is_staff", "is_superuser", "role", "country_id",
                "administrative_area_id", "organization_id", "facility_id", "starts_at", "ends_at",
                "status", "dataset", "source_type", "is_enabled"}


def _values(instance):
    return {field.attname: str(getattr(instance, field.attname)) if getattr(instance, field.attname) is not None else None
            for field in instance._meta.fields if field.attname in _SAFE_FIELDS}


@receiver(pre_save)
def capture_old_values(sender, instance, **kwargs):
    if sender._meta.label_lower not in _TRACKED or not instance.pk:
        return
    try:
        old = sender.objects.filter(pk=instance.pk).first()
        instance._audit_before = _values(old) if old else {}
    except Exception:
        instance._audit_before = {}


@receiver(post_save)
def audit_tracked_save(sender, instance, created, **kwargs):
    label = sender._meta.label_lower
    action = _TRACKED.get(label)
    if not action:
        return
    record_audit(action=action if not created else action.replace("CHANGED", "CREATED"), entity=label,
                 entity_id=instance.pk, before=getattr(instance, "_audit_before", {}), after=_values(instance))


@receiver(pre_delete)
def audit_tracked_delete(sender, instance, **kwargs):
    label = sender._meta.label_lower
    action = _TRACKED.get(label)
    if action:
        record_audit(action=action.replace("CHANGED", "DELETED"), entity=label,
                     entity_id=instance.pk, before=_values(instance))
