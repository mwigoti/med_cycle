import csv
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib.gis.gdal import DataSource as GDALDataSource
from django.contrib.gis.gdal import SpatialReference
from django.contrib.gis.geos import GEOSGeometry
from django.db.models import Q
from django.utils import timezone

from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.provenance.models import DataSource as ProvenanceSource, ProvenanceRecord
from engines.ingestion.adapters import AdapterError, get_adapter

from .models import (DataImport, DataImportRecord, DataLineage, DataQualityIssue, DataValidationRule)


class ImportFileError(ValueError):
    pass


def _parse_geojson(data):
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImportFileError(f"Malformed GeoJSON: {exc}") from exc
    if document.get("type") != "FeatureCollection" or not isinstance(document.get("features"), list):
        raise ImportFileError("GeoJSON must be a FeatureCollection with a features array.")
    crs_value = document.get("crs")
    crs = "EPSG:4326"
    if crs_value:
        try:
            crs = crs_value["properties"]["name"]
            SpatialReference(crs)
        except (KeyError, TypeError, ValueError) as exc:
            raise ImportFileError("GeoJSON declares an invalid or unsupported CRS.") from exc
    try:
        srs = SpatialReference(crs)
        if not srs.srid:
            raise ImportFileError("GeoJSON source CRS has no recognised authority code.")
        records = []
        for feature in document["features"]:
            if feature.get("type") != "Feature" or not isinstance(feature.get("properties") or {}, dict):
                raise ImportFileError("Every GeoJSON feature must have a properties object.")
            payload = dict(feature.get("properties") or {})
            payload["geometry"] = feature.get("geometry")
            if feature.get("id") is not None:
                payload.setdefault("external_id", str(feature["id"]))
            geometry_json = feature.get("geometry")
            if geometry_json is not None:
                geom = GEOSGeometry(json.dumps(geometry_json), srid=srs.srid)
                records.append((payload, geom, crs))
            else:
                records.append((payload, None, crs))
        return records, crs
    except (ValueError, TypeError) as exc:
        if isinstance(exc, ImportFileError):
            raise
        raise ImportFileError(f"Invalid GeoJSON geometry: {exc}") from exc


def _parse_geopackage(path, layer_name):
    try:
        dataset = GDALDataSource(str(path))
    except Exception as exc:
        raise ImportFileError(f"Cannot open GeoPackage: {exc}") from exc
    if not len(dataset):
        raise ImportFileError("GeoPackage has no vector layers.")
    if layer_name:
        try:
            layers = [dataset[layer_name]]
        except Exception as exc:
            raise ImportFileError(f"GeoPackage layer '{layer_name}' was not found.") from exc
    else:
        layers = [dataset[0]]
    records, crs_values = [], set()
    for layer in layers:
        if not layer.srs or not layer.srs.srid:
            raise ImportFileError(f"GeoPackage layer '{layer.name}' has missing or unrecognised CRS metadata.")
        crs = f"EPSG:{layer.srs.srid}"
        crs_values.add(crs)
        for feature in layer:
            payload = {field.name: feature.get(field.name) for field in layer.fields}
            geom = None
            if feature.geom:
                geom = GEOSGeometry(feature.geom.json, srid=layer.srs.srid)
            payload["geometry"] = json.loads(geom.geojson) if geom else None
            records.append((payload, geom, crs))
    if len(crs_values) > 1:
        raise ImportFileError("A single import cannot mix source CRS values across selected layers.")
    return records, next(iter(crs_values))


def parse_source_file(data_import):
    if not data_import.source_file:
        raise ImportFileError("An import file is required.")
    data_import.source_file.open("rb")
    try:
        raw = data_import.source_file.read()
    finally:
        data_import.source_file.close()
    if data_import.file_format == DataImport.FileFormat.JSON:
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ImportFileError(f"Malformed JSON: {exc}") from exc
        if isinstance(document, list):
            values = document
        elif isinstance(document, dict) and isinstance(document.get("records"), list):
            values = document["records"]
        elif isinstance(document, dict):
            values = [document]
        else:
            raise ImportFileError("JSON import must contain an object, a records array, or an array of objects.")
        if any(not isinstance(value, dict) for value in values):
            raise ImportFileError("Every JSON data record must be an object.")
        return [(value, None, "") for value in values], ""
    if data_import.file_format == DataImport.FileFormat.CSV:
        try:
            text = raw.decode("utf-8-sig")
            values = list(csv.DictReader(text.splitlines()))
        except (UnicodeDecodeError, csv.Error) as exc:
            raise ImportFileError(f"Malformed CSV: {exc}") from exc
        if not values:
            raise ImportFileError("CSV file contains no data rows.")
        return [(value, None, "") for value in values], ""
    if data_import.file_format == DataImport.FileFormat.GEOJSON:
        return _parse_geojson(raw)
    if data_import.file_format == DataImport.FileFormat.GEOPACKAGE:
        try:
            path = data_import.source_file.path
        except (AttributeError, NotImplementedError) as exc:
            raise ImportFileError("GeoPackage imports require a file-backed storage backend.") from exc
        return _parse_geopackage(path, data_import.source_layer)
    raise ImportFileError("Unsupported import file format.")


