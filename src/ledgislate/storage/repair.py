"""Read-only diagnosis, explicit recovery and projection rebuild (17.02).

`diagnose` gathers, without locking or writing anything, every condition that
needs attention: a pending publication (with the storage recovery state),
interrupted packs and maintenance applies, unsettled external actions, hook
spool entries, orphan staging and every 17.01 integrity problem. Each
finding says whether a recognized repair exists and which explicit command
performs it, or that a visible repair decision is required.

`rebuild_projections` re-derives the current projection map from the
authoritative records: each case's latest `qualification` record names the
projection bytes by digest. Bytes that verify are republished through the
ordinary publisher as a new generation; history is never rewritten. A
projection whose bytes are lost or altered cannot be reconstructed. Rebuild
refuses unless the caller explicitly decides, per case, to restore that case's
latest earlier intact projection and accepts the named loss. The decision is
kept in the generation's receipt, which integrity checking then reports as an
acknowledged loss instead of an open problem.
"""

from __future__ import annotations

import os

from ledgislate.domain.errors import Conflict, IntegrityFailure, InvalidRequest, LedgislateError
from ledgislate.domain.identity import (TypedID, canonical_json, digest_bytes, parse_canonical,
                                        parse_digest, parse_recorded)

from .files import FileOps, StateRoot, _OS, acquire_writer_lock, read_regular, writer_active, entries
from .publication import _exists, _manifest, pending_intents, publish_locked, read_root

REPAIR_WORKFLOW = "repair.rebuild"
DEFAULT_GRACE = 3600


def _finding(kind, subject, detail, *, repair=None, decision=None) -> dict:
    row = {"kind": kind, "subject": subject, "detail": detail,
           "recognized": repair is not None}
    if repair is not None:
        row["repair"] = repair
    else:
        row["decision_required"] = decision or "inspect it; no automatic repair is offered"
    return row


def diagnose(root: StateRoot, *, now: int, payloads: bool = False, grace: int = DEFAULT_GRACE,
             recent: int | None = None, progress=None, ops: FileOps = _OS) -> dict:
    """Everything that needs attention, read-only; see the module docstring.

    It runs one integrity check, with the same `recent` scope and `progress`
    as `verify` (32.04), and reuses its report for the rebuild plan, so it
    never costs more than `verify` plus one read of each current case.
    """
    from .integrity import verify
    from .recovery import diagnose as publication
    if not isinstance(root, StateRoot):
        raise InvalidRequest("diagnosis requires an admitted state root")
    report = verify(root, payloads=payloads, recent=recent, progress=progress, ops=ops)
    findings = []
    pending = publication(root, ops=ops)
    in_flight = pending.state != "clean" and writer_active(root, ops=ops)
    if pending.state != "clean" and not in_flight:
        recognized = pending.state in ("roll_forward", "cleanup", "abandon")
        findings.append(_finding(
            "interrupted_publication", pending.operation or "pending",
            f"{pending.state}: {pending.detail}",
            repair="ledgislate recover" if recognized else None,
            decision=pending.next_action))
    folder = root.path / "packs"
    if folder.is_dir():
        for name in entries(folder):
            if name.endswith(".intent.json"):
                findings.append(_finding("interrupted_pack", name[:-len(".intent.json")],
                                         "a pack was interrupted before it finished",
                                         repair="ledgislate recover"))
    folder = root.path / "maintenance"
    if folder.is_dir():
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json") and not name.startswith("."):
                findings.append(_finding(
                    "interrupted_maintenance", name[:-5],
                    "a maintenance apply was interrupted; its plan is in the intent",
                    repair="ledgislate maintenance apply --plan FILE (the same plan)"))
    findings += _actions(root, ops=ops)
    findings += _spool(root, ops)
    findings += _orphans(root, now, grace, ops)
    try:
        plan = (rebuild_plan(root, ops=ops, report=report, keep=False)
                if read_root(root, ops=ops) is not None else None)
    except LedgislateError:
        plan = None  # The integrity findings below name what blocks it.
    if plan is not None and plan["republished"]:
        findings.append(_finding(
            "stale_projection_map", ", ".join(plan["republished"]),
            "the current generation does not name the projections the records derive",
            repair="ledgislate rebuild"))
    for problem in report["problems"]:
        findings.append(_finding(
            f"integrity_{problem['kind']}", f"{problem['subject']} {problem['name']}",
            problem["detail"], repair=_integrity_repair(problem, report),
            decision="restore the named file from a backup, or for a lost case projection "
                     "decide explicitly with 'ledgislate rebuild --restore-earlier CASE "
                     "--accept-loss'; nothing is reconstructed by guesswork"))
    return {"schema": 1, "generation": report["generation"], "now": now,
            "attention": bool(findings), "findings": findings,
            "integrity_scope": report["scope"],
            "acknowledged_losses": report.get("acknowledged_losses", []),
            "loss_acknowledgements": report.get("loss_acknowledgements", []),
            "verifiable_history_start": report.get("verifiable_history_start"),
            "declared_absent": report.get("declared_absent", {}),
            # A live writer's publication is reported, not offered for recovery (G18.1).
            "publication_in_flight": in_flight or bool(report.get("in_flight")),
            "note": "diagnosis is read-only: it writes and repairs nothing, and only "
                    "probes the writer lock without waiting"}


