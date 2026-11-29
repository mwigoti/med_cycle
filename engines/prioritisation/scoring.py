from math import isfinite

from . import DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, INDICATOR_NAMES, MODEL_VERSION, NORMALISATION_METHOD


def validate_weights(weights):
    """Validate non-negative finite GHRPI weights and require all five indicators."""
    if set(weights) != set(DEFAULT_WEIGHTS):
        raise ValueError("weights must define exactly E, D, V, C, and S")
    parsed = {}
    for key, value in weights.items():
        value = float(value)
        if not isfinite(value) or value < 0:
            raise ValueError(f"weight {key} must be finite and non-negative")
        parsed[key] = value
    total = sum(parsed.values())
    if total <= 0 or abs(total - 1.0) > 1e-6:
        raise ValueError("weights must sum to 1.0")
    return parsed


def validate_thresholds(thresholds):
    result = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    if set(result) != set(DEFAULT_THRESHOLDS):
        raise ValueError("thresholds must define high, elevated, and moderate")
    values = [float(result[key]) for key in ("high", "elevated", "moderate")]
    if any(not isfinite(value) or not 0 <= value <= 1 for value in values):
        raise ValueError("classification thresholds must be within 0 and 1")
    if not values[0] > values[1] > values[2]:
        raise ValueError("thresholds must be strictly ordered high > elevated > moderate")
    return dict(zip(("high", "elevated", "moderate"), values))


def percentile(values, probability):
    """Linear-interpolated percentile with no numpy/pandas dependency."""
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return None
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def robust_bounds(values):
    present = [float(value) for value in values if value is not None]
    if not present:
        return None, None
    return percentile(present, 0.10), percentile(present, 0.90)


def normalize_minmax(value, lower, upper):
    """Clamp a relative risk indicator to 0..1; equal cohorts map to neutral 0.5."""
    if value is None or lower is None or upper is None:
        return None
    value, lower, upper = float(value), float(lower), float(upper)
    if not all(isfinite(item) for item in (value, lower, upper)):
        return None
    if upper <= lower:
        return 0.5
    return min(1.0, max(0.0, (value - lower) / (upper - lower)))


def _classification(score, thresholds):
    if score is None:
        return "UNAVAILABLE"
    if score >= thresholds["high"]:
        return "HIGH"
    if score >= thresholds["elevated"]:
        return "ELEVATED"
    if score >= thresholds["moderate"]:
        return "MODERATE"
    return "LOW"


def score_targets(records, *, weights=None, thresholds=None, model_version=MODEL_VERSION):
    """Score a cohort of target records with explicit missingness and weighted completeness.

    Each record is `{target_id, target_type, indicators: {E: {value, confidence,
    missing_reason, normalization}}}`. E/D are robust-normalized against this run's
    cohort; V/C/S are expected to already be bounded 0..1.
    """
    weights = validate_weights(weights or DEFAULT_WEIGHTS)
    thresholds = validate_thresholds(thresholds)
    bounds = {}
    for key in ("E", "D"):
        bounds[key] = robust_bounds([
            record.get("indicators", {}).get(key, {}).get("value") for record in records
        ])

    results = []
    total_weight = sum(weights.values())
    for record in records:
        indicators = record.get("indicators", {})
        present_weight = sum(weights[key] for key in weights
                             if indicators.get(key, {}).get("value") is not None)
        completeness = present_weight / total_weight if total_weight else 0.0
        factors = {}
        confidence_numerator = 0.0
        confidence_weight = 0.0
        weighted_sum = 0.0
        score = None
        if present_weight > 0:
            score = 0.0
        for key, weight in weights.items():
            indicator = indicators.get(key, {})
            raw = indicator.get("value")
            if raw is None:
                factors[key] = {
                    "name": INDICATOR_NAMES[key], "rawValue": None, "normalizedValue": None,
                    "weight": weight, "effectiveWeight": 0.0, "contribution": 0.0,
                    "confidence": None, "missingReason": indicator.get("missing_reason", "NOT_REPORTED"),
                }
                continue
            if key in bounds:
                normalized = normalize_minmax(raw, *bounds[key])
            else:
                normalized = float(raw)
                if not isfinite(normalized) or not 0 <= normalized <= 1:
                    raise ValueError(f"normalized indicator {key} must be within 0 and 1")
            if normalized is None:
                factors[key] = {
                    "name": INDICATOR_NAMES[key], "rawValue": raw, "normalizedValue": None,
                    "weight": weight, "effectiveWeight": 0.0, "contribution": 0.0,
                    "confidence": None, "missingReason": "INVALID_OR_UNNORMALIZABLE_VALUE",
                }
                continue
            effective_weight = weight / present_weight
            contribution = normalized * effective_weight
            score += contribution
            weighted_sum += contribution
            confidence = indicator.get("confidence")
            if confidence is not None:
                confidence = min(1.0, max(0.0, float(confidence)))
                confidence_numerator += confidence * weight
                confidence_weight += weight
            factors[key] = {
                "name": INDICATOR_NAMES[key], "rawValue": raw, "normalizedValue": normalized,
                "weight": weight, "effectiveWeight": effective_weight, "contribution": contribution,
                "confidence": confidence, "missingReason": None,
            }
        confidence_score = confidence_numerator / confidence_weight if confidence_weight else None
        results.append({
            "targetId": str(record["target_id"]),
            "targetType": record["target_type"],
            "priorityScore": score,
            "priorityClassification": _classification(score, thresholds),
            "indicatorContributions": factors,
            "dataCompleteness": completeness,
            "confidence": confidence_score,
            "confidenceMethod": "WEIGHTED_SOURCE_QUALITY_OF_AVAILABLE_INDICATORS" if confidence_score is not None else None,
            "modelVersion": model_version,
            "weightConfiguration": weights,
            "normalisationMethod": NORMALISATION_METHOD,
            "normalisationBounds": {key: {"lowerP10": value[0], "upperP90": value[1]}
                                    for key, value in bounds.items()},
            "contributionSum": weighted_sum,
        })
    return results
