# MedCycle GHRPI prioritisation

## Status and purpose

The first GHRPI implementation is a transparent, deterministic baseline for comparing facility or administrative-area resource priority. It is not a clinical triage system and does not automatically allocate or redistribute commodities. The default weights are **provisional and require expert validation** before operational use.

The independent analytical implementation lives in `engines/prioritisation/`; Django orchestration, persistence, and API code live in `apps/prioritisation/`.

## Scoring method

For indicator weights `wE`, `wD`, `wV`, `wC`, and `wS`, the score is:

```text
P = sum(wi * normalized_i) / sum(wi for observed indicators)
```

The denominator is renormalized over observed indicators only. A missing indicator is represented as `null` with a reason and contributes no score. It is not imputed as zero. `dataCompleteness` is the sum of the original configured weights for observed indicators. `confidence` is a separately reported weighted source-quality estimate; it is not a multiplier on priority.

Default provisional weights, which sum to 1.0:

| Indicator | Meaning | Weight | Input and initial normalization |
| --- | --- | ---: | --- |
| E | Epidemiological risk | 0.30 | Commodity-linked reported/verified/under-review disease cases per 100,000 population, then cohort P10–P90 scaling and clamp to 0–1. Modelled environmental risk is excluded. |
| D | Commodity demand | 0.15 | Mean daily non-stockout consumption over up to 90 days, then cohort P10–P90 scaling and clamp. This is observed consumption, not a claim of unmet demand. |
| V | Population vulnerability | 0.20 | Sourced vulnerability index already bounded 0–1. |
| C | Capacity/readiness deficit | 0.20 | Bed unavailability ratio and, for cold-chain commodities, a reported cold-chain capability deficit; components are averaged when available. |
| S | Shortage severity | 0.15 | Deficit against consumption times a 30-day minimum coverage buffer or a sourced supplier lead time, clamped to 0–1. |

P10 and P90 use linear interpolation within the current country, commodity, period, and target cohort; values outside those bounds clamp to 0 or 1. If all observed values in a cohort are equal, each normalizes to 0.5 (neutral) instead of an arbitrary extreme. E and D are relative cohort measures. V, C, and S are bounded indicators. Thresholds are provisional: HIGH >= 0.75, ELEVATED >= 0.50, MODERATE >= 0.25, otherwise LOW. A target with no available indicators is UNAVAILABLE, not LOW.

## Missingness, confidence, and correlated inputs

Each factor reports its raw value, normalized value, configured and effective weights, score contribution, confidence and missing reason. The run records missing-factor counts, normalization bounds, warnings, method, and model version. Confidence currently maps provenance quality bands to a bounded score and penalizes simulated or unverified sources; the heuristic is a quality signal, not a calibrated probability.

E uses only diseases explicitly linked to a commodity through `DiseaseCommodityRelevance`; no default disease-to-commodity assumptions are made. Only signals at the exact facility administrative level (or exact area for area runs) are used. This avoids counting both a parent aggregate and its child reports as independent cases. D is calculated from non-stockout consumption; S uses that D rate and current/historical available stock. D and S are conceptually related, so their combined weight is capped at 0.30 in the default configuration. Custom weights are validated to sum to 1, but an expert should review correlations before changing them.

Vulnerability is accepted only from explicit, sourced `PopulationVulnerability` records. Capacity uses reported bed availability and available cold-chain capability where applicable; cold-chain presence is not volume-matched to a commodity requirement and each run flags this limitation. Missing demand, stock snapshots, population, capacity, signal counts, or vulnerability remain explicit. For historical runs, stock evidence requires complete snapshots for candidate batches; current batch balances are not presented as historical truth.

## Facility and area scope

Facility runs produce one row per active facility in the selected country/subtree. Area runs produce rows for an explicitly selected area, or for areas containing active facilities in the run cohort. E and V are read at the exact area. D and C are means over facility observations; S is the mean only when every included facility has valid S evidence. Area geometry is currently unavailable in the geography model; map features for those areas have `geometry: null` and `geometryAvailability: NOT_LOADED`.

Accessibility is not part of P and never reduces a remote community's priority. It remains a logistics consideration and equity constraint to be reviewed alongside the score. No route-distance data is currently ingested by this module.

## Historical comparisons

