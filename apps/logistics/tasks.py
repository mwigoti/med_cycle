import logging

from celery import shared_task

from .models import RouteAssessment
from .services import RouteProviderError, assess_route, fail_route_assessment

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="logistics.assess_facility_route")
def assess_route_task(self, assessment_id):
    try:
        assessment = assess_route(assessment_id)
        return {"assessmentId": str(assessment.pk), "status": assessment.status,
                "selectedRouteId": str(assessment.selected_route_id) if assessment.selected_route_id else None}
    except RouteProviderError as exc:
        fail_route_assessment(assessment_id, error_code=exc.code, message=str(exc))
        return {"assessmentId": str(assessment_id), "status": RouteAssessment.Status.FAILED,
                "errorCode": exc.code}
    except Exception:
        logger.exception("Route assessment failed", extra={"route_assessment_id": str(assessment_id)})
        fail_route_assessment(assessment_id)
        raise
