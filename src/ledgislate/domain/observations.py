"""Derive an action observation from verified external facts and validity barriers.

The verifier reports what actually exists; the caller's claimed result ID is
only where it looked. A git.commit action is observed only when the claimed
commit exists, the prepared ref now points at it, its tree is the prepared
candidate's tree and its parents are the prepared parents, and the preparation
was still valid when the observation was recorded. Missing objects or a ref
that does not point at the commit, or a claim naming the prepared HEAD itself,
are inconclusive (`unresolved`); a commit
that is real but differs from what was prepared, or that lands after the
preparation was invalidated, is `observed-unqualified`. Nothing inconclusive
can later be finalized.
"""

from __future__ import annotations

from .action_states import ResultDescriptor, result_descriptor
from .errors import InvalidRequest, UnsupportedCapability
from .preparations import Preparation

# Problems that do not invalidate an observation: the action itself moves HEAD.
_EXPECTED_MOVES = frozenset({"external_state_changed"})


def derive(preparation: Preparation, prepared_context: tuple[tuple[str, str], ...],
           inspected: dict | None, problems: tuple[str, ...]
           ) -> tuple[str, ResultDescriptor | None, tuple[str, ...]]:
    """Return (derived state, actual result, reason codes)."""
    if not isinstance(preparation, Preparation):
        raise InvalidRequest("an observation is derived for a preparation")
    if preparation.intent.kind != "git.commit":
        raise UnsupportedCapability(f"no verifier for {preparation.intent.kind} actions yet")
    if inspected is None:
        return "unresolved", None, ("object_missing",)
    expected = dict(prepared_context)
    external = dict(preparation.intent.expected_external_state)
    ref = external.get("ref")
    if inspected["commit"] == external.get("head"):
        return "unresolved", None, ("commit_is_prepared_head",)  # Nothing happened yet.
    if inspected["ref_value"] != inspected["commit"]:
        return "unresolved", None, ("ref_not_at_commit",)
    result = result_descriptor("git.commit", {
        "commit": inspected["commit"], "tree": inspected["tree"] or "",
        "parents": inspected["parents"], "ref": inspected["ref"] or ref or ""})
    reasons = []
    if inspected["tree"] != expected.get("tree"):
        reasons.append("tree_differs")
    if inspected["parents"] != expected.get("parents"):
        reasons.append("parents_differ")
    if inspected["ref"] != ref:
        reasons.append("ref_differs")
    reasons += [code for code in problems if code not in _EXPECTED_MOVES]
    return ("observed-unqualified" if reasons else "observed"), result, tuple(reasons)


__all__ = ["derive"]
