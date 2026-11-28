import logging

import redis
from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


@require_GET
def live(request):
    """Liveness does not depend on external services."""
    return JsonResponse({"status": "ok"})


@require_GET
def ready(request):
    """Readiness checks required runtime dependencies without leaking details."""
    checks = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks["database"] = "ok"
    except Exception:
        logger.exception("Database readiness check failed", extra={"request_id": getattr(request, "request_id", None)})
        checks["database"] = "unavailable"

    try:
        client = redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_connect_timeout=1, socket_timeout=1)
        client.ping()
        checks["redis"] = "ok"
    except Exception:
        logger.exception("Redis readiness check failed", extra={"request_id": getattr(request, "request_id", None)})
        checks["redis"] = "unavailable"

    ready_status = "ok" if all(value == "ok" for value in checks.values()) else "unavailable"
    return JsonResponse({"status": ready_status, "checks": checks}, status=200 if ready_status == "ok" else 503)
