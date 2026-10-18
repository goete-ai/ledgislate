"""Action intents, result descriptors and the versioned action state machine.

Readiness says a case may qualify an action; preparation freezes one exact
intent: the operation kind, the repository and worktree scope, the candidate,
the expected external state, the frozen policy, the selected result vector
and the action ID. An action record then moves through the states below,
one verified observation at a time. Only `observed` can become `finalized`;
`unresolved` is the only state that a later observation may still resolve, and
nothing ambiguous ever reaches `finalized`.

Each operation kind names the external facts that describe its result, so a
new commit, a fast-forward ref update and an artifact publication can never
be mistaken for one another even when some fact values coincide.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .actions import Observation, PreparedAction, _facts, _text
from .errors import Conflict, InvalidRequest, NotReady

STATE_MACHINE_VERSION = 1
STATES = ("prepared", "observed", "finalized", "aborted", "unresolved",
          "observed-unqualified")
TERMINAL = frozenset({"finalized", "aborted", "observed-unqualified"})
# Every permitted move; anything else is refused. Observations name the state
# they derive (see `Observation.state`); `finalize` is the only other event.
TRANSITIONS: dict[str, frozenset[str]] = {
    "prepared": frozenset({"observed", "aborted", "unresolved", "observed-unqualified"}),
    "unresolved": frozenset({"observed", "aborted", "unresolved", "observed-unqualified"}),
    "observed": frozenset({"finalized"}),
    "finalized": frozenset(),
    "aborted": frozenset(),
    "observed-unqualified": frozenset(),
}

# The external facts each kind's result must carry, and nothing else.
RESULT_FACTS: dict[str, tuple[str, ...]] = {
    "git.commit": ("commit", "parents", "tree", "ref"),
    "git.merge": ("commit", "parents", "tree", "ref"),  # 13.03: a verified merge commit
    "git.squash": ("commit", "parents", "tree", "ref"),  # 13.04: the later single-parent commit
    "git.fast_forward": ("ref", "old", "new"),
    "artifact.publish": ("destination", "digest", "size"),
}


@dataclass(frozen=True, slots=True)
class ResultDescriptor:
    """What an action of one kind produced, as its verifier inspected it."""

    kind: str
    facts: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if self.kind not in RESULT_FACTS:
            raise InvalidRequest(f"no result descriptor for action kind {self.kind!r}")
        _facts(self.facts, "result facts")
        names = tuple(sorted(key for key, _ in self.facts))
        if names != tuple(sorted(RESULT_FACTS[self.kind])):
            raise InvalidRequest(f"a {self.kind} result has exactly "
                                 f"{', '.join(RESULT_FACTS[self.kind])}")


def result_descriptor(kind: str, facts: dict[str, str]) -> ResultDescriptor:
    if not isinstance(facts, dict):
        raise InvalidRequest("result facts map names to strings")
    return ResultDescriptor(kind, tuple(sorted(facts.items())))


@dataclass(frozen=True, slots=True)
class ActionIntent:
    """The exact intent a preparation freezes."""

    action_id: str
    kind: str
    repository: str
    worktree: str | None
    candidate: str
    expected_external_state: tuple[tuple[str, str], ...]
    policy: str
    selected: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        for name in ("action_id", "kind", "repository", "candidate", "policy"):
            _text(getattr(self, name), name)
        if self.worktree is not None:
            _text(self.worktree, "worktree")
        _facts(self.expected_external_state, "expected external state")
        _facts(self.selected, "selected result vector")


def intent_of(prepared: PreparedAction, *, repository: str,
              worktree: str | None = None) -> ActionIntent:
    """Freeze a prepared action's intent; the selected vector covers every gate."""
    if not isinstance(prepared, PreparedAction):
        raise InvalidRequest("an intent is taken from a prepared action")
    q = prepared.qualification
    unselected = [g.id for g in q.gates if g.selected is None and g.required]
    if unselected:
        raise NotReady(f"required gate {unselected[0]} has no selected result")
    return ActionIntent(prepared.id, prepared.descriptor.kind, repository, worktree,
                        q.candidate.id, prepared.descriptor.expected_external_state,
                        q.policy_id, tuple((g.id, g.selected) for g in q.gates
                                           if g.selected is not None))


