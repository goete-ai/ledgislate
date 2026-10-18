"""`ledgislate rewrite import`: publish one explicit or native rewrite mapping (15.02).

Two inputs exist and neither is ever inferred:

- `--post-rewrite amend|rebase` reads Git's post-rewrite input from standard
  input, exactly as a post-rewrite hook receives it;
- `--file PATH` reads a versioned explicit mapping file, for tools that never
  call the hook (and for split, drop and unknown relations Git cannot report).

The input bytes are read once. Their digest binds the event's source, the
exact text is kept in the publication's receipt, and the default request ID
derives from repository, source and bytes, so a repeated callback or import
replays instead of recording twice. The relation is checked against recorded
lineage under the writer lock; conflicts and cycles are refused. Object
presence is checked outside the lock and reported as each relation's
verification; a missing object keeps the claim with verification unknown.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import canonical_json
from ledgislate.domain.lineage import (MAX_INPUT, MappingSource, RewriteEvent, encode_event,
                                       parse_mapping_file, parse_post_rewrite, record_rewrite,
                                       verification)
from ledgislate.services.execution import _body, _publish

from .commands import _parser, state_root

SUBCOMMANDS = ("import", "reuse", "suggest", "lineage", "reconcile")


def run_rewrite(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'rewrite import|reuse|suggest|lineage|reconcile'")
    if argv[0] == "lineage":
        return _lineage(argv[1:], ledger)
    if argv[0] == "reconcile":
        return _reconcile(argv[1:], ledger)
    if argv[0] == "reuse":
        return _reuse(argv[1:], ledger)
    if argv[0] == "suggest":
        return _suggest(argv[1:], ledger)
    parser = _parser("rewrite import")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--post-rewrite", dest="native")
    parser.add_argument("--file")
    parser.add_argument("--request-id")
    args = parser.parse_args(argv[1:])
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    if (args.native is None) == (args.file is None):
        raise InvalidRequest("name exactly one input: --post-rewrite COMMAND (standard input) "
                             "or --file PATH")
    if args.request_id is not None and not args.request_id.strip():
        raise InvalidRequest("--request-id is nonblank")
    raw = _stdin() if args.native is not None else _file(ledger, args.file)
    state = state_root(args.state_root)
    root = ledger.admit_root(state)
    return import_mapping(ledger, root, args.repository, raw, native=args.native,
                          file_name=None if args.file is None else os.path.basename(args.file),
                          request_id=args.request_id), 0


def publish_event(ledger, root, repository_path, event, text: str, digest: str) -> dict:
    """Validate one event against recorded lineage under the lock and publish it."""
    # Outside any lock: whether each named object exists now. Nothing is fetched.
    checked = [verification(relation, lambda o: ledger.object_present(repository_path, o))
               for relation in event.relations]
    timeless = {k: v for k, v in encode_event(event).items() if k != "recorded_at"}
    body = _body("rewrite.import", event.request, event=timeless, input=digest)

    def change(book):
        # Under the writer lock: the event must agree with every recorded one.
        record_rewrite(ledger.load_lineage(root), event)
        return book

    return _publish(ledger, root, body, "import", change, lambda book: {
        "event": encode_event(event), "input": text, "verification": checked,
        "shapes": [relation.shape for relation in event.relations]})


def default_request(repository: str, source_kind: str, reference: str, digest: str) -> str:
    """Repository, source and exact bytes: a repeated callback or import replays."""
    return "rewrite-" + hashlib.sha256(canonical_json(
        ["ledgislate.rewrite-import.v1", repository, source_kind, reference, digest])
    ).hexdigest()[:32]


def record_verified_amend(ledger, root, repository_path: str, rewrite: dict) -> dict:
    """Publish a finalized amend's verified relation as lineage, exactly once (19.03).

    The request derives from the action, so the wrapper, `action finalize` and
    `action reconcile` replay one event. A post-rewrite callback for the same
    commits records its own native event, which agrees with this one.
    """
    from ledgislate.domain.lineage import amend_event
    repository, _ = ledger.rewrite_repository(root, repository_path)
    text = canonical_json(rewrite).decode("utf-8")
    digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    request = default_request(repository, "verified_action", rewrite["action"], digest)
    event = amend_event(rewrite, repository, request, ledger.now())
    receipt = publish_event(ledger, root, repository_path, event, text, digest)
    return {"request_id": request, "operation": "amend",
            "relations": receipt["event"]["relations"], "publication": receipt["publication"]}


def import_mapping(ledger, root, repository_path: str, raw: bytes, *, native: str | None = None,
                   file_name: str | None = None, request_id: str | None = None) -> dict:
    """Parse, validate and publish one mapping; shared by the command and the hook."""
    repository, object_format = ledger.rewrite_repository(root, repository_path)
    if native is not None:
        operation, relations = parse_post_rewrite(native, raw, object_format)
        source_kind, reference = "post-rewrite", f"post-rewrite:{native}"
    else:
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise InvalidRequest("a mapping file is UTF-8 JSON") from None
        operation, relations, tool = parse_mapping_file(document, object_format)
        source_kind = "mapping-import"
        reference = f"file:{file_name}" + (f" ({tool})" if tool else "")
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    request = request_id or default_request(repository, source_kind, reference, digest)
    event = RewriteEvent(request, repository, operation, relations,
                         MappingSource(source_kind, reference, digest), ledger.now())
    receipt = publish_event(ledger, root, repository_path, event, raw.decode("utf-8"), digest)
    return {"request_id": request, "repository": repository, "operation": operation,
            "source": receipt["event"]["source"], "relations": receipt["event"]["relations"],
            "shapes": receipt["shapes"], "verification": receipt["verification"],
            "clearance_copied": False, "publication": receipt["publication"]}


def _reuse(argv, ledger) -> tuple[dict, int]:
    """Reuse a source case's current passes in a rewritten object's case (15.03)."""
    from ledgislate.domain.identity import parse_id
    from ledgislate.domain.links import reuse_across_rewrite
    from .commands import _request, operation_for
    parser = _parser("rewrite reuse")
    parser.add_argument("--qualification", required=True)
    parser.add_argument("--from", dest="source", required=True)
    parser.add_argument("--gate", action="append", default=[])
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    target_id = parse_id(args.qualification, "qualification")
    source_id = parse_id(args.source, "qualification")
    from .commands import refuse_imported_source
    refuse_imported_source(ledger, root, source_id)
    book = ledger.load_cases(root)
    source = book.get(source_id)
    gates = tuple(dict.fromkeys(args.gate)) or tuple(
        g.id for g in book.get(target_id).qualification.gates)
    captures = tuple(sorted({e.capture for row in source.evidence for e in row.evidence}))
    evidence = ledger.evidence_status(root, captures)
    request = _request(args, ledger)
    result_ids = {gate: str(ledger.new_id("result")) for gate in gates}
    lineage = ledger.load_lineage(root)
    box = {}

    def change(current):
        updated, decisions = reuse_across_rewrite(
            current, ledger.load_lineage(root), target_id, source_id, gates, request=request,
            now=ledger.now(), evidence=evidence, result_ids=result_ids)
        box["decisions"] = decisions
        return updated

    reuse_across_rewrite(book, lineage, target_id, source_id, gates, request=request,
                         now=ledger.now(), evidence=evidence, result_ids=result_ids)  # Refusals first.
    ledger.transact(root, operation_for(request), canonical_json(
        {"rewrite_reuse": str(target_id), "from": str(source_id), "gates": list(gates)}),
        change, receipt=lambda: {"decisions": box.get("decisions", [])})
    found = ledger.lookup_request(root, operation_for(request), canonical_json(
        {"rewrite_reuse": str(target_id), "from": str(source_id), "gates": list(gates)}))
    decisions = (found or {}).get("receipt", {}).get("decisions") or box.get("decisions", [])
    head, rows = decisions[0], decisions[1:]
    return {"qualification": str(target_id), "from": str(source_id), "request_id": request,
            **head, "decisions": rows,
            "reused": [r["gate"] for r in rows if r["reused"]],
            "requalify": [r["gate"] for r in rows if not r["reused"]]}, 0


def _suggest(argv, ledger) -> tuple[dict, int]:
    """Patch-id correspondences between commits: suggestions, never decisions."""
    parser = _parser("rewrite suggest")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--original", action="append", default=[], required=True)
    parser.add_argument("--candidate", action="append", default=[], required=True)
    args = parser.parse_args(argv)
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    ids = ledger.patch_ids(args.repository, args.original + args.candidate)
    pairs = [{"original": o, "candidate": c, "patch_id": ids[o]}
             for o in args.original for c in args.candidate
             if ids.get(o) is not None and ids[o] == ids.get(c)]
    return {"suggestions": pairs, "patch_ids": ids,
            "decision": "none: a patch-id match is a correspondence hint only; record a "
                        "mapping with 'rewrite import' and let 'rewrite reuse' compare exact "
                        "input projections"}, 0


def _repository_args(name, argv):
    parser = _parser(f"rewrite {name}")
    parser.add_argument("--repository", required=True)
    return parser


def _cases_by_commit(ledger, root, repository) -> dict[str, list[str]]:
    """Historical identity: the commit each case is about, never a current label."""
    from ledgislate.domain.links import case_commit
    found: dict[str, list[str]] = {}
    for case in ledger.load_cases(root).cases:
        commit = case_commit(case)
        if commit and case.context.split("/", 1)[0] == repository:
            found.setdefault(commit, []).append(str(case.id))
    return found


def _lineage(argv, ledger) -> tuple[dict, int]:
    """Forward and backward lineage of one commit, with current labels (15.04)."""
    from ledgislate.domain.lineage import object_format, related
    parser = _repository_args("lineage", argv)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    root = ledger.admit_root(state_root(args.state_root))
    repository, fmt = ledger.rewrite_repository(root, args.repository)
    commit = args.commit if ":" in args.commit else f"{fmt}:{args.commit}"
    object_format(commit)
    lineage = ledger.load_lineage(root)
    forward = related(lineage, repository, commit, "forward")
    backward = related(lineage, repository, commit, "backward")
    commits = list(dict.fromkeys([commit] + [c for e in forward + backward
                                             for c in [e["from"], *e["to"]]]))
    names = ledger.commit_labels(args.repository, commits)
    cases = _cases_by_commit(ledger, root, repository)
    objects = {c: {"present": ledger.object_present(args.repository, c),
                   "labels": names[c], "orphaned": not names[c],
                   "cases": cases.get(c, [])} for c in commits}
    for edge in forward + backward:
        edge["verification"] = ("verified" if all(objects[c]["present"] for c in
                                                  edge["relation"]["originals"]
                                                  + edge["relation"]["replacements"])
                                and edge["shape"] != "unknown" else "unknown")
    return {"repository": repository, "commit": commit, "forward": forward,
            "backward": backward, "objects": objects,
            "note": "labels are current presentation only; identity is the commit, and "
                    "recorded relations and receipts are never relabelled"}, 0


REWRITE_MESSAGES = (("commit (amend)", "amend"), ("rebase", "rebase"))


def _reconcile(argv, ledger) -> tuple[dict, int]:
    """Reconcile missed hooks from retained records, object checks and reflog hints."""
    from ledgislate.domain.lineage import MappingSource, RewriteEvent, RewriteRelation
    parser = _repository_args("reconcile", argv)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    root = ledger.admit_root(state_root(args.state_root))
    repository, _ = ledger.rewrite_repository(root, args.repository)
    present = lambda c: ledger.object_present(args.repository, c)  # noqa: E731
    # 1. Retained mapping records: spooled post-rewrite input not yet imported.
    retained, applied = [], []
    for entry in ledger.load_spool(root):
        if entry["hook"] != "post-rewrite" or entry["state"] != "pending":
            continue
        retained.append(entry["id"])
        if args.apply:
            from .hooks import _import_entry
            failure = _import_entry(ledger, root, entry)
            if failure is None:
                ledger.remove_spool_entry(root, entry["id"])
                applied.append({"spool": entry["id"], "request": entry["request"]})
    lineage = ledger.load_lineage(root)
    # 2. External object verification of everything recorded; claims are kept.
    relations = [{"request": event.request, "shape": relation.shape,
                  "originals": list(relation.originals),
                  "replacements": list(relation.replacements),
                  "verification": verification(relation, present)}
                 for event, relation in lineage.relations(repository)]
    # 3. Reflog hints for commits whose fate is unrecorded and that no label names.
    fates = {o for _, r in lineage.relations(repository) for o in r.originals}
    known = set(_cases_by_commit(ledger, root, repository)) | {
        n for _, r in lineage.relations(repository) for n in r.replacements}
    unlabelled = [c for c, names in ledger.commit_labels(args.repository,
                                                         sorted(known - fates)).items()
                  if not names]
    history = ledger.reflog_moves(args.repository)
    available = any(state == "available" for state in history["logs"].values())
    hints = []
    for commit in unlabelled:
        moves = []
        for move in history["moves"]:
            operation = next((op for prefix, op in REWRITE_MESSAGES
                              if move["message"].startswith(prefix)), None)
            if move["old"] == commit and move["new"] and operation:
                moves.append({**move, "operation": operation})
        targets = sorted({m["new"] for m in moves})
        state = ("ambiguous" if len(targets) > 1 else
                 "unambiguous" if targets else
                 "no_hint" if available else "reflog_unavailable")
        hint = {"original": commit, "candidates": targets, "state": state,
                "moves": moves, "original_present": present(commit)}
        if state == "unambiguous":
            replacement = targets[0]
            hint["replacement_present"] = present(replacement)
            if args.apply and hint["replacement_present"]:
                move = moves[0]
                text = f"{move['ref']} {commit} {replacement} {move['message']}"
                digest = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
                operation = move["operation"] if all(
                    m["operation"] == move["operation"] for m in moves) else "unknown"
                request = "reflog-" + hashlib.sha256(canonical_json(
                    ["ledgislate.reflog-hint.v1", repository, commit, replacement])
                ).hexdigest()[:32]
                event = RewriteEvent(request, repository, operation,
                                     (RewriteRelation((commit,), (replacement,)),),
                                     MappingSource("reflog", f"reflog:{move['ref']}", digest),
                                     ledger.now())
                publish_event(ledger, root, args.repository, event, text, digest)
                applied.append({"hint": commit, "request": request})
        hints.append(hint)
    return {"repository": repository, "retained": retained, "relations": relations,
            "reflogs": history["logs"], "hints": hints, "applied": applied,
            "note": "reflogs are optional recovery hints: only an unambiguous hint whose "
                    "objects exist is recorded, and only with --apply, as a claimed "
                    "relation; ambiguous or unverifiable hints stay unresolved"}, 0


def _stdin() -> bytes:
    stream = sys.stdin
    if stream is None or stream.closed:
        raise InvalidRequest("post-rewrite input is read from standard input, which is closed")
    if stream.isatty():
        raise InvalidRequest("post-rewrite input is read from standard input, not a terminal")
    data = stream.buffer.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise InvalidRequest("post-rewrite input exceeds the 1 MiB limit")
    return data


def _file(ledger, path: str) -> bytes:
    if not os.path.isabs(path):
        raise InvalidRequest("--file is an absolute path")
    data = ledger.read_path(path)
    if len(data) > MAX_INPUT:
        raise InvalidRequest("a mapping file exceeds the 1 MiB limit")
    return data


__all__ = ["default_request", "import_mapping", "run_rewrite"]
