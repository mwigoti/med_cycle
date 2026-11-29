from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math


@dataclass(frozen=True)
class ForecastResult:
    method: str
    model_version: str
    generated_at: object
    input_start_date: date | None
    input_end_date: date | None
    observed_days: int
    daily_rate: Decimal | None
    uncertainty_method: str | None
    warnings: tuple[str, ...]
    points: tuple[dict, ...]


def calculate_demand_forecast(*, observations, horizon_days, as_of, current_stock=None,
                              stockout_periods=(), method="AUTO", min_observed_days=7,
                              moving_average_days=28, seasonal_min_months=18, generated_at=None):
    """Forecast using a transparent trailing daily mean and optional monthly seasonality.

    Observations overlapping a known stockout period are omitted wholesale. The engine
    never imputes unmet demand. Intervals must be non-overlapping after stockout exclusion.
    The function is pure Python and accepts mappings with interval_start/end and quantity.
    """
    if not isinstance(horizon_days, int) or not 1 <= horizon_days <= 365:
        raise ValueError("horizon_days must be an integer between 1 and 365")
    if method not in {"AUTO", "MOVING_AVERAGE", "SEASONAL"}:
        raise ValueError("method must be AUTO, MOVING_AVERAGE, or SEASONAL")
    generated_at = generated_at or datetime.now(timezone.utc)
    warnings = []
    stockouts = [(row["start_date"], row.get("end_date") or as_of) for row in stockout_periods]

    clean = []
    excluded_stockout = 0
    for item in sorted(observations, key=lambda row: (row["interval_start"], row["interval_end"])):
        start, end = item["interval_start"], item["interval_end"]
        if end <= start or end > as_of:
            warnings.append("INVALID_OR_FUTURE_CONSUMPTION_INTERVAL_IGNORED")
            continue
        if any(start < stockout_end and end > stockout_start for stockout_start, stockout_end in stockouts):
            excluded_stockout += 1
            continue
        if clean and start < clean[-1]["interval_end"]:
            warnings.append("OVERLAPPING_CONSUMPTION_PERIODS_IGNORED")
            continue
        quantity = Decimal(str(item["quantity"]))
        if not quantity.is_finite() or quantity < 0:
            warnings.append("INVALID_CONSUMPTION_VALUE_IGNORED")
            continue
        clean.append({"interval_start": start, "interval_end": end, "quantity": quantity})
    if excluded_stockout:
        warnings.append("STOCKOUT_PERIOD_CONSUMPTION_EXCLUDED_UNMET_DEMAND_NOT_IMPUTED")

    cutoff = as_of - timedelta(days=moving_average_days)
    recent = []
    for row in clean:
        start = max(row["interval_start"], cutoff)
        end = min(row["interval_end"], as_of)
        days = (end - start).days
        if days <= 0:
            continue
        # Whole observations crossing the moving-average cutoff are prorated uniformly.
        interval_days = (row["interval_end"] - row["interval_start"]).days
        quantity = row["quantity"] * Decimal(days) / Decimal(interval_days)
        recent.append((start, end, quantity / Decimal(days), days))

    observed_days = sum(row[3] for row in recent)
    input_start = min((row["interval_start"] for row in clean), default=None)
    input_end = max((row["interval_end"] for row in clean), default=None)
    if observed_days < min_observed_days:
        warnings.append("INSUFFICIENT_NON_STOCKOUT_CONSUMPTION_HISTORY")
        if stockouts:
            warnings.append("STOCKOUT_CENSORING_MAY_UNDERSTATE_UNMET_DEMAND")
        return ForecastResult("NONE", "baseline-1.0.0", generated_at, input_start, input_end,
                              observed_days, None, None, tuple(dict.fromkeys(warnings)), ())

    daily_mean = sum((rate * Decimal(days) for _, _, rate, days in recent), Decimal("0")) / Decimal(observed_days)
    observation_samples = len(recent)
    variance = sum((float(rate - daily_mean) ** 2 for _, _, rate, _ in recent), 0.0) / max(observation_samples - 1, 1)
    stddev = Decimal(str(math.sqrt(variance)))
    uncertainty_method = None
    half_width = None
    if observation_samples >= 14:
        half_width = Decimal("1.96") * stddev / Decimal(str(math.sqrt(observation_samples)))
        uncertainty_method = "NORMAL_APPROX_95_PERCENT"
    else:
        warnings.append("UNCERTAINTY_INTERVAL_UNSUPPORTED_INSUFFICIENT_VARIATION_HISTORY")

    monthly_totals = defaultdict(lambda: Decimal("0"))
    monthly_days = defaultdict(int)
    month_year_coverage = defaultdict(set)
    calendar_month_coverage = set()
    for row in clean:
        cursor = row["interval_start"]
        days = (row["interval_end"] - cursor).days
        if days <= 0:
            continue
        per_day = row["quantity"] / Decimal(days)
        while cursor < row["interval_end"]:
            month_end = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)
            segment_end = min(row["interval_end"], month_end)
            segment_days = (segment_end - cursor).days
            monthly_totals[cursor.month] += per_day * segment_days
            monthly_days[cursor.month] += segment_days
            month_year_coverage[cursor.month].add(cursor.year)
            calendar_month_coverage.add((cursor.year, cursor.month))
            cursor = segment_end
    distinct_months = len(calendar_month_coverage)
    span_days = (input_end - input_start).days if input_start and input_end else 0
    two_cycles = all(len(month_year_coverage[month]) >= 2 for month in range(1, 13))
    use_seasonal = (method in ("AUTO", "SEASONAL") and span_days >= 365 * 2
                    and distinct_months >= seasonal_min_months and two_cycles)
    if method == "SEASONAL" and not use_seasonal:
        warnings.append("SEASONAL_MODEL_NOT_USED_INSUFFICIENT_HISTORY")
    if use_seasonal:
        warnings.append("SEASONAL_MONTH_OF_YEAR_ADJUSTMENT_APPLIED")
        model_method = "MONTH_OF_YEAR_SEASONAL_MEAN"
    else:
        model_method = "MOVING_AVERAGE_28D"
    if method == "AUTO" and not use_seasonal:
        warnings.append("SEASONAL_MODEL_NOT_USED_INSUFFICIENT_HISTORY")
    if current_stock is None:
        warnings.append("CURRENT_AVAILABLE_INVENTORY_NOT_REPORTED")
    if stockouts:
        warnings.append("STOCKOUT_CENSORING_MAY_UNDERSTATE_UNMET_DEMAND")

    points = []
    for offset in range(1, horizon_days + 1):
        target = as_of + timedelta(days=offset)
        rate = daily_mean
        if use_seasonal and monthly_days.get(target.month):
            seasonal_mean = monthly_totals[target.month] / Decimal(monthly_days[target.month])
            # Damp the month-specific estimate to avoid a sparse monthly bucket dominating.
            rate = (daily_mean + seasonal_mean) / Decimal("2")
        low = max(Decimal("0"), rate - half_width) if half_width is not None else None
        high = rate + half_width if half_width is not None else None
        points.append({"target_date": target, "forecast_quantity": rate,
                       "lower_bound": low, "upper_bound": high})
    return ForecastResult(model_method, "baseline-1.0.0", generated_at, input_start, input_end,
                          observed_days, daily_mean, uncertainty_method,
                          tuple(dict.fromkeys(warnings)), tuple(points))
