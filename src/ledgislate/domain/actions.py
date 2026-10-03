"""Pure action qualification over admitted domain values.

These operations do not execute an action or establish durable ordering. A service
must supply an explicit trusted outcome verifier and an observation order checked
by its publication protocol. In particular, an outcome ID and a wall-clock time
are not verification. Git/artifact adapters and durable publication are separate
boundaries; none is implicitly implemented by this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .contracts import Qualification, evaluate
from .errors import Conflict, InvalidRequest, NotReady


Facts = tuple[tuple[str, str], ...]


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f"{name} must be a nonblank string")


def _facts(value: object, name: str) -> None:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{name} must be an immutable tuple of string pairs")
    keys = set()
    for pair in value:
        if (not isinstance(pair, tuple) or len(pair) != 2
                or not all(isinstance(part, str) for part in pair)):
            raise InvalidRequest(f"{name} must be an immutable tuple of string pairs")
        _text(pair[0], f"{name} key")
        if pair[0] in keys:
            raise InvalidRequest(f"{name} contains a duplicate key: {pair[0]}")
        keys.add(pair[0])


@dataclass(frozen=True, slots=True)
class ActionDescriptor:
    """Exact action intent interpreted by a named verification contract."""

    kind: str
    candidate_id: str
    verification_contract: str = "v1"
    expected_external_state: Facts = ()
    parameters: Facts = ()
    context: Facts = ()

    def __post_init__(self) -> None:
        for name in ("kind", "candidate_id", "verification_contract"):
            _text(getattr(self, name), name)
        for name in ("expected_external_state", "parameters", "context"):
            _facts(getattr(self, name), name)


@dataclass(frozen=True, slots=True)
class PreparedAction:
    """Frozen complete qualification, including optional gate population."""

    id: str
    descriptor: ActionDescriptor
    qualification: Qualification

    def __post_init__(self) -> None:
        _text(self.id, "action ID")
        if not isinstance(self.descriptor, ActionDescriptor):
            raise InvalidRequest("action descriptor is required")
        if not isinstance(self.qualification, Qualification):
            raise InvalidRequest("qualification is required")
        if (self.qualification.population is not None
                and self.descriptor.kind != self.qualification.population.action):
            raise Conflict("action kind differs from the captured profile action")
        if self.descriptor.candidate_id != self.qualification.candidate.id:
            raise Conflict("action candidate differs from the qualification candidate")
        if self.qualification.closed:
            raise Conflict("a closed qualification cannot prepare another action")
        if not self.qualification.candidate.complete:
            raise NotReady("action preparation requires a complete candidate capture")
        if not evaluate(self.qualification).ready:
            raise NotReady("action preparation requires the complete profile to be ready")


def prepare_action(qualification: Qualification, action_id: str,
                   descriptor: ActionDescriptor) -> PreparedAction:
    """Freeze admitted facts; this does not pin evidence or publish a record."""

    return PreparedAction(action_id, descriptor, qualification)


def validate_preparation(prepared: PreparedAction,
                         current: Qualification) -> None:
    """Check exact permission immediately before an external action boundary."""

    if not isinstance(prepared, PreparedAction) or not isinstance(current, Qualification):
        raise InvalidRequest("prepared action and current qualification are required")
    # Recheck invariants as well as equality: this is deliberately conservative
    # about any intervening revision, including a newly recorded attempt.
    prepared.__post_init__()
    if prepared.qualification != current:
        raise Conflict("the prepared qualification has changed")


@dataclass(frozen=True, slots=True)
class OutcomeClaim:
    """Untrusted caller assertions, passed to a verifier without promotion."""

    outcome_id: str
    claims: Facts = ()

    def __post_init__(self) -> None:
        _text(self.outcome_id, "claimed outcome ID")
        _facts(self.claims, "claims")


@dataclass(frozen=True, slots=True)
class OutcomeVerification:
    """Trusted adapter output, bound to the intent it actually inspected.

    ``matches`` asserts actual external facts satisfy the descriptor's contract.
    The caller's claims alone cannot justify that assertion. A concrete adapter
    owns inspection of object bytes, parents, destination, or similar facts.
    """

    action_id: str
    descriptor: ActionDescriptor
    outcome_id: str
    external_outcome: str
    matches: bool
    facts: Facts
    reason: str

    def __post_init__(self) -> None:
        for name in ("action_id", "outcome_id", "reason"):
            _text(getattr(self, name), name)
        if not isinstance(self.descriptor, ActionDescriptor):
            raise InvalidRequest("verified descriptor is required")
        if self.external_outcome not in ("succeeded", "failed", "unknown", "no_op"):
            raise InvalidRequest("invalid verified external outcome")
        if type(self.matches) is not bool:
            raise InvalidRequest("matches must be a boolean")
        _facts(self.facts, "verified facts")
        if self.external_outcome != "unknown" and not self.facts:
            raise InvalidRequest("a known external outcome requires inspected facts")
        if self.external_outcome == "unknown" and self.matches:
            raise InvalidRequest("unknown external facts cannot match the action contract")


class OutcomeVerifier(Protocol):
    """Explicit trusted port; implementation must inspect the external outcome."""

    def verify(self, prepared: PreparedAction,
               claim: OutcomeClaim) -> OutcomeVerification:
        ...


@dataclass(frozen=True, slots=True)
class ObservationOrder:
    """Logical observation order supplied by the publication boundary.

    ``ordered`` means the supplied qualification revision was checked when the
    observation was recorded. The pure domain layer verifies the binding, but
    cannot establish durability or infer ordering from timestamps. ``unknown``
    and ``overlapping`` explicitly withhold a qualified-consumption claim.
    """

    qualification_id: str
    revision: int
    status: str = "ordered"

    def __post_init__(self) -> None:
        _text(self.qualification_id, "ordered qualification ID")
        if type(self.revision) is not int or self.revision < 0:
            raise InvalidRequest("observation revision must be a nonnegative integer")
        if self.status not in ("ordered", "overlapping", "unknown"):
            raise InvalidRequest("invalid observation ordering")


@dataclass(frozen=True, slots=True)
class _VerifiedObservation:
    """The exact values passed through the trusted verification port."""

    prepared: PreparedAction
    claim: OutcomeClaim
    qualification: Qualification
    verification: OutcomeVerification
    order: ObservationOrder


@dataclass(frozen=True, slots=True)
class Observation:
    """Immutable facts returned by :func:`observe_action`.

    The private authority record catches construction or replacement without using
    the verifier port. It is API discipline, not a security boundary against Python.
    All bindings are rechecked at finalization, rather than trusting a cached
    success flag. The receipt retains actual external success even when its
    qualification is unresolved or invalid.
    """

    prepared: PreparedAction
    claim: OutcomeClaim
    qualification_at_observation: Qualification
    verification: OutcomeVerification
    order: ObservationOrder
    _authority: _VerifiedObservation | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self._authority, _VerifiedObservation):
            raise InvalidRequest("observations must be produced through an outcome verifier")
        for value, expected, name in (
                (self.prepared, PreparedAction, "prepared action"),
                (self.claim, OutcomeClaim, "outcome claim"),
                (self.qualification_at_observation, Qualification, "observed qualification"),
                (self.verification, OutcomeVerification, "outcome verification"),
                (self.order, ObservationOrder, "observation order")):
            if not isinstance(value, expected):
                raise InvalidRequest(f"{name} is required")
        authorized = self._authority
        if ((self.prepared, self.claim, self.qualification_at_observation,
             self.verification, self.order)
                != (authorized.prepared, authorized.claim, authorized.qualification,
                    authorized.verification, authorized.order)):
            raise InvalidRequest("observation differs from the facts verified by its port")
        self.prepared.__post_init__()
        self.claim.__post_init__()
        self.verification.__post_init__()
        self.order.__post_init__()

    @property
    def external_outcome(self) -> str:
        return self.verification.external_outcome

    @property
    def state(self) -> str:
        """Derived ledger disposition; never recasts external success as failure."""

        self.__post_init__()
        verification = self.verification
        bound = (verification.action_id == self.prepared.id
                 and verification.descriptor == self.prepared.descriptor
                 and verification.outcome_id == self.claim.outcome_id)
        if verification.external_outcome == "unknown":
            return "unresolved"
        if verification.external_outcome == "failed":
            return "aborted" if bound and verification.matches else "unresolved"
        if not bound or not verification.matches:
            return "observed-unqualified"
        if verification.external_outcome == "no_op":
            return "observed-unqualified"
        observed = self.qualification_at_observation
        if (self.order.qualification_id != observed.id
                or self.order.revision != observed.revision):
            return "unresolved"
        if self.order.status == "unknown":
            return "unresolved"
        if self.order.status == "overlapping":
            return "observed-unqualified"
        if observed != self.prepared.qualification:
            return "observed-unqualified"
        return "observed"


def observe_action(prepared: PreparedAction, claim: OutcomeClaim,
                   current: Qualification, *, verifier: OutcomeVerifier,
                   order: ObservationOrder) -> Observation:
    """Inspect once through an explicit port and retain the actual outcome.

    A stale preparation is deliberately not rejected before verification: an
    action may already have succeeded, and that fact must remain representable.
    A verifier exception propagates without manufacturing an abort or a retry.
    """

    if not isinstance(prepared, PreparedAction) or not isinstance(claim, OutcomeClaim):
        raise InvalidRequest("prepared action and outcome claim are required")
    if not isinstance(current, Qualification) or not isinstance(order, ObservationOrder):
        raise InvalidRequest("current qualification and observation order are required")
    verify = getattr(verifier, "verify", None)
    if not callable(verify):
        raise InvalidRequest("an explicit outcome verifier is required")
    prepared.__post_init__()
    claim.__post_init__()
    order.__post_init__()
    verified = verify(prepared, claim)
    authority = _VerifiedObservation(prepared, claim, current, verified, order)
    return Observation(prepared, claim, current, verified, order, authority)


@dataclass(frozen=True, slots=True)
class FinalizedAction:
    """Historical qualification fact; later state cannot mutate its snapshot."""

    observation: Observation

    def __post_init__(self) -> None:
        if not isinstance(self.observation, Observation):
            raise InvalidRequest("a verified observation is required")
        if self.observation.state != "observed":
            raise NotReady("only a verified, ordered, qualified success may be finalized")

    @property
    def state(self) -> str:
        return "finalized"


def finalize_action(observation: Observation) -> FinalizedAction:
    """Consume only frozen verified facts, allowing a provably later reset.

    This pure value operation publishes nothing and closes no stored case. It
    never runs the external action or re-verifies a newer external state. Repeated
    calls produce the same immutable value; durable request deduplication belongs
    to the future service/publication layer.
    """

    return FinalizedAction(observation)
