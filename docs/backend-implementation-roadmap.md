# MedCycle backend implementation roadmap

**Status:** proposed sequence; backend implementation has not started. This sequence assumes the architecture in [backend-architecture.md](backend-architecture.md) and the contracts in the neighboring documents.

## Delivery principles

- Resolve the decisions that affect data rights, identity scope, operational policy and source data before loading real operational records.
- Keep the backend a modular monolith. Separate calculations into testable engine packages; do not split services prematurely.
- Ship useful read-only integration slices before write workflows.
- Preserve provenance and policy/model versions from the first persisted record.
- Never turn frontend mock records into production fixtures or quietly substitute synthetic data when an integration is unavailable.
- Use the OpenAPI schema as the frontend/backend agreement. Keep adapters and generated DTOs in the frontend; do not couple React pages to Django models.

## Phase 0 — Product and data decisions

**Outputs**

- Confirm organization/tenant model, roles, country/area scope, approval steps and maker-checker requirements.
- Identify authorized sources and named owners for administrative boundaries, facility registry, commodity catalog, inventory, consumption, surveillance, climate, roads and population layers.
- Record source licences, refresh cadence, time zones, external identifier formats, retention and quality rules.
- Approve initial stock thresholds, minimum shelf life, storage compatibility and unit conversion policy per country/commodity.
- Approve forecast scope, GHRPI factors/weights and missing-data/fairness treatment, optimizer objective and sustainability methods—or explicitly defer those modules.
- Confirm hosting region, data-residency, incident response, privacy/legal review and backup requirements.

**Exit gate:** no production feed is ingested until it has a source owner, permitted use, schema, provenance rules and operational interpretation. Unapproved policy remains unavailable in country config.

## Phase 1 — Repository and runtime foundation

**Outputs**

- Add a backend project beside the frontend with pinned Python dependencies and reproducible lock file.
- Configure Django 5.2 LTS, DRF, GeoDjango, PostGIS, Celery, Redis, JWT and drf-spectacular through environment-specific settings.
- Create a custom user model in the initial migration, organization/membership/role-grant tables, standard request IDs and structured logging.
- Add database, worker, and web health/readiness checks; local development profile; secrets template without real credentials.
- Establish CI for formatting, static checks, migrations, unit/API tests, OpenAPI generation and dependency scan.

**Exit gate:** clean local startup; database migrations and PostGIS checks succeed; API schema endpoint builds; no default public write access; no operational records are seeded.

## Phase 2 — Country configuration, hierarchy and provenance

**Outputs**

- Implement Country, CountryAdminLevel, AdministrativeArea, CountryConfigurationVersion, DataSource, ImportBatch, ProvenanceRecord and DataQualityIssue.
- Load only approved country/configuration skeletons and licensed geography. Preserve boundary/source version and effective dates.
- Add GeoDjango/PostGIS indexes, geometry validation, source checksum and idempotent import command patterns.
- Implement `/countries/`, `/admin-areas/`, `/sources/` and `/data-quality/` read APIs.
- Publish country-level administrative hierarchy without hardcoding frontend labels.

**Exit gate:** hierarchy tests prove Kenya County → Sub-county → Ward and Nigeria State → LGA → Ward; cross-country parent references are rejected; missing geometry is represented honestly.

## Phase 3 — Identity, scoped access and API contract baseline

**Outputs**

- Implement JWT login/refresh/revoke, auth-me, scoped role grants, DRF permissions, scoped querysets, audit events and rate limits.
- Implement common pagination, filtering, error envelope, idempotency support and OpenAPI descriptions.
- Establish security test matrix for country/area boundaries before any sensitive endpoints ship.

**Exit gate:** negative authorization tests cover country and descendant-area access, cross-scope UUIDs, aggregates, maps, exports and asynchronous job results.

## Phase 4 — Facility directory and read-only map

**Outputs**

