from .models import AuditLog
from .context import audit_actor, audit_request_id


def record_audit(*, action, entity, actor=None, before=None, after=None, request_id="", reason="",
                 approval_reference="", entity_id=None):
    """Append a redacted-by-caller operational event; never pass secrets or raw health payloads."""
    actor = actor or audit_actor.get()
    request_id = request_id or audit_request_id.get()
    return AuditLog.objects.create(
        user=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        entity_type=entity._meta.label_lower if hasattr(entity, "_meta") else str(entity),
        entity_id=str(entity_id if entity_id is not None else getattr(entity, "pk", "")),
        before_values=before or {}, after_values=after or {}, request_id=str(request_id or ""),
        reason=reason or "", approval_reference=approval_reference or "",
    )
