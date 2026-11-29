import logging

from celery import shared_task

from .services import fail_forecast_run, run_demand_forecast

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="forecasting.run_demand_forecast")
def run_demand_forecast_task(self, run_id):
    try:
        run = run_demand_forecast(run_id)
        if run.task_id != self.request.id:
            run.task_id = self.request.id or ""
            run.save(update_fields=("task_id", "updated_at"))
        return {"runId": str(run.pk), "status": run.status}
    except Exception:
        logger.exception("Demand forecast failed", extra={"forecast_run_id": str(run_id)})
        fail_forecast_run(run_id)
        raise
