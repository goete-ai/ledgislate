"""Live references, retention holds and a reachability-based proposal (16.02).

Retention decides per stored object, never per attachment. An object (a blob,
or a directory manifest and every file it names) may be shared by several
captures, and each capture may be evidence in several cases; it is
collectible only when every reference to it, through every attachment,
permits payload deletion and nothing holds it. One aged-out attachment never
makes a shared object collectible.

References come from cases: evidence rows of every result (selected or not),
execution output captures and report captures. A case's facts become a
16.01 `Reference`: open cases hold; a finalized case is aged from its
recorded `finalized_at` and its latest preparation; an abandoned case has no
recorded closure time, which is itself a hold (`closure_time_unknown`).
Holds also come from unsettled actions (prepared, observed or unresolved),
from staging leases that have not expired, and from explicit pins. A pinned
derivative is held itself; it never holds its original's payload, which
retention may still remove (16.04 keeps derivatives honest).

The graph of captures, objects and directory members is traversed to a
fixed point with an explicit worklist, so cycles, sharing and depth are all
handled finitely. The result is a proposal tied to one generation and one
policy snapshot; nothing here deletes anything (16.05/16.06).
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import InvalidRequest
from .retention import DEFAULT_CLASS, Reference, RetentionPolicy, evaluate

SETTLED = ("finalized", "aborted", "observed-unqualified")


@dataclass(frozen=True, slots=True)
class Attachment:
    """One capture: the objects it stores and an optional original it derives from."""

    capture: str
    objects: tuple[str, ...]
    derived_from: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.capture, str) or not self.capture:
            raise InvalidRequest("an attachment names its capture")
        if not isinstance(self.objects, tuple) or any(not isinstance(o, str) or not o
                                                     for o in self.objects):
            raise InvalidRequest("an attachment lists its object digests")


@dataclass(frozen=True, slots=True)
class Lease:
    """A staging hold: captures kept alive until `expires` (UTC seconds)."""

    token: str
    expires: int
    captures: tuple[str, ...]


def case_references(book) -> dict[str, list[Reference]]:
    """Every case's references to captures, as 16.01 reference facts."""
    found: dict[str, list[Reference]] = {}
    for case in book.cases:
        captures = _case_captures(case)
        if not captures:
            continue
        closed_at, holds = _closure(case)
        used = [p.prepared_at for p in case.preparations]
        used_at = max(used) if used else None
        selected = {g.selected for g in case.qualification.gates if g.selected is not None}
        pinned = {item.capture for row in case.evidence if row.result_id in selected
                  for item in row.evidence}
        unsettled = [r for r in case.actions if r.state not in SETTLED]
        active = [p for p in case.preparations if p.state == "active"]
        for capture, retention_class in captures.items():
            reasons = list(holds)
            if unsettled and capture in pinned:
                reasons.append("unresolved_action")
            if active and capture in pinned:
                reasons.append("prepared_action")
            found.setdefault(capture, []).append(Reference(
                str(case.id), case.state == "open", retention_class,
                None if case.state == "open" else closed_at, used_at, tuple(reasons)))
    return found


def _case_captures(case) -> dict[str, str]:
    outcomes = {r.id: r.outcome for r in case.qualification.results}
    captures: dict[str, str] = {}
    for row in case.evidence:
        cls = DEFAULT_CLASS if outcomes.get(row.result_id) == "passed" else "failing"
        for item in row.evidence:
            # A capture that is evidence of any failure keeps the failing schedule
            # too; evaluation takes the least lossy of the classes involved.
            captures[item.capture] = (cls if captures.get(item.capture) in (None, cls)
                                      else "failing")
    for run in case.executions:
        for output in (run.stdout, run.stderr):
            if output is not None and output.capture_id is not None:
                captures.setdefault(output.capture_id, DEFAULT_CLASS)
    for report in case.reports:
        captures.setdefault(report.capture, DEFAULT_CLASS)
    return captures


def _closure(case) -> tuple[int, tuple[str, ...]]:
    """A closed case's recorded closure time, or a hold when none is recorded."""
    if case.state == "open":
        return 0, ()
    times = [int(dict(r.receipt)["finalized_at"]) for r in case.actions
             if r.state == "finalized" and "finalized_at" in dict(r.receipt)]
    if times:
        return max(times), ()
    return 0, ("closure_time_unknown",)


