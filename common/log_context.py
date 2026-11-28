from contextvars import ContextVar

request_id_context: ContextVar[str | None] = ContextVar("medcycle_request_id", default=None)


class RequestIDLogFilter:
    """Add the active request ID to structured logs; background logs use null."""

    def filter(self, record):
        if not hasattr(record, "request_id"):
            record.request_id = request_id_context.get()
        return True
