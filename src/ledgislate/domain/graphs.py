"""Typed dependency graphs with independent readiness and execution analysis.

Edges point from a dependent to its prerequisite. ``requires`` and ``consumes``
participate in readiness; only ``consumes`` carries result validity semantics.
``after`` participates solely in execution ordering. Names and tuple order never
add relationships. Traversal is iterative and visits every admitted node and edge.
"""

from dataclasses import dataclass

from .errors import InvalidRequest


_KINDS = ("requires", "after", "consumes")
_READINESS = frozenset(("requires", "consumes"))
_EXECUTION = frozenset(("after",))


def _node(value: object) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest("graph node must be a nonblank string")


@dataclass(frozen=True, slots=True)
class Edge:
    dependent: str
    prerequisite: str
    kind: str

    def __post_init__(self) -> None:
        _node(self.dependent)
        _node(self.prerequisite)
        if not isinstance(self.kind, str) or self.kind not in _KINDS:
            raise InvalidRequest("graph edge kind must be requires, after or consumes")


@dataclass(frozen=True, slots=True)
class Graph:
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.nodes, tuple):
            raise InvalidRequest("graph nodes must be an immutable tuple")
        for node in self.nodes:
            _node(node)
        known = set(self.nodes)
        if len(known) != len(self.nodes):
            raise InvalidRequest("duplicate graph node")
        if (not isinstance(self.edges, tuple)
                or any(not isinstance(edge, Edge) for edge in self.edges)):
            raise InvalidRequest("graph edges must be an immutable tuple of Edge")
        seen = set()
        for edge in self.edges:
            edge.__post_init__()
            if edge.dependent not in known or edge.prerequisite not in known:
                raise InvalidRequest(
                    f"unknown graph endpoint: {edge.dependent} "
                    f"-[{edge.kind}]-> {edge.prerequisite}")
            if edge in seen:
                raise InvalidRequest("duplicate typed graph edge")
            seen.add(edge)
        nodes = tuple(sorted(self.nodes))
        edges = tuple(sorted(self.edges,
                             key=lambda edge: (edge.dependent, edge.kind,
                                               edge.prerequisite)))
        if nodes != self.nodes:
            object.__setattr__(self, "nodes", nodes)
        if edges != self.edges:
            object.__setattr__(self, "edges", edges)


class GraphCycle(InvalidRequest):
    """A closed, directed witness retaining each authored relationship kind."""

    def __init__(self, graph_kind: str, cycle: tuple[Edge, ...]) -> None:
        self.graph_kind = graph_kind
        self.cycle = cycle
        witness = "; ".join(
            f"{edge.dependent} -[{edge.kind}]-> {edge.prerequisite}"
            for edge in cycle)
        super().__init__(f"{graph_kind} cycle: {witness}")


@dataclass(frozen=True, slots=True)
class GraphAnalysis:
    graph: Graph
    readiness_order: tuple[str, ...]
    execution_order: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.graph, Graph):
            raise InvalidRequest("graph analysis requires a Graph")
        self.graph.__post_init__()
        for order, kinds, label in (
                (self.readiness_order, _READINESS, "readiness"),
                (self.execution_order, _EXECUTION, "execution")):
            if (not isinstance(order, tuple)
                    or any(not isinstance(node, str) for node in order)
                    or len(order) != len(self.graph.nodes)
                    or set(order) != set(self.graph.nodes)):
                raise InvalidRequest(f"{label} order must contain every graph node once")
            positions = {node: index for index, node in enumerate(order)}
            if any(positions[edge.prerequisite] >= positions[edge.dependent]
                   for edge in self.graph.edges if edge.kind in kinds):
                raise InvalidRequest(f"{label} order violates a declared edge")


def _order(graph: Graph, kinds: frozenset[str], graph_kind: str) -> tuple[str, ...]:
    adjacency: dict[str, list[Edge]] = {node: [] for node in graph.nodes}
    for edge in graph.edges:
        if edge.kind in kinds:
            adjacency[edge.dependent].append(edge)

    # Explicit DFS frames avoid recursion and retain the exact incoming edge at
    # each level. Canonical admission makes order and cycle choice reproducible.
    finished: set[str] = set()
    active: dict[str, int] = {}
    ordered: list[str] = []
    for root in graph.nodes:
        if root in finished:
            continue
        frames = [(root, iter(adjacency[root]))]
        path: list[Edge] = []
        active[root] = 0
        while frames:
            node, outgoing = frames[-1]
            edge = next(outgoing, None)
            if edge is None:
                frames.pop()
                del active[node]
                finished.add(node)
                ordered.append(node)
                if frames:
                    path.pop()
                continue
            target = edge.prerequisite
            if target in active:
                raise GraphCycle(graph_kind, tuple(path[active[target]:]) + (edge,))
            if target not in finished:
                active[target] = len(frames)
                path.append(edge)
                frames.append((target, iter(adjacency[target])))
    return tuple(ordered)


def analyze_graph(graph: Graph) -> GraphAnalysis:
    """Validate separate edge families and return prerequisite-first orders.

    Canonical admission sorts identifiers and typed edges. Each subsequent
    traversal uses linear time and space, with no depth or population cutoff.
    A readiness failure is reported before an execution failure when both exist.
    Cross-family cycles are not readiness cycles or execution cycles.
    """
    if not isinstance(graph, Graph):
        raise InvalidRequest("graph analysis requires a Graph")
    graph.__post_init__()
    readiness = _order(graph, _READINESS, "readiness")
    execution = _order(graph, _EXECUTION, "execution")
    return GraphAnalysis(graph, readiness, execution)
