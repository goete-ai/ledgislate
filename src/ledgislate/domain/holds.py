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
    return references_from({str(case.id): case_facts(case) for case in book.cases})


def case_facts(case) -> dict:
    """The raw facts of one case that its references depend on, as JSON (31.07).

    Pure and clock-free: holds that depend on time or on other cases are
    decided from these facts when references are read (`references_from`), so
    a store can keep them per case instead of decoding every case's history.
    """
    closed_at, holds = _closure(case)
    selected = {g.selected for g in case.qualification.gates if g.selected is not None}
    outcomes = {r.id: r.outcome for r in case.qualification.results if r.id in selected}
    return {
        "state": case.state, "context": case.context,
        "captures": {capture: sorted(classes)
                     for capture, classes in sorted(_case_captures(case).items())},
        "closed_at": closed_at, "closure_holds": list(holds),
        "sequence": _sequence(case),
        "unresolved": [g for g in dict(case.closing).get("unresolved", "").split(",") if g],
        "outcomes": {g.id: outcomes.get(g.selected) for g in case.qualification.gates},
        "used_at": max((p.prepared_at for p in case.preparations), default=None),
        "pinned": sorted({item.capture for row in case.evidence if row.result_id in selected
                          for item in row.evidence}),
        "unsettled": any(r.state not in SETTLED for r in case.actions),
        "active": any(p.state == "active" for p in case.preparations),
    }


def references_from(facts: dict[str, dict]) -> dict[str, list[Reference]]:
    """References from every case's `case_facts`, keyed by case ID."""
    found: dict[str, list[Reference]] = {}
    for name, case in facts.items():
        if not case["captures"]:
            continue
        holds = tuple(case["closure_holds"])
        if _unresolved(facts, name, case):
            holds += ("unresolved_failure",)
        pinned = set(case["pinned"])
        for capture, classes in case["captures"].items():
            reasons = list(holds)
            if case["unsettled"] and capture in pinned:
                reasons.append("unresolved_action")
            if case["active"] and capture in pinned:
                reasons.append("prepared_action")
            # One reference per class (28.03): evaluation applies the least lossy
            # due stage across all of them, so no obligation is dropped.
            for retention_class in classes:
                found.setdefault(capture, []).append(Reference(
                    name, case["state"] == "open", retention_class,
                    None if case["state"] == "open" else case["closed_at"],
                    case["used_at"], tuple(reasons)))
    return found


def _case_captures(case) -> dict[str, set[str]]:
    """Every retention class each capture carries in one case (28.03).

    A passed result's evidence takes its gate's declared class (27.06), and
    evidence of a result that did not pass takes `failing`. A capture cited by
    several results keeps every class: none is assumed to protect more than
    another, and evaluation applies the least lossy due stage across them.
    """
    results = {r.id: r for r in case.qualification.results}
    policy = case.qualification.policy
    declared = {g.instance_id: g.retention for g in policy.gates} if policy else {}
    captures: dict[str, set[str]] = {}
    for row in case.evidence:
        result = results.get(row.result_id)
        cls = ((declared.get(result.gate_id) or DEFAULT_CLASS)
               if result is not None and result.outcome == "passed" else "failing")
        for item in row.evidence:
            captures.setdefault(item.capture, set()).add(cls)
    for run in case.executions:
        for output in (run.stdout, run.stderr):
            if output is not None and output.capture_id is not None:
                captures.setdefault(output.capture_id, {DEFAULT_CLASS})
    for report in case.reports:
        captures.setdefault(report.capture, {DEFAULT_CLASS})
    return captures


def _closure(case) -> tuple[int, tuple[str, ...]]:
    """A closed case's recorded closure time, or a hold when none is recorded."""
    if case.state == "open":
        return 0, ()
    facts = dict(case.closing)
    if case.state == "abandoned" and facts.get("closed_at", "").isdigit():
        return int(facts["closed_at"]), ()  # Closed with `close` (27.06).
    times = [int(dict(r.receipt)["finalized_at"]) for r in case.actions
             if r.state == "finalized" and "finalized_at" in dict(r.receipt)]
    if times:
        return max(times), ()
    return 0, ("closure_time_unknown",)


def _sequence(case) -> int | None:
    value = dict(case.closing).get("close_sequence", "")
    return int(value) if value.isdigit() else None


def _closed_after(other: dict, case: dict) -> bool:
    """Whether `other` was closed strictly after `case` (28.02), from their facts.

    Closes recorded by `close` carry a strict `close_sequence`. Without one on
    both sides (a finalized case, or a close recorded before 28.02), only a
    strictly later closure time counts: whole-second times cannot order two
    closures in the same second, so such a pair conservatively keeps the hold.
    A close that has a sequence was published after every close that lacks
    one, because sequences were introduced later.
    """
    mine, theirs = case["sequence"], other["sequence"]
    if mine is not None and theirs is not None:
        return theirs > mine
    if theirs is not None:
        return True
    return other["closed_at"] > case["closed_at"]