def _integrity_repair(problem, report):
    """Only a projection map that records still derive is rebuilt without a decision."""
    if problem["subject"] == "record" and "projection is not the one" in problem["detail"]:
        return "ledgislate rebuild"
    return None


def _cases_one_at_a_time(root, *, ops=_OS, only=None, strict=False):
    """Each case of the current generation, decoded in turn and then released (32.04).

    With a bounded history-file cache, rather than a case book or the shared
    decoded-case cache. `strict` preserves orphan detection's all-or-nothing
    behavior when any case cannot be read.
    """
    from .cases import _decode_cases
    from . import case_entries
    from .format import ENTRIES, storage_version
    from .inspection_index import Indexes
    from .integrity import HISTORY_BUDGET
    head = read_root(root, ops=ops)
    if head is None:
        return
    try:
        projections = _manifest(root, head, ops)["projections"]
    except LedgislateError:
        if strict:
            raise
        return  # Reported by integrity checking instead.
    with Indexes(root.path) as indexes:
        files = case_entries.Files(root, ops=ops, budget=HISTORY_BUDGET, indexes=indexes)
        for name, text in sorted(projections.items()):
            if only is not None and name not in only:
                continue
            try:
                digest = parse_digest(text)
                data = read_regular(root.path / "projections" / f"{digest.hex}.json", ops=ops)
                if digest_bytes(data) != digest:
                    raise IntegrityFailure(f"cannot read cases: corrupt projection {name}")
                value = parse_recorded(data)
                del data
                if type(value) is dict and value.get("schema") == case_entries.SCHEMA:
                    if storage_version(root, ops=ops) < ENTRIES:
                        raise InvalidRequest(f"case {name} has an unknown schema")
                    value = case_entries.rebuild(files, value)
                yield _decode_cases(((name, value),)).cases[0]
            except LedgislateError:
                if strict:
                    raise
                continue  # Reported by integrity checking instead.


def _actions(root, *, ops=_OS) -> list[dict]:
    from ledgislate.domain.holds import SETTLED
    found = []
    for case in _cases_one_at_a_time(root, ops=ops):
        recorded = {record.intent.action_id for record in case.actions}
        for preparation in case.preparations:
            if preparation.state != "active" or preparation.action_id in recorded:
                continue
            found.append(_finding(
                "unsettled_action", f"{case.id} {preparation.action_id}",
                "action is prepared and not yet observed; Git may or may not have run it",
                decision=f"run 'ledgislate action diagnose --qualification {case.id} "
                         f"--action {preparation.action_id}', then an explicit observe, "
                         "reconcile or cancel; recovery never guesses a Git outcome"))
        for record in case.actions:
            if record.state in SETTLED:
                continue
            found.append(_finding(
                "unsettled_action", f"{case.id} {record.intent.action_id}",
                f"action is {record.state}; whether Git applied it is decided only from "
                "recorded facts",
                decision=f"run 'ledgislate action diagnose --qualification {case.id} "
                         f"--action {record.intent.action_id}', then an explicit observe, "
                         "reconcile or cancel; recovery never guesses a Git outcome"))
    return found