- Implement Facility and reporting-state models with external identifiers, location, source, verification and freshness metadata.
- Load a controlled sample only if the data owner and licence approve; otherwise use synthetic fixture namespace isolated from production.
- Implement `/facilities/`, facility detail, `/map/layers/`, bounded GeoJSON `/map/features/`, layer availability and data-quality endpoints.
- Add frontend API client/adapter for country selectors, directory, map points and visible stale/error/no-data states.
- Keep facility master status separate from inventory status.

**Exit gate:** MapLibre reads authorized real or clearly simulated GeoJSON, validates coordinate order/CRS, enforces bbox/feature caps, and never returns a disabled/unlicensed layer as live data.

## Phase 5 — Catalog and inventory read slice

**Outputs**

- Implement Commodity, CountryCommodity, StorageRequirement, InventoryBatch, InventorySnapshot, InventoryMovement and ConsumptionObservation.
- Implement idempotent ingestion, unit validation, balance reconciliation, stock freshness, status derivation and batch expiry queries.
- Implement inventory batches, facility inventory, summary aggregates, expiry risk and associated dashboard metrics.
- Replace the hardcoded inventory array with country-aware batch DTOs; ensure changing country changes inventory records and labels correctly.

**Exit gate:** balance and unit invariants pass; `daysOfStock` returns null when its rate basis is absent; no unsupported currency valuation appears; status tests identify their policy version.

## Phase 6 — Dashboard, alerts and signal integration

**Outputs**

- Implement scoped dashboard overview/trends/priority queue and metric definitions with denominators, periods and freshness.
- Implement separate Disease/SurveillanceSignal and ContextualIndicator paths, verification status and disclosure/small-count controls.
- Add charts for only metrics supported by approved sources; display unavailable/stale states rather than invented values.
- Adapt frontend KPIs from hardcoded constants to response metrics, and align trend data to dated buckets.

**Exit gate:** dashboard totals reconcile with authorized source records and filters; disease signals are not inferred from flood/climate indicators; provenance renders for each aggregate.

## Phase 7 — Forecasting and prioritisation engines

**Implemented slice:** asynchronous `ForecastRun`/`ForecastPoint`, a framework-independent moving-average engine with conservative two-cycle monthly seasonality, stockout-period exclusion/warnings, scoped forecast APIs, and expiry intelligence with reliable-price gating. This baseline is not a validated demand model; see [forecasting-and-expiry-integration.md](forecasting-and-expiry-integration.md).

**Outputs**

- Implement Celery-backed ForecastRun/Point and PriorityRun/Score lifecycle, immutable inputs, job polling/cancellation, data cutoff and algorithm version.
- Build pure calculation packages for baseline forecasting and configurable GHRPI before model sophistication; define uncertainty, missing-data, validation and fairness criteria with domain owners.
- Add frontend async job polling, factor breakdowns, evidence quality and stale input warnings.

**Exit gate:** reproducible run from a frozen input manifest; benchmark/validation method documented; score explanation and uncertainty visible; no unreviewed score presented as authoritative.

## Phase 8 — Route intelligence and constrained optimisation

**Implemented slice:** versioned route input, country/commodity default-deny transfer policy, sourced batch-level CP-SAT allocation, FEFO supply, demand/safety-stock/commitment accounting, receiving-storage and cold-chain gates, nearest-feasible baseline, persisted input snapshots, comparison metrics, scoped APIs and advisory-only recommendations. See [optimisation-engine.md](optimisation-engine.md). Licensed road-network ingestion, live route updates, transfer approval/execution and frontend integration remain future work.

**Outputs**

- Approve and load licensed road network and route-disruption data; implement RouteEstimate with versioned inputs and limitations.
- Implement OR-Tools candidate generation with documented integer scaling, solver status, constraints and alternatives.
- Enforce source surplus, recipient demand, shelf-life, batch, storage/cold-chain, route, cost/availability and country policy checks.
- Persist OptimizationRun, Recommendation and each RecommendationCheck; expose `INFEASIBLE` and failed/unknown reasons.
- Adapt the UI to show full evidence and no autonomous action; recommendation-to-proposal requires user request.

