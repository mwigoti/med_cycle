# MedCycle database schema

This is a proposed PostgreSQL/PostGIS logical schema for the modular monolith. It is not a migration or a claim that operational datasets exist. Use UUID primary keys for all application entities; use country-specific external identifiers only as alternate keys with a source namespace.

## 1. Conventions

- Primary key: `id UUID`; create with `uuid.uuid4()` and expose in APIs as canonical UUID strings.
- Timestamps: `created_at`, `updated_at` in UTC. Observed/source event times are separate fields.
- Country context: every country-scoped row has a non-null `country_id`, directly or through a validated parent. Reject cross-country relations at the service/database constraint layer where possible.
- External identifiers: `(country_id, source_namespace, external_id)` uniqueness; nullable when a valid source ID has not been assigned. Never derive an external ID from a UUID.
- Provenance: attach a `provenance_record_id` to every imported or derived fact. Do not infer `VERIFIED` from successful parsing or from a source being official.
- Soft retirements/effective dating: use `valid_from`, `valid_to`, `retired_at` or versioned rows for registries and config that change over time. Avoid deleting historical facts needed to explain prior runs.
- Currency and quantity: PostgreSQL `NUMERIC`/Django `DecimalField`, never binary float. Store unit codes with measured quantities.
- Geometry: SRID 4326 at interchange; `PointField` for facilities, `MultiPolygonField` for administrative boundaries, and `LineStringField` for route geometries. Add GiST indexes. Use deliberate CRS transforms for metric operations.
- Source files and large immutable geodata belong in object storage; persist storage key, checksum, licence and import metadata in the database.

## 2. Entity map

```mermaid
erDiagram
  COUNTRY ||--o{ COUNTRY_ADMIN_LEVEL : defines
  COUNTRY ||--o{ ADMIN_AREA : contains
  ADMIN_AREA ||--o{ ADMIN_AREA : parent_of
  COUNTRY ||--o{ FACILITY : scopes
  ADMIN_AREA ||--o{ FACILITY : locates
  DATA_SOURCE ||--o{ IMPORT_BATCH : supplies
  IMPORT_BATCH ||--o{ PROVENANCE_RECORD : records
  DATA_SOURCE ||--o{ PROVENANCE_RECORD : identifies
  FACILITY ||--o{ INVENTORY_BATCH : stores
  COMMODITY ||--o{ INVENTORY_BATCH : classifies
  INVENTORY_BATCH ||--o{ INVENTORY_SNAPSHOT : snapshots
  INVENTORY_BATCH ||--o{ INVENTORY_MOVEMENT : changes
  COUNTRY ||--o{ FORECAST_RUN : scopes
  FORECAST_RUN ||--o{ FORECAST_POINT : emits
  COUNTRY ||--o{ OPTIMISATION_RUN : scopes
  OPTIMISATION_RUN ||--o{ RECOMMENDATION : returns
  RECOMMENDATION ||--o{ RECOMMENDATION_CHECK : explains
  RECOMMENDATION ||--o{ TRANSFER : may_propose
  TRANSFER ||--o{ TRANSFER_LINE : contains
  TRANSFER ||--o{ TRANSFER_EVENT : audits
```

The ER diagram focuses on key paths; the full model inventory follows.

## 3. Identity, country and geography tables

| Table | Important fields | Constraints and indexes |
| --- | --- | --- |
| `identity_user` | UUID, login/email, display name, active flag, auth timestamps | Unique normalized login; use a custom Django user model before first migration |
| `identity_organization` | UUID, name, organization type, active flag | Name is not a security boundary |
| `identity_membership` | user, organization, active, starts/ends | Unique active membership per user/org |
| `identity_role_grant` | membership, role code, country nullable only for platform role, optional admin area, grantor, starts/ends | Index by user + country + area + role; validate area country matches grant country |
| `country` | UUID, ISO alpha-2 code, name, currency code, IANA time zone, enabled | Unique code; code used as stable lookup not primary key |
| `country_admin_level` | country, ordinal, code, label singular/plural, parent level code, external namespace | Unique `(country, ordinal)` and `(country, code)`; active/effective dates |
| `administrative_area` | UUID, country, parent, level code, name, source namespace/external ID, validity dates, `MultiPolygonField(srid=4326)` nullable, provenance | Unique source identifier tuple; GiST boundary index; btree country/parent/level; same-country parent validation |
| `country_configuration_version` | country, version, effective dates, labels, currency, timezone, map bounds, policy JSON, editor, approval timestamp | Immutable after activation; config JSON schema validated; policy changes audited |

