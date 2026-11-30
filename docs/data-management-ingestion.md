# Data management and ingestion

## Provider-neutral design

`DataSource` keeps source metadata in the provenance app. `apps.data_management` stores imports, each original and normalized record, validation rules, quality issues, and lineage. Country normalization adapters live under `engines/ingestion/adapters`; they map provider field aliases into a common record envelope without making domain apps depend on provider SDKs. Optional provider packages can register a `BaseCountryAdapter` with `register_adapter()` during app startup.

The initial catalog covers Kenya MFL, KHIS exports, Kenyan public boundaries, WorldPop, OpenStreetMap, Nigeria NHFR, authorised NHMIS/DHIS2 exports, NCDC surveillance exports where access is confirmed, Nigerian boundaries, WorldPop, and OpenStreetMap. Catalog entries describe permitted file formats and access expectations. They do not assert that an API or dataset is publicly accessible. At present, integrations ingest supplied files; no provider endpoint is called automatically. Facility records that pass validation are added to the facility registry. Other accepted records remain in the auditable normalized import staging table until a dataset-specific domain importer is configured. For a GeoPackage with multiple layers, all layers are imported by default; `sourceLayer` selects a specific layer intentionally.

Configure a source through Django Admin or source provisioning code with country, dataset, adapter code, URL/reference, licence, and non-secret connection configuration. Put credentials in environment variables and store only their names, for example `{"token_env": "KENYA_MFL_API_TOKEN"}`. Catalog credential variable names include `KENYA_MFL_API_TOKEN`, `KENYA_KHIS_USERNAME`, `KENYA_KHIS_PASSWORD`, `NIGERIA_NHFR_API_TOKEN`, `NIGERIA_DHIS2_BASE_URL`, `NIGERIA_DHIS2_TOKEN`, and `NCDC_DATA_TOKEN`. These are optional and are not read by file imports. Configure `DATA_STALE_AFTER_DAYS` to adjust the default 365-day stale-data threshold. In Docker Compose, the `media_data` volume is mounted at `/app/media` for both web and worker processes so queued tasks can read uploaded files; set the same `MEDIA_ROOT` for both if changing it.

Imports use multipart upload at `POST /api/v1/data/imports/` and always execute through Celery. The response contains an import identifier; poll `GET /api/v1/data/imports/{id}/`. GeoJSON and GeoPackage are supported alongside JSON and CSV. The importer validates geometry, transforms it to EPSG:4326, and preserves source CRS on the import and lineage record. GeoJSON without a legacy CRS member follows the GeoJSON default of WGS 84 (EPSG:4326); GeoPackage layers must have a recognized CRS.

Every row is retained in `DataImportRecord`, including rejected rows and their original payload. Malformed whole files remain attached to failed imports with an import-level quality issue. Quality scores are the percentage of accepted rows; import-level issues such as missing reporting periods are counted separately. Rejected records are not applied to domain tables. Area-scoped imports require an area identifier on each record and reject rows outside that scope. Source configuration and imports require data-management role grants, and country and administrative-area scopes are enforced for source metadata and import results.

## Data quality codes

Built-in checks cover missing or out-of-range coordinates, invalid or wrong-type geometry, duplicate facilities, unknown/out-of-scope administrative areas, invalid country identifiers or country mismatches, invalid/stale dates, negative or nonnumeric quantities, missing periods for time-series datasets, inconsistent units, and batch expiry before manufacture. Additional dataset rules can be configured using required, nonnegative, date, unit-match, enum, and regular-expression rules. Each failing row retains structured validation errors and has linked `DataQualityIssue` rows; records are not silently dropped.

## API routes

- `GET /api/v1/data/sources/` lists configured sources and country adapter catalog metadata.
- `POST /api/v1/data/imports/` initiates an upload.
- `GET /api/v1/data/imports/{id}/` returns status and counts.
- `GET /api/v1/data/imports/{id}/validation/` returns paged rejected or warned records and issue counts.
- `GET /api/v1/data/quality/summary/` and `GET /api/v1/data/quality/issues/` return scoped quality measures.
- `GET /api/v1/data/provenance/` returns dataset lineage.

External source licensing and attribution must be kept on the configured source. In particular, OpenStreetMap data uses ODbL attribution requirements. Restricted KHIS, DHIS2, registry, or surveillance data must be exported through authorised access; the importer does not scrape or bypass authentication.
