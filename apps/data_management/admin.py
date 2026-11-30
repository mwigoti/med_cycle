from django.contrib import admin

from apps.provenance.models import DataSource

from .models import DataImport, DataImportRecord, DataLineage, DataQualityIssue, DataValidationRule


@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "source_type", "country", "dataset", "adapter_code", "is_active")
    list_filter = ("source_type", "country", "is_active")
    search_fields = ("name", "dataset", "adapter_code")


@admin.register(DataImport)
class DataImportAdmin(admin.ModelAdmin):
    list_display = ("id", "source", "country", "dataset", "status", "record_count", "rejected_records", "imported_at")
    list_filter = ("country", "dataset", "status", "file_format")
    readonly_fields = ("file_sha256", "record_count", "successful_records", "rejected_records", "task_id")


@admin.register(DataImportRecord)
class DataImportRecordAdmin(admin.ModelAdmin):
    list_display = ("data_import", "record_number", "external_record_id", "status")
    list_filter = ("status",)
    search_fields = ("external_record_id", "record_hash")


@admin.register(DataQualityIssue)
class DataQualityIssueAdmin(admin.ModelAdmin):
    list_display = ("data_import", "code", "severity", "status", "created_at")
    list_filter = ("severity", "status", "code")
    search_fields = ("message", "code")


@admin.register(DataValidationRule)
class DataValidationRuleAdmin(admin.ModelAdmin):
    list_display = ("country", "dataset", "code", "field_path", "rule_type", "severity", "is_active")
    list_filter = ("country", "dataset", "rule_type", "severity", "is_active")


@admin.register(DataLineage)
class DataLineageAdmin(admin.ModelAdmin):
    list_display = ("data_import", "import_record", "target_model", "target_record_id", "created_at")
    search_fields = ("target_record_id", "target_model")
