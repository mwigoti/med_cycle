# MedCycle API contract

**Status:** partially implemented. The foundation, inventory, surveillance, capacity, demand forecasting, expiry-risk, GHRPI, resource optimisation, logistics route assessment, road disruption verification and transfer lifecycle routes are implemented. Dashboard aggregates and other future routes remain proposals; UUIDs in examples are schema placeholders, not live records.

## 1. Conventions

- Base path: `/api/v1/`; JSON request/response except explicitly GeoJSON endpoints and file downloads.
- Resource IDs: UUID strings. Country code is `KE` or `NG`; it is a filter/business code, never a row ID or authorization credential.
- Field casing: `camelCase` in HTTP JSON, `snake_case` in Django models. `drf-spectacular` schema is authoritative.
- Timestamps: RFC 3339 UTC (for example `2026-01-02T10:15:30Z`). Periods are ISO dates or RFC 3339 intervals with inclusive/exclusive semantics documented per endpoint.
- Quantities: decimal strings plus an explicit unit. Currency values: decimal strings plus ISO currency code. Never send money or measured amounts as binary floats.
- Lists: `page`, `pageSize` (default 50, maximum 200), `ordering`; response includes `count`, `next`, `previous`, and `results`. Large map queries require a bounding box or area and have a feature cap.
- Filters are intersected with the authenticated user's country and area grants. A request parameter cannot widen a grant.
- Provenance and freshness are included per record or in a documented aggregation metadata envelope. Missing values are `null`, never a fabricated zero.
- All write operations use validation, authorization, audit, and idempotency where duplicate submission could create a second job or action.

## 2. Authentication and session endpoints

JWT is required for workspace APIs. Public marketing content may remain static and does not need an API. Suggested routes (exact JWT package/configuration is an implementation choice):

| Method and path | Purpose |
| --- | --- |
| `POST /api/v1/auth/token/` | Exchange credentials for short-lived access and rotating refresh token |
| `POST /api/v1/auth/refresh/` | Rotate refresh token and issue access token |
| `POST /api/v1/auth/logout/` | Revoke/blacklist refresh token |
| `GET /api/v1/auth/me/` | Current user, memberships, roles and effective scopes |

Tokens must not be embedded in URLs. Browser implementation should prefer a secure, HttpOnly, SameSite refresh cookie with CSRF protection and keep access tokens in memory; if the frontend cannot support this flow, review the threat model before choosing an alternate storage strategy.

## 3. Country configuration and administration

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/countries/` | Enabled country configurations visible to the caller: currency, timezone, administrative levels, map bounds, enabled data layers and policy/config version |
| `GET /api/v1/countries/{countryCode}/admin-areas/` | Search hierarchy by `parentId`, `levelCode`, text and active date |
| `GET /api/v1/countries/{countryCode}/admin-areas/{id}/` | Area metadata and geometry/boundary version metadata |
| `GET /api/v1/countries/{countryCode}/data-quality/` | Ingestion freshness, coverage and issue counts visible to the caller |
| `GET /api/v1/countries/{countryCode}/sources/` | Authorized data-source catalog and last successful import metadata; never includes credentials |

The hierarchy labels are config values: Kenya County → Sub-county → Ward; Nigeria State → LGA → Ward. The country is the root. Do not expose a fixed `county` property for Nigerian responses.

## 4. Facility and map endpoints

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/facilities/` | Search by country, area, facility type, reporting status and derived resource status |
| `GET /api/v1/facilities/{facilityId}/` | Facility registry and reporting metadata |
| `GET /api/v1/facilities/{facilityId}/inventory/` | Authorized current inventory view for one facility |
| `GET /api/v1/map/layers/` | Layer catalog, availability, provenance and supported filters for country/area |
| `GET /api/v1/map/features/` | Bounded GeoJSON FeatureCollection for a layer; accepts `countryCode`, `layer`, `bbox`, `adminAreaId`, `from`, `to`, `commodityId`, `status` |

