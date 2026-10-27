"""Refresh a case's candidate with projections and coverage computed from policy.

Each runtime gate's projection for the new candidate is computed from its
frozen input contract, the input policy's sets and globals, named context
values and its currently selected consumed results. Changes since the previous
candidate are classified; unknown paths become unknown inputs of the new
candidate, which the shared evaluator applies to required gates. Selected
results are carried unchanged with their original candidate identities, so a
result stays current exactly when its own captured inputs still match.
"""

from ledgislate.domain.candidates import CapturedCandidate
from ledgislate.domain.cases import CaseBook, refresh_candidate
from ledgislate.domain.changes import diff
from ledgislate.domain.contracts import Projection, Selection
from ledgislate.domain.coverage import InputPolicy, classify, unclassified
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.environments import EnvironmentSnapshot
from ledgislate.domain.impact_index import SetIndex, project_indexed
from ledgislate.domain.identity import TypedID

Facts = tuple[tuple[str, str], ...]


def normalized_identities(case, candidate: CapturedCandidate, content
                          ) -> dict[tuple[str, str], str]:
    """(normalizer, raw identity) -> normalized identity for paths gates normalize (24.02).

    `content(identity)` returns a file's bytes or None. A file whose bytes are
    unavailable, or that its normalizer cannot handle with certainty, has no
    entry and keeps its raw identity.
    """
    from .normalizers import normalize
    policy = case.qualification.policy
    rules = [rev.inputs for rev in policy.gates if rev.inputs.normalize] if policy else []
    if not rules or content is None:
        return {}
    wanted = {(name, e.identity) for e in candidate.inventory.entries if e.type == "file"
              for name in {inputs.normalizer(e.path) for inputs in rules} if name}
    # Grouped by blob (30.11): each blob is read once, every normalizer it needs
    # runs, and its bytes are released before the next. Pure results are reused
    # from memory across calls; nothing is written.
    by_identity: dict[str, list[str]] = {}
    for name, identity in sorted(wanted):
        by_identity.setdefault(identity, []).append(name)
    found = {}
    for identity, names in by_identity.items():
        missing = [name for name in names if (name, identity) not in _NORMALIZED]
        if missing:
            data = content(identity)
            for name in missing:
                value = normalize(name, data)
                if data is None:
                    if value is not None:
                        found[(name, identity)] = value
                    continue  # Unavailable now; it may be available later.
                _remember(name, identity, value)
            del data
        for name in names:
            value = _NORMALIZED.get((name, identity))
            if value is not None:
                found[(name, identity)] = value
    return found


# (versioned normalizer, raw blob identity) -> normalized identity or None (30.11).
# A normalizer is versioned and pure, and a raw identity names exact bytes, so the
# answer never changes; this process-local cache is bounded by entry count.
_NORMALIZED: dict[tuple[str, str], str | None] = {}
_NORMALIZED_LIMIT = 65536


def _remember(name: str, identity: str, value: str | None) -> None:
    if len(_NORMALIZED) >= _NORMALIZED_LIMIT:
        _NORMALIZED.clear()
    _NORMALIZED[(name, identity)] = value


def gate_projections(case, candidate: CapturedCandidate, policy: InputPolicy,
                     context: Facts = (), *, environment: EnvironmentSnapshot | None = None,
                     content=None) -> tuple[tuple[str, Projection], ...]:
    """Every runtime gate's projection of `candidate` under its frozen contract.

    Paths the policy classifies nowhere are inputs of every required
    declared-input gate (every declared-input gate under `invalidate-all`), so
    each result records the unclassified paths it saw and cannot become
    current again merely because a later refresh changed nothing (19.01).
    """
    q = case.qualification
    contracts = {g.instance_id: g for g in q.policy.gates}
    gates = {g.id: g for g in q.gates}
    unknown = tuple(sorted(e.path for e in candidate.inventory.entries
                           if e.type != "absent" and unclassified(e.path, policy)))
    normalized = normalized_identities(case, candidate, content)
    # One context for every gate (30.02): the candidate's digest once, and every
    # named set matched against the inventory once, not once per gate.
    content_id = str(candidate.content_id)
    index = SetIndex.build(candidate.inventory, policy.by_name)
    fallback: dict = {}  # Gates with identical inputs share their exclusion filtering.
    rows = []
    for gate in q.gates:
        revision = contracts[gate.id]
        consumed = tuple(Selection(p, gates[p].selected, gates[p].epoch)
                         for p in gate.consumes if gates[p].selected is not None)
        if gate.required or policy.unknown_changes == "invalidate-all":
            # A gate's own exclusions (24.01) take their paths out of its fallback.
            if revision.inputs not in fallback:
                fallback[revision.inputs] = tuple(
                    p for p in unknown if revision.inputs.exclusion(p) is None)
            seen = fallback[revision.inputs]
        else:
            seen = ()
        rows.append((gate.id, project_indexed(
            index, gate.contract, revision.inputs, sets=policy.by_name,
            global_sets=policy.global_sets, context=context, consumed=consumed,
            candidate_content=content_id, environment=environment, unclassified=seen,
            normalized=normalized)))
    return tuple(rows)


def reproject(case, policy: InputPolicy, *, content=None
              ) -> tuple[tuple[tuple[str, Projection], ...], tuple[str, ...]]:
    """The latest candidate's projections under `policy`, and its last change's unknowns.

    Putting new input rules in force (26.01) reclassifies the case's latest
    candidate exactly as a refresh to it would have under those rules.
    """
    if not case.candidates:
        raise InvalidRequest("a case without a captured candidate cannot be reprojected")
    latest = case.candidates[-1]
    unknown: tuple[str, ...] = ()
    if len(case.candidates) > 1:
        contracts = {g.instance_id: g for g in case.qualification.policy.gates}
        exposure = classify(diff(case.candidates[-2].inventory, latest.inventory), policy,
                            {g.id: (contracts[g.id].inputs, g.required)
                             for g in case.qualification.gates})
        unknown = tuple(path.decode("utf-8", "backslashreplace") for path in exposure.unknown)
    return gate_projections(case, latest, policy, latest.context, content=content), unknown


def refresh_with_policy(book: CaseBook, case_id: TypedID, candidate: CapturedCandidate,
                        policy: InputPolicy, *, expected_revision: int,
                        context: Facts = (), environment: EnvironmentSnapshot | None = None,
                        content=None) -> CaseBook:
    """Advance a case to `candidate` with computed projections and coverage."""
    if not isinstance(policy, InputPolicy):
        raise InvalidRequest("refresh needs the input policy")
    case = book.get(case_id)
    if not case.candidates:
        raise InvalidRequest("a case without a captured candidate history cannot be compared")
    previous = case.candidates[-1]
    q = case.qualification
    contracts = {g.instance_id: g for g in q.policy.gates}
    exposure = classify(diff(previous.inventory, candidate.inventory), policy,
                        {g.id: (contracts[g.id].inputs, g.required) for g in q.gates})
    unknown = tuple(path.decode("utf-8", "backslashreplace") for path in exposure.unknown)
    return refresh_candidate(book, case_id, candidate,
                             gate_projections(case, candidate, policy, context,
                                              environment=environment, content=content),
                             expected_revision=expected_revision, unknown_inputs=unknown)
