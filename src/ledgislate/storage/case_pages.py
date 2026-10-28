"""Pages of a schema-2 case's history and evidence, read row by row (31.03).

A paged schema-2 record keeps each collection's row count and, in its row map,
where each row is by position. A page therefore reads only the rows it shows
(and, for a result, its evidence row), while totals come from the counts. The
events and rows are built by the same functions as the whole-case listing, so
a page equals the corresponding slice of the full listing; tests hold that.

Filters that must look at every row to count matches exactly (`--gate`,
`--capture`, `--availability`) are not paged: those listings decode the whole
case, as before, and say so.
"""

from ledgislate.domain.codec import decode
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.history import (SEGMENTS, case_event, closing_events, result_event)
from ledgislate.domain.identity import TypedID

from . import case_entries

# The event kind each recorded segment lists (`history --kind`).
KINDS = {"candidates": "candidate", "tickets": "ticket", "attempts": "attempt",
         "executions": "execution", "reports": "report_validation",
         "evaluations": "outcome_evaluation", "result_choices": "result_choice",
         "qualification.results": "result", "links": "link", "adoptions": "adoption",
         "rules": "rules", "handoffs": "merge_handoff", "qualification.reset_events": "reset",
         "qualification.policy_events": "policy_refresh", "decisions": "decision",
         "revocations": "revocation", "qualification.withdrawn": "withdrawal",
         "action_uses": "action_use"}


def _row(name: str, row):
    if name in ("attempts", "revocations", "reset_requests"):
        return tuple(row)
    if name == "action_uses":
        return (row[0], tuple(row[1]))
    if name in ("qualification.withdrawn", "qualification.unavailable"):
        return row
    return decode(row)


def _paged(book, case_id: TypedID):
    """(Files, record) when the case is a paged schema-2 record of a stored book."""
    source = getattr(book, "source", None)
    name = str(case_id)
    if source is None or name in getattr(book, "overlay", {}) or not hasattr(source, "_record"):
        return None
    record = source._record(name) if name in source.names() else None
    if record is None or "positions" not in record:
        return None
    return case_entries.Files(source.root), record


def history_page(book, case_id: TypedID, case, withdrawals: dict, *, offset: int,
                 limit: int, kinds=()) -> tuple | None:
    """`(events, total, matched)` for one page, or None when the case is not paged.

    `case` is the case's current view (header and gates); `withdrawals` the
    store's evidence withdrawals by capture.
    """
    found = _paged(book, case_id)
    if found is None:
        return None
    files, record = found
    shape = record["collections"]
    cited = []  # (position, item, capture, row) of withdrawn captures this case cites.
    for capture in sorted(withdrawals):
        for position in case_entries.citing(files, record, capture):
            row = case_entries.row_at(files, record, "evidence", position)
            cited += [(position, index, capture, row) for index, item in
                      enumerate(row["evidence"]) if item["capture"] == capture]
    cited.sort(key=lambda found: found[:2])
    closing = closing_events(case)
    # Segments in history order: (kind, size, events for a slice of it).
    segments = [("case", 1, lambda a, b: [case_event(case)][a:b])]
    for name, event in SEGMENTS:
        segments.append((KINDS[name], shape[name][1], _segment(files, record, name, event)))
    segments.append(("evidence_withdrawal", len(cited), lambda a, b: [
        _withdrawal_event(files, record, row, index, capture, withdrawals)
        for _, index, capture, row in cited[a:b]]))
    segments += [(event.kind, 1, (lambda e: lambda a, b: [e][a:b])(event)) for event in closing]
    total = sum(size for _, size, _ in segments)
    chosen = [s for s in segments if not kinds or s[0] in kinds]
    matched = sum(size for _, size, _ in chosen)
    events, skip = [], offset
    for _, size, read in chosen:
        if len(events) == limit:
            break
        if skip >= size:
            skip -= size
            continue
        events += read(skip, min(size, skip + limit - len(events)))
        skip = 0
    return events, total, matched


def _segment(files, record, name, event):
    def read(start, stop):
        rows = case_entries.rows_at(files, record, name, start, stop, items=True)
        if event is not None:
            return [event(_row(name, row)) for row, _ in rows]
        found = []
        for result, item in rows:  # The result's item names its evidence row.
            evidence = (None if item[2] is None
                        else case_entries.row_at(files, record, "evidence", item[2]))
            found.append(result_event(decode(result),
                                      None if evidence is None else decode(evidence)))
        return found
    return read


def _withdrawal_event(files, record, row, index, capture, withdrawals):
    from ledgislate.domain.history import Event
    result = case_entries.find(files, record, "qualification.results", row["result_id"])
    return Event("evidence_withdrawal", capture, (
        ("result", row["result_id"]), ("gate", result["gate_id"] if result else ""),
        ("reason", withdrawals[capture]["reason"])))


def evidence_page(book, case_id: TypedID, *, offset: int, limit: int) -> tuple | None:
    """`(items, total)` for one page of evidence items, or None when not paged.

    Each item is `(evidence row, item index, gate)`, decoded, in listing order.
    """
    found = _paged(book, case_id)
    if found is None:
        return None
    files, record = found
    if offset < 0 or limit < 1:
        raise InvalidRequest("offset is nonnegative and limit is positive")
    items = [(decode(row), index, gate) for _, row, index, gate
             in case_entries.evidence_window(files, record, offset, limit)]
    return items, record["pages"]["evidence_items"]


__all__ = ["KINDS", "evidence_page", "history_page"]