def _unresolved(facts: dict[str, dict], name: str, case: dict) -> bool:
    """Whether a closed case's failed required gates still await a passing successor.

    `close` records them as `unresolved` (27.06). They are resolved once another
    case of the same context, closed after this one in recorded order, has each
    of those gates passing (28.02).
    """
    gates = case["unresolved"]
    if not gates or case["state"] == "open":
        return False
    for other_name, other in facts.items():
        if other_name == name or other["context"] != case["context"] or other["state"] == "open":
            continue
        if _closed_after(other, case) and all(other["outcomes"].get(g) == "passed"
                                              for g in gates):
            return False
    return True


def propose(book, generation: str, attachments: tuple[Attachment, ...],
            leases: tuple[Lease, ...], pins: dict[str, str], policy: RetentionPolicy | None,
            *, now: int) -> dict:
    """A reachability-based retention proposal for one generation; applies nothing.

    `book` is a case book, or every case's `case_facts` by case ID (31.07).
    """
    if type(now) is not int or now < 0:
        raise InvalidRequest("the injected clock gives nonnegative UTC seconds")
    references = references_from(book) if isinstance(book, dict) else case_references(book)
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
    # Each original's derivatives, found once rather than per object (30.01).
    derived: dict[str, list[str]] = {}
    for attachment in attachments:
        if attachment.derived_from:
            derived.setdefault(attachment.derived_from, []).append(attachment.capture)
    rows, collectible = [], []
    for item in sorted(object_attachments):
        captures = sorted(object_attachments[item])
        refs = tuple(r for c in captures for r in references.get(c, ()))
        holds = sorted({h for c in captures for h in held_captures.get(c, ())})
        row = {"object": item, "attachments": captures,
               "cases": sorted({r.case for r in refs}), "holds": holds,
               "classes": sorted({r.retention_class for r in refs}),
               "derivatives": sorted(d for c in captures for d in derived.get(c, ()))}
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


def proposal_objects(attachments: tuple[Attachment, ...]) -> list[str]:
    """Exactly the objects a proposal over these attachments has rows for (30.01).

    `propose` starts its traversal from every attachment, and following a
    derivative to its original adds no objects the original's own attachment
    does not, so its rows are the union of every attachment's objects. The
    budget check counts these without building holds, classes or stages.
    """
    return sorted({item for attachment in attachments for item in attachment.objects})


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


def pack_bound(stored: int) -> int:
    """The most bytes zlib can store for `stored` bytes (its `compressBound`, 28.04)."""
    return stored + (stored >> 12) + (stored >> 14) + (stored >> 25) + 13


