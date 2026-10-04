"""Reset proposals for a case: exact targets, a preview, and idempotent application.

Targets are resolved before anything changes: a gate definition name means all
of its current instances, an instance ID means itself, and `all` means every
current instance of the case, including optional, pending and waived ones.
Unknown or duplicate names refuse the whole request. The preview lists each
target's old and new epoch, the selections and decisions the reset clears, and
the consuming gates whose conclusions become stale through their captured
prerequisites; those dependents keep their own epochs. Applying checks the
case revision and policy revision captured by the preview. A request ID binds
one request body: an exact retry is a no-op and a different body conflicts. A
reset never edits candidate content or evidence; an already pending gate still
advances when a new request names it.
"""

from dataclasses import dataclass, replace

from .cases import CaseBook, _with
from .contracts import reset as reset_gates
from .errors import Conflict, InvalidRequest
from .identity import TypedID, canonical_json, digest_bytes

ALL = "all"


@dataclass(frozen=True, slots=True)
class ResetPreview:
    case: str
    targets: tuple[tuple[str, int, int], ...]          # instance, old epoch, new epoch
    cleared_selections: tuple[tuple[str, str], ...]    # instance, result
    cleared_decisions: tuple[str, ...]
    stale_dependents: tuple[tuple[str, tuple[str, ...]], ...]  # gate, path of consumes edges
    revision: int
    policy_id: str
    request: str

    @property
    def empty(self) -> bool:
        return not self.targets


def _resolve(case, names) -> tuple[str, ...]:
    gates = [g.id for g in case.qualification.gates]
    if names == ALL:
        return tuple(gates)
    if not isinstance(names, tuple) or any(not isinstance(n, str) or not n for n in names):
        raise InvalidRequest("reset targets are an explicit tuple of gate names, or 'all'")
    if len(set(names)) != len(names):
        raise InvalidRequest("reset targets name a gate twice")
    instances = {}
    population = case.qualification.population
    if population is not None:
        for item in population.instances:
            if item.requirement != "disabled" and item.id in gates:
                instances.setdefault(item.definition_id, []).append(item.id)
    resolved, unknown = [], []
    for name in names:
        if name in gates:
            resolved.append(name)
        elif name in instances:
            resolved += instances[name]
        else:
            unknown.append(name)
    if unknown:
        raise InvalidRequest(f"unknown reset targets: {', '.join(unknown)}; nothing was reset")
    if len(set(resolved)) != len(resolved):
        raise InvalidRequest("reset targets overlap; name each gate once")
    return tuple(resolved)


def _body(case_id: TypedID, targets: tuple[str, ...], reason: str, revision: int,
          policy_id: str) -> str:
    return str(digest_bytes(canonical_json({"case": str(case_id), "targets": list(targets),
                                            "reason": reason, "revision": revision,
                                            "policy": policy_id})))


def preview_reset(book: CaseBook, case_id: TypedID, targets, *, reason: str) -> ResetPreview:
    """Describe exactly what a reset would do, changing nothing."""
    case = book.get(case_id)
    if case.state != "open":
        raise Conflict(f"case {case_id} is {case.state}; reset a successor case instead")
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("a reset needs a nonblank reason")
    q = case.qualification
    chosen = _resolve(case, targets)
    gates = {g.id: g for g in q.gates}
    revoked = {d for d, _ in case.revocations}
    cleared = tuple((g, gates[g].selected) for g in chosen if gates[g].selected is not None)
    decisions = tuple(d.id for d in case.decisions if d.gate in chosen and d.id not in revoked
                      and d.epoch == gates[d.gate].epoch)
    consumers: dict[str, list[str]] = {}
    for gate in q.gates:
        for parent in gate.consumes:
            consumers.setdefault(parent, []).append(gate.id)
    paths: dict[str, tuple[str, ...]] = {}
    frontier = [(g, (g,)) for g in chosen]
    while frontier:
        node, path = frontier.pop(0)
        for dependent in sorted(consumers.get(node, ())):
            if dependent not in chosen and dependent not in paths:
                paths[dependent] = path + (dependent,)
                frontier.append((dependent, paths[dependent]))
    return ResetPreview(str(case_id), tuple((g, gates[g].epoch, gates[g].epoch + 1)
                                             for g in chosen),
                        cleared, decisions, tuple(sorted(paths.items())), q.revision, q.policy_id,
                        _body(case_id, chosen, reason, q.revision, q.policy_id))


def apply_reset(book: CaseBook, case_id: TypedID, preview: ResetPreview, *, reason: str,
                request_id: str) -> CaseBook:
    """Apply a previewed reset once; the request ID makes retries exact."""
    if not isinstance(preview, ResetPreview) or preview.case != str(case_id):
        raise InvalidRequest("apply the preview computed for this case")
    if not isinstance(request_id, str) or not request_id.strip():
        raise InvalidRequest("a reset needs a request ID")
    case = book.get(case_id)
    targets = tuple(t for t, _, _ in preview.targets)
    if preview.request != _body(case_id, targets, reason, preview.revision, preview.policy_id):
        raise InvalidRequest("the reason differs from the previewed request")
    earlier = next((r for r in case.reset_requests if r[0] == request_id), None)
    if earlier is not None:
        if earlier[1] != preview.request:
            raise Conflict(f"reset request {request_id} was already used for a different reset")
        return book
    q = case.qualification
    if (q.revision, q.policy_id) != (preview.revision, preview.policy_id):
        raise Conflict("the case or its policy changed since the preview; preview again")
    if preview.empty:
        return _with(book, replace(case, reset_requests=case.reset_requests + (
            (request_id, preview.request, "empty"),)))
    updated = reset_gates(q, targets, reason=reason, expected_revision=preview.revision)
    return _with(book, replace(case, qualification=updated, reset_requests=case.reset_requests + (
        (request_id, preview.request, str(updated.revision)),)))
