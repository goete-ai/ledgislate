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

SUBCOMMANDS = ("import",)


def run_rewrite(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'rewrite import'")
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
