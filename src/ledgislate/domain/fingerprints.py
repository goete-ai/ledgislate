"""Gate input projections: exactly the inputs a gate's contract declares.

A projection lists the gate contract revision, every selected path with its
type, mode and identity, an explicit absence for each declared literal that is
missing, the population of each declared set (so a file appearing under a
formerly empty glob changes the projection), each named context value and each
consumed result. Unselected paths are not inputs, so changing them leaves the
projection unchanged even though the whole-tree candidate identity changes.
Modification times are never inputs. A missing context value or an incomplete
inventory makes the projection incomplete. Projections are cached only by the
exact identity of everything they were computed from.
"""

from dataclasses import dataclass

from .candidates import Inventory
from .catalogue import InputContract
from .contracts import Projection, Selection
from .errors import InvalidRequest
from .environments import EnvironmentSnapshot, projection_context
from .identity import digest_value
from .selectors import InputSet, select

Facts = tuple[tuple[str, str], ...]


def _set_entries(name: str, group: InputSet, inventory: Inventory,
                 chosen: frozenset[bytes]) -> list[tuple[str, str]]:
    entries = []
    members = sorted(p for p in chosen if any(s.matches(p) for s in group.include))
    entries.append((f"set:{name}", str(digest_value([m.hex() for m in members]))))
    present = {e.path for e in inventory.entries if e.type != "absent"}
    for selector in group.include:
        if selector.kind == "literal" and selector.pattern not in present:
            entries.append((f"absent:{selector.pattern.hex()}", "absent"))
    return entries


def project(inventory: Inventory, contract: str, inputs: InputContract, *,
            sets: dict[str, InputSet], global_sets: tuple[str, ...] = (), context: Facts = (),
            consumed: tuple[Selection, ...] = (), candidate_content: str | None = None,
            environment: EnvironmentSnapshot | None = None,
            unclassified: tuple[bytes, ...] = (),
            normalized: dict[tuple[str, str], str] | None = None) -> Projection:
    """Compute one gate's projection from a candidate inventory and its contract.

    `unclassified` names inventory paths the input policy classifies nowhere
    that this declared-input gate must treat as inputs under its unknown-change
    fallback (19.01). They are entries of their own kind, so a result recorded
    without them is unknown, never current, while they differ.

    `normalized` maps (normalizer, raw identity) to a normalized identity
    (24.02). A path one of the gate's rules names takes that identity instead
    of its raw one; without an entry the raw identity stays, so any change counts.
    """
    if not isinstance(inventory, Inventory) or not isinstance(inputs, InputContract):
        raise InvalidRequest("a projection needs an inventory and an input contract")
    if not isinstance(contract, str) or not contract:
        raise InvalidRequest("a projection names its gate contract revision")
    values = dict(projection_context(context, environment))
    entries = [("contract", contract)]
    complete = inventory.complete
    if inputs.mode == "candidate":
        if candidate_content is None:
            raise InvalidRequest("whole-candidate gates bind the candidate content identity")
        entries.append(("candidate", candidate_content))
    elif inputs.mode == "declared":
        names = tuple(inputs.sets or ()) + tuple(n for n in global_sets
                                                if n not in (inputs.sets or ()))
        unknown = [n for n in names if n not in sets]
        if unknown:
            raise InvalidRequest(f"undefined input set: {', '.join(unknown)}")
        paths = [e.path for e in inventory.entries]
        local = tuple(sets[n] for n in inputs.sets or ())
        globals_ = tuple(sets[n] for n in global_sets)
        chosen = select(paths, local, global_sets=globals_)
        by_path = {e.path: e for e in inventory.entries}
        for path in sorted(chosen):
            entry = by_path[path]
            entries.append((f"path:{path.hex()}",
                            f"{entry.type}:{entry.mode}:{_identity(inputs, entry, normalized)}"))
        for name in names:
            entries += _set_entries(name, sets[name], inventory, chosen)
        entries += _unclassified_entries(inventory, unclassified)
    elif inputs.mode != "artifact":
        raise InvalidRequest(f"unknown input mode: {inputs.mode!r}")
    for name in tuple(inputs.context or ()) + tuple(inputs.artifacts or ()):
        if name in values:
            entries.append((f"context:{name}", values[name]))
        else:
            complete = False  # An omitted material value is unknown, never a wildcard.
    for selection in consumed:
        if not isinstance(selection, Selection):
            raise InvalidRequest("consumed inputs are Selection values")
        entries.append((f"consumes:{selection.gate_id}",
                        f"{selection.result_id}@{selection.epoch}"))
    return Projection(tuple(entries), complete)


def _identity(inputs: InputContract, entry, normalized) -> str:
    name = inputs.normalizer(entry.path) if inputs.normalize and entry.type == "file" else None
    return (normalized or {}).get((name, entry.identity), entry.identity) if name else entry.identity


def _unclassified_entries(inventory: Inventory, unclassified: tuple[bytes, ...],
                          by_path: dict | None = None) -> list:
    if not isinstance(unclassified, tuple) or any(not isinstance(p, bytes) for p in unclassified):
        raise InvalidRequest("unclassified inputs are path bytes")
    if not unclassified:
        return []
    by_path = by_path or {e.path: e for e in inventory.entries}
    return [(f"unclassified:{path.hex()}",
             f"{by_path[path].type}:{by_path[path].mode}:{by_path[path].identity}")
            for path in sorted(set(unclassified)) if path in by_path]


@dataclass(slots=True)
class ProjectionCache:
    """Projections keyed by the exact identity of all their inputs."""

    entries: dict

    def get(self, inventory: Inventory, contract: str, inputs: InputContract, **options
            ) -> Projection:
        key = digest_value([
            str(inventory.content_id), contract, inputs.mode, list(inputs.sets or ()),
            list(inputs.context or ()), list(inputs.artifacts or ()),
            sorted([name, [[s.kind, s.pattern.hex()] for s in group.include],
                    [[s.kind, s.pattern.hex()] for s in group.exclude]]
                   for name, group in options.get("sets", {}).items()),
            list(options.get("global_sets", ())), [list(p) for p in options.get("context", ())],
            [[s.gate_id, s.result_id, s.epoch] for s in options.get("consumed", ())],
            options.get("candidate_content"),
            list(projection_context((), options.get("environment"))),
            sorted(p.hex() for p in options.get("unclassified", ())),
            [[r.normalizer, [[s.kind, s.pattern.hex()] for s in r.include]]
             for r in inputs.normalize],
            sorted([list(k), v] for k, v in (options.get("normalized") or {}).items())])
        if key not in self.entries:
            self.entries[key] = project(inventory, contract, inputs, **options)
        return self.entries[key]