def _geometry_for_storage(geometry, source_crs):
    if geometry is None:
        return None
    if not geometry.valid:
        raise ValueError("Geometry is invalid or self-intersecting.")
    if geometry.srid is None:
        raise ValueError("Geometry has no source CRS.")
    if geometry.srid != 4326:
        geometry.transform(4326)
    return json.loads(geometry.geojson)


def _field(payload, *keys):
    for key in keys:
        if key in payload and payload[key] not in (None, ""):
            return payload[key]
    return None


def _validate_date_fields(payload):
    errors = []
    for key, value in payload.items():
        if value in (None, "") or "date" not in key.lower():
            continue
        try:
            if isinstance(value, datetime):
                continue
            date.fromisoformat(str(value)[:10])
        except (TypeError, ValueError):
            errors.append({"code": "INVALID_DATE", "field": key, "message": f"'{value}' is not a valid ISO date."})
    manufactured = _field(payload, "manufacturing_date", "manufacture_date")
    expiry = _field(payload, "expiry_date", "expiration_date")
    try:
        if manufactured and expiry and date.fromisoformat(str(expiry)[:10]) < date.fromisoformat(str(manufactured)[:10]):
            errors.append({"code": "INVALID_BATCH_EXPIRY", "field": "expiry_date",
                           "message": "Batch expiry date precedes its manufacturing date."})
    except ValueError:
        pass  # The malformed date is already reported above.
    return errors


