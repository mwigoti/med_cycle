import pytest

from engines.prioritisation import DEFAULT_WEIGHTS
from engines.prioritisation.scoring import normalize_minmax, score_targets, validate_weights


def test_robust_normalisation_clamps_and_equal_values_are_neutral():
    assert normalize_minmax(2, 0, 10) == pytest.approx(0.2)
    assert normalize_minmax(-1, 0, 10) == 0
    assert normalize_minmax(11, 0, 10) == 1
    assert normalize_minmax(4, 4, 4) == 0.5
    assert normalize_minmax(None, 0, 10) is None


def test_weights_must_be_complete_and_sum_to_one():
    assert validate_weights(DEFAULT_WEIGHTS) == DEFAULT_WEIGHTS
    with pytest.raises(ValueError):
        validate_weights({"E": 1})
    with pytest.raises(ValueError):
        validate_weights({**DEFAULT_WEIGHTS, "E": 0.9})


def test_missing_indicator_is_reported_and_remaining_weights_are_renormalised():
    result = score_targets([{
        "target_id": "a", "target_type": "FACILITY",
        "indicators": {
            "E": {"value": 10, "confidence": 0.8},
            "D": {"value": None, "missing_reason": "NO_HISTORY"},
            "V": {"value": 0.5, "confidence": 0.6},
            "C": {"value": None, "missing_reason": "NOT_REPORTED"},
            "S": {"value": 1, "confidence": 0.4},
        },
    }])[0]
    assert result["priorityScore"] is not None
    assert result["dataCompleteness"] == pytest.approx(0.65)
    assert result["indicatorContributions"]["D"]["missingReason"] == "NO_HISTORY"
    assert result["indicatorContributions"]["D"]["effectiveWeight"] == 0
    assert sum(item["contribution"] for item in result["indicatorContributions"].values()) == pytest.approx(
        result["priorityScore"])


def test_all_missing_produces_unavailable_score_without_zero_imputation():
    result = score_targets([{"target_id": "x", "target_type": "ADMIN_AREA", "indicators": {
        key: {"value": None, "missing_reason": "NOT_REPORTED"} for key in DEFAULT_WEIGHTS
    }}])[0]
    assert result["priorityScore"] is None
    assert result["priorityClassification"] == "UNAVAILABLE"
    assert result["dataCompleteness"] == 0


def test_ranking_follows_higher_priority_score():
    records = [
        {"target_id": "low", "target_type": "FACILITY", "indicators": {
            **{key: {"value": None} for key in DEFAULT_WEIGHTS}, "V": {"value": 0.1, "confidence": 1}
        }},
        {"target_id": "high", "target_type": "FACILITY", "indicators": {
            **{key: {"value": None} for key in DEFAULT_WEIGHTS}, "V": {"value": 0.9, "confidence": 1}
        }},
    ]
    results = sorted(score_targets(records), key=lambda row: row["priorityScore"], reverse=True)
    assert [row["targetId"] for row in results] == ["high", "low"]
