# MedCycle backend architecture

**Status:** architecture specification; the foundation, inventory, surveillance, facility capacity, forecasting, prioritisation, optimisation, logistics routes and transfer workflow slices are implemented. Live integrations and policy validation remain planned.
**Decision:** modular monolith built with Django 5.2 LTS, Django REST Framework, PostgreSQL/PostGIS, GeoDjango, Celery/Redis, JWT, and `drf-spectacular`. Analytical engines are separate Python packages within the repository and execute through application services or Celery workers.

## 1. Scope and constraints

The backend serves the existing React frontend at `src/App.tsx`, `src/data.ts`, and `src/MapView.tsx`. The repository contains the Django project, migrations, scoped API services and domain slices described in the integration documents. Live data imports, validated forecasting models, configured road routing and authorized operational policy remain unconfigured. `API_CONTRACT.md` is a frontend-era sketch; the versioned OpenAPI document is generated from implemented routes.

Backend records must not be seeded from the frontend's sample records as though they were operational observations. Every incoming or derived record must retain provenance, data freshness, and quality context. The API must never claim a transfer was completed merely because an optimisation returned a candidate.

## 2. Framework and runtime decisions

| Concern | Decision |
| --- | --- |
| Web framework | Django 5.2 LTS, latest supported 5.2 patch at build time |
| Runtime | Python 3.12 baseline; pin and validate a supported version from Django 5.2's supported matrix |
| HTTP API | Django REST Framework, JSON-only public API under `/api/v1/` |
| Database | PostgreSQL with PostGIS; GeoDjango backend `django.contrib.gis.db.backends.postgis` |
| Background work | Celery workers and Celery Beat, Redis as broker/result backend only where operationally needed |
| Authentication | JWT access and rotating refresh tokens using a maintained DRF-compatible JWT package (SimpleJWT is the default candidate) |
| OpenAPI | drf-spectacular, generated from DRF serializers and views; validate schema in CI |
| Optimisation | OR-Tools behind a pure Python optimisation engine package |
| Geospatial processing | PostGIS remains authoritative for persisted spatial data/query filtering; NetworkX ranks sourced route alternatives in `engines/logistics/`; GeoPandas/Shapely remain optional worker tools |
| Files | Object storage for source files, large boundary/road datasets and generated exports; persist checksums and provenance in PostgreSQL |

