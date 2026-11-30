import json
from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.data_management.ingestion import run_data_import
from apps.data_management.models import DataImport, DataImportRecord
from apps.facilities.models import Facility
from apps.geography.models import AdministrativeArea, Country
from apps.provenance.models import DataSource

pytestmark = pytest.mark.django_db


def make_import(*, content, filename="facilities.json", file_format="JSON", dataset="facilities"):
    country, _ = Country.objects.get_or_create(code="KE", defaults={"name": "Kenya", "currency_code": "KES",
        "time_zone": "Africa/Nairobi"})
    area, _ = AdministrativeArea.objects.get_or_create(country=country, level_code="county", name="Nairobi")
    source, _ = DataSource.objects.get_or_create(name="Kenya MFL test", defaults={
        "source_type": DataSource.SourceType.PUBLIC, "country": country, "dataset": "facilities",
        "adapter_code": "kenya_mfl"})
    upload = SimpleUploadedFile(filename, content, content_type="application/octet-stream")
    data_import = DataImport.objects.create(source=source, country=country, dataset=dataset,
        file_format=file_format, source_file=upload, reporting_period_start=date.today() - timedelta(days=1),
        reporting_period_end=date.today())
    return data_import, area


def facility(name="Synthetic Clinic", **overrides):
    return {"name": name, "external_id": "KE-MFL-1", "administrative_area": "Nairobi",
            "latitude": -1.28, "longitude": 36.82, **overrides}


def test_malformed_json_file_is_retained_as_failed_import_with_quality_issue():
    data_import, _ = make_import(content=b'{"records": [')

    result = run_data_import(str(data_import.pk))

    assert result.status == DataImport.Status.FAILED
    assert result.source_file
    assert result.quality_issues.filter(code="IMPORT_FILE_INVALID").exists()


def test_geojson_with_unrecognised_crs_is_rejected():
    document = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "THIS_IS_NOT_A_CRS"}},
                "features": [{"type": "Feature", "properties": {"name": "Bad CRS"},
                              "geometry": {"type": "Point", "coordinates": [0, 0]}}]}
    data_import, _ = make_import(content=json.dumps(document).encode(), filename="facilities.geojson",
                                 file_format="GEOJSON")

    result = run_data_import(str(data_import.pk))

    assert result.status == DataImport.Status.FAILED
    assert "CRS" in result.error_message
    assert result.source_crs


def test_projected_geojson_is_transformed_and_source_crs_is_preserved():
    feature = {"type": "Feature", "id": "KE-MFL-PROJECTED", "properties": {
        "name": "Projected Synthetic Clinic", "administrative_area": "Nairobi"},
        "geometry": {"type": "Point", "coordinates": [20037508.34, 0]}}
    document = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:3857"}},
                "features": [feature]}
    data_import, _ = make_import(content=json.dumps(document).encode(), filename="facilities.geojson",
                                 file_format="GEOJSON")

    result = run_data_import(str(data_import.pk))
    imported_facility = Facility.objects.get(country=result.country, name="Projected Synthetic Clinic")

    assert result.source_crs == "EPSG:3857"
    assert imported_facility.location.srid == 4326
    assert imported_facility.location.x == pytest.approx(180, abs=0.001)


def test_duplicate_facilities_are_retained_and_second_record_is_rejected():
    data_import, _ = make_import(content=json.dumps([facility(), facility(name="Same clinic")]).encode())

    result = run_data_import(str(data_import.pk))

    records = list(DataImportRecord.objects.filter(data_import=result).order_by("record_number"))
    assert result.successful_records == 1
    assert result.rejected_records == 1
    assert records[1].status == DataImportRecord.Status.REJECTED
    assert any(error["code"] == "DUPLICATE_FACILITY" for error in records[1].validation_errors)
    assert Facility.objects.filter(country=result.country).count() == 1


def test_out_of_range_facility_coordinates_are_rejected():
    data_import, _ = make_import(content=json.dumps([facility(latitude=91)]).encode())

    result = run_data_import(str(data_import.pk))
    record = result.records.get(record_number=1)

    assert result.rejected_records == 1
    assert any(error["code"] == "INVALID_COORDINATES" for error in record.validation_errors)
    assert not Facility.objects.filter(country=result.country).exists()


def test_record_country_mismatch_is_rejected_without_creating_facility():
    data_import, _ = make_import(content=json.dumps([facility(country_code="NG")]).encode())

    result = run_data_import(str(data_import.pk))
    record = result.records.get(record_number=1)

    assert result.rejected_records == 1
    assert any(error["code"] == "COUNTRY_MISMATCH" for error in record.validation_errors)
    assert not Facility.objects.filter(country=result.country).exists()
