"""`ledgislate maintenance plan|apply`: revalidated, resumable retention work (16.06).

`plan` is read-only. It evaluates the configured policy against one
generation at one instant and lists the steps that proposal allows: payload
deletion for captures whose every object is collectible, lossless packing of
loose objects due a lossless stage, and (never applied implicitly) objects due
an explicit lossy derivative. The plan is identified by the digest of its
content.

`apply --plan FILE` never trusts the plan. Under the exclusive collection
guard (captures and pins wait) it first recovers interrupted packs, records
an intent, and then recomputes the proposal from the current generation,
attachments, staging leases and pins at the plan's instant. Payload deletion
is revalidated again under the writer lock immediately before each tombstone,
so a reference, preparation or pin published after planning drops that step.
Only steps both the plan and the fresh proposal allow are applied; the rest
are reported as dropped with a reason. A receipt is published, and only then
is the intent removed, so an interrupted apply is resumed by repeating it
exactly. Hooks and status never run maintenance.

With `[retention] max_bytes` (25.01) the plan also carries a `budget` report
and the extra steps that bring stored evidence within it (`domain.holds.
budget_steps`); apply revalidates them exactly like age-driven steps.

With `[retention] automatic = true` (25.02), `run_automatic` is called after a
write has published and its output is written: it resumes any interrupted
apply, then plans, and applies the plan only when the store is over budget,
as an ordinary `maintenance apply` with its own request. Each run is recorded
under `maintenance-runs/`; `maintenance runs` lists them.

`budget_check` (29.03) compares the stored total with `max_bytes` from
metadata alone, reading and compressing no payloads, so a write can report an
over-budget store and `status` can show the budget without planning.
"""

from __future__ import annotations

import json

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.holds import (blocking, budget_steps, maintenance_steps,
                                     proposal_objects, propose)
from ledgislate.domain.identity import canonical_json, digest_bytes

from .commands import _parser, state_root
from .retention import _clock, _policy

SUBCOMMANDS = ("plan", "apply", "runs")
_FIELDS = {"schema", "plan_id", "generation", "policy", "now", "delete", "pack", "derive",
           "budget"}
_REPORTED = {"metadata"}  # Reported beside the plan's steps, not applied (31.06).