`country_admin_level` supplies the legal sequence. Kenya config uses Country → County → Sub-county → Ward; Nigeria uses Country → State → LGA → Ward. Country is a `Country` row rather than a duplicate administrative-area level. The API can return a virtual country root plus descendant areas. Keep country-specific external codes on each area and preserve retired boundaries as versions rather than overwriting historical run context.

## 4. Provenance and data-quality tables

| Table | Important fields | Constraints and indexes |
| --- | --- | --- |
| `data_source` | UUID, country nullable for cross-country source, source name/owner, source type, endpoint or internal reference, licence, terms, active state, steward | Store credentials elsewhere; do not persist secrets/PHI in source metadata |
| `import_batch` | UUID, source, country, submitted by, dataset version, source file URI/checksum, received/started/completed timestamps, state, row counts, validation summary | Unique idempotency/source-file checksum per source as agreed; index source + received time |
| `provenance_record` | UUID, origin enum, source nullable, import batch nullable, source record ID, source dataset/version, observed time, received time, verification state, quality grade/score, transformation name/version, parent provenance IDs, notes | Origin: `SIMULATED`, `ESTIMATED`, `VERIFIED`, `PUBLIC_SOURCE`; verification status is separate; index origin + source + observed time |
| `data_quality_issue` | UUID, import batch or record reference, code, severity, field path, safe detail, state, reviewer, resolution time | No sensitive source payload in issue text; index state/severity |

Use a normalized provenance relation or an explicit provenance bridge for derived rows with multiple parents; do not collapse multiple evidence sources into a single fake source. Derived outputs should retain all input provenance IDs or a run-input manifest.

## 5. Facilities, commodity catalog and inventory

| Table | Important fields | Constraints and indexes |
| --- | --- | --- |
| `facility` | UUID, country, admin area, external ID namespace/value, name, facility type code, `PointField(srid=4326)` nullable, operational status, source registry, valid dates, provenance | Unique country + namespace + external ID; GiST point index; btree country + area + status; point must fall within configured country/area when valid geometry exists |
| `facility_reporting_state` | facility, reporting status, last reported/received timestamps, expected cadence, current source | Unique facility + source; staleness derived using config/cadence, not hardcoded in UI |
| `facility_capacity_observation` | facility, observed time, capacity measures with unit, provenance | Append-only; no invented beds/occupancy; index facility + observed time |
| `commodity` | UUID, stable internal code, canonical name, category, base unit code, product/clinical metadata fields as approved | Unique internal code; no country-specific source IDs here |
| `commodity_compatibility` | UUID, commodity pair, compatible flag, handling explanation | Unique ordered pair; self compatibility is forbidden |
| `country_commodity` | country, commodity, local display name/code, local units, conversion factor/version, regulatory/storage flags, active state, provenance | Unique country + commodity + source namespace + local code; conversions require explicit unit dimensions and review |
| `storage_requirement` | commodity, temperature range/unit, cold-chain flag, handling requirements, valid dates, source/provenance | Effective-dated and approved; no free-form string used for compatibility decisions |
| `inventory_policy` | country, optional commodity, expiry-risk days, critical/watch days-of-stock thresholds, provenance | Unique country + commodity/default policy; configuration is absent until approved |
| `inventory_batch` | UUID, facility, commodity, lot ID, quantity received, on-hand/reserved balance, manufacture/expiry dates, storage condition, supplier reference, source/provenance | Unique `(facility, commodity, lot)`; checks on nonnegative quantities and reserved <= on-hand |
| `inventory_snapshot` | UUID, batch, captured time, on-hand quantity, reserved quantity, unit, source, provenance | Check `on_hand >= 0`, `reserved >= 0`, `reserved <= on_hand`; index batch + captured time and facility/time through batch |
| `inventory_movement` | UUID, batch, movement type, signed on-hand/reserved deltas, unit, occurred/recorded time, reference type/UUID, reason, actor/source, idempotency key, provenance | Append-only; unique idempotency key per batch; corrections are reversing movements, not destructive edits |
| `consumption_observation` | UUID, facility, country commodity, interval start/end, quantity, unit, method, provenance | `end > start`; unique source-period key; index facility + commodity + interval |

Stock balance is based on the latest accepted snapshot plus subsequent accepted movements. Available quantity is `on_hand - reserved`. Days of stock is derived only when a supported consumption rate exists; return `null` when consumption basis is missing or zero, and carry the calculation window/version. Status (`critical`, `watch`, `healthy`) is a derived signal using approved country/commodity thresholds and freshness, not a permanent facility attribute.

## 6. Disease and contextual signals

