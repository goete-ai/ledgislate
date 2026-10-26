"""Faster impact computation with the same answers as the simple one.

`SetIndex` matches every inventory path against every input set once, so the
cost of projecting many gates no longer multiplies by the number of gates;
identical projections are shared. `affected` walks only the consumes edges
downstream of changed gates. Every path, set and gate is still accounted for:
there is no cap on counts used as a shortcut. A caller may give a work budget;
exhausting it yields an explicitly incomplete projection or an `exhausted`
traversal, never a result that looks complete. `fingerprints.project` remains
the plain reference these must equal.
"""

from dataclasses import dataclass, field

from .candidates import Inventory
from .catalogue import InputContract
from .contracts import Projection, Selection
from .errors import InvalidRequest
from .environments import EnvironmentSnapshot, projection_context
from .graphs import Graph
from .identity import digest_value
from .selectors import InputSet


class Budget:
    """Counts units of work; `spend` returns False once the limit is passed."""

    __slots__ = ("limit", "used")

    def __init__(self, limit: int | None = None) -> None:
        if limit is not None and (type(limit) is not int or limit < 0):
            raise InvalidRequest("a work budget is a nonnegative integer")
        self.limit, self.used = limit, 0

    def spend(self, units: int = 1) -> bool:
        self.used += units
        return self.limit is None or self.used <= self.limit


@dataclass(frozen=True, slots=True)
class SetIndex:
    inventory: Inventory
    members: tuple[tuple[str, frozenset[bytes]], ...]   # include minus exclude
    included: tuple[tuple[str, frozenset[bytes]], ...]  # include only, for populations
    present: frozenset[bytes]
    complete: bool
    # Path -> entry, built once (30.02); derived from `inventory`, so not compared.
    by_path: dict | None = field(default=None, compare=False, hash=False, repr=False)

    @classmethod
    def build(cls, inventory: Inventory, sets: dict[str, InputSet], *,
              budget: Budget | None = None) -> "SetIndex":
        budget = budget or Budget()
        paths = [e.path for e in inventory.entries]
        members, included, complete = [], [], inventory.complete
        for name, group in sorted(sets.items()):
            chosen, inside = set(), set()
            for path in paths:
                if not budget.spend(len(group.include) + len(group.exclude)):
                    complete = False
                    break
                if any(s.matches(path) for s in group.include):
                    inside.add(path)
                    if not any(s.matches(path) for s in group.exclude):
                        chosen.add(path)
            members.append((name, frozenset(chosen)))
            included.append((name, frozenset(inside)))
        present = frozenset(e.path for e in inventory.entries if e.type != "absent")
        return cls(inventory, tuple(members), tuple(included), present, complete,
                   {e.path: e for e in inventory.entries})


def project_indexed(index: SetIndex, contract: str, inputs: InputContract, *,
                    sets: dict[str, InputSet], global_sets: tuple[str, ...] = (),
                    context: tuple[tuple[str, str], ...] = (),
                    consumed: tuple[Selection, ...] = (),
                    candidate_content: str | None = None, cache: dict | None = None,
                    environment: EnvironmentSnapshot | None = None,
                    unclassified: tuple[bytes, ...] = (),
                    normalized: dict[tuple[str, str], str] | None = None) -> Projection:
    """The same projection as `fingerprints.project`, using precomputed members."""
    if inputs.mode != "declared":
        # Only declared mode benefits from the index.
        from .fingerprints import project
        return project(index.inventory, contract, inputs, sets=sets, global_sets=global_sets,
                       context=context, consumed=consumed, candidate_content=candidate_content,
                       environment=environment, unclassified=unclassified,
                       normalized=normalized)
    context = projection_context(context, environment)
    key = digest_value([str(index.inventory.content_id), contract, list(inputs.sets or ()),
                        list(inputs.context or ()), list(inputs.artifacts or ()),
                        list(global_sets), [list(p) for p in context],
                        [[s.gate_id, s.result_id, s.epoch] for s in consumed],
                        sorted(p.hex() for p in unclassified),
                        # Normalized identities (24.02) decide path entries too.
                        [[r.normalizer, [[x.kind, x.pattern.hex()] for x in r.include]]
                         for r in inputs.normalize],
                        sorted([list(k), v] for k, v in (normalized or {}).items())])
    if cache is not None and key in cache:
        return cache[key]
    members = dict(index.members)
    names = tuple(inputs.sets or ()) + tuple(n for n in global_sets if n not in (inputs.sets or ()))
    missing = [n for n in names if n not in members]
    if missing:
        raise InvalidRequest(f"undefined input set: {', '.join(missing)}")
    # A gate's own sets select their members (include minus exclude); a global
    # set adds every path it includes, its exclusions notwithstanding, exactly
    # as `selectors.select` does (corrected in 30.02).
    inside = dict(index.included)
    chosen = set()
    for name in inputs.sets or ():
        chosen |= members[name]
    for name in global_sets:
        chosen |= inside[name]
    by_path = index.by_path or {e.path: e for e in index.inventory.entries}
    from .fingerprints import _identity, _unclassified_entries
    entries = [("contract", contract)]
    entries += [(f"path:{p.hex()}", f"{by_path[p].type}:{by_path[p].mode}:"
                 f"{_identity(inputs, by_path[p], normalized)}") for p in sorted(chosen)]
    for name in names:
        own = sorted(inside[name] & chosen)
        entries.append((f"set:{name}", str(digest_value([m.hex() for m in own]))))
        for selector in sets[name].include:
            if selector.kind == "literal" and selector.pattern not in index.present:
                entries.append((f"absent:{selector.pattern.hex()}", "absent"))
    entries += _unclassified_entries(index.inventory, unclassified, by_path)
    values, complete = dict(context), index.complete
    for name in tuple(inputs.context or ()) + tuple(inputs.artifacts or ()):
        if name in values:
            entries.append((f"context:{name}", values[name]))
        else:
            complete = False
    entries += [(f"consumes:{s.gate_id}", f"{s.result_id}@{s.epoch}") for s in consumed]
    result = Projection(tuple(entries), complete)
    if cache is not None:
        cache[key] = result
    return result


@dataclass(frozen=True, slots=True)
class Affected:
    gates: frozenset[str]
    edges_visited: int
    exhausted: bool


def affected(graph: Graph, changed: frozenset[str], *, budget: Budget | None = None) -> Affected:
    """Gates whose validity can change: the changed ones and their consumers."""
    if not isinstance(graph, Graph):
        raise InvalidRequest("traversal needs a Graph")
    budget = budget or Budget()
    consumers: dict[str, list[str]] = {}
    for edge in graph.edges:
        if edge.kind == "consumes":
            consumers.setdefault(edge.prerequisite, []).append(edge.dependent)
    unknown = set(changed) - set(graph.nodes)
    if unknown:
        raise InvalidRequest(f"unknown gates: {', '.join(sorted(unknown))}")
    seen, stack, visited = set(changed), list(changed), 0
    while stack:
        node = stack.pop()
        for dependent in consumers.get(node, ()):
            visited += 1
            if not budget.spend():
                return Affected(frozenset(graph.nodes), visited, True)
            if dependent not in seen:
                seen.add(dependent)
                stack.append(dependent)
    return Affected(frozenset(seen), visited, False)
