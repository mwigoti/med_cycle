import logging

from celery import shared_task

from .services import execute_simulation, fail_simulation

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="simulation.run_what_if_simulation")
def run_simulation_task(self, run_id):
    try:
        run = execute_simulation(run_id)
        if self.request.id and run.task_id != self.request.id:
            run.task_id = self.request.id
            run.save(update_fields=("task_id", "updated_at"))
        return {"runId": str(run.pk), "status": run.status}
    except Exception:
        logger.exception("What-if simulation failed", extra={"simulation_run_id": str(run_id)})
        fail_simulation(run_id)
        raise
