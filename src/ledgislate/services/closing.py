"""Closing a case without an action, so retention can age its evidence (27.06).

`close` ends an open case with a reason and records `closed_at`, from which
retention ages the case's evidence like a finalized case. A required gate whose
selected result failed or was interrupted is recorded as `unresolved`: that
holds the case's evidence until a later case of the same context closes with
the gate passing, unless the close names it in `accept_failure`. The case
becomes `abandoned`, a closure that records no qualification consumption.

Each close also records `close_sequence`, one more than any close before it,
assigned inside the publishing transaction under the writer lock (28.02). It
orders closes strictly where whole-second `closed_at` times cannot.
"""

from __future__ import annotations

from ledgislate.domain.cases import close_case
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import TypedID, canonical_json


def close(ledger, root, case_id: TypedID, *, reason: str, accept_failure=(),
          operation_id: TypedID, request: str) -> dict:
    """Close one open case; the same request replays its original closure."""
    if not isinstance(reason, str) or not reason.strip():
        raise InvalidRequest("closing a case needs a nonblank reason")
    accepted = sorted(set(accept_failure))
    now = ledger.now()

    def change(current):
        q = current.get(case_id).qualification
        outcomes = {r.id: r.outcome for r in q.results}
        failed = sorted(g.id for g in q.gates if g.required and g.selected is not None
                        and outcomes.get(g.selected) in ("failed", "interrupted"))
        unknown = sorted(set(accepted) - set(failed))
        if unknown:
            raise InvalidRequest(f"--accept-failure names no failed required gate: "
                                 f"{', '.join(unknown)}")
        unresolved = [g for g in failed if g not in accepted]
        sequence = 1 + max((int(dict(c.closing).get("close_sequence", "0"))
                            for c in current.cases), default=0)
        facts = (("closed_at", str(now)), ("close_sequence", str(sequence)))
        facts += (("unresolved", ",".join(unresolved)),) if unresolved else ()
        facts += (("failure_accepted", ",".join(accepted)),) if accepted else ()
        return close_case(current, case_id, reason=reason, expected_revision=q.revision,
                          facts=facts)

    body = canonical_json({"close": str(case_id), "reason": reason, "accept_failure": accepted})
    case = ledger.transact(root, operation_id, body, change).get(case_id)
    closing = dict(case.closing)
    return {"qualification": str(case_id), "state": case.state, "reason": reason,
            "closed_at": int(closing["closed_at"]),
            "unresolved": [g for g in closing.get("unresolved", "").split(",") if g],
            "failure_accepted": [g for g in closing.get("failure_accepted", "").split(",") if g],
            "request_id": request}


__all__ = ["close"]