Runs and their score rows are immutable snapshots of a model version, weight configuration, period and inputs at generation time. Compare completed runs using the rankings endpoint with `runId` and `compareToRunId`; comparison requires matching country, commodity and target scope. Scores are cohort-relative: changes in the cohort or P10/P90 bounds can change a score even when a target's underlying raw value is unchanged. Review factor contributions, bounds, data completeness and confidence before interpreting a change.

## API

All endpoints require JWT and role grants. Planner and analyst roles can request runs; sensitive-data roles and planners can read results. Results are constrained to each user's country and administrative-area scope.

### Create a run

`POST /api/v1/prioritisation/runs/` returns HTTP 202 with a run resource and asynchronous status. The task states are `PENDING`, `RUNNING`, `COMPLETED`, and `FAILED`.

```json
{
  "countryCode": "KE",
  "commodityId": "0b19772b-8fc1-4c8c-a780-57b4a6fa67a3",
  "periodId": "04b5f351-c713-4852-a1ef-cf2d51ad203b",
  "scopeType": "FACILITY",
  "administrativeAreaId": null,
  "weights": {"E": 0.3, "D": 0.15, "V": 0.2, "C": 0.2, "S": 0.15}
}
```

`weights` and `thresholds` are optional; supplied weights must include exactly E/D/V/C/S and sum to 1. Thresholds must define high/elevated/moderate in descending order. `GET /api/v1/prioritisation/runs/{id}/` retrieves status, warnings, configuration, and in-scope score rows. Queue submission failure returns a normalized 503 error and marks the run failed.

### Read score data

- `GET /api/v1/prioritisation/scores/`: paginated scores, filterable by `countryCode`, `commodityId`, `administrativeAreaId`, `periodId`, and `runId`.
- `GET /api/v1/prioritisation/rankings/`: the same filters, ordered by descending score. Add `compareToRunId` with a single `runId` for historical score deltas; unavailable matches yield a `null` delta.
- `GET /api/v1/prioritisation/map/`: GeoJSON FeatureCollection using the same filters. Facility point geometry is included when present; administrative-area geometry is null until boundaries are loaded.

Example score shape:

```json
{
  "targetId": "b461ba56-32c7-4b36-b15a-a719e0c27d86",
  "targetType": "FACILITY",
  "priorityScore": "0.731250",
  "priorityClassification": "ELEVATED",
  "dataCompleteness": "0.8500",
  "confidence": "0.7200",
  "modelVersion": "ghrpi-0.1.0",
  "indicatorContributions": {
    "E": {"rawValue": 25.0, "normalizedValue": 0.8, "weight": 0.3, "effectiveWeight": 0.3529, "contribution": 0.2823},
    "D": {"rawValue": null, "normalizedValue": null, "missingReason": "INSUFFICIENT_NON_STOCKOUT_CONSUMPTION_HISTORY"}
  }
}
```

The global API error envelope is documented in `docs/api-contract.md`. Validation errors use the shared normalized error shape; invalid weight configurations return HTTP 400.

## Provisional decisions and open integration questions

1. Validate the weight set and classification thresholds with country clinical, logistics, epidemiology, and equity experts.
2. Confirm which disease/commodity mappings and relevance weights are governed by national programs.
3. Agree a standard source for comparable population vulnerability index values and confidence.
4. Confirm whether capacity should remain a composite of bed and cold-chain deficits or use commodity-specific readiness measures.
5. Confirm the appropriate stock coverage buffer when supplier lead-time evidence is absent; the baseline uses 30 days and emits a warning.
6. Load administrative boundary geometries and confirm facility coordinate CRS/quality checks before relying on area map output.
7. Decide how a country-level area run should include areas with no active facilities; the initial implementation only scores areas represented by facilities unless a specific area is requested.

No operational facility inventory or surveillance records are fabricated by the prioritisation module. SIMULATED provenance is surfaced in run warnings and is not suitable for operational decisions.

## Design references

- WHO's *Analysis and Use of Health Facility Data* recommends intervention-area aggregation and simple, explainable weighting for facility-derived comparisons. This supports keeping the baseline score inspectable and its weights configurable; it does not validate MedCycle's selected factors or provisional values. ([WHO guidance](https://www.who.int/docs/default-source/documents/ddi/facilityanalysisguidance-integratedhealthsservices.pdf))
- WHO's [AccessMod](https://www.who.int/tools/accessmod-geographic-access-to-health-care) treats physical accessibility, geographic coverage, and referral/logistics analysis as explicit geospatial analyses. This supports keeping accessibility as a logistics/equity view alongside GHRPI rather than a penalty embedded in the need score.