| Table | Important fields | Constraints and indexes |
| --- | --- | --- |
| `disease` | UUID, stable code, approved display label, case definition reference/version | Unique stable code; scoped label policy if necessary |
| `surveillance_signal` | UUID, country, disease, admin area or facility, event/report interval, aggregate count/unit, verification status, confidence, report status, provenance | Index country + disease + interval and GiST location via area; no patient identifiers in initial scope |
| `contextual_indicator` | UUID, country, indicator type (e.g. flood exposure), area/geometry, observed interval, value/unit, confidence, provenance | Kept separate from disease signal table; must never by itself set `outbreak=true` |

Only data owners can define whether surveillance aggregates are publishable at a given geography and time window. Suppress or aggregate small counts where disclosure risk requires it.

## 7. Analysis, logistics and sustainability

| Table | Important fields | Constraints and indexes |
| --- | --- | --- |
| `analysis_job` | UUID, job type, country, requester, state, submitted/started/finished times, progress, safe error code, input manifest, idempotency key | State machine; unique requester + idempotency key; index country + state + submitted time |
| `forecast_run` | UUID, country, commodity/facility scope, horizon, model/version, parameters, data cutoff, input manifest, uncertainty method, job FK, provenance | Immutable run metadata; index scope + created time |
| `forecast_point` | UUID, run, facility/area, country commodity, target interval, point estimate, lower/upper bounds, unit, stockout date nullable | Unique run + target + scope; estimates retain source/run lineage |
| `priority_run` | UUID, country/area, formula/version, weights, data cutoff, missing-data policy, validation status, job FK | Immutable configuration and run snapshot |
| `priority_score` | UUID, run, facility, score/classification, factor contribution JSON or normalized factors, evidence quality, missing factors, explanation, provenance | Unique run + facility; no single score without factor and uncertainty detail |
| `road_network_version` | UUID, country, source, licence, version, CRS, import batch, checksum, validity | Source and licence required before use |
| `route_estimate` | UUID, origin facility, destination facility, network version, `LineStringField(srid=4326)` nullable, distance/time/cost with units/currency, method/version, observed/computed time, constraints, provenance | GiST route index; invalidate/recompute when network or disruption versions change |
| `route_disruption` | UUID, country, geometry/area, disruption type, start/end, severity, source, verification, provenance | GiST and active-time indexes; environmental estimates separate from confirmed closures |
| `route_assessment` | UUID, country, origin/destination, status/task, provider/profile/method, selected route, isolation risk, warning/error | Facility and country scope match; async provider work; straight-line fallback explicitly approximate |
| `transport_route` | UUID, assessment, country, origin/destination, rank, `LineStringField(srid=4326)`, distance/time, OSRM/approximation method, accessibility, provenance and assessment time | Unique alternative rank per assessment; approximation has no travel time; confirmed closures block selection |
| `route_segment` | UUID, route, ordered geometry, distance/duration, road-class/name and provider metadata | Unique route + segment sequence; GeoJSON uses `[longitude, latitude]` |
| `road_disruption_review_record` | UUID, disruption, actor, prior/new verification and reason | Append-only reviewer history; one review from `REPORTED` |
| `transport_capacity` | UUID, country, organization, mode/vehicle, capacity/unit, vehicle count, cold/frozen capability, validity and provenance | Positive capacity/count and valid interval; no unit conversions are inferred |
| `logistics_constraint` | UUID, country, kind/code, JSON scope, validity and provenance | Unique country/code/effective start; active policy must be explicitly configured |
| `optimisation_run` | UUID, country/area/commodity scope, model version, objective/constraints, policy version, data cutoff, solver status, job FK, input manifest | Immutable; store solver status and duration |
| `recommendation` | UUID, run, source/destination facility, country commodity, batch, quantity/unit, shelf-life result, route estimate, cost, estimated benefit, rank, explanation, expiry time | Unique run + rank; candidate quantities must meet source/destination, compatibility, shelf-life and transport checks |
| `recommendation_check` | UUID, recommendation, check code/version, result, threshold/value/unit, explanation, provenance refs | Every required safety check present; failed/unknown checks cannot produce an eligible recommendation |
| `transfer_order` | UUID, country, recommendation, source/destination, optional assessed route, status, requester, idempotency key, frozen assumptions and action times | One order per recommendation; same-country facilities; state transitions are transaction-locked |
| `transfer_item` | UUID, order/recommendation, source batch, commodity, requested/approved/dispatched/received/discrepancy quantities and unit | One recommendation-backed item per order; state-dependent quantity checks |
| `approval_record` | UUID, order, one approve/reject decision, actor, required reason, reviewed assumption snapshot and request ID | Unique per order; approver differs from creator; approval reserves stock transactionally |
| `transfer_event` | UUID, transfer, from/to state, actor, timestamp, reason, metadata, request and idempotency keys | Append-only audit; unique idempotency key per order; no autonomous physical movement |
| `scenario_run` | UUID, country/scope, scenario inputs, baseline run IDs, model versions, job state, output JSON/version, data cutoff | Outputs segregated; never writes operational inventory/transfer rows |
| `impact_estimate` | UUID, country, run/transfer link nullable, metric code, estimate, unit, method/version, assumptions, provenance, period | Explicitly marked estimated/modelled; estimates and verified outcomes use separate record type/status |
| `verified_impact` | UUID, confirmed transfer/action, metric, measured value/unit, observed time, verification actor, provenance | Only recorded from an approved source/evidence; never auto-promote estimates |