def run_maintenance(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'maintenance plan|apply|runs'")
    sub, argv = argv[0], argv[1:]
    parser = _parser(f"maintenance {sub}")
    if sub == "plan":
        parser.add_argument("--at")
    elif sub == "runs":
        args = parser.parse_args(argv)
        root = ledger.admit_root(state_root(args.state_root))
        runs = ledger.maintenance_runs(root)
        return {"runs": runs, "total": len(runs),
                "interrupted": sorted(ledger.maintenance_intents(root))}, 0
    else:
        parser.add_argument("--plan", required=True)
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    if sub == "plan":
        return _plan(ledger, root, _clock(args.at, ledger)), 0
    return _apply(ledger, root, _load(ledger.read_path(args.plan)), args.request_id), 0


def _fresh(ledger, root, policy, now):
    book, generation, attachments, leases, pins = ledger.retention_inputs(root)
    proposal = propose(book, generation or "none", attachments, leases, pins, policy, now=now)
    return proposal, {a.capture: a for a in attachments}


def _steps(ledger, root, policy, now):
    """The age-driven steps, plus the budget's (25.01), for one instant."""
    proposal, attachments = _fresh(ledger, root, policy, now)
    steps = maintenance_steps(proposal, tuple(attachments.values()))
    dead = ledger.tombstoned(root)
    where = ledger.object_representations(root, steps["pack"])
    steps = {"delete": [c for c in steps["delete"] if c not in dead],
             "pack": [o for o in steps["pack"] if where[o] == "loose"],
             "derive": steps["derive"], "budget": None}
    if policy is not None and policy.max_bytes is not None:
        live = tuple(a for c, a in sorted(attachments.items()) if c not in dead)
        storage = ledger.object_storage(root, [r["object"] for r in proposal["objects"]])
        # Payloads are read only to estimate packing once over budget (27.02).
        extra = budget_steps(proposal, live, storage, policy, steps,
                             estimate=lambda item: ledger.object_packed_size(root, item))
        steps = {"delete": sorted(set(steps["delete"]) | set(extra["delete"])),
                 "pack": sorted(set(steps["pack"]) | set(extra["pack"])),
                 "derive": sorted(set(steps["derive"]) | set(extra["derive"])),
                 "budget": extra["budget"]}
    return proposal, attachments, steps


def _plan(ledger, root, now) -> dict:
    policy = _policy(ledger, root)
    proposal, _, steps = _steps(ledger, root, policy, now)
    plan = {"schema": 1, "generation": proposal["generation"], "policy": proposal["policy"],
            "now": now, **steps}
    return {**plan, "plan_id": _identify(plan), "metadata": ledger.metadata_usage(root)}


def _identify(plan: dict) -> str:
    return digest_bytes(canonical_json({k: v for k, v in plan.items()
                                        if k != "plan_id" and k not in _REPORTED})).hex


def _load(raw: bytes) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InvalidRequest("--plan is the UTF-8 JSON written by 'maintenance plan'") from None
    if type(value) is dict and type(value.get("result")) is dict:
        value = value["result"]  # A saved --json envelope.
    if type(value) is dict:
        value = {k: v for k, v in value.items() if k not in _REPORTED}
    if (type(value) is not dict or set(value) != _FIELDS or value["schema"] != 1
            or type(value["now"]) is not int
            or any(type(value[k]) is not list or any(type(i) is not str for i in value[k])
                   for k in ("delete", "pack", "derive"))
            or not (value["budget"] is None or type(value["budget"]) is dict)):
        raise InvalidRequest("--plan is not a maintenance plan")
    if _identify(value) != value["plan_id"]:
        raise InvalidRequest("the maintenance plan was altered: its plan_id does not match")
    return value


def _apply(ledger, root, plan, request_id) -> dict:
    from ledgislate.services.execution import _body, _found, _publish
    plan_id = plan["plan_id"]
    request = request_id if request_id is not None else plan_id
    if not request.strip():
        raise InvalidRequest("--request-id is nonblank")
    body = _body("maintenance.apply", request, plan=plan_id)
    prior = _found(ledger, root, body, "maintenance")
    if prior is not None and plan_id not in ledger.maintenance_intents(root):
        return prior
    policy = _policy(ledger, root)
    if (None if policy is None else policy.digest) != plan["policy"]:
        raise Conflict("the retention policy changed since this plan was made; plan again")
    with ledger.collection_guard(root):
        recovered = ledger.recover_packs(root)
        ledger.write_maintenance_intent(root, plan_id, {"request_id": request, "plan": plan})
        dropped = []

        # Packing is judged against what is due now, before anything is deleted.
        proposal, _, before = _steps(ledger, root, policy, plan["now"])

        def revalidate(captures):
            # Under the writer lock: age- and budget-driven deletion recomputed.
            proposal, attachments, fresh = _steps(ledger, root, policy, plan["now"])
            allowed = set(fresh["delete"])
            return {c: blocking(proposal, attachments.get(c)) for c in captures
                    if c not in allowed}

        deleted = {"reclaimed": [], "kept_shared": [], "dropped": {}}
        if plan["delete"]:
            deleted = ledger.delete_payloads(root, plan["delete"],
                                             f"retention-policy:{plan['policy']}", revalidate)
        dropped += [{"step": "delete", "subject": c, "reason": r}
                    for c, r in deleted["dropped"].items()]
        # Recovery may already have packed some: those stay due, as before 25.01.
        already = ledger.object_representations(root, plan["pack"])
        due = (set(maintenance_steps(proposal, ())["pack"]) | set(before["pack"])
               | {o for o in plan["pack"] if already[o] == "packed"})
        pack = [o for o in plan["pack"] if o in due]
        dropped += [{"step": "pack", "subject": o,
                     "reason": "no longer due a lossless stage or needed by the budget"}
                    for o in plan["pack"] if o not in due]
        if pack:
            from ledgislate.domain.identity import parse_digest
            ledger.pack_objects(root, [parse_digest(o) for o in pack], plan_id[:32])
        where = ledger.object_representations(root, pack)
        # What the store actually holds now, from metadata (28.04).
        after, _ = _fresh(ledger, root, policy, plan["now"])
        sizes = ledger.object_storage(root, [r["object"] for r in after["objects"]])
        stored_after = sum(s["stored"] for s in sizes.values() if s["representation"])
        result = _publish(ledger, root, body, "maintenance", lambda book: book, lambda book: {
            "request_id": request, "plan_id": plan_id, "planned_generation": plan["generation"],
            "policy": plan["policy"], "now": plan["now"],
            "deleted": [c for c in plan["delete"] if c not in deleted["dropped"]],
            "reclaimed": deleted["reclaimed"], "kept_shared": deleted["kept_shared"],
            "packed": [o for o in pack if where[o] == "packed"],
            "derive_explicitly": plan["derive"], "dropped": dropped,
            "recovered_packs": recovered, "budget": plan["budget"],
            "stored_bytes_after": stored_after})
        ledger.clear_maintenance_intent(root, plan_id)
    return result


def run_automatic(ledger, root, trigger: str) -> dict | None:
    """One automatic maintenance pass after a published write (25.02).

    Returns None when automatic maintenance is not configured or the store is
    within budget; otherwise the run record. Failures are recorded and
    returned, never raised: the triggering operation has already completed.
    """
    try:
        policy = _policy(ledger, root)
    except Exception:  # Unreadable configuration cannot have opted in.
        return None
    if policy is None or not policy.automatic:
        return None
    now = ledger.now()
    record = {"trigger": trigger, "started_at": now, "state": "running"}
    name = None
    try:
        resumed = []
        for plan_id, intent in sorted(ledger.maintenance_intents(root).items()):
            # An earlier run (or explicit apply) stopped mid-way: finish it first.
            _apply(ledger, root, intent["plan"], intent["request_id"])
            resumed.append(plan_id)
        plan = _plan(ledger, root, now)
        if plan["budget"] is None or plan["budget"]["before"] != "over":
            if not resumed:
                return None
            plan = None
        # Seconds alone do not order two runs started in the same second.
        name = (f"{now:012d}-{len(ledger.maintenance_runs(root)):06d}-"
                f"{(plan or {}).get('plan_id', 'resume')[:16]}")
        record.update(resumed=resumed, plan_id=None if plan is None else plan["plan_id"],
                      budget=None if plan is None else plan["budget"])
        ledger.record_maintenance_run(root, name, record)
        if plan is not None:
            receipt = _apply(ledger, root, plan, f"auto:{plan['plan_id']}")
            record.update(request_id=receipt["request_id"], deleted=receipt["deleted"],
                          reclaimed=receipt["reclaimed"], packed=receipt["packed"],
                          kept_shared=receipt["kept_shared"], dropped=receipt["dropped"],
                          derive_explicitly=receipt["derive_explicitly"])
        record["state"] = "completed"
    except Exception as error:  # Recorded and reported; the trigger already succeeded.
        message = getattr(error, "message", None) or f"{type(error).__name__}: {error}"
        record.update(state="failed", error=message,
                      recovery="the next automatic run, or 'maintenance apply' with the "
                               "interrupted plan, resumes it")
    if name is None:
        try:
            name = f"{now:012d}-{len(ledger.maintenance_runs(root)):06d}-failed"
        except Exception:
            name = f"{now:012d}-failed"
    try:
        ledger.record_maintenance_run(root, name, record)
    except Exception:  # The run itself is still reported to the caller.
        pass
    return record


def budget_check(ledger, root) -> dict | None:
    """Stored bytes against `[retention] max_bytes`, from metadata alone (29.03).

    The total is the plan's `stored_bytes`: the size on disk of every object a
    proposal has a row for (27.02). Those are exactly the objects of the
    capture records (`proposal_objects`), so the check loads neither cases nor
    a proposal, only capture metadata and object sizes (30.01). None without a
    budget.
    """
    policy = _policy(ledger, root)
    if policy is None or policy.max_bytes is None:
        return None
    objects = proposal_objects(ledger.retention_attachments(root))
    stored = sum(s["stored"] for s in ledger.object_storage(root, objects).values()
                 if s["representation"])
    limit = policy.max_bytes
    return {"max_bytes": limit, "stored_bytes": stored,
            "status": "below" if stored < limit else "at" if stored == limit else "over",
            "over_bytes": max(0, stored - limit), "automatic": bool(policy.automatic)}


def holding(budget: dict | None, most: int = 3) -> list[dict]:
    """What keeps a shortfall, grouped by reason, largest first (29.03)."""
    groups: dict[str, dict] = {}
    for row in (budget or {}).get("remaining", []):
        group = groups.setdefault(row["reason"], {"reason": row["reason"], "objects": 0,
                                                  "bytes": 0})
        group["objects"] += 1
        group["bytes"] += row["bytes"]
    return sorted(groups.values(), key=lambda g: (-g["bytes"], g["reason"]))[:most]


__all__ = ["budget_check", "holding", "run_automatic", "run_maintenance"]
