# Surveillance and capacity API integration

All routes are under `/api/v1/`, require a Bearer JWT, and enforce active country/area grants before applying query filters or aggregates. Surveillance reads are available to platform administrators, country administrators, data stewards, analysts, and auditors. Capacity reads additionally allow planners, logistics operators, and transfer approvers. A filter can narrow a user's scope but cannot widen it. No write endpoint is exposed for these sensitive records; controlled data ingestion and verification workflows are a follow-on phase.

## Routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/surveillance/diseases/` | Active disease catalogue |
| GET | `/surveillance/signals/` | Paginated time-aware surveillance signals |
| GET | `/surveillance/diseases/{diseaseId}/trends/` | Signal aggregation by reporting period |
| GET | `/surveillance/geographic-summary/` | Disease summary by administrative area and period for map layers |
| GET | `/surveillance/reporting-coverage/` | Reporting-area counts versus mapped administrative-area denominator by level and period |
| GET | `/surveillance/verification-status/` | Counts by country, classification, and verification state |
| GET | `/facilities/capacity/` | Paginated period-specific facility capacity records |
| GET | `/facilities/capacity/summary/` | Readiness-oriented capacity, storage, and service aggregation |
| GET | `/facilities/readiness/?facilityId={uuid}` | Period-level readiness history for one authorized facility |
| GET | `/facilities/storage-capacity/` | Storage capacities |
| GET | `/facilities/service-capabilities/` | Facility service capability records |

Surveillance filters: `countryCode`, `diseaseId`, `reportingPeriodId`, `adminAreaId` (includes descendants), `classification`, `verificationStatus`, `reportingStatus`, `startDate`, `endDate`. Date bounds are inclusive and match periods that overlap the requested range. Capacity filters: `countryCode`, `facilityId`, `adminAreaId`, `reportingPeriodId`. Use standard `page`/`pageSize` pagination.

## Signal response example

```json
{
  "id": "520ffae2-c941-4ae5-88db-7d0b39240eb5",
  "disease": {"id": "890b5414-d28a-4930-9611-0a936fbbebaa", "code": "DEMO", "name": "Example disease", "description": ""},
  "countryCode": "KE",
  "administrativeAreaId": "b2e58cbc-c6d6-47f6-8b1d-dac060d7de2b",
  "administrativeAreaName": "Example Ward",
  "reportingPeriod": {"id": "d695a806-b038-49a4-b175-76e43241011a", "countryCode": "KE", "periodType": "WEEK", "startDate": "2026-11-01", "endDate": "2026-11-07", "label": ""},
  "casesReported": null,
  "casesConfirmed": 0,
  "hospitalisations": null,
  "deaths": null,
  "reportingStatus": "PARTIAL",
  "verificationStatus": "PENDING",
  "signalClassification": "REPORTED",
  "sourceName": "Synthetic example source",
  "provenance": {"id": "a6d2e2c6-2650-4e5c-aeaf-824b4a20eea4", "origin": "SIMULATED", "quality": "synthetic", "datasetVersion": "", "observedAt": null},
  "confidence": null,
  "qualityMetadata": {},
  "lastUpdatedAt": "2026-11-08T08:00:00Z",
  "notes": ""
}
```

Null means the source did not provide a value. It is never converted to zero. A reported zero is represented as `0`. The classifications are `REPORTED`, `VERIFIED`, `UNDER_REVIEW`, `REJECTED`, and `MODELLED_RISK`; verification states are `NOT_ASSESSED`, `PENDING`, `VERIFIED`, and `REJECTED`. Modelled-risk records must have null observed case/hospitalisation/death fields, and they are excluded from disease trend and geographic case totals. They are not evidence of an outbreak.

Trend and geographic aggregates expose null sums when every contributing source value is missing, and preserve zero when zero was actually reported. Rejected and modelled-risk records are excluded. Trends group by reporting period. Geographic output carries administrative-area IDs and names; it cannot provide polygon geometry until authoritative, versioned boundary data is loaded.

## Facility capacity example

```json
{
  "facilityId": "b601e243-7b4e-4fd4-a3a7-b4320ff314c5",
  "facilityName": "Example Facility",
  "countryCode": "NG",
  "administrativeAreaId": "b2e58cbc-c6d6-47f6-8b1d-dac060d7de2b",
  "reportingPeriodId": "d695a806-b038-49a4-b175-76e43241011a",
  "readinessStatus": "UNKNOWN",
  "bedCapacity": null,
  "occupiedBeds": null,
  "availableBeds": null,
  "bedUtilizationPercent": null,
  "staffAvailableCount": null,
  "criticalCareCapable": null,
  "laboratoryCapable": null,
  "coldChainCapacity": null,
  "coldChainUnit": "",
  "storage": [],
  "services": [],
  "lastUpdatedAt": "2026-11-08T08:00:00Z"
}
```

`readinessStatus=UNKNOWN` means required capacity signals are not reported. Capacity measures and booleans remain nullable; `false` is an explicit report that a capability is absent. Bed utilization is calculated only when occupied beds and a non-zero bed-capacity denominator exist. Available beds are not inferred from total minus occupied beds.

## Aggregation and provenance notes

`reporting-coverage` computes a denominator from mapped administrative areas at each level code observed in the selected reporting periods; the percentage therefore describes data coverage in the current loaded boundary register and should be interpreted alongside boundary completeness. Results with no signals cannot be generated for a period unless the caller scopes a period through signal filters; a future reporting-calendar ingestion will support explicit zero-report coverage.

Every signal and capacity row requires a provenance record. Origins follow the shared provenance vocabulary: `SIMULATED`, `ESTIMATED`, `VERIFIED`, and `PUBLIC_SOURCE`. Demonstration rows are opt-in using `python manage.py load_health_demo` under `DEBUG=True` only; the command labels them SIMULATED and inserts synthetic example values solely for UI development. It does not load or imply real surveillance data.

## Errors

Errors use the shared envelope, for example:

```json
{"error":{"code":"validation_error","message":"startDate must be on or before endDate.","details":null,"requestId":"req-123"}}
```

Invalid UUID/date/filter values return 400. Missing or invalid JWT returns 401. A valid JWT without an eligible, active scoped grant returns 403. Out-of-scope facilities are returned as 404 by the facility readiness endpoint to avoid revealing their existence. Unexpected server failures return the shared generic 500 envelope.

OpenAPI schema is served dynamically from `/api/schema/`; Swagger UI is `/api/docs/` and ReDoc is `/api/redoc/`.
