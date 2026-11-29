"""Framework-independent MedCycle resource optimisation engines."""

MODEL_VERSION = "medcycle-redistribution-0.1.0"
QUANTITY_SCALE = 1000  # inventory quantities use three decimal places
COST_SCALE = 10000  # preserve four decimal places in per-unit cost coefficients
FAIRNESS_SCALE = 10000  # destination fill ratios are represented in basis points

OBJECTIVE_METHOD = (
    "LEXICOGRAPHIC:MAX_SHORTAGE_COVERAGE,MAX_MIN_DESTINATION_COVERAGE,MAX_EXPIRY_RISK_RECOVERY,"
    "MIN_TRANSPORT_COST,MIN_QUANTITY_WEIGHTED_DISTANCE,MIN_QUANTITY_WEIGHTED_TIME,MIN_ROUTE_COUNT"
)