Django 5.2 is an LTS release, with security support for at least three years from its April 2025 release. Pin the latest 5.2 patch, lock all Python dependencies, and review the framework upgrade plan before Django 5.2 security support ends. See the [Django 5.2 release notes](https://docs.djangoproject.com/en/5.2/releases/5.2/) and [GeoDjango database API](https://docs.djangoproject.com/en/5.2/ref/contrib/gis/db-api/).

Use GeoDjango's PostGIS backend and GiST spatial indexes. Store facility points and route geometries with explicit SRID 4326 at the API boundary. Use geography for appropriate metre-based geodesic queries, or transform to an agreed projected CRS for planar analysis; do not treat degrees as metres. Geography is convenient for cross-country distances but has a narrower function set and can be slower, so choose per operation and benchmark. See PostGIS's [geometry versus geography guidance](https://postgis.net/documentation/faq/geometry-or-geography/).

## 3. Modular monolith boundaries

One deployable Django project and one primary PostgreSQL database. Django applications own persistence and use-case orchestration; analytical engines do not own Django models, HTTP concerns, or user authorization. They accept validated immutable inputs and return versioned result objects.

```text
backend/
  config/                       settings, urls, Celery app, health checks
  apps/
    identity/                   users, organisations, memberships, scoped roles
    countries/                  country and country-specific configuration
    geography/                  administrative hierarchy, boundaries, spatial queries
    provenance/                 sources, import batches, lineage and quality
    facilities/                 facility registry and reporting state
    catalog/                    commodity and country commodity configuration
    inventory/                  batches, snapshots, stock movements, consumption
    surveillance/               verified disease signals, separate context indicators
    forecasting/                forecast jobs, series and model metadata
    prioritisation/              explainable priority runs and factor contributions
    optimisation/                runs, candidates, feasibility checks and alternatives
    logistics/                   routes, disruptions, transfer orders and audit history
    sustainability/              modelled estimates and verified outcomes
    scenarios/                   what-if inputs and isolated outputs
    data_quality/                import status, freshness and completeness summaries
    audit/                       append-only security and domain audit events
    api/                         versioned serializers, views, filters, permissions
  engines/
    forecasting/                 pure forecast functions and model adapters
    prioritisation/              GHRPI calculation and explanation
    optimisation/                OR-Tools formulation and feasibility validation
    logistics/                   NetworkX route-alternative graph ranking
  tests/
```

### Dependency direction

1. API views authenticate, authorize and validate requests.
2. Application services enforce domain rules and transact writes.
3. Django apps persist normalized state and provenance.
4. Engines receive immutable input DTOs, run calculations and return versioned output DTOs.
5. Celery tasks invoke application services; tasks never bypass country/area authorization when reading their inputs or publishing results.

Keep recommendations and projections as immutable run outputs tied to input snapshots, engine version, assumptions and data cutoff. User actions create separate domain events and transfer records. The optimizer may suggest; it must not approve, dispatch or mark a transfer received.

## 4. Country configuration

Country behavior comes from persisted configuration, not `if country == ...` branches scattered across views or engines. `Country.code` uses the country code string (`KE`, `NG`) as a unique business key; all row primary keys remain UUIDs.

| Configuration | Kenya (`KE`) | Nigeria (`NG`) | Configuration rule |
| --- | --- | --- | --- |
| Administrative path | Country → County → Sub-county → Ward | Country → State → LGA → Ward | Stored as ordered level records and effective-dated area rows |
| Currency | KES | NGN | ISO 4217 code; use Decimal/minor-unit rules, never float |
| Time zone | `Africa/Nairobi` | `Africa/Lagos` | Stored per country; API timestamps remain UTC |
| Facility identifiers | External registry namespace(s), to be confirmed | External registry namespace(s), to be confirmed | Store namespace + external ID; do not derive from UUID |
| Thresholds and policy | Per-country/per-commodity configuration | Per-country/per-commodity configuration | Effective-dated, owned by an authorized country administrator |
| Map bounds/CRS | Configured from approved boundary dataset | Configured from approved boundary dataset | Data source, version, licence and CRS are mandatory metadata |

For reusable hierarchy queries, `AdministrativeArea` has a country FK, parent FK, `level_code`, stable UUID, source namespace/external identifier, validity interval, and optional MultiPolygon boundary. Validate that a child and parent belong to the same country and that the configured level sequence is legal. Do not hardcode `county`, `LGA`, or `ward` as frontend API field names: return country configuration that supplies labels and level codes.

## 5. Analytical engines

### Optimisation

The `engines.optimisation` package builds a versioned OR-Tools model from a frozen eligible-candidate set. It must reject or constrain candidates unless surplus is available after source safety stock, recipient demand is supported, product and storage are compatible, remaining shelf life clears policy, batch identity is traceable, and route/transport constraints are feasible. It returns alternatives, objective contribution, violated/accepted checks, input snapshot IDs and solver status. If no feasible option exists, return `INFEASIBLE` with explanations, not a fabricated route.

OR-Tools CP-SAT uses integer-valued constraints. Convert monetary and fractional objective values to documented scaled integers, preserve original values for display, and document rounding. Solver states such as `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, and `UNKNOWN` must remain distinguishable in API responses. See [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver).

### Geospatial

PostGIS is authoritative for geometry persistence, spatial filters, administrative containment and API map queries. Worker-side GeoPandas/Shapely transformations must validate CRS and geometry validity, record software/dataset versions, and not silently repair or simplify source geometry. NetworkX currently ranks alternatives returned by a configured road router; it does not build a complete country road graph or source live road conditions. Road data licensing and routing accuracy still require owner validation.

### Forecasting, prioritisation and scenarios

Each run stores algorithm/model version, parameter set, source data cutoff, uncertainty representation and completion state. GHRPI factor weights are country-configurable, versioned and marked provisional until approved by health-system experts. Scenarios read a frozen view and write scenario-only outcomes; they do not alter real inventory, forecasts, transfers or facility status.

## 6. Background processing and reliability

Use Celery for imports, forecast/priority/optimisation/scenario runs, large GeoJSON exports and data-quality recomputation. Redis is a queue/cache component, not the source of truth. Persist a `Job` record (or a shared analysis-run base) before enqueueing. API submission returns `202 Accepted`, a stable job UUID and polling URL. Workers update durable state transactionally and use idempotent task handlers; retry only transient failures. Add request idempotency keys for expensive user-submitted jobs and approval commands.

Suggested queues: `imports`, `analytics`, `optimisation`, `exports`, and `default`; route by workload after measured capacity. Apply per-job time limits and concurrency caps. Never put access tokens or unnecessary operational data into Redis task arguments; pass UUIDs and fetch authorized, immutable inputs in the worker.

## 7. Existing frontend surface and integration findings

The frontend is a Vite/React single-page app with `BrowserRouter`; it contains no API client, backend authentication state, API handlers, or domain service modules. `src/data.ts` holds all typed demo records. `src/App.tsx` selects the pages; most module routes share a generic table renderer rather than implementing the full module workflows.

| Frontend route | Current page behavior | Backend slice needed |
| --- | --- | --- |
| `/` | Public story page; hero and geographic maps, country cards, hardcoded illustrative impact figures | Public configuration only if needed; all impact examples stay labeled simulated |
| `/app`, `/app/overview` | Executive dashboard; KPI tiles, facility map, alerts, hardcoded trends and facility list | Dashboard aggregate/trend, map features, current inventory/resource signals, alert/priority queue |
| `/app/geospatial` | Facility-only MapLibre view | Layer catalog and bounded GeoJSON; additional layers only from approved sources |
| `/app/alerts` | Generic facility-derived table under alert title | Alert/signal model and action/read state if required |
| `/app/inventory` | Generic table using a static inventory array | Country-aware batches/snapshots, commodity catalog, stock movements and freshness |
| `/app/expiry` | Same generic table with expiry title | Batch expiry risk and policy thresholds |
| `/app/forecasting` | Generic facility-derived table | Forecast jobs, output time series, uncertainty and model lineage |
| `/app/prioritisation` | Generic facility-derived table | Priority runs, score factors, missingness and evidence quality |
| `/app/optimisation` | Generic facility-derived table | Candidate run, explanation and mandatory feasibility checks |
| `/app/transfers` | Generic facility-derived table | Auditable transfer workflow and event history |
| `/app/logistics` | Generic facility-derived table | Licensed route estimates and separately verified disruptions |
| `/app/outbreaks` | Generic facility-derived table | Verified surveillance signals; environmental context separate |
| `/app/simulation` | Scenario selector and demand slider; output figures are constants unrelated to inputs | Asynchronous, isolated scenario job and baseline/result DTOs |
| `/app/sustainability` | Generic facility-derived table | Estimated metrics separated from verified outcomes |
| `/app/facilities` | Generic table | Facility registry, country-specific identifiers and reporting state |
| `/app/data-quality` | Generic facility-derived table | Import/source quality and freshness aggregates |
| `/app/settings` | Generic facility-derived table | Scoped country config and administrative-level read APIs; writes need admin roles |

Landing page sections are hero, challenge, five-step approach, map-led geographic explanation, Kenya/Nigeria country descriptions, illustrative impact and CTA/footer. The application shell has a left navigation, static user profile, country selector, search affordance and dashboard/module area. “Sign in” currently opens the app; it is not an authentication flow.

The current TypeScript `Facility` interface puts a stock label, days of stock and a resource status directly on a facility; its ID is a mock string, coordinates are a bare tuple and area/city are names. `inventoryRows` is a static list without `countryCode`, batch IDs, units, data source or provenance. Country switching updates facility points but not that inventory list. Dashboard metrics and the seven unlabeled-year trends are hardcoded and do not reconcile with 9 Kenya / 7 Nigeria facility points. The MapLibre map clusters facility points and changes marker colors for selected “layers”; it has no administrative boundary, choropleth, route or environmental feature source. The UI’s assistant is a local canned-response demo.

Treat these as adapter changes, not backend model requirements. Details and field mappings are in [api-contract.md](api-contract.md#10-frontend-adaptation-required-before-enabling-real-api-data) and [data-dictionary.md](data-dictionary.md).

## 8. API and frontend integration boundary

The API is described in [api-contract.md](api-contract.md). `drf-spectacular` publishes versioned OpenAPI JSON and authenticated Swagger/Redoc only in approved environments. API response serialization is separate from database models. The existing Vite frontend needs an adapter/service layer; it must not import Django model assumptions or infer that current mock statuses are official.

Use [drf-spectacular](https://drf-spectacular.readthedocs.io/en/latest/readme.html) schema customization and examples. DRF authentication identifies the caller; permission checks then authorize their action and scope, as described in the [DRF permissions guide](https://www.django-rest-framework.org/api-guide/permissions/).

## 9. Operational requirements

- Separate local, test, staging and production settings; secrets come from a secret manager/environment, never source control.
- Run migrations as a release step with backup/restore plan; enable PostGIS extension through controlled infrastructure migration.
- Use structured JSON logs with request ID, actor UUID, country scope, job UUID and outcome; never log credentials or sensitive payloads.
- Add `/health/live` and `/health/ready`; readiness checks database and required queue connectivity without disclosing details.
- Back up PostgreSQL with tested point-in-time recovery; separately version and checksum object-storage source files.
- Monitor Celery queue age, job failures, import freshness, spatial-query latency and API error rates.
- Establish retention and deletion rules for source imports, job outputs, audit events, and JWT blacklist records before production.

## 10. Architecture assumptions and unresolved decisions

### Assumptions used in this design

- No patient-level or directly identifying clinical data is required by the current frontend; the initial domain is facilities, commodities, stock, aggregate demand and area-level signals.
- Kenya and Nigeria are the initial supported country configurations, but models do not constrain future countries to those two codes.
- UUIDs are public resource identifiers; external registry identifiers remain separate and may be absent or sensitive.
- Application-level country and area scopes are mandatory; data-source records can be restricted separately from user-facing analytics.
- Public, verified, estimated and synthetic origins remain distinct throughout ingestion and derivation.

### Unresolved before implementation

1. Which facility registries and identifier namespaces are authorized for each country, and under what licence?
2. Which administrative boundary datasets are authoritative, what are their versions/licences, and how should boundary changes be historized?
3. Which inventory, consumption, procurement, surveillance, population, climate and road data sources will be connected? Who owns each feed and approves its meaning?
4. Which commodity catalog, units of measure, conversion rules, storage profiles and controlled-product policies apply in each country?
5. Which country- and commodity-specific stockout thresholds, buffer stock, shelf-life, transfer and cold-chain rules are approved by clinical/logistics owners?
6. What organization/tenant model and country/administrative-area access scopes match the participating institutions?
7. Which user roles may propose, approve, dispatch and receive a transfer? Is maker-checker separation mandatory, and what approval thresholds apply?
8. What forecast horizons, training data, validation methodology and model owners are expected?
9. Which GHRPI factors/weights and fairness safeguards are acceptable, including remote-facility treatment and missing-data behavior?
10. Which routing data/service is licensed and authoritative, how are travel-time estimates validated, and should the first optimiser use straight-line pre-screening only?
11. What valuation basis and emissions methodology should support potential procurement avoidance and sustainability metrics?
12. What hosting region, data-residency, retention, incident-response and regulatory/legal review requirements apply to Kenya and Nigeria?
13. Should dashboard examples in this frontend be replaced with explicit demo fixtures or hidden until APIs return data? They currently include hardcoded metrics inconsistent with the 9 Kenya/7 Nigeria facility fixtures.