@dataclass(frozen=True, slots=True)
class ActionRecord:
    """An action's current state and every observation that moved it."""

    intent: ActionIntent
    state: str = "prepared"
    observations: tuple[tuple[str, str], ...] = ()  # (outcome ID, derived state)
    result: ResultDescriptor | None = None
    version: int = STATE_MACHINE_VERSION
    receipt: tuple[tuple[str, str], ...] = ()  # facts of the finalization, once finalized

    def __post_init__(self) -> None:
        if not isinstance(self.intent, ActionIntent):
            raise InvalidRequest("an action record holds its frozen intent")
        if self.version != STATE_MACHINE_VERSION:
            raise InvalidRequest(f"unknown action state machine version {self.version!r}")
        if self.state not in STATES:
            raise InvalidRequest(f"unknown action state {self.state!r}")
        if self.result is not None and not isinstance(self.result, ResultDescriptor):
            raise InvalidRequest("a result is a ResultDescriptor")
        if self.result is not None and self.result.kind != self.intent.kind:
            raise Conflict("the result describes a different kind of action")


def prepare_record(prepared: PreparedAction, *, repository: str,
                   worktree: str | None = None) -> ActionRecord:
    return ActionRecord(intent_of(prepared, repository=repository, worktree=worktree))


def transition(state: str, target: str) -> str:
    """The permitted move from `state` to `target`, or a refusal."""
    if state not in TRANSITIONS or target not in STATES:
        unknown = state if state not in TRANSITIONS else target
        raise InvalidRequest(f"unknown action state {unknown!r}")
    if target not in TRANSITIONS[state]:
        raise Conflict(f"an action cannot move from {state} to {target}")
    return target


def observe(record: ActionRecord, observation: Observation,
            result: ResultDescriptor | None = None) -> ActionRecord:
    """Apply one verified observation; an exact duplicate changes nothing."""
    if not isinstance(record, ActionRecord) or not isinstance(observation, Observation):
        raise InvalidRequest("observe takes an action record and a verified observation")
    if observation.prepared.id != record.intent.action_id:
        raise Conflict("the observation belongs to a different action")
    return record_observation(record, observation.claim.outcome_id, observation.state, result)


def record_observation(record: ActionRecord, outcome: str, derived: str,
                       result: ResultDescriptor | None = None) -> ActionRecord:
    """Apply a state derived by a trusted verifier for one outcome ID."""
    if not isinstance(record, ActionRecord):
        raise InvalidRequest("an observation is applied to an action record")
    _text(outcome, "outcome ID")
    latest = {seen: state for seen, state in record.observations}
    if outcome in latest:
        if latest[outcome] == derived:
            return record
        if latest[outcome] != "unresolved":  # A definite judgment is never revised.
            raise Conflict(f"outcome {outcome} was already observed as {latest[outcome]}")
    if derived == "observed" and result is None:
        raise InvalidRequest("a qualified success records its result descriptor")
    if derived != "observed" and result is not None and derived != "observed-unqualified":
        raise InvalidRequest("only an external success has a result descriptor")
    target = transition(record.state, derived)
    return replace(record, state=target, observations=record.observations + ((outcome, derived),),
                   result=result if result is not None else record.result)


def finalize(record: ActionRecord, receipt: tuple[tuple[str, str], ...] = ()) -> ActionRecord:
    """Finalize an observed action; finalizing a finalized one changes nothing."""
    if not isinstance(record, ActionRecord):
        raise InvalidRequest("finalize takes an action record")
    if record.state == "finalized":
        return record
    if record.state != "observed":
        raise NotReady(f"an action in state {record.state} cannot be finalized")
    _facts(receipt, "finalization receipt")
    return replace(record, state=transition(record.state, "finalized"), receipt=receipt)


__all__ = ["ActionIntent", "ActionRecord", "RESULT_FACTS", "ResultDescriptor", "STATES",
           "STATE_MACHINE_VERSION", "TERMINAL", "TRANSITIONS", "finalize", "intent_of",
           "observe", "prepare_record", "record_observation", "result_descriptor",
           "transition"]
