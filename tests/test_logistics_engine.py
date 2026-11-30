import pytest

from engines.logistics import MODEL_VERSION
from engines.logistics.graph import rank_route_alternatives


def test_networkx_selects_fastest_accessible_alternative_and_ranks_all():
    routes = [
        {"distanceM": 1000, "durationS": 900},
        {"distanceM": 1500, "durationS": 600},
        {"distanceM": 500, "durationS": 100, "blocked": True},
    ]
    result = rank_route_alternatives(routes)
    assert result["selectedIndex"] == 1
    assert result["rankByIndex"] == {1: 1, 0: 2}
    assert result["modelVersion"] == MODEL_VERSION


def test_network_graph_has_no_selected_route_if_every_alternative_is_blocked():
    result = rank_route_alternatives([{"distanceM": 10, "durationS": 5, "blocked": True}])
    assert result["selectedIndex"] is None
    assert result["rankByIndex"] == {}


def test_network_graph_rejects_unsupported_route_weight():
    with pytest.raises(ValueError):
        rank_route_alternatives([], primary_weight="cost")
