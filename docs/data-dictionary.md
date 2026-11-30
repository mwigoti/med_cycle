# MedCycle data dictionary

This dictionary defines the canonical API vocabulary and the preferred database meaning for current and planned frontend fields. Field names in API JSON use `camelCase`; database columns use `snake_case`. UUID IDs and provenance are required for persisted domain facts unless a row is an explicit, non-persisted aggregate.

## 1. Provenance, verification and quality

The existing frontend-era sketch defines `DataProvenance = SIMULATED | ESTIMATED | VERIFIED | PUBLIC_SOURCE`. That list is useful for badges but mixes **where/how data originated** with **whether it was checked**. Preserve the visible terms while separating them in backend storage/API:

| API field | Values | Meaning |
| --- | --- | --- |
| `origin` | `SIMULATED`, `ESTIMATED`, `PUBLIC_SOURCE`, `OPERATIONAL_SOURCE` | How the value entered the system. A public source is not automatically accurate or current. `OPERATIONAL_SOURCE` means an authorized, non-public operational feed/entry. |
| `verificationStatus` | `NOT_REQUIRED`, `UNVERIFIED`, `PENDING`, `VERIFIED`, `REJECTED` | Review/validation state. `VERIFIED` means the stated verification workflow passed, not that future truth is guaranteed. |
| `quality` | `HIGH`, `MEDIUM`, `LOW`, `UNKNOWN` | Completeness/consistency/fitness for the specific use. It is not a confidence interval. |
| `source` | `null` or source summary | Source UUID/name, dataset version, licence/reference. Never include credentials. |
| `observedAt` | RFC 3339 timestamp or `null` | When the source says the fact was observed/measured. |
| `receivedAt` | RFC 3339 timestamp | When MedCycle received/ingested the record. |
| `method` / `methodVersion` | string or `null` | Transformation/model and version for derived values. |
| `lineageIds` | UUID array | Parent records/runs used to derive a value, if permitted to expose. |

Mapping frontend labels: `SIMULATED` → origin `SIMULATED`; `ESTIMATED` → origin `ESTIMATED`; `PUBLIC_SOURCE` → origin `PUBLIC_SOURCE`; `VERIFIED` → `verificationStatus: VERIFIED` plus the true underlying origin. Do not mark a public-source row verified unless its content passed a documented verification rule. A synthetic fixture can never be verified operational data.

## 2. Shared conventions and enums

| Concept | Type/format | Null behavior / invariant |
| --- | --- | --- |
| `id` | UUID string | Stable, opaque resource identifier; never parse country or source from it |
| `countryCode` | ISO alpha-2 string; initially `KE` or `NG` | Required for country-scoped facts; must match related entities |
| `administrativeArea.id` | UUID string | Stable internal area ID |
| `administrativeArea.levelCode` | country-configured string (`county`, `sub_county`, `state`, `lga`, `ward`, etc.) | Must exist in country's effective configuration; display label supplied separately |
| `externalIdentifier` | string + `namespace` | Nullable; uniqueness is country + namespace + value, not value alone |
| `coordinates` | GeoJSON geometry, SRID 4326; points in `[longitude, latitude]` order | `null` if absent or not validated; never use `[lat, lng]` |
| `unit` | UCUM-compatible or explicitly governed code | Required for measured quantity; conversion needs an approved conversion record |
| `money` | decimal string and ISO 4217 currency | Never a float; null if valuation basis unavailable |
| `status` | derived enum | Include `asOf` and policy/version; unknown if required inputs are missing/stale |
| `asOf` | RFC 3339 UTC timestamp | Required for snapshot/aggregate semantics; means the effective cutoff, not request time |
| `validFrom`, `validTo` | RFC 3339 or ISO date interval | Effective dates for registry/configuration; `validTo: null` means current, not unknown |

Shared status values where applicable: `critical`, `watch`, `healthy`, `unknown`. These are not interchangeable with API job state or transfer state. UI copy may display “Monitor” for `watch`, but API value remains `watch`.

## 3. Country configuration

| API field | Type | Meaning |
| --- | --- | --- |
| `code` | string | Country business code (`KE`, `NG`) |
| `name` | string | Configured display name |
| `currencyCode` | ISO 4217 string | Country accounting/display currency (`KES`, `NGN` initially) |
| `timeZone` | IANA timezone string | Country-local schedules; transport timestamps remain UTC |
| `administrativeLevels[]` | ordered objects `{code,labelSingular,labelPlural,parentCode,ordinal}` | Kenya County → Sub-county → Ward; Nigeria State → LGA → Ward |
| `mapBounds` | GeoJSON bbox / `[west,south,east,north]` | Derived from an approved country boundary source; not hand-typed presentation config |
| `enabledLayers[]` | layer descriptors | Only configured, licensed, authorized and populated layers are enabled |
| `configurationVersion` | string/UUID | Immutable version used for a calculation |
| `policyVersion` | string/UUID | Version of approved stock, shelf-life, transfer and prioritisation policy |

