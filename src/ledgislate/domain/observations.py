"""Derive observations and diagnoses from adapter verifications.

An action adapter (see `ledgislate.ports.actions`) inspects the external world
and returns a `Verification`; the claimed result ID is only where it looked.
These rules are the same for every kind of action:

- `absent`, `not_performed` and `elsewhere` are inconclusive and yield
  `unresolved`, which a later observation may still resolve;
- `present` with any mismatch, or after the preparation was invalidated,
  yields `observed-unqualified`, keeping the actual result facts;
- `present` with neither yields `observed`.

Nothing inconclusive can later be finalized.
"""

from __future__ import annotations

from dataclasses import dataclass

from .action_states import ResultDescriptor
from .errors import InvalidRequest
from .preparations import Preparation

STATUSES = ("absent", "not_performed", "elsewhere", "present")
# Problems that do not invalidate an observation: performing the action is
# exactly what changes the external state the preparation expected.
_EXPECTED_MOVES = frozenset({"external_state_changed"})


@dataclass(frozen=True, slots=True)
class Verification:
    """What a trusted adapter actually found for one outcome or destination."""

    status: str
    outcome: str | None = None
    facts: tuple[tuple[str, str], ...] = ()
    mismatches: tuple[str, ...] = ()
    reason: str = ""
    notes: tuple[str, ...] = ()
    # Actual metadata identities (for example `message`), compared only where
    # the frozen policy binds them; never part of the stored result facts.
    metadata: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise InvalidRequest(f"unknown verification status {self.status!r}")
        if (not isinstance(self.metadata, tuple) or any(
                not isinstance(pair, tuple) or len(pair) != 2
                or not all(isinstance(v, str) and v for v in pair) for pair in self.metadata)
                or len({k for k, _ in self.metadata}) != len(self.metadata)):
            raise InvalidRequest("verification metadata is distinct name/identity pairs")
        if self.status == "present" and (not self.outcome or not self.facts):
            raise InvalidRequest("a present outcome has an identity and result facts")
        if self.status != "present" and not self.reason:
            raise InvalidRequest("an inconclusive verification names its reason")


def derive(preparation: Preparation, verification: Verification, problems: tuple[str, ...]
           ) -> tuple[str, ResultDescriptor | None, tuple[str, ...]]:
    """Return (derived state, actual result, reason codes)."""
    if not isinstance(preparation, Preparation) or not isinstance(verification, Verification):
        raise InvalidRequest("an observation is derived for a preparation and a verification")
    if verification.status != "present":
        return "unresolved", None, verification.notes + (verification.reason,)
    result = ResultDescriptor(preparation.intent.kind, verification.facts)
    reasons = list(verification.mismatches)
    reasons += [code for code in problems if code not in _EXPECTED_MOVES]
    state = "observed-unqualified" if reasons else "observed"
    return state, result, verification.notes + tuple(reasons)


# Action metadata a gate can bind as a named input-context value. Its qualified
# identity is in the prepared candidate's context; the actual one is reported by
# the adapter only once the outcome exists, never assumed before the action.
METADATA = ("message",)


def metadata_obligations(policy) -> tuple[str, ...]:
    """Metadata that some active gate of the frozen policy certifies."""
    return tuple(name for name in METADATA
                 if any(name in (revision.inputs.context or ()) for revision in policy.gates))


def metadata_mismatches(obligations: tuple[str, ...], expected: tuple[tuple[str, str], ...],
                        verification: Verification) -> tuple[str, ...]:
    """Mismatch codes for bound metadata; an unknown value never matches."""
    if verification.status != "present":
        return ()
    qualified, actual = dict(expected), dict(verification.metadata)
    codes = []
    for name in obligations:
        if name not in qualified:
            codes.append(f"{name}_unbound")
        elif name not in actual:
            codes.append(f"{name}_unverified")
        elif actual[name] != qualified[name]:
            codes.append(f"{name}_differs")
    return tuple(codes)


# Advice never tells anyone to perform an action again once it may have happened.
ADVICE = {
    "finalized": "nothing to do: the action is finalized and its receipt is stored",
    "observed": "finalize the action; it was observed and verified",
    "observed-unqualified": "do not repeat the action; its outcome cannot be qualified by "
                            "this preparation",
    "aborted": "the action failed; prepare again before retrying",
    "not_performed": "the action has not happened; perform it, or cancel the preparation",
    "not_performed_expired": "the action has not happened and the preparation expired; "
                             "prepare again",
    "external_succeeded_ledger_pending": "the action already succeeded; reconcile to record "
                                         "it, and do not perform it again",
    "ambiguous": "do not perform the action again; reconcile naming the action's outcome, "
                 "or investigate",
}


def diagnose(preparation: Preparation, record, current: Verification, *, now: int
             ) -> tuple[str, str | None]:
    """Return (diagnosis, outcome to reconcile) from durable and verified facts.

    `current` verifies the destination as it is now. Only an exact, matching
    outcome there counts as proof; anything else must be named explicitly.
    """
    if record is not None and record.state != "unresolved":
        return record.state, None
    if current.status == "not_performed":
        return ("not_performed_expired" if now >= preparation.expires else "not_performed"), None
    if current.status == "present" and not current.mismatches:
        return "external_succeeded_ledger_pending", current.outcome
    return "ambiguous", None


__all__ = ["ADVICE", "METADATA", "STATUSES", "Verification", "derive", "diagnose",
           "metadata_mismatches", "metadata_obligations"]
