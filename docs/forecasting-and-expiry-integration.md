# Demand forecasting and expiry intelligence API

Forecast calculations run in the independent, framework-free `engines/demand/` package. Django services collect and scope inputs, persist the run/result, and dispatch Celery work. The baseline is a trailing 28-day moving average of observed daily consumption. It requires at least seven non-stockout observed days. Optional seasonal adjustment requires two complete calendar cycles with observations for each month and is damped against the baseline. If history is insufficient, no demand points are fabricated; the run completes with `method=NONE`, no values, and quality warnings.

## Asynchronous forecast workflow

All routes require JWT authentication and active country/area scope. Analysts, planners, data stewards, country administrators, and platform administrators may submit runs. Forecast run and demand reads additionally allow auditors and other configured read roles. The facility must be visible within the caller's grant and match the submitted country.

### Submit a run

`POST /api/v1/forecasting/runs/`

```json
{
  "countryCode": "KE",
  "facilityId": "b601e243-7b4e-4fd4-a3a7-b4320ff314c5",
  "commodityId": "890b5414-d28a-4930-9611-0a936fbbebaa",
  "horizonDays": 28,
  "method": "AUTO"
}
```

`method` accepts `AUTO`, `MOVING_AVERAGE`, or `SEASONAL`. A successful enqueue returns HTTP 202 with a forecast run. Poll `GET /api/v1/forecasting/runs/{id}/` for `PENDING`, `RUNNING`, `COMPLETED`, or `FAILED`. The response includes the `taskId`, model/method, input dates and context summary, warnings, generated time, and forecast values. A queue outage marks the run failed and returns a 503 dependency error. A failed calculation returns a generic error code/message; stack traces are only logged server-side.

```json
{
  "id": "a1c3e4dd-7143-4d24-ad17-5cbda871f753",
  "countryCode": "KE",
  "facilityId": "b601e243-7b4e-4fd4-a3a7-b4320ff314c5",
  "commodityId": "890b5414-d28a-4930-9611-0a936fbbebaa",
  "status": "COMPLETED",
  "horizonDays": 2,
  "method": "MOVING_AVERAGE_28D",
  "modelVersion": "baseline-1.0.0",
  "inputStartDate": "2026-11-01",
  "inputEndDate": "2026-11-29",
  "generatedAt": "2026-11-29T08:00:00Z",
  "qualityWarnings": ["UNCERTAINTY_INTERVAL_UNSUPPORTED_INSUFFICIENT_VARIATION_HISTORY"],
  "values": [
    {"targetDate": "2026-11-30", "forecastQuantity": "2.000", "lowerBound": null, "upperBound": null, "unit": "pack", "uncertaintyMethod": ""},
    {"targetDate": "2026-12-01", "forecastQuantity": "2.000", "lowerBound": null, "upperBound": null, "unit": "pack", "uncertaintyMethod": ""}
  ]
}
```

`GET /api/v1/forecasting/demand/` returns paginated daily forecast points and accepts `countryCode`, `facilityId`, `commodityId`, `runId`, `targetFrom`, and `targetTo`. It includes completed runs only. `GET /api/v1/forecasting/runs/{id}/` returns status and all points for that run. A normal deployment requires the configured Celery worker and Redis broker; tests can use eager task execution.

## Inputs and calculation limits

- Consumption observations from the latest 730 days are read in the commodity's base unit. The moving average uses the trailing 28 days and at least seven observed days.
- A consumption interval overlapping a recorded stockout is excluded wholesale. No unmet demand is inferred from stockout-period consumption; the run flags potential underestimation. Interval overlap is also flagged and duplicate overlapping observations are not counted twice.
- Current eligible inventory is included in the run input summary and always excludes reservations, expired batches, and non-compliant storage. It is not treated as demand.
- Recent disease signals, population context, facility type/capacity and supplier lead time are captured in the input summary. The baseline does not apply them as multipliers; when present, quality warnings explicitly say so. No disease-specific uplift or population scaling is implied.
- Monthly seasonality uses historical consumption only and is selected only with at least two observed annual cycles across all calendar months. Otherwise the moving-average baseline is used.
- A normal-approximation 95% interval is emitted only with at least 14 non-overlapping consumption observations. Bounds are `null` when this support threshold is not met. These are descriptive uncertainty bounds, not calibrated probabilistic guarantees.
- `forecastQuantity` is an estimated future demand value. Historical observations remain separate records and are never relabelled as forecasts.

## Expiry risk

`GET /api/v1/inventory/expiry-risk/` returns paginated batch-level exposure and accepts the existing inventory filters, including `countryCode`, `facilityId`, `commodityId`, `adminAreaId`, `expiryPeriodDays`, and `inventoryCondition`.

Key response fields:

- `daysUntilExpiry`: signed day count from the response's `asOf` date.
- `availableQuantityAtRisk`: on-hand minus reserved quantity. Reserved stock is not counted as surplus or redistribution stock.
- `estimatedDemandBeforeExpiry`: facility/commodity demand rate times the remaining in-date days; null when consumption history is insufficient, and zero only when zero consumption was sufficiently observed.
- `estimatedUnconsumedQuantity`: simple screening estimate after subtracting that demand; it does not simulate FEFO depletion across every lot.
- `estimatedValueAtRisk`: estimated unconsumed quantity times a current, unit/currency-matched price when consumption history is sufficient; otherwise gross available quantity times that reliable price as a conservative exposure. The price must be explicitly verified, high/medium quality, and sourced from a non-synthetic source. Null otherwise.
- `redistributionEligibility`: `POTENTIAL_REVIEW`, `NOT_INDICATED`, `UNKNOWN`, or `NOT_ELIGIBLE`. This is a screening flag only; it never creates a recommendation or transfer.

Expired, compromised, reserved, or otherwise ineligible stock is never suggested for redistribution. Expiry risk does not itself imply product safety; a human review must check lot condition, policy, recipient need, route and approval rules before any movement.

## Synthetic data and known limitations

No operational consumption, price, stockout, population, lead-time or disease data is bundled. `StockoutPeriod`, `PopulationContext`, `SupplierLeadTime` and `CommodityPriceObservation` are sourced inputs that must be populated through a governed import or later authorized API. The initial model is a baseline for integration testing, not a validated public-health or procurement forecast. It does not model reporting delays, substitutions, wastage, procurement schedules, outbreak response, seasonality beyond monthly historical patterns, or uncertainty calibration. Always display the input period, method/version, warnings, and `asOf` date in the frontend.