The map layer catalog can include facilities, shortage status, surplus candidates, expiry risk, verified disease signals, population, flood exposure, road network, travel-time accessibility and priority index. A layer is enabled only when an authorized source and processing method exist. Return `available: false` with a reason such as `NO_APPROVED_SOURCE` instead of filling the gap with simulated data. Data-heavy national layers may move to vector tiles after use and licensing are known.

Facility list response envelope (placeholder UUID is not a stored record):

```json
{
  "count": 0,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000001",
      "countryCode": "KE",
      "externalIdentifier": null,
      "name": "EXAMPLE ONLY — no facility record",
      "facilityType": {"code": "", "label": ""},
      "administrativeArea": {"id": "00000000-0000-4000-8000-000000000002", "levelCode": "", "name": ""},
      "location": null,
      "reporting": {"status": "unknown", "lastObservedAt": null, "lastReceivedAt": null},
      "resourceStatus": "unknown",
      "provenance": {"origin": "SIMULATED", "sourceId": null, "observedAt": null, "quality": "unknown"}
    }
  ]
}
```

GeoJSON coordinates follow RFC 7946 `[longitude, latitude]` order. Set `geometry: null` when no validated location exists. A feature's `properties` must include stable `id`, `countryCode`, `layer`, `provenance`, `observedAt`, and only the layer-specific attributes needed by the UI.

## 5. Dashboard, inventory, expiry and signals