def propose(book, generation: str, attachments: tuple[Attachment, ...],
            leases: tuple[Lease, ...], pins: dict[str, str], policy: RetentionPolicy | None,
            *, now: int) -> dict:
    """A reachability-based retention proposal for one generation; applies nothing."""
    if type(now) is not int or now < 0:
        raise InvalidRequest("the injected clock gives nonnegative UTC seconds")
    references = case_references(book)
    by_capture = {a.capture: a for a in attachments}
    # Every capture a case references is part of the graph, even if its record
    # is not supplied: its objects are then unknown, which is reported.
    held_captures: dict[str, list[str]] = {}
    for lease in leases:
        if lease.expires > now:
            for capture in lease.captures:
                held_captures.setdefault(capture, []).append(f"staging_lease:{lease.token}")
    for capture, reason in pins.items():
        held_captures.setdefault(capture, []).append(f"pin:{reason}")
    # Traverse captures -> objects to a fixed point (explicit worklist).
    object_attachments: dict[str, set[str]] = {}
    seen, work = set(), sorted(set(by_capture) | set(references) | set(held_captures))
    while work:
        capture = work.pop()
        if capture in seen:
            continue
        seen.add(capture)
        attachment = by_capture.get(capture)
        if attachment is None:
            continue
        for item in attachment.objects:
            object_attachments.setdefault(item, set()).add(capture)
        if attachment.derived_from and attachment.derived_from not in seen:
            work.append(attachment.derived_from)  # Described, never held, by the derivative.
    missing = sorted(c for c in seen if c not in by_capture)
    rows, collectible = [], []
    for item in sorted(object_attachments):
        captures = sorted(object_attachments[item])
        refs = tuple(r for c in captures for r in references.get(c, ()))
        holds = sorted({h for c in captures for h in held_captures.get(c, ())})
        row = {"object": item, "attachments": captures,
               "cases": sorted({r.case for r in refs}), "holds": holds,
               "derivatives": sorted(a.capture for a in attachments
                                     if a.derived_from in captures)}
        unreferenced = [c for c in captures if c not in references]
        if policy is None:
            row.update(due="original", collectible=False, reason="no_retention_policy")
        elif not refs:
            row.update(due="original", collectible=False,
                       reason="unreferenced: staging reclamation decides, not retention")
        else:
            # Leases and pins hold the object like 16.01 pins do.
            evaluation = evaluate(policy, refs, now=now, pins=tuple(holds))
            reference_holds = {h for h in evaluation["holds"] if not h.startswith("pin:")}
            row.update(due=evaluation["due"], operation=evaluation["operation"],
                       age_seconds=evaluation["age_seconds"],
                       uncertain=evaluation["uncertain"],
                       class_conflict=evaluation.get("class_conflict", False),
                       holds=sorted(set(holds) | reference_holds),
                       reason=evaluation["reason"])
            # Collectible only if every attachment is referenced and every
            # reference, through every attachment, permits deletion.
            row["collectible"] = (evaluation["due"] == "payload-deletion"
                                  and not row["holds"] and not unreferenced)
            if unreferenced:
                row["reason"] = "an attachment of this object is not referenced by any case"
        rows.append(row)
        if row["collectible"]:
            collectible.append(item)
    return {"generation": generation, "policy": None if policy is None else policy.digest,
            "now": now, "objects": rows, "collectible": collectible,
            "kept": len(rows) - len(collectible), "unknown_captures": missing,
            "note": "a proposal only: nothing is deleted, and maintenance must revalidate "
                    "this generation and every hold before any destructive step"}


def maintenance_steps(proposal: dict, attachments: tuple[Attachment, ...]) -> dict:
    """The destructive and lossless work a proposal allows (16.06).

    A capture's payload may be deleted only when every object it stores is
    collectible; a shared object is deleted with its last attachment. Objects
    due a lossless stage are packed. A due lossy derivative is never made
    implicitly: it is listed for an explicit `retention derive`.
    """
    collectible = set(proposal["collectible"])
    delete = sorted(a.capture for a in attachments
                    if a.objects and all(o in collectible for o in a.objects))
    rows = proposal["objects"]
    return {"delete": delete,
            "pack": sorted(r["object"] for r in rows if r.get("due") == "lossless"),
            "derive": sorted(r["object"] for r in rows if r.get("due") == "lossy-derivative")}


def blocking(proposal: dict, attachment: Attachment | None) -> str:
    """Why a capture is no longer deletable under a fresh proposal."""
    if attachment is None:
        return "the capture record is gone"
    rows = {r["object"]: r for r in proposal["objects"]}
    reasons = sorted({h for o in attachment.objects for h in rows.get(o, {}).get("holds", ())})
    if reasons:
        return "held: " + ", ".join(reasons)
    found = sorted({rows[o]["reason"] for o in attachment.objects
                    if o in rows and not rows[o]["collectible"]})
    return "; ".join(found) or "no longer collectible"


__all__ = ["Attachment", "Lease", "blocking", "case_references", "maintenance_steps", "propose"]