## 4. Facility

| API field | Type | Current frontend field | Meaning / required change |
| --- | --- | --- | --- |
| `id` | UUID | `Facility.id` string values like `KE-001` | Replace with UUID; current string values are mock identifiers, not registry IDs |
| `countryCode` | string | None | Add; must not be inferred from ID prefix |
| `externalIdentifier` | `{namespace,value}` or null | None | Add country-specific official/source identifier without hardcoding format |
| `name` | string | `name` | Facility display name; retain source spelling and aliases separately |
| `facilityType.code/label` | object | `type` string | Normalize into a configurable classification; preserve source category |
| `administrativeArea` | UUID + level code + label/path | `area`, `city` strings | Replace labels as foreign key identity; nested labels are presentation only |
| `location` | GeoJSON Point or null | `coordinates: [lng,lat]` | Use GeoJSON point; include validation/CRS and provenance |
| `operationalStatus` | enum | None | Registry/operating state; distinct from inventory signal |
| `reporting` | object | None | `status`, `lastObservedAt`, `lastReceivedAt`, `cadence`, data source |
| `resourceStatus` | enum | `status` | Derived from authorized current observations and country/commodity policy; not stored on facility |
| `provenance` | provenance metadata | `provenance: 'SIMULATED'` | Expand into origin, verification, quality, source, observation/receipt times |
| `capacityObservations[]` | typed measures | Example prompt only; absent from current code | Time-stamped and unit-tagged values; do not infer capacity |

## 5. Commodity, batch and inventory