**Exit gate:** safety/property tests demonstrate that no candidate is returned eligible if a mandatory check is failed or unknown. Solver result cannot mutate stock or dispatch records.

## Phase 9 — Transfer workflow and audit trail

**Outputs**

- Implement proposed → approved → in transit → received/rejected/cancelled workflow with optimistic locking and idempotency.
- Enforce maker-checker separation, exact approved batch/quantity/route terms, dispatch and receipt evidence, immutable transfer events and inventory reconciliation.
- Integrate notifications only after approved channel and operational procedures are selected.

**Exit gate:** concurrent/stale transitions, self-approval, partial receipt, cancellation and duplicate command cases have explicit expected results. Inventory changes only through approved movement evidence/imports.

## Phase 10 — Scenarios, sustainability and exports

**Outputs**

- Implement isolated scenario input/output versions and comparisons against frozen baseline runs.
- Implement estimated impact separately from verified outcome; add formula, currency, factor and emissions source metadata.
- Add asynchronous report/GeoJSON exports with scope checks, short-lived download links and audit events.

**Exit gate:** scenario runs cannot write operational records; modeled estimates never render as verified outcomes; export authorization is checked at creation and download.

## Phase 11 — Pilot hardening and operational readiness

**Outputs**

- Perform performance profiling for national-scale spatial queries, map feature caps, large imports and dashboard aggregates.
- Validate database backups/PITR, recovery, Celery queue operations, alerting, migration/rollback process, logging and dependency/container security.
- Conduct role/scope penetration tests and legal/privacy review for each live dataset and country.
- Pilot with one approved country/area and a narrow resource workflow; use feature flags and a rollback path.

**Exit gate:** named owners accept source freshness/quality SLAs, model limitations, security controls, user training, incident response and rollback criteria before wider rollout.

## Frontend integration sequence

1. Add `src/services/api.ts`, environment-based API URL and typed response DTOs.
2. Add loading/error/stale/no-data handling and an API adapter while retaining explicit local simulated mode.
3. Integrate country config and facility/geospatial reads first; test country selector and map bbox/layer behavior.
4. Integrate catalog/inventory, replace stale static batch dates and separate facility records from stock records.
5. Integrate dashboard and dated trend endpoints; remove static KPI figures and ensure response denominators/freshness are displayed.
6. Add async job polling for forecast/priority/optimization/scenario; link results to immutable run IDs.
7. Add authenticated role/scope-aware UI for route assessment and transfer workflow; production activation remains gated on local approval policy, source contracts and operator training.
8. Keep the frontend demo fallback visibly labelled `SIMULATED`; never silently fall back to demo records when an API call fails.

## Cross-cutting verification gates

- **Domain:** country hierarchy, identifiers, quantities/units, expiry, status policy, idempotency and state-machine invariants.
- **Security:** every endpoint/aggregate/export/job result under role × country × area matrix; JWT lifecycle; audit coverage.
- **GIS:** axis order, CRS transforms, geometry validity, spatial index plan, bbox caps and boundary licensing.
- **Analytics:** frozen-input reproducibility, solver statuses, model versioning, uncertainty, missingness and safe no-solution behavior.
- **Data:** provenance, observation versus ingestion times, stale-feed behavior, source reconciliation, import replay and correction flows.
- **Operations:** backups/restore, monitoring, queue failure/retry, safe migrations, capacity and incident response.
- **Frontend:** generated OpenAPI client/schema compatibility, correct Kenya/Nigeria behavior, async job states and truthful synthetic/estimated/verified labels.

## Dependencies and unresolved blockers

Phase 0 decisions are blockers for production data and policy, but not for a synthetic-only backend skeleton. Real facility records, stock thresholds, clinical compatibility, routing, GHRPI weights, environmental layers and impact assumptions must stay disabled or explicitly illustrative until authorized owners resolve the questions in [backend-architecture.md](backend-architecture.md#10-architecture-assumptions-and-unresolved-decisions).