def _spool(root, ops) -> list[dict]:
    from .hooks import load_spool
    try:
        entries = load_spool(root, ops=ops)
    except LedgislateError as error:
        return [_finding("hook_spool", "spool", error.message)]
    return [_finding("hook_spool", entry["id"],
                     f"{entry['state']} {entry['hook']} observation not yet accounted for",
                     repair="ledgislate hooks replay" if entry["state"] == "pending" else None,
                     decision="inspect with 'ledgislate hooks spool'; discard explicitly "
                              "with 'ledgislate hooks discard' if it is not needed")
            for entry in entries]


def orphan_staging(root: StateRoot, *, now: int, grace: int = DEFAULT_GRACE,
                   ops: FileOps = _OS) -> list[dict]:
    """Capture records nothing names, holds or derives, older than `grace` seconds."""
    from .inspection_index import Indexes
    with Indexes(root.path) as indexes:
        return _orphan_staging(root, now=now, grace=grace, ops=ops, indexes=indexes)


def _orphan_staging(root, *, now, grace, ops, indexes):
    from ledgislate.domain.holds import case_facts, references_from
    from .capture_index import _read as cached_facts
    folder = root.path / "staging"
    if not folder.is_dir():
        return []
    try:
        head = read_root(root, ops=ops)
        projections = {} if head is None else _manifest(root, head, ops)["projections"]
        facts, missing = {}, set()
        for name, text in projections.items():
            value = cached_facts(root, name, text)
            if value is None:
                missing.add(name)
            else:
                facts[name] = value
        for case in _cases_one_at_a_time(root, ops=ops, only=missing, strict=True):
            facts[str(case.id)] = case_facts(case)
        named = set(references_from(facts))
        if head is not None:
            from .integrity import _History, _Report
            from .losses import receipts
            history = _History(root, head, _Report(), ops, indexes)
            for receipt in receipts(history.envelopes()):
                named.update(receipt.get("retained_captures", []))
    except LedgislateError:
        return []
    held = indexes.index()
    holds = root.path / "holds"
    if holds.is_dir():
        for name in indexes.names(holds):
            if name.endswith(".json") and not name.startswith("."):
                value = parse_canonical(read_regular(holds / name, ops=ops))
                if value["expires_ms"] > now * 1000:
                    for capture, _ in value["attachments"]:
                        held.add(capture)
    derived = root.path / "derivations"
    derivative_captures = indexes.index()
    if derived.is_dir():
        for name in indexes.names(derived):
            if name.endswith(".json"):
                derivative_captures.add(name[:-5])
    found = []
    for name in indexes.names(folder):
        if name.startswith(".") or not name.endswith(".json"):
            continue
        capture = name[:-5]
        age = now - int(os.lstat(folder / name).st_mtime)
        if capture in named or capture in held or capture in derivative_captures or age < grace:
            continue
        found.append({"capture": capture, "age_seconds": age})
    return found


def _orphans(root, now, grace, ops) -> list[dict]:
    return [_finding("orphan_staging", row["capture"],
                     f"no case, hold or derivation names it; staged {row['age_seconds']}s ago",
                     repair="ledgislate recover --reclaim-staging")
            for row in orphan_staging(root, now=now, grace=grace, ops=ops)]


# --- projection rebuild ---------------------------------------------------------

def _rebuildable(problem) -> bool:
    if problem["subject"] == "projection":
        return problem["kind"] in ("missing", "corrupt", "unreadable")
    return problem["subject"] == "record" and "projection is not the one" in problem["detail"]


