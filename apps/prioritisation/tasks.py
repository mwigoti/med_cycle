import logging

from celery import shared_task

from .services import fail_priority_run, run_priority_scoring

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="prioritisation.run_priority_scoring")
def run_priority_scoring_task(self, run_id):
    try:
        run = run_priority_scoring(run_id)
        if run.task_id != self.request.id:
            run.task_id = self.request.id or ""
            run.save(update_fields=("task_id", "updated_at"))
        return {"runId": str(run.pk), "status": run.status}
    except Exception:
        logger.exception("GHRPI run failed", extra={"priority_run_id": str(run_id)})
        fail_priority_run(run_id)
        raise
