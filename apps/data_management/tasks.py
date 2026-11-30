import logging

from celery import shared_task

from .ingestion import fail_data_import, run_data_import

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="data_management.process_data_import")
def process_data_import_task(self, import_id):
    try:
        data_import = run_data_import(import_id)
        if self.request.id and data_import.task_id != self.request.id:
            data_import.task_id = self.request.id
            data_import.save(update_fields=("task_id", "updated_at"))
        return {"importId": str(data_import.pk), "status": data_import.status,
                "recordCount": data_import.record_count, "rejectedRecords": data_import.rejected_records}
    except Exception:
        logger.exception("Data import processing failed", extra={"data_import_id": str(import_id)})
        fail_data_import(import_id)
        raise
