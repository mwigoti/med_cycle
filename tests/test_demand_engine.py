from datetime import date, timedelta
from decimal import Decimal

from engines.demand.expiry import assess_expiry
from engines.demand.forecast import calculate_demand_forecast


def _daily(start, quantities):
    return [{"interval_start": start + timedelta(days=index),
             "interval_end": start + timedelta(days=index + 1), "quantity": quantity}
            for index, quantity in enumerate(quantities)]


def test_moving_average_returns_known_daily_demand_and_horizon():
    as_of = date(2026, 5, 10)
    result = calculate_demand_forecast(
        observations=_daily(as_of - timedelta(days=7), ["2"] * 7),
        horizon_days=3, as_of=as_of, method="MOVING_AVERAGE",
    )

    assert result.method == "MOVING_AVERAGE_28D"
    assert result.daily_rate == Decimal("2")
    assert [point["forecast_quantity"] for point in result.points] == [Decimal("2")] * 3
    assert [point["target_date"] for point in result.points] == [
        date(2026, 5, 11), date(2026, 5, 12), date(2026, 5, 13),
    ]
    assert result.points[0]["lower_bound"] is None


def test_stockout_overlapping_usage_is_excluded_not_imputed():
    as_of = date(2026, 5, 10)
    result = calculate_demand_forecast(
        observations=_daily(as_of - timedelta(days=8), ["1", "1", "100", "1", "1", "1", "1", "1"]),
        stockout_periods=[{"start_date": as_of - timedelta(days=6), "end_date": as_of - timedelta(days=5)}],
        horizon_days=1, as_of=as_of,
    )

    assert result.daily_rate == Decimal("1")
    assert "STOCKOUT_PERIOD_CONSUMPTION_EXCLUDED_UNMET_DEMAND_NOT_IMPUTED" in result.warnings
    assert "STOCKOUT_CENSORING_MAY_UNDERSTATE_UNMET_DEMAND" in result.warnings


def test_seasonal_method_falls_back_with_short_history():
    as_of = date(2026, 5, 10)
    result = calculate_demand_forecast(
        observations=_daily(as_of - timedelta(days=14), ["3"] * 14),
        horizon_days=2, as_of=as_of, method="SEASONAL",
    )

    assert result.method == "MOVING_AVERAGE_28D"
    assert "SEASONAL_MODEL_NOT_USED_INSUFFICIENT_HISTORY" in result.warnings
    assert result.points[0]["lower_bound"] is not None


def test_seasonal_method_uses_month_adjustment_after_two_cycles():
    as_of = date(2026, 4, 30)
    observations = []
    cursor = date(2024, 4, 30)
    while cursor < as_of:
        next_day = cursor + timedelta(days=1)
        quantity = "1" if cursor.month == 5 else "4" if cursor.month == 4 else "2"
        observations.append({"interval_start": cursor, "interval_end": next_day, "quantity": quantity})
        cursor = next_day
    result = calculate_demand_forecast(observations=observations, horizon_days=1, as_of=as_of,
                                       method="SEASONAL")

    assert result.method == "MONTH_OF_YEAR_SEASONAL_MEAN"
    assert result.points[0]["target_date"] == date(2026, 5, 1)
    assert result.points[0]["forecast_quantity"] == Decimal("2.5")
    assert "SEASONAL_MONTH_OF_YEAR_ADJUSTMENT_APPLIED" in result.warnings


def test_expiry_assessment_preserves_missing_zero_and_review_only_semantics():
    as_of = date(2026, 5, 10)
    missing = assess_expiry(expiry_date=as_of + timedelta(days=5), as_of=as_of,
                            available_quantity="8", consumption_status="MISSING")
    zero = assess_expiry(expiry_date=as_of + timedelta(days=5), as_of=as_of,
                         available_quantity="8", consumption_status="ZERO")

    assert missing.estimated_demand_before_expiry is None
    assert missing.redistribution_eligibility == "UNKNOWN"
    assert zero.estimated_demand_before_expiry == 0
    assert zero.estimated_unconsumed_quantity == 8
    assert zero.redistribution_eligibility == "POTENTIAL_REVIEW"
