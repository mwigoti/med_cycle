import networkx as nx

from . import MODEL_VERSION


def rank_route_alternatives(routes, *, primary_weight="duration"):
    """Rank sourced route alternatives in a directed graph; closures are hard exclusions.

    Each route mapping has `distanceM`, `durationS`, and optional `blocked` values.
    NetworkX is used to select the least-weight reachable route while all alternatives
    remain available for the operator to compare.
    """
    if primary_weight not in {"duration", "distance"}:
        raise ValueError("primary_weight must be duration or distance")
    graph = nx.MultiDiGraph()
    for index, route in enumerate(routes):
        if route.get("blocked"):
            continue
        value = route.get("durationS" if primary_weight == "duration" else "distanceM")
        if value is None or float(value) < 0:
            continue
        graph.add_edge("origin", "destination", key=index, weight=float(value), route_index=index)
    selected = None
    if graph.has_node("origin") and nx.has_path(graph, "origin", "destination"):
        nx.shortest_path(graph, "origin", "destination", weight="weight")
        parallel = graph.get_edge_data("origin", "destination")
        selected = min(parallel.values(), key=lambda data: (data["weight"], data["route_index"]))["route_index"]
    ordering = sorted(
        (index for index, route in enumerate(routes) if not route.get("blocked")),
        key=lambda index: (
            float(routes[index].get("durationS") if primary_weight == "duration" else routes[index].get("distanceM")
                  or float("inf")),
            float(routes[index].get("distanceM") or float("inf")), index,
        ),
    )
    return {"modelVersion": MODEL_VERSION, "selectedIndex": selected,
            "rankByIndex": {index: rank + 1 for rank, index in enumerate(ordering)}}