The implemented optimisation slice stores explicit country/commodity policy (`country_transfer_policy`), active inventory commitments (`inventory_commitment`), sourced commodity route estimates (`route_estimate`), and advisory `optimisation_run` / `recommendation` records. The run stores its frozen JSON candidate input snapshot and policy assumptions for reproducibility. Passed/failed checks are currently JSON fields on each recommendation and rejected-candidate details on the run; normalize into `recommendation_check` if requirements and governance need evolve independently. Logistics route assessment has a separate route representation because provider route geometry is not commodity-specific capacity/cost evidence. The transfer workflow has approval/reservation, dispatch, receipt and append-only audit; no transfer step is triggered by optimisation or Celery.

## 8. Surveillance and facility capacity

- `Disease` is a shared reportable-condition catalogue.
- `SurveillanceSource` identifies national, facility, public, partner, model and synthetic inputs.
- `ReportingPeriod` is country-bound, constrained to a non-reversed interval, and unique by country/type/dates.
- `SurveillanceReport` stores report submission/review metadata with source and provenance.
- `DiseaseSignal` links disease, country, optional administrative area, reporting period, source, provenance, and optional report. Clinical counts are nullable. Classification is separate from verification; modelled-risk signals cannot store observed counts. Country relationships are validated.
- `FacilityCapacity` is unique per facility/period and holds nullable bed, staff, capability and cold-chain values with provenance.
- `StorageCapacity` is unique by facility, period, storage type and unit. `FacilityServiceCapability` is unique by facility, period and service code.
- Capacity observations must use a reporting period from the facility's country. Unknown values remain null. Database checks reject occupied/available quantities beyond reported totals; model validation also checks combined occupied plus available beds.

## 9. Demand forecasting and expiry context

- `forecast_run` stores country/facility/commodity scope, requester, requested/actual method, model version, async task status, input date range, generated/completed timestamps, input summary, quality warnings and generic failure details.
- `forecast_point` stores one estimated demand quantity per target date and unit with optional uncertainty bounds; a run/date pair is unique. Insufficient inputs produce no fabricated forecast points.
- `stockout_period` stores half-open date intervals and provenance used to exclude censored consumption from the baseline.
- `population_context`, `supplier_lead_time` and `commodity_price_observation` are separately sourced, time-bounded context. Prices are only used when explicitly verified, quality-rated, unit/currency-matched, and sourced outside synthetic feeds.
- The analytical calculations live in the framework-independent `engines/demand/` package. Django ORM reads/writes and Celery orchestration remain in `apps/forecasting` and inventory services.

## 9. Audit, retention and database safeguards

Create append-only `audit_event` rows with actor, action, object type/UUID, country scope, request/job IDs, before/after field allowlist, reason and timestamp. Do not copy secret values or source documents into audit JSON. Protect audit storage from application-role update/delete privileges where deployment design allows.

Use database constraints for simple invariants (positive quantities, valid date ranges, unique source identities), service transactions for cross-row rules, and scheduled consistency jobs for derived balance checks. Consider time partitioning only after observed row volume and query patterns justify it. Use PostgreSQL row-level security as defense in depth only if connection pooling/session context is safely designed; application querysets must always enforce scope regardless.

## 10. Migration and seed-data policy

1. Install PostGIS and the Django GIS backend before first schema migration.
2. Create a custom user model in the first migration.
3. Load country codes/config skeletons through versioned migrations or a controlled admin import; keep authority boundaries and thresholds unset until sources/owners approve them.
4. Development fixtures, if added, must be clearly marked `SIMULATED`, carry synthetic provenance and never be loaded into production by default.
5. Never copy the frontend facility names, inventory quantities, surveillance signals, dashboard values or 2025 expiry dates into a production database.