Implemented surveillance/capacity contracts are documented in [surveillance-capacity-api-integration.md](surveillance-capacity-api-integration.md). Forecast submission/status/demand contracts and expiry-intelligence semantics are in [forecasting-and-expiry-integration.md](forecasting-and-expiry-integration.md). The baseline captures contextual inputs but does not apply unvalidated demand multipliers; proposed dashboard/map routes below are not all implemented.

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/dashboard/overview/` | KPI aggregates, priority counts and freshness for country/area/period |
| `GET /api/v1/dashboard/trends/` | Time series for requested metric codes and interval |
| `GET /api/v1/inventory/batches/` | Batch search by country, area, facility, commodity, stock status, expiry range and as-of time |
| `GET /api/v1/inventory/summary/` | Quantity/status aggregates grouped by commodity, facility or admin area |
| `GET /api/v1/inventory/by-commodity-area/` | Balances grouped by commodity and administrative area |
| `GET /api/v1/inventory/movements/` | Scoped append-only movement history |
| `POST /api/v1/inventory/movements/record/` | Transactionally record a stock change with idempotency |
| `POST /api/v1/inventory/fefo-issues/` | Atomically issue eligible lots in first-expiry-first-out order |
| `GET /api/v1/inventory/expiry-risk/` | Batches crossing configured expiry-risk windows; estimated value only if an approved price source exists |
| `GET /api/v1/inventory/stock-status/` | Current derived per-batch stock status |
| `GET /api/v1/signals/surveillance/` | Disease surveillance records, verification state and aggregation level |
| `GET /api/v1/signals/context/` | Separate flood/climate/accessibility indicators, never implicitly an outbreak confirmation |

Example dashboard query: `GET /api/v1/dashboard/overview/?countryCode=KE&adminAreaId={uuid}&period=30d`. The response should return a `metrics` object with `value`, `unit`, `change`, `window`, and provenance/quality metadata per metric. Counts must derive from eligible, current data and expose the denominator and cutoff. Currency metric values must use the selected country's configured code. The current frontend's `248`/`316` monitored-facility KPIs conflict with its 9/7 mock point records; server values must not mimic those constants.

Example batch row (no actual batch is represented):

```json
{
  "id": "00000000-0000-4000-8000-000000000003",
  "facilityId": "00000000-0000-4000-8000-000000000001",
  "commodity": {"id": "00000000-0000-4000-8000-000000000004", "code": "", "name": ""},
  "batchIdentifier": null,
  "quantityOnHand": "0",
  "quantityReserved": "0",
  "quantityAvailable": "0",
  "unit": "",
  "expiryDate": null,
  "daysOfStock": null,
  "stockStatus": "unknown",
  "asOf": null,
  "provenance": {"origin": "SIMULATED", "sourceId": null, "observedAt": null, "quality": "unknown"}
}
```

## 6. Forecast, prioritisation, optimisation and simulation jobs

| Method and path | Purpose |
| --- | --- |
| `POST /api/v1/forecast-runs/` | Submit a forecast job with country, scope, commodity IDs and horizon |
| `GET /api/v1/forecast-runs/{id}/` | Run metadata, uncertainty and result links |
| `POST /api/v1/priority-runs/` | Submit an explainable prioritisation run with config version |
| `GET /api/v1/priority-runs/{id}/` | Scores, factor contributions, missing inputs and evidence quality |
| `POST /api/v1/optimisation-runs/` | Submit a constrained candidate-generation job |
| `GET /api/v1/optimisation-runs/{id}/` | Solver status, data cutoff, candidate list and infeasibility reasons |
| `GET /api/v1/recommendations/{id}/` | Candidate detail, alternatives, safety checks, explanation, expiry and route assumptions |
| `POST /api/v1/scenario-runs/` | Submit isolated what-if inputs; no operational state changes |
| `GET /api/v1/scenario-runs/{id}/` | Baseline/scenario comparison and assumptions |
| `GET /api/v1/jobs/{jobId}/` | Shared job state and safe error detail |
| `POST /api/v1/jobs/{jobId}/cancel/` | Best-effort cancellation for cancellable work |

Optimisation example request:

```json
{
  "countryCode": "KE",
  "administrativeAreaId": null,
  "commodityIds": ["00000000-0000-4000-8000-000000000004"],
  "asOf": "2026-01-02T10:15:30Z",
  "constraints": {"minimumRemainingShelfLifeDays": null, "maximumRouteHours": null},
  "objectiveProfile": "approved-default"
}
```

The request supplies policy choices, not permission to bypass them. Server-side country configuration is authoritative. Missing or unapproved safety parameters must make a candidate ineligible or make the run fail validation.

Accepted asynchronous response:

```json
{
  "jobId": "00000000-0000-4000-8000-000000000005",
  "resourceId": "00000000-0000-4000-8000-000000000006",
  "status": "queued",
  "statusUrl": "/api/v1/jobs/00000000-0000-4000-8000-000000000005/",
  "resultUrl": "/api/v1/optimisation-runs/00000000-0000-4000-8000-000000000006/",
  "submittedAt": "2026-01-02T10:15:30Z",
  "idempotencyKey": "client-generated-key"
}
```

Job state values: `queued`, `running`, `succeeded`, `failed`, `cancel_requested`, `cancelled`. A succeeded job can still return solver result `FEASIBLE`, `OPTIMAL`, or `INFEASIBLE`; job state and solver state are different. Clients poll with backoff using `statusUrl`. Use `Idempotency-Key` on POST submissions and return the original job for a same-caller replay. Jobs are scoped to their owner/country grant; guessed UUIDs must not disclose existence.

## 7. Transfer workflow, logistics and sustainability

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/transfers/` | List transfers by country, area and workflow state |
| `POST /api/v1/transfers/create/` | Create an idempotent draft from a persisted optimisation recommendation |
| `GET /api/v1/transfers/{id}/` | Transfer lines, state and history |
| `POST /api/v1/transfers/{id}/submit/` | Submit a draft for approval |
| `POST /api/v1/transfers/{id}/approve/` | Approve as an authorized independent approver and reserve stock |
| `POST /api/v1/transfers/{id}/reject/` | Reject with a required reason |
| `POST /api/v1/transfers/{id}/prepare/` | Record preparation start |
| `POST /api/v1/transfers/{id}/dispatch/` | Record authorized dispatch and stock-out movement |
| `POST /api/v1/transfers/{id}/receive/` | Confirm received quantity and report discrepancy |
| `POST /api/v1/transfers/{id}/cancel/` | Cancel with reason under transition rules |
| `GET /api/v1/transfers/{id}/timeline/` | Read ordered transfer events and approval decisions |
| `POST /api/v1/logistics/route-assessments/` | Start asynchronous OSRM-compatible route assessment |
| `GET /api/v1/logistics/route-assessments/{id}/` | Poll assessment and alternatives |
| `GET /api/v1/logistics/routes/{id}/geojson/` | Read bounded GeoJSON for MapLibre |
| `GET /api/v1/logistics/disruptions/` | Current authorized route disruption/context layer |
| `POST /api/v1/logistics/disruptions/create/` | Submit a new, unverified disruption report |
| `POST /api/v1/logistics/disruptions/{id}/review/` | Confirm or reject a reported disruption with audit |
| `GET /api/v1/sustainability/summary/` | Modelled estimates and verified outcomes as separate metric series |

