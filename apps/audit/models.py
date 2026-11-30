import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class ImmutableAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise TypeError("Audit records are immutable.")

    def delete(self):
        raise TypeError("Audit records cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise TypeError("Audit records are immutable.")


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                             related_name="audit_events")
    action = models.CharField(max_length=80)
    entity_type = models.CharField(max_length=120)
    entity_id = models.CharField(max_length=80, blank=True)
    timestamp = models.DateTimeField(default=timezone.now, db_index=True)
    before_values = models.JSONField(default=dict, blank=True)
    after_values = models.JSONField(default=dict, blank=True)
    request_id = models.CharField(max_length=64, blank=True, db_index=True)
    reason = models.TextField(blank=True)
    approval_reference = models.CharField(max_length=180, blank=True)

    objects = ImmutableAuditQuerySet.as_manager()

    class Meta:
        ordering = ("-timestamp",)
        indexes = [models.Index(fields=("entity_type", "entity_id", "timestamp"))]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError("Audit records are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Audit records cannot be deleted.")