def _intact(root, digest, ops, indexes=None) -> bytes | None:
    path = root.path / "projections" / f"{digest.hex}.json"
    try:
        if not _exists(path, ops):
            return None
        data = read_regular(path, ops=ops)
    except LedgislateError:
        return None
    if digest_bytes(data) != digest:
        return None
    try:
        value = parse_recorded(data)
    except LedgislateError:
        return None
    if type(value) is dict and value.get("schema") == 1:
        return data
    from . import case_entries
    from .format import ENTRIES, storage_version
    if (type(value) is dict and value.get("schema") == case_entries.SCHEMA
            and storage_version(root, ops=ops) >= ENTRIES):
        # Intact only if everything it reaches verifies (31.07): a record whose
        # history lost a batch or node cannot be republished as it is.
        from .integrity import HISTORY_BUDGET
        _, problems = case_entries.check(case_entries.Files(
            root, ops=ops, budget=HISTORY_BUDGET, indexes=indexes), value)
        return None if problems else data
    return None


def rebuild_plan(root: StateRoot, *, restore_earlier=(), accept_loss: bool = False,
                 ops: FileOps = _OS, report: dict | None = None, keep: bool = True) -> dict:
    """What a rebuild would publish; raises when a visible decision is missing.

    Rebuild repairs only the projection map. Any other integrity problem (an
    altered policy revision, a damaged capture or object, an unknown schema)
    is unrecognized here and refuses the whole rebuild. `report` reuses an
    integrity report already made; with `keep=False` the projections to
    republish are named but their bytes are not kept (32.04), as diagnosis
    needs only the names.
    """
    from .inspection_index import Indexes
    with Indexes(root.path) as indexes:
        return _rebuild_plan(root, restore_earlier=restore_earlier, accept_loss=accept_loss,
                             ops=ops, report=report, keep=keep, indexes=indexes)


def _rebuild_plan(root, *, restore_earlier, accept_loss, ops, report, keep, indexes):
    from .integrity import _History, _Report, verify
    head = read_root(root, ops=ops)
    if head is None:
        raise InvalidRequest("an empty store has nothing to rebuild")
    report = report if report is not None else verify(root, ops=ops)
    other = [p for p in report["problems"] if not _rebuildable(p)]
    if other:
        raise IntegrityFailure(
            "rebuild refused: unrecognized corruption that rebuilding projections cannot "
            "repair: " + "; ".join(f"{p['kind']} {p['subject']} {p['name']}: {p['detail']}"
                                   for p in other[:3])
            + ("; ..." if len(other) > 3 else "") + "; restore those files from a backup")
    walked = _Report()
    history = _History(root, head, walked, ops, indexes)  # One envelope at a time (32.04).
    expected = head.sequence - (walked.history_start.sequence - 1 if walked.history_start else 0)
    if walked.problems or len(history) != expected:
        detail = (walked.problems[0]["detail"] if walked.problems
                  else "history ends before the first generation")
        raise IntegrityFailure(f"rebuild refused: the authoritative history is damaged "
                               f"(transaction history is not intact: {detail}); restore it "
                               "from a backup")
    named: dict[str, list] = {}
    if walked.history_start is not None:
        # The accepted boundary's verified manifest is the baseline for cases
        # whose original qualification records were in the lost prefix.
        named.update({case: [parse_digest(text)] for case, text in _manifest(
            root, walked.history_start, ops)["projections"].items()})
    for envelope in history.envelopes():
        for record in envelope.records:
            if record.kind == "qualification":
                case = record.fields.get("case")
                digest = parse_digest(record.fields["projection"])
                if keep:
                    named.setdefault(case, []).append(digest)
                else:
                    named[case] = [digest]
        from .losses import receipts
        for receipt in receipts((envelope,)):
            for case in receipt["cases"]:
                named.pop(case, None)
    current = _manifest(root, head, ops)["projections"]
    unknown = sorted(set(current) - set(named))
    if unknown:
        raise IntegrityFailure("rebuild refused: the current generation names cases no record "
                               f"derives ({', '.join(unknown)}); this is not a recognized state")
    restore = set(restore_earlier)
    stray = sorted(restore - set(named))
    if stray:
        raise InvalidRequest(f"no recorded case to restore: {', '.join(stray)}")
    changes, restored, lost, republished, undecided = {}, {}, {}, [], []
    for case, digests in sorted(named.items()):
        latest = digests[-1]
        data = _intact(root, latest, ops, indexes)
        if data is not None:
            if case in restore:
                raise InvalidRequest(f"case {case} is intact; there is nothing to restore")
            if current.get(case) != str(latest):
                changes[case] = data if keep else None
                republished.append(case)
            continue
        if case not in restore:
            undecided.append(case)
            continue
        earlier = next(((d, b) for d in reversed(digests[:-1])
                        if (b := _intact(root, d, ops)) is not None), None)
        if earlier is None:
            raise IntegrityFailure(f"rebuild refused: case {case} has no intact earlier "
                                   "projection to restore")
        index = digests.index(earlier[0])
        lost[case] = [str(d) for d in digests[index + 1:] if _intact(root, d, ops) is None]
        restored[case] = str(earlier[0])
        changes[case] = earlier[1]
    if undecided:
        raise IntegrityFailure(
            "rebuild refused: the current projection of " + ", ".join(undecided) + " is lost "
            "or altered and cannot be reconstructed from records; restore it from a backup, "
            "or decide explicitly with --restore-earlier CASE --accept-loss")
    if restored and not accept_loss:
        raise InvalidRequest("restoring an earlier projection loses later recorded state ("
                             + "; ".join(f"{c}: {len(v)} generation(s)" for c, v in lost.items())
                             + "); pass --accept-loss to record that decision")
    return {"changes": changes, "restored": restored, "lost": lost,
            "republished": republished}


