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

SUBCOMMANDS = ("import", "reuse", "suggest")


def run_rewrite(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'rewrite import|reuse|suggest'")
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


def default_request(repository: str, source_kind: str, reference: str, digest: str) -> str:
    """Repository, source and exact bytes: a repeated callback or import replays."""
    return "rewrite-" + hashlib.sha256(canonical_json(
        ["ledgislate.rewrite-import.v1", repository, source_kind, reference, digest])
    ).hexdigest()[:32]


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
        except (UnicodeDecodeError, ValueError):
            raise InvalidRequest("a mapping file is UTF-8 JSON") from None
        operation, relations, tool = parse_mapping_file(document, object_format)
        source_kind = "mapping-import"
        reference = f"file:{file_name}" + (f" ({tool})" if tool else "")
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    request = request_id or default_request(repository, source_kind, reference, digest)
    event = RewriteEvent(request, repository, operation, relations,
                         MappingSource(source_kind, reference, digest), ledger.now())
    # Outside any lock: whether each named object exists now. Nothing is fetched.
    checked = [verification(relation, lambda o: ledger.object_present(repository_path, o))
               for relation in event.relations]
    timeless = {k: v for k, v in encode_event(event).items() if k != "recorded_at"}
    body = _body("rewrite.import", request, event=timeless, input=digest)

    def change(book):
        # Under the writer lock: the event must agree with every recorded one.
        record_rewrite(ledger.load_lineage(root), event)
        return book

    receipt = _publish(ledger, root, body, "import", change, lambda book: {
        "event": encode_event(event), "input": raw.decode("utf-8"),
        "verification": checked,
        "shapes": [relation.shape for relation in event.relations]})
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
