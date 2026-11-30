from contextvars import ContextVar


audit_actor = ContextVar("medcycle_audit_actor", default=None)
audit_request_id = ContextVar("medcycle_audit_request_id", default="")


class AuditContextMiddleware:
    """Attach authenticated Django request identity to model-signal audit events."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        actor_token = audit_actor.set(request.user if getattr(request.user, "is_authenticated", False) else None)
        request_token = audit_request_id.set(getattr(request, "request_id", ""))
        try:
            return self.get_response(request)
        finally:
            audit_actor.reset(actor_token)
            audit_request_id.reset(request_token)
