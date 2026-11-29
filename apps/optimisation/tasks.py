import logging

from celery import shared_task

from .services import fail_optimisation_run, run_optimisation

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="optimisation.run_resource_optimisation")
def run_optimisation_task(self, run_id):
    try:
        run = run_optimisation(run_id)
        if run.task_id != self.request.id:
            run.task_id = self.request.id or ""
            run.save(update_fields=("task_id", "updated_at"))
        return {"runId": str(run.pk), "status": run.status, "solverStatus": run.solver_status}
    except Exception:
        logger.exception("Resource optimisation failed", extra={"optimisation_run_id": str(run_id)})
        fail_optimisation_run(run_id)
        raise
