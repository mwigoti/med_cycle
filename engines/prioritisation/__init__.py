"""Framework-independent Geospatial Healthcare Resource Priority Index engine."""

MODEL_VERSION = "ghrpi-0.1.0"
DEFAULT_WEIGHTS = {"E": 0.30, "D": 0.15, "V": 0.20, "C": 0.20, "S": 0.15}
DEFAULT_THRESHOLDS = {"high": 0.75, "elevated": 0.50, "moderate": 0.25}
INDICATOR_NAMES = {
    "E": "epidemiological_risk",
    "D": "commodity_demand",
    "V": "population_vulnerability",
    "C": "capacity_readiness_deficit",
    "S": "shortage_severity",
}
NORMALISATION_METHOD = "P10_P90_COUNTRY_COMMODITY_COHORT_CLAMP_0_1"