def budget_steps(proposal: dict, attachments: tuple[Attachment, ...], storage: dict,
                 policy: RetentionPolicy | None, planned: dict, *,
                 estimate=None) -> dict | None:
    """Extra steps that bring stored evidence within `policy.max_bytes` (25.01).

    `storage` maps each object to its `representation` (loose, packed or
    None) and `stored` bytes on disk, known from metadata, and optionally the
    exact `packed` size it would take (zlib level 9, as packs store it).
    Otherwise `estimate(object)` supplies that size, and is called only while
    the store is still over budget and only for the object being considered
    (27.02, 27.03): age-due packing first, oldest first, then budget packing;
    planning stops as soon as the shortfall is covered. Without either,
    packing is assumed to save nothing. Compression can expand incompressible
    data, so age-due packing not yet estimated counts at zlib's worst-case
    size for its stored bytes (`pack_bound`, 28.04): every `after_*` figure is
    a true upper bound of what applying the plan stores, and `met` means that
    bound is within the budget. Estimates replace bounds, oldest first, only
    while the bound total is over the budget. A budget pack is chosen only
    when it saves space. `planned` holds the age-driven steps,
    which are counted first. Then, oldest evidence first, the budget escalates
    through the operations every class referencing an object configures:
    lossless packing (allowed for held evidence: it stays exactly recoverable),
    then explicit derivatives for captures about to be deleted (listed, never
    made implicitly), then payload deletion of whole captures. Held, uncertain
    or unreferenced evidence is never degraded or deleted; when the budget
    still cannot be met, the shortfall and what holds the rest are reported.
    Returns None without a budget.
    """
    if policy is None or policy.max_bytes is None:
        return None
    limit = policy.max_bytes
    rows = {r["object"]: r for r in proposal["objects"]}
    present = {o: s for o, s in storage.items() if o in rows and s["representation"]}
    size = {o: s["stored"] for o, s in present.items()}
    holders: dict[str, set[str]] = {}
    for attachment in attachments:
        for item in attachment.objects:
            holders.setdefault(item, set()).add(attachment.capture)
    deleted = set(planned["delete"])
    packed = set(planned["pack"])
    known: dict[str, int] = {}

    def packed_of(item):
        if "packed" in present[item]:
            return present[item]["packed"]
        if item not in known:
            known[item] = present[item]["stored"] if estimate is None else estimate(item)
        return known[item]

    # A running total (27.03): each step adjusts it instead of recounting the store.
    alive = {item: len(holders.get(item, set()) - deleted) for item in size}

    def freed(item):
        return bool(holders.get(item)) and alive[item] == 0

    # Age-due packing is applied anyway; until estimated, count each at the most
    # zlib could store for it, never assuming compression helps (28.04).
    estimated: set[str] = set()
    for item in packed & set(present):
        if present[item]["representation"] == "loose" and "packed" not in present[item]:
            size[item] = pack_bound(size[item])
        elif present[item]["representation"] == "loose":
            size[item] = present[item]["packed"]
            estimated.add(item)
    current = sum(n for item, n in size.items() if not freed(item))

    def shrink(item):
        """Count a loose object at its estimated packed size instead of its bound."""
        nonlocal current
        if present[item]["representation"] == "loose" and not freed(item):
            exact = packed_of(item)
            current -= size[item] - exact
            size[item] = exact
            estimated.add(item)

    def delete(capture, objects):
        nonlocal current
        deleted.add(capture)
        for item in set(objects):
            if item in alive and capture in holders.get(item, ()):
                alive[item] -= 1
                if alive[item] == 0:
                    current -= size[item]

    order = sorted(rows.values(), key=lambda r: (r.get("age_seconds") is None,
                                                 -(r.get("age_seconds") or 0), r["object"]))
    # Age-due packing happens anyway; its savings are estimated, oldest first,
    # only while they are still needed to reach the budget (27.03).
    for row in order:
        if current <= limit:
            break
        if row["object"] in packed and row["object"] in present and row["object"] not in estimated:
            shrink(row["object"])
    stored = sum(s["stored"] for s in present.values())
    report = {"max_bytes": limit, "stored_bytes": stored, "after_age_stages_bytes": current,
              "before": "below" if stored < limit else "at" if stored == limit else "over"}
    steps = {"pack": [], "derive": [], "delete": []}

    def operations(row):
        return policy.operations(row.get("classes", ()))

    def degradable(row):
        # Never held, of unknown age, or with an attachment no case references.
        return (row["cases"] and not row["holds"] and not row.get("uncertain")
                and row.get("age_seconds") is not None
                and row["reason"] != "an attachment of this object is not referenced by any case")

    for row in order:  # 1. Lossless packing, oldest first, until the budget is met.
        item = row["object"]
        if current <= limit:
            break
        if (item in present and present[item]["representation"] == "loose"
                and item not in packed and "lossless-pack" in operations(row)
                and packed_of(item) < size[item]):  # Only a pack that saves space (28.04).
            steps["pack"].append(item)
            packed.add(item)
            shrink(item)

    def capture_age(attachment):
        ages = [rows[o].get("age_seconds") for o in attachment.objects if o in rows]
        return min(ages) if ages and None not in ages else None

    candidates = sorted((a for a in attachments if a.objects and a.capture not in deleted),
                        key=lambda a: (capture_age(a) is None, -(capture_age(a) or 0),
                                       a.capture))
    for attachment in candidates:  # 2-3. Derivatives listed, then whole-capture deletion.
        if current <= limit:
            break
        objects = [rows.get(o) for o in attachment.objects]
        if any(r is None or not degradable(r) or "delete-payloads" not in operations(r)
               for r in objects):
            continue
        delete(attachment.capture, attachment.objects)
        steps["delete"].append(attachment.capture)
        steps["derive"] += [r["object"] for r in objects
                            if "retain-declared-derivatives" in operations(r)
                            and not r["derivatives"] and r["object"] not in steps["derive"]]
    after = current
    report.update(after_plan_bytes=after, status="met" if after <= limit else "shortfall",
                  shortfall_bytes=max(0, after - limit))
    if after > limit:
        blocked = []
        for item in sorted((o for o in size if not freed(o)), key=lambda o: (-size[o], o)):
            row = rows[item]
            if row["holds"]:
                why = "held: " + ", ".join(row["holds"])
            elif not degradable(row):
                why = row["reason"]
            elif "delete-payloads" not in operations(row):
                why = ("no class referencing it configures delete-payloads: "
                       + ", ".join(row.get("classes", ())))
            else:
                why = "shares a capture with evidence that cannot be deleted"
            blocked.append({"object": item, "bytes": size[item], "reason": why})
        report["remaining"] = blocked
    return {"budget": report, **steps}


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


__all__ = ["Attachment", "Lease", "blocking", "budget_steps", "case_facts", "case_references",
           "maintenance_steps", "pack_bound", "proposal_objects", "propose", "references_from"]