def _validate_record(data_import, adapter, payload, geometry, source_crs, duplicate_keys):
    errors = []
    normalized = adapter.normalize_record(payload)
    if normalized.get("country_code") and str(normalized["country_code"]).upper() != data_import.country.code:
        errors.append({"code": "COUNTRY_MISMATCH", "field": "country_code",
                       "message": "Record country identifier does not match the import country."})
    country_id = normalized.get("country_id")
    if country_id and str(country_id) not in (str(data_import.country_id), data_import.country.code):
        try:
            matched = Country.objects.filter(pk=country_id, code=data_import.country.code).exists()
        except (ValueError, TypeError):
            matched = False
        if not matched:
            errors.append({"code": "INVALID_COUNTRY_IDENTIFIER", "field": "country_id",
                           "message": "Country identifier is invalid or does not match the import country."})

    gis_dataset = data_import.dataset in {"facilities", "administrative_boundaries", "roads_and_places"}
    if geometry is not None:
        try:
            storage_geometry = _geometry_for_storage(geometry, source_crs)
            geom_type = geometry.geom_type.upper().replace("3D ", "")
            expected = {"facilities": {"POINT", "MULTIPOINT"},
                        "administrative_boundaries": {"POLYGON", "MULTIPOLYGON"},
                        "roads_and_places": {"LINESTRING", "MULTILINESTRING", "POINT", "MULTIPOINT"}}
            if data_import.dataset in expected and geom_type not in expected[data_import.dataset]:
                errors.append({"code": "INVALID_GEOMETRY_TYPE", "field": "geometry",
                               "message": f"Geometry type {geom_type} is not valid for {data_import.dataset}."})
            normalized["geometry"] = storage_geometry
            if geom_type in {"POINT", "MULTIPOINT"}:
                points = [geometry] if geom_type == "POINT" else list(geometry)
                if any(not (-180 <= point[0] <= 180 and -90 <= point[1] <= 90) for point in points):
                    errors.append({"code": "INVALID_COORDINATES", "field": "geometry",
                                   "message": "Transformed coordinate is outside longitude/latitude bounds."})
        except (ValueError, TypeError) as exc:
            errors.append({"code": "INVALID_GEOMETRY", "field": "geometry", "message": str(exc)})
    elif data_import.dataset == "facilities":
        latitude = _field(normalized, "latitude", "lat")
        longitude = _field(normalized, "longitude", "longitude", "lon", "lng")
        if latitude is None or longitude is None:
            errors.append({"code": "MISSING_COORDINATES", "field": "coordinates",
                           "message": "Facility record has no latitude/longitude or geometry."})
        else:
            try:
                latitude, longitude = float(latitude), float(longitude)
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    raise ValueError("Coordinates are outside latitude/longitude bounds.")
                normalized["latitude"], normalized["longitude"] = latitude, longitude
            except (TypeError, ValueError) as exc:
                errors.append({"code": "INVALID_COORDINATES", "field": "coordinates", "message": str(exc)})

    if data_import.dataset == "facilities":
        name = str(_field(normalized, "name") or "").strip()
        external_id = str(_field(normalized, "external_id") or "").strip()
        area_name = str(_field(normalized, "administrative_area") or "").strip()
        if area_name and not AdministrativeArea.objects.filter(country=data_import.country, name__iexact=area_name).exists():
            errors.append({"code": "UNKNOWN_ADMINISTRATIVE_AREA", "field": "administrative_area",
                           "message": f"Administrative area '{area_name}' is not known in {data_import.country.code}."})
        if external_id:
            duplicate_key = (data_import.source.adapter_code or data_import.source.name, external_id.lower())
            existing_duplicate = Facility.objects.filter(country=data_import.country, external_namespace=duplicate_key[0],
                                                         external_id__iexact=external_id).exists()
        else:
            duplicate_key = (area_name.lower(), name.lower())
            existing_duplicate = bool(name and Facility.objects.filter(country=data_import.country, name__iexact=name,
                administrative_area__name__iexact=area_name).exists())
        if duplicate_key in duplicate_keys or existing_duplicate:
            errors.append({"code": "DUPLICATE_FACILITY", "field": "external_id",
                           "message": "Facility matches a facility in this import or the existing registry."})
        duplicate_keys.add(duplicate_key)

    errors.extend(_validate_date_fields(normalized))
    for key, value in normalized.items():
        if "quantity" in key.lower() and value not in (None, ""):
            try:
                if Decimal(str(value)) < 0:
                    errors.append({"code": "NEGATIVE_QUANTITY", "field": key, "message": "Quantity cannot be negative."})
            except InvalidOperation:
                errors.append({"code": "INVALID_QUANTITY", "field": key, "message": "Quantity must be numeric."})
    unit = _field(normalized, "unit", "unit_of_measure")
    expected_unit = _field(normalized, "expected_unit", "commodity_unit")
    if unit and expected_unit and str(unit).strip().lower() != str(expected_unit).strip().lower():
        errors.append({"code": "INCONSISTENT_UNIT", "field": "unit",
                       "message": f"Unit '{unit}' does not match expected unit '{expected_unit}'."})

    if data_import.reporting_period_start is None or data_import.reporting_period_end is None:
        errors.append({"code": "MISSING_REPORTING_PERIOD", "field": "reporting_period",
                       "message": "Import is missing a complete reporting period."})
    stale_days = int(getattr(settings, "DATA_STALE_AFTER_DAYS", 365))
    if data_import.reporting_period_end and data_import.reporting_period_end < timezone.localdate() - timedelta(days=stale_days):
        errors.append({"code": "STALE_DATA", "field": "reporting_period_end",
                       "message": f"Reporting period is more than {stale_days} days old."})

    for rule in DataValidationRule.objects.filter(is_active=True).filter(
        Q(country__isnull=True) | Q(country=data_import.country), Q(dataset="") | Q(dataset=data_import.dataset)
    ):
        value = normalized.get(rule.field_path)
        reason = None
        if rule.rule_type == DataValidationRule.RuleType.REQUIRED and value in (None, ""):
            reason = "Value is required."
        elif rule.rule_type == DataValidationRule.RuleType.NONNEGATIVE and value not in (None, ""):
            try:
                if Decimal(str(value)) < 0:
                    reason = "Value must be nonnegative."
            except InvalidOperation:
                reason = "Value must be numeric."
        elif rule.rule_type == DataValidationRule.RuleType.DATE and value not in (None, ""):
            try:
                date.fromisoformat(str(value)[:10])
            except ValueError:
                reason = "Value must be an ISO date."
        elif rule.rule_type == DataValidationRule.RuleType.UNIT_MATCH and value not in (None, ""):
            if str(value).lower() != str(rule.parameters.get("expected", "")).lower():
                reason = f"Unit must match {rule.parameters.get('expected')}."
        elif rule.rule_type == DataValidationRule.RuleType.ENUM and value not in rule.parameters.get("allowed", []):
            reason = "Value is not in the configured allowed set."
        elif rule.rule_type == DataValidationRule.RuleType.REGEX and value not in (None, ""):
            import re
            if not re.fullmatch(rule.parameters.get("pattern", "(?!)"), str(value)):
                reason = "Value does not match the configured pattern."
        if reason:
            errors.append({"code": rule.code, "field": rule.field_path, "message": reason,
                           "severity": rule.severity})
    return normalized, errors


