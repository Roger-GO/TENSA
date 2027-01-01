"""The islands, references and bridges of a pandapower network."""

from __future__ import annotations

from typing import Any

from tensa.engines.pandapower.network import BuiltNetwork
from tensa.engines.routines import Answer


def _descendant_sizes(graph: Any, component: set[int], root: int) -> tuple[dict[int, int | None], dict[int, int]]:
    """Parent and subtree size of every bus in one depth-first search."""
    parent: dict[int, int | None] = {root: None}
    order = [root]
    for bus in order:
        for neighbour in graph.neighbors(bus):
            if neighbour not in parent:
                parent[neighbour] = bus
                order.append(neighbour)
    sizes = dict.fromkeys(component, 1)
    for bus in reversed(order[1:]):
        ancestor = parent[bus]
        assert ancestor is not None
        sizes[ancestor] += sizes[bus]
    return parent, sizes


def _bridge_cut_offs(
    graph: Any,
    components: list[set[int]],
    references: set[int],
) -> dict[tuple[int, int], int]:
    """The buses separated by each bridge, without another search per bridge."""
    import networkx as nx
    from pandapower.topology.graph_searches import find_graph_characteristics

    # The search iterates neighbours, so parallel edges must be collapsed for
    # it to see that neither edge of a parallel pair is a bridge.
    simple = nx.Graph(graph)
    roots = [next(iter(component & references)) if len(component & references) == 1 else min(component)
             for component in components]
    found = find_graph_characteristics(simple, roots=roots, characteristics=["bridges"])
    answer: dict[tuple[int, int], int] = {}
    for component, root in zip(components, roots, strict=True):
        parent, sizes = _descendant_sizes(simple, component, root)
        component_references = component & references
        for first, second in found["bridges"]:
            # Collapsing parallel edges makes each pair look like a bridge to
            # the search; only a sole physical branch can split the network.
            if first not in component or graph.number_of_edges(first, second) != 1:
                continue
            if parent.get(second) == first:
                child = second
            else:
                assert parent.get(first) == second
                child = first
            below = sizes[child]
            # With one reference, the buses cut off are those on its far side.
            # Otherwise either side can be the useful one, so report the smaller.
            answer[(first, second)] = below if len(component_references) == 1 else min(
                below, len(component) - below
            )
    return answer


def run(state: Any, options: dict[str, Any]) -> Answer:
    """Answer the network-structure study; it has no options."""
    import copy

    from pandapower.topology.create_graph import create_nxgraph
    from pandapower.topology.graph_searches import (
        calc_distance_to_bus,
        connected_components,
        unsupplied_buses,
    )

    built: BuiltNetwork = state.require_built()
    net = copy.deepcopy(built.net)
    graph = create_nxgraph(net, respect_switches=True, multi=True, include_out_of_service=False)
    # pandapower leaves out-of-service buses out of its graph. They remain rows
    # of this study, each as an island with no connection and no reference.
    out_of_service = {number for number, bus in built.buses.items() if not bus.in_service}
    graph.add_nodes_from(out_of_service)
    components = sorted((set(component) for component in connected_components(graph)), key=min)
    island_of = {
        number: island
        for island, component in enumerate(components, start=1)
        for number in component
    }

    unsupplied = unsupplied_buses(net, mg=graph)
    slack_buses = {
        int(bus)
        for bus in (
            set(net.ext_grid[net.ext_grid.in_service].bus.values)
            | set(net.gen[net.gen.in_service & net.gen.slack].bus.values)
        )
        if int(bus) not in out_of_service
    }
    distances: dict[int, int] = {}
    for component in components:
        for reference in component & slack_buses:
            reached = calc_distance_to_bus(net, reference, weight=None, g=graph)
            for number, distance in reached.items():
                number = int(number)
                distances[number] = min(distances.get(number, int(distance)), int(distance))

    degrees = dict.fromkeys(built.buses, 0)
    for first, second, _ in graph.edges(keys=True):
        degrees[first] += 1
        if second != first:
            degrees[second] += 1
    bus_rows = []
    for number in sorted(built.buses):
        supplied = number not in unsupplied and number not in out_of_service
        bus_rows.append({
            "key": built.buses[number].key,
            "island": island_of[number],
            "supplied": supplied,
            "branches": degrees[number],
            "distance": distances.get(number) if supplied else None,
        })

    cut_offs = _bridge_cut_offs(graph, components, slack_buses)
    bridge_rows = []
    for first, second, edge_key in graph.edges(keys=True):
        cut_off = cut_offs.get((first, second), cut_offs.get((second, first)))
        if cut_off is None:
            continue
        table, index = edge_key
        row = built.branch_at(str(table), int(index))
        bridge_rows.append({"key": row.key, "buses_cut_off": cut_off})
    bridge_rows.sort(key=lambda row: str(row["key"]))

    return Answer(
        method=(
            "pandapower's NetworkX topology finds the in-service connected components and "
            "Tarjan bridges and measures unweighted distances from slack buses; a bridge cuts "
            "off the side without the sole reference, or the smaller side when there is not one."
        ),
        summary={"islands": len(components), "bridges": len(bridge_rows)},
        tables={"buses": bus_rows, "bridges": bridge_rows},
        notes=list(built.notes),
    )
