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

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise InvalidRequest(f"unknown verification status {self.status!r}")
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


__all__ = ["ADVICE", "STATUSES", "Verification", "derive", "diagnose"]
