from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class ExpiryAssessment:
    days_until_expiry: int
    available_quantity_at_risk: Decimal
    estimated_demand_before_expiry: Decimal | None
    estimated_unconsumed_quantity: Decimal | None
    estimated_value_at_risk: Decimal | None
    redistribution_eligibility: str
    consumption_status: str


def assess_expiry(*, expiry_date, as_of, available_quantity, daily_consumption=None,
                  consumption_status="MISSING", unit_price=None, redistribution_allowed=True,
                  storage_compliant=True):
    """Assess potential expiry exposure. This produces no transfer recommendation."""
    quantity = Decimal(str(available_quantity))
    days = (expiry_date - as_of).days
    remaining_days = max(days, 0)
    demand = None
    unconsumed = None
    if consumption_status == "AVAILABLE" and daily_consumption is not None:
        demand = max(Decimal("0"), Decimal(str(daily_consumption))) * remaining_days
        unconsumed = max(Decimal("0"), quantity - demand)
    elif consumption_status == "ZERO":
        demand = Decimal("0")
        unconsumed = quantity

    value_quantity = unconsumed if unconsumed is not None else quantity
    value = value_quantity * Decimal(str(unit_price)) if unit_price is not None else None
    if days < 0 or quantity <= 0 or not redistribution_allowed or not storage_compliant:
        eligibility = "NOT_ELIGIBLE"
    elif unconsumed is None:
        eligibility = "UNKNOWN"
    elif unconsumed > 0:
        eligibility = "POTENTIAL_REVIEW"
    else:
        eligibility = "NOT_INDICATED"
    return ExpiryAssessment(days, quantity, demand, unconsumed, value, eligibility, consumption_status)