def rebuild_projections(root: StateRoot, operation: TypedID, *, restore_earlier=(),
                        accept_loss: bool = False, ops: FileOps = _OS,
                        wait: float = 0.0) -> dict:
    """Republish the projections the records derive, as one new generation."""
    from ledgislate.domain.records import Envelope, Record
    from .publication import Batch
    from .recovery import _published
    if not isinstance(root, StateRoot):
        raise InvalidRequest("rebuild requires an admitted state root")
    if not isinstance(operation, TypedID) or operation.kind != "operation":
        raise InvalidRequest("rebuild is identified by an operation ID")
    request = canonical_json({"rebuild": "projections", "restore": sorted(restore_earlier),
                              "accept_loss": accept_loss})
    with acquire_writer_lock(root, ops=ops, wait=wait):
        if pending_intents(root):
            raise Conflict("a pending publication requires 'ledgislate recover' before rebuild")
        found = _published(root, operation, ops)
        if found is not None:
            if found[1] != digest_bytes(request):
                raise Conflict("request ID is already bound to a different request body")
            return {"replayed": True, "generation": str(found[0].generation)}
        plan = rebuild_plan(root, restore_earlier=restore_earlier, accept_loss=accept_loss,
                            ops=ops)
        if not plan["changes"]:
            return {"replayed": False, "changed": False, "generation": None,
                    "republished": [], "restored": {}, "lost": {}}
        head = read_root(root, ops=ops)
        generation = TypedID("generation", operation.value)
        receipt = {"schema": 1, "workflow": REPAIR_WORKFLOW,
                   "republished": plan["republished"], "restored": plan["restored"],
                   "lost": plan["lost"]}
        records = tuple(Record("qualification", f"{case}/{generation}",
                               {"case": case, "projection": str(digest_bytes(data))}, ())
                        for case, data in sorted(plan["changes"].items()))
        records += (Record("batch_receipt", str(operation), receipt),)
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(request), generation,
                            head.generation, head.transaction, records)
        pointer = publish_locked(root, Batch(envelope, tuple(sorted(plan["changes"].items()))),
                                 ops=ops)
    return {"replayed": False, "changed": True, "generation": str(pointer.generation),
            "republished": plan["republished"], "restored": plan["restored"],
            "lost": plan["lost"]}


def acknowledged_losses(envelopes, *, into=None) -> dict[str, str]:
    """Projection digests a recorded repair decision accepted as lost: digest -> case."""
    found = {} if into is None else into
    for envelope in envelopes:
        for record in envelope.records:
            if record.kind == "batch_receipt" and isinstance(record.fields, dict) and (
                    record.fields.get("workflow") == REPAIR_WORKFLOW):
                for case, digests in record.fields.get("lost", {}).items():
                    for digest in digests:
                        found[digest] = case
    return found


__all__ = ["acknowledged_losses", "diagnose", "orphan_staging", "rebuild_plan",
           "rebuild_projections"]