Creating or approving a recommendation never dispatches stock. Transfer review, preparation, dispatch and receipt are separate auditable transitions. Approving an order reserves inventory in a transaction; dispatch and receipt require separate authorized user actions. Row locks, state validation and deterministic movement idempotency keys prevent duplicate approval/execution. Sustainability reports distinguish `ESTIMATED` potential from verified outcomes and state transport assumptions/method versions.

## 8. Error format

All API errors use a stable envelope. Do not expose stack traces, SQL, source payloads, or whether a forbidden UUID exists.

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request could not be processed.",
    "details": {"countryCode": ["This country is outside the caller's scope."]},
    "requestId": "req-example"
  }
}
```

| HTTP status | Example code | Use |
| --- | --- | --- |
| 400 | `validation_error` | Invalid shape, unknown filter or field-level validation |
| 401 | `authentication_required` / `token_expired` | Missing or invalid credentials |
| 403 | `permission_denied` | Authenticated caller lacks role/scope |
| 404 | `not_found` | Missing or deliberately concealed out-of-scope object |
| 409 | `state_conflict` / `idempotency_conflict` | Invalid workflow transition or same key/different payload |
| 422 | `domain_rule_failed` | Valid request shape but impossible/ineligible domain request |
| 429 | `rate_limited` | Throttle exceeded, include `Retry-After` |
| 500 | `internal_error` | Unexpected failure with request ID only |
| 503 | `dependency_unavailable` | Required service temporarily unavailable |

Configure DRF exception handling to preserve this format for serializer errors, authentication, permissions, throttles and application/domain exceptions. OpenAPI must describe error responses on every operation.

## 9. Pagination, filtering, exports and OpenAPI

Use cursor pagination for high-volume chronological/audit streams and page-number pagination for bounded directories; document ordering stability. Whitelist sortable/filterable fields. Large report and GeoJSON exports should be asynchronous jobs with expiring, authorization-checked download URLs. Never return unbounded GeoJSON.

Publish `GET /api/schema/` as the OpenAPI JSON document and Swagger/Redoc only in authorized non-public environments. Add `@extend_schema` examples, tags and error responses; validate that the schema builds in CI. See [drf-spectacular](https://drf-spectacular.readthedocs.io/en/latest/readme.html).

## 10. Frontend adaptation required before enabling real API data

1. Add `src/services/api.ts`, typed request/response DTOs and a normalized API adapter; remove direct imports of `src/data.ts` from pages after a feature's endpoint is ready.
2. Replace the flattened `Facility` shape (`id`, `area`, `city`, `[longitude, latitude]`, `status`, one `stock` name, `days`) with UUID, `countryCode`, `externalIdentifier`, `facilityType`, administrative-area UUID/path, nullable GeoJSON location, reporting metadata, and provenance. Keep stock state in inventory/derived-signal DTOs.
3. Replace `inventoryRows` with country-aware inventory batch records (`id`, facility UUID, country commodity UUID, batch, on-hand/reserved/available quantity, unit, expiry, as-of, days-of-stock nullable, status, provenance). The current inventory rows contain no country field and remain unchanged when the selector switches to Nigeria.
4. Make `status` a derived response with `statusPolicyVersion`, threshold context and `asOf`; do not store it as facility master data. `days` becomes nullable and names its consumption period.
5. Country config changes from presentation-only `name/currency/admin/center/zoom/areas` to server config: currency code, time zone, level hierarchy, map bounds, policy version and layer availability. Area options become ID-bearing tree nodes.
6. Change map coordinates from anonymous tuples to GeoJSON geometry `[longitude, latitude]` and use layer catalog + bounded feature requests. Current `MapView` supports clustered facility points only; its layer selection restyles those points, not shortage, expiry, outbreak, population, flood, roads or travel-time features.
7. Change dashboard `trendData` from unlabeled week strings to time-bucketed, scoped metric points with dates, unit, denominator and provenance. Current KPIs and the seven trend points are hardcoded and not consistent with facility fixtures.
8. Model simulation as request + asynchronous job + result with baseline run, assumptions and uncertainty. Current result values are constants unrelated to scenario inputs.
9. Resource optimisation screens must consume recommendation/check/route records and show ineligible reasons; current generic table page is not an optimisation workflow. Sustainability values must carry `ESTIMATED` or verified provenance and a method.
10. Wire sign-in, role/scope-aware route guards, loading/empty/error/stale states, cancellation and polling. The current “Alex Morgan” identity is static, and no API client, auth state or mock API handler exists.

## 11. Explicit exclusions

This contract does not claim any live facility registry, inventory, outbreak, population, flood, road or surveillance integration. It does not promise autonomous transfers, patient-level data or a validated GHRPI/forecasting model. Enable each data domain only after its source, rights, owner, quality rules and refresh behavior are agreed.

## 12. GHRPI prioritisation API (initial implementation)

The implemented prioritisation routes are `POST /api/v1/prioritisation/runs/`, `GET /api/v1/prioritisation/runs/{id}/`, `GET /api/v1/prioritisation/scores/`, `GET /api/v1/prioritisation/rankings/` and `GET /api/v1/prioritisation/map/`. Runs are asynchronous and return `PENDING`, `RUNNING`, `COMPLETED` or `FAILED`. Score and ranking collections accept `countryCode`, `commodityId`, `administrativeAreaId`, `periodId` and `runId`. Historical rankings accept `compareToRunId` alongside one `runId`.

The model version, provisional weights, indicator contributions, missing reasons, data completeness and separate confidence accompany each score. Default weights are not approved for operational decisions. Read/write role grants and country/area scoping are enforced server-side. See [GHRPI methodology and payload examples](ghrpi-prioritisation.md) and the generated [OpenAPI schema](openapi-medcycle.yaml).

## 13. Resource optimisation API (initial implementation)

The implemented routes are `POST /api/v1/optimisation/runs/`, `GET /api/v1/optimisation/runs/{id}/`, `GET /api/v1/optimisation/recommendations/`, `GET /api/v1/optimisation/recommendations/{id}/` and `POST /api/v1/optimisation/recommendations/{id}/compare/`. Runs are Celery-backed and persist a solver status, model/objective versions, policy assumptions, data cutoff, input snapshot, recommendations and metrics. Recommendation reads require the caller's scope to cover both facilities. The compare action reports the saved optimiser result against the nearest-feasible-surplus baseline.

The optimiser currently runs one commodity at a time. It requires an explicit country/commodity transfer policy, sufficient non-stockout consumption history, eligible batch stock, fresh compatible receiving capacity, and a sourced route estimate. Missing route, demand, storage or cost evidence is reported as unavailable or failed; the service does not synthesize routes or treat unknown cost as zero. Recommendations have `advisoryOnly: true` and `approvalRequired: true`. Transfer APIs create a separate auditable workflow, revalidate data at approval, and never approve or execute automatically.

See [resource optimisation methodology and limitations](optimisation-engine.md) and the generated [OpenAPI schema](openapi-medcycle.yaml).

## 14. Logistics and transfer API implementation

OSRM-compatible routing is optional and Celery-backed. No road distance/time is invented when routing is absent. A caller can explicitly allow a straight-line approximation; it is labeled, has no travel-time estimate, and cannot be used as dispatch route evidence. Confirmed disruptions block intersecting route alternatives; flood exposure remains a separate contextual layer. Disruption submissions are `REPORTED` until a scoped reviewer confirms/rejects them.

Transfer creation only accepts a persisted optimization recommendation. The transfer API requires maker-checker approval, reserves inventory only after revalidating current policy, source surplus, destination need, expiry, receiving capacity, storage and cold-chain constraints, then requires independent logistics-operator preparation, dispatch and receipt actions. See [logistics routing and transfer workflow](logistics-transfer-integration.md) for payload examples, job states, role requirements and discrepancy handling.