| API field | Type | Current frontend field | Meaning / required change |
| --- | --- | --- | --- |
| `commodity.id` | UUID | None | Add; stable catalog resource |
| `commodity.code` | string | None | Governed internal code; country identifiers belong in country commodity mapping |
| `commodity.name` | string | `stock` (facility's one commodity name) or `inventoryRows.commodity` | Keep catalog name separate from quantity/status |
| `category` | code + label | `category` | Normalize category and return label |
| `batch.id` | UUID | None | Add; stable batch record identity |
| `batch.identifier` | string or null | None | Source batch/lot number; access may be restricted |
| `batch.expiryDate` | ISO date or null | `expiry` formatted text | Use ISO date; null only when source/policy permits |
| `quantityOnHand` | decimal string | `stock` numeric | Add unit, as-of and source; no display-only fake quantity |
| `quantityReserved` | decimal string | None | Add to avoid offering committed stock as surplus |
| `quantityAvailable` | decimal string | None | Derived `onHand - reserved`; never negative |
| `daysOfStock` | decimal number or null | `days` number | Add calculation basis/window; null when consumption inputs are absent/invalid |
| `stockStatus` | enum | `status` capitalized | Derived using policy version, days/quantity and freshness |
| `storageRequirement` | typed object | None | Temperature range, cold-chain, handling code; source/effective date |
| `asOf` | RFC 3339 timestamp | None | Observation/snapshot cutoff |
| `provenance` | provenance metadata | None on inventory rows | Required at batch/snapshot/movement level |

`inventoryRows` currently has no UUID, `countryCode`, batch ID, batch number, units, reservations, source, observation time or provenance. It is Kenya-flavored static data reused when Nigeria is selected. The new API must not preserve that coupling.

The implemented inventory response and error contract are in [inventory-api-integration.md](inventory-api-integration.md). `stockStatus` is one of `EXPIRED`, `COMPROMISED`, `OUT_OF_STOCK`, `EXPIRING`, `UNKNOWN`, `CRITICAL`, `WATCH`, or `HEALTHY`. `expiryStatus` is `EXPIRED`, `EXPIRING`, `IN_DATE`, or `UNKNOWN`. `consumptionDataStatus` is `MISSING`, `ZERO`, or `AVAILABLE`; it stays separate from `daysOfStock: null`.

## 6. Dashboard metrics and time series

| API metric code | Current UI label | Value definition required from backend |
| --- | --- | --- |
| `facilities_monitored` | Facilities monitored | Count of in-scope facilities with accepted reporting/observation within a configured window; return denominator and cutoff |
| `facilities_critical_shortage` | Critical shortages | Unique in-scope facilities with one or more current critical commodity signals; definition/version included |
| `inventory_expiry_risk_value` | Inventory at expiry risk | Valued batch quantity crossing configured expiry window; currency and price basis required; otherwise null/unavailable |
| `redistribution_candidates` | Redistribution opportunities | Eligible, non-expired recommendation candidates in the specified run, not generic shortage/surplus counts |
| `recoverable_units` | Resources recoverable | Sum quantities of eligible candidates grouped by unit/commodity; do not sum incompatible units |
| `shortage_signals` | Chart series `shortage` | Time bucket, count/denominator, scope, and status/policy definition |
| `expiry_risk_signals` | Chart series `expiry` | Time bucket and explicit risk window/quantity basis |

KPI payloads require `value`, `unit`, `denominator` (when meaningful), `period`, `asOf`, `change` only when a comparable prior period exists, and provenance/quality. Current values `248`, `316`, `18`, `24`, `8.4M`, `32`, `2,480` and trend points are hardcoded UI demonstration values and must not be treated as facts or initial backend seed values. `trendData.week` currently omits year and precise period boundaries; replace with `bucketStart`, `bucketEnd`, metric code and unit.

## 7. Signals and analysis outputs

### Surveillance and capacity entities

| Entity | Important fields | Semantics |
| --- | --- | --- |
| `Disease` | `code`, `name`, `isActive` | Stable disease catalogue entry; not a case count. |
| `SurveillanceSource` | `sourceType`, `countryCode`, organization/reference | Identifies the reporter/model separately from data provenance; synthetic sources are explicit. |
| `ReportingPeriod` | `countryCode`, `periodType`, `startDate`, `endDate`, label | Country-specific closed interval shared by signals and capacity. |
| `SurveillanceReport` | country/area, period, source, provenance, status, external ID | Report envelope and review state. |
| `DiseaseSignal` | disease, country/area, period, nullable cases/hospitalisations/deaths, classification, verification, confidence/quality, provenance | `null` means missing/unreported; `0` means explicitly observed zero. Modelled-risk records cannot contain observed counts. |
| `FacilityCapacity` | facility/period, beds, staff, critical-care/lab capability, cold-chain capacity, provenance | Measures and capabilities may be unknown (`null`). Available beds are not inferred. |
| `StorageCapacity` | facility/period, type, capacity/occupied quantity, unit, temperature, provenance | Values are time-specific and unit-specific; no implicit unit conversion. |
| `FacilityServiceCapability` | facility/period, code/name, nullable availability/capacity, provenance | Null availability means unreported; false means explicitly unavailable. |

Signal classifications are `REPORTED`, `VERIFIED`, `UNDER_REVIEW`, `REJECTED`, and `MODELLED_RISK`. Verification status is a separate state. Rejected and modelled-risk records do not contribute to reported-case trends or geographic case totals. Administrative-area summaries return identifiers and labels; polygon geometry requires a separately sourced boundary dataset.

### Forecasting and expiry

| Entity/field | Type | Semantics |
| --- | --- | --- |
| `forecastRun.status` | enum | `PENDING`, `RUNNING`, `COMPLETED`, `FAILED`; asynchronous task lifecycle, not model quality. |
| `forecastRun.method/modelVersion` | string | Method actually used and immutable calculation version; may be `NONE` if no defensible forecast can be produced. |
| `forecastRun.inputStartDate/inputEndDate` | ISO date/null | Period of usable historical consumption included, after stockout/invalid interval exclusions. |
| `forecastRun.qualityWarnings[]` | codes | Explicit stockout censoring, insufficient history, unsupported intervals or unapplied contextual inputs. |
| `forecastPoint.forecastQuantity` | decimal string/null + unit | Estimated future demand; separate from observed consumption. Null points are not emitted when the run has insufficient usable history. |
| `forecastPoint.lowerBound/upperBound` | decimal string/null | Normal-approximation interval only when the minimum history threshold is met; not guaranteed calibrated. |
| `expiryRisk.availableQuantityAtRisk` | decimal string + unit | On-hand less reserved quantity; reserved stock is never presented as surplus. |
| `expiryRisk.estimatedDemandBeforeExpiry` | decimal string/null | Historical non-stockout daily rate multiplied by remaining days; null if evidence is insufficient. |
| `expiryRisk.estimatedValueAtRisk` | decimal string + currency/null | Gross available quantity at risk times a current verified, unit/currency-matched, non-synthetic price. |
| `expiryRisk.redistributionEligibility` | enum | `POTENTIAL_REVIEW`, `NOT_INDICATED`, `UNKNOWN`, `NOT_ELIGIBLE`; never an automatic recommendation. |

| Entity/field | Type | Meaning / invariant |
| --- | --- | --- |
| `surveillanceSignal.diseaseId` | UUID | Disease catalog entry; not free-text alone |
| `surveillanceSignal.eventPeriod` | interval | Period represented by the report; distinct from received time |
| `surveillanceSignal.caseCount` | integer/null | Aggregate only, with approved geography and suppression rules |
| `surveillanceSignal.verificationStatus` | enum | Must not be replaced with environmental hazard value |
| `contextualIndicator.type` | code | E.g. flood exposure; kept in a separate entity from disease signals |
| `forecastPoint.value/lower/upper` | decimal strings | Same unit/period; uncertainty bounds must be ordered and documented |
| `forecastPoint.stockoutAt` | timestamp/date/null | Estimated date with forecast-run lineage |
| `priorityScore.value` | decimal | Bounded scale configured by formula version |
| `priorityScore.factors[]` | `{code,rawValue,normalizedValue,weight,contribution,quality,missingReason}` | Explain contribution and missingness; don't silently impute without recording method |
| `recommendation.solverStatus` | enum | `OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`, etc.; distinct from job state |
| `recommendation.checks[]` | check objects | Surplus, demand, shelf life, batch, storage, route, policy and approval eligibility |
| `scenario.inputs/outputs` | versioned JSON schemas | Isolated hypothetical case; never changes operational facts |
| `impactEstimate.metricCode` | controlled code | Modelled estimate separate from measured/verified outcome |

## 8. Job and transfer states

**Analysis job:** `queued` → `running` → `succeeded` or `failed`; `cancel_requested` → `cancelled` where supported. Job state is task execution, not solver feasibility.

**Transfer:** `DRAFT` → `PENDING_APPROVAL` → `APPROVED` → `PREPARING` → `IN_TRANSIT` → `RECEIVED`; terminal alternatives include `REJECTED` and `CANCELLED`. Only transfer event records establish that action occurred. Approval and execution are separate authorized actions.

## 9. Data formats and validation

- Normalize Unicode names but retain source value and source identifiers for reconciliation.
- Reject impossible country/admin-area relationships, invalid coordinate axis order, non-finite coordinates and geometry with invalid SRID.
- Validate geometry against country extent and known admin boundaries with an explicit review state; do not snap to a boundary silently.
- Validate unit compatibility before aggregation or optimization. An API must not add tablets and vials into one total.
- Mark stale data explicitly from configured expected reporting cadence. Do not rewrite observation timestamps to ingestion time.
- Preserve raw source values where rights and retention policy permit; retain transformation version and normalized value.
- Keep decimal precision appropriate to product unit and currency scale; never use JavaScript/JSON floating-point assumptions for server calculations.

## 10. Logistics and transfer fields

| Entity/field | Type | Meaning / invariant |
| --- | --- | --- |
| `routeAssessment.status` | enum | `PENDING`, `RUNNING`, `COMPLETED`, `FAILED`; independent of provider result |
| `routeAssessment.method` | enum | `OSRM` for sourced road routing or `STRAIGHT_LINE_APPROX`; approximation is never represented as a road route |
| `transportRoute.geometry` | GeoJSON `LineString` | WGS84 geometry in `[longitude, latitude]`; null if no validated route geometry exists |
| `transportRoute.distanceKm` | decimal string/null | OSRM route length or explicitly approximate straight-line length, interpreted with `method` |
| `transportRoute.estimatedTravelTimeMinutes` | decimal string/null | OSRM-provided duration only; null when no routed travel time is available |
| `transportRoute.accessibility` | enum | `ACCESSIBLE`, `BLOCKED`, `UNKNOWN`; confirmed disruption blocks, hazard exposure annotates only |
| `transportRoute.provenanceId` | UUID/null | Estimated route provenance with provider version or explicit approximation method; null only for legacy rows |
| `routeAssessment.isolationRisk` | enum | `POTENTIAL` means no assessed alternative passed disruption checks; it does not prove whole-network isolation |
| `roadDisruption.kind` | enum | Road closure, inaccessible bridge, weather disruption, flood exposure/disruption, or other |
| `roadDisruption.verification` | enum | New reports are `REPORTED`; authorized review moves once to `CONFIRMED` or `REJECTED` |
| `roadDisruption.isHazardExposure` | boolean | Contextual hazard geometry; never used alone as confirmed road closure |
| `transferItem.requestedQuantity/approvedQuantity` | decimal strings + unit | Approval binds the reviewed quantity; source reservations use inventory movement history |
| `transferItem.dispatchedQuantity/receivedQuantity` | decimal strings + unit | Receipt may be below dispatch; `discrepancyQuantity` records the difference and requires an explanation |
| `transferOrder.assumptionsSnapshot` | versioned JSON | Recommendation/model, batch, source/destination, route assumptions, quantity, expiry and advisory-only flag reviewed at approval |
| `transferEvent` | append-only event | Actor, state change, reason, request ID, metadata and timestamp for every transition |
