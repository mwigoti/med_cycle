import logging

from django.http import JsonResponse
from rest_framework import status
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


class StockConflict(Exception):
    """An inventory write conflicts with the current locked stock balance."""


class StockInputError(Exception):
    """An inventory movement request is inconsistent with its movement type."""


def _error_code(status_code: int, exc) -> str:
    if isinstance(exc, StockConflict):
        return "stock_conflict"
    if isinstance(exc, StockInputError):
        return "validation_error"
    if status_code == status.HTTP_401_UNAUTHORIZED:
        return "authentication_required"
    if status_code == status.HTTP_403_FORBIDDEN:
        return "permission_denied"
    if status_code == status.HTTP_404_NOT_FOUND:
        return "not_found"
    if status_code == status.HTTP_429_TOO_MANY_REQUESTS:
        return "rate_limited"
    if status_code == status.HTTP_400_BAD_REQUEST:
        return "validation_error"
    return str(getattr(exc, "default_code", "api_error"))


def api_exception_handler(exc, context):
    """Normalize handled DRF errors without exposing internals."""
    if isinstance(exc, StockConflict):
        from rest_framework.response import Response

        request = context.get("request")
        return Response(
            {"error": {"code": "stock_conflict", "message": str(exc), "details": None,
                        "requestId": getattr(request, "request_id", None)}},
            status=409,
        )
    if isinstance(exc, StockInputError):
        from rest_framework.response import Response

        request = context.get("request")
        return Response(
            {"error": {"code": "validation_error", "message": str(exc), "details": None,
                        "requestId": getattr(request, "request_id", None)}},
            status=400,
        )
    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    request = context.get("request")
    request_id = getattr(request, "request_id", None)
    status_code = response.status_code
    details = response.data
    if isinstance(details, dict) and set(details) == {"detail"}:
        message = str(details["detail"])
        details = None
    else:
        message = "The request could not be processed." if status_code < 500 else "An unexpected error occurred."

    response.data = {
        "error": {
            "code": _error_code(status_code, exc),
            "message": message,
            "details": details,
            "requestId": request_id,
        }
    }
    return response


def _not_found_payload(request):
    request_id = getattr(request, "request_id", None)
    return JsonResponse(
        {"error": {"code": "not_found", "message": "The requested resource was not found.", "details": None, "requestId": request_id}},
        status=404,
    )


def api_not_found(request, exception=None, template_name=None):
    if request.path.startswith("/api/") or request.path.startswith("/health/"):
        return _not_found_payload(request)
    return JsonResponse({"detail": "Not found."}, status=404)


def api_server_error(request, template_name=None):
    logger.exception("Unhandled request failure", extra={"request_id": getattr(request, "request_id", None)})
    return JsonResponse(
        {"error": {"code": "internal_error", "message": "An unexpected error occurred.", "details": None, "requestId": getattr(request, "request_id", None)}},
        status=500,
    )