def _provenance_origin(source):
    return {
        ProvenanceSource.SourceType.SYNTHETIC: ProvenanceRecord.Origin.SIMULATED,
        ProvenanceSource.SourceType.PUBLIC: ProvenanceRecord.Origin.PUBLIC_SOURCE,
        ProvenanceSource.SourceType.PARTNER: ProvenanceRecord.Origin.PARTNER,
        ProvenanceSource.SourceType.INTERNAL: ProvenanceRecord.Origin.INTERNAL,
    }[source.source_type]


def run_data_import(import_id):
    data_import = DataImport.objects.select_related("country", "source").get(pk=import_id)
    data_import.status = DataImport.Status.RUNNING
    data_import.started_at = timezone.now()
    data_import.save(update_fields=("status", "started_at", "updated_at"))
    try:
        records, source_crs = parse_source_file(data_import)
        adapter = get_adapter(data_import.country.code)
        spec_country = data_import.source.adapter_code
        if spec_country and not any(item["code"] == spec_country and item["country_code"] == data_import.country.code
                                    for item in __import__("engines.ingestion.adapters", fromlist=["source_catalog"]).source_catalog()):
            raise AdapterError("Configured source adapter does not match the import country.")
        data_import.source_crs = source_crs
        data_import.file_sha256 = _file_hash(data_import)
        data_import.record_count = len(records)
        data_import.save(update_fields=("source_crs", "file_sha256", "record_count", "updated_at"))
        data_source = data_import.source
        provenance = ProvenanceRecord.objects.create(origin=_provenance_origin(data_source), source=data_source,
            dataset_version=str(data_import.pk), observed_at=data_import.imported_at,
            quality="imported", notes=f"Imported dataset {data_import.dataset} ({data_import.file_sha256}).")
        data_import.provenance = provenance
        duplicate_keys = set()
        accepted = rejected = 0
        issue_objects = []
        lineage_objects = []
        for number, (payload, geometry, row_crs) in enumerate(records, start=1):
            normalized, errors = _validate_record(data_import, adapter, payload, geometry, row_crs, duplicate_keys)
            raw_payload = dict(payload)
            if geometry is not None:
                raw_payload["_source_crs"] = row_crs
            status_value = DataImportRecord.Status.REJECTED if errors else DataImportRecord.Status.ACCEPTED
            record = DataImportRecord.objects.create(data_import=data_import, record_number=number,
                external_record_id=str(_field(normalized, "external_id", "id") or ""),
                record_hash=DataImportRecord.payload_hash(raw_payload), original_payload=raw_payload,
                normalized_payload=normalized, status=status_value, validation_errors=errors,
                provenance=provenance)
            if errors:
                rejected += 1
            else:
                accepted += 1
            for error in errors:
                issue_objects.append(DataQualityIssue(data_import=data_import, import_record=record,
                    code=error["code"], field_path=error.get("field", ""),
                    severity=error.get("severity", DataQualityIssue.Severity.ERROR), message=error["message"]))
            lineage_objects.append(DataLineage(data_import=data_import, import_record=record,
                provenance=provenance, transformation=f"{data_import.country.code} source normalization",
                metadata={"source_crs": row_crs or None, "target_crs": "EPSG:4326", "record_number": number}))
        if not data_import.reporting_period_start or not data_import.reporting_period_end:
            issue_objects.append(DataQualityIssue(data_import=data_import, code="MISSING_REPORTING_PERIOD",
                field_path="reporting_period", severity=DataQualityIssue.Severity.ERROR,
                message="Import is missing a complete reporting period."))
        DataQualityIssue.objects.bulk_create(issue_objects)
        DataLineage.objects.bulk_create(lineage_objects)
        data_import.successful_records = accepted
        data_import.rejected_records = rejected
        data_import.status = (DataImport.Status.COMPLETED_WITH_ERRORS if rejected or issue_objects
                              else DataImport.Status.COMPLETED)
        data_import.completed_at = timezone.now()
        data_import.save(update_fields=("provenance", "successful_records", "rejected_records", "status",
                                        "completed_at", "updated_at"))
        return data_import
    except (ImportFileError, AdapterError) as exc:
        DataQualityIssue.objects.create(data_import=data_import, code="IMPORT_FILE_INVALID", severity="ERROR",
                                        message=str(exc))
        data_import.status = DataImport.Status.FAILED
        data_import.error_message = str(exc)[:500]
        data_import.validation_errors = [{"code": "IMPORT_FILE_INVALID", "message": str(exc)}]
        data_import.completed_at = timezone.now()
        data_import.save(update_fields=("status", "error_message", "validation_errors", "completed_at", "updated_at"))
        return data_import


def _file_hash(data_import):
    digest = hashlib.sha256()
    data_import.source_file.open("rb")
    try:
        for block in data_import.source_file.chunks():
            digest.update(block)
    finally:
        data_import.source_file.close()
    return digest.hexdigest()
