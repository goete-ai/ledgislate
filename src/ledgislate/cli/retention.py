"""`ledgislate retention holds|pin|unpin`: live references and explicit pins (16.02).

`pack` stores loose objects losslessly in a verified pack and
`recover-packs` finishes or rolls back an interrupted one (16.03).
`holds` reports, for one generation and the configured policy snapshot,
every stored object with the attachments and cases that reference it, the
holds keeping it (open cases, unsettled actions, staging leases, pins,
unknown closure times) and whether retention would allow its payload to be
deleted now. It is read-only: maintenance must revalidate before acting
(16.05/16.06). `pin`/`unpin` record explicit pins with a reason.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.holds import propose
from ledgislate.domain.identity import parse_id
from ledgislate.domain.retention import parse_retention

from .commands import _parser, state_root

SUBCOMMANDS = ("holds", "pin", "unpin", "pack", "recover-packs", "derive", "delete",
               "purge-metadata")


def run_retention(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'retention holds|pin|unpin|pack|recover-packs|derive|delete|"
                             "purge-metadata'")
    sub, argv = argv[0], argv[1:]
    parser = _parser(f"retention {sub}")
    if sub == "derive":
        return _derive(parser, argv, ledger)
    if sub in ("delete", "purge-metadata"):
        return _delete(sub, parser, argv, ledger)
    if sub in ("pack", "recover-packs"):
        return _representations(sub, parser, argv, ledger)
    if sub == "holds":
        parser.add_argument("--at")
    else:
        parser.add_argument("--capture", required=True)
        if sub == "pin":
            parser.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    if sub == "holds":
        book, generation, attachments, leases, pins = ledger.retention_inputs(root)
        return propose(book, generation or "none", attachments, leases, pins,
                       _policy(ledger, root), now=_clock(args.at, ledger)), 0
    capture = str(parse_id(args.capture, "capture"))
    pins, digest = ledger.retention_pins(root)
    if sub == "pin":
        if not args.reason.strip():
            raise InvalidRequest("a pin needs a reason")
        pins[capture] = args.reason
    elif pins.pop(capture, None) is None:
        return {"capture": capture, "pinned": False, "changed": False}, 0
    ledger.save_retention_pins(root, pins, digest)
    return {"capture": capture, "pinned": sub == "pin", "changed": True,
            "reason": pins.get(capture)}, 0


def _representations(sub, parser, argv, ledger) -> tuple[dict, int]:
    """Explicit lossless packing and its crash recovery (16.03); no policy decides here."""
    import hashlib
    from ledgislate.domain.identity import parse_digest
    if sub == "pack":
        parser.add_argument("--object", action="append", default=[], required=True)
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    if sub == "recover-packs":
        return ledger.recover_packs(root), 0
    digests = [parse_digest(text) for text in args.object]
    pack = hashlib.sha256((args.request_id or str(ledger.new_id("operation"))).encode()
                          ).hexdigest()[:32]
    return ledger.pack_objects(root, digests, pack), 0


def _derive(parser, argv, ledger) -> tuple[dict, int]:
    """An explicit lossy derivative of one capture; idempotent by request (16.04)."""
    import json
    from ledgislate.domain.identity import canonical_json, digest_bytes
    from ledgislate.services.execution import _body, _found, _publish
    from .commands import _request
    parser.add_argument("--capture", required=True)
    parser.add_argument("--transformation", required=True)
    parser.add_argument("--config")
    parser.add_argument("--document")
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    try:
        config = json.loads(args.config) if args.config else None
    except (ValueError, RecursionError):  # Nesting deeper than the decoder allows.
        raise InvalidRequest("--config is a JSON object") from None
    document, document_digest = None, None
    if args.document:
        raw = ledger.read_path(args.document)
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise InvalidRequest("--document is a UTF-8 JSON derivative document") from None
        document_digest = str(digest_bytes(raw))
    request = _request(args, ledger)
    body = _body("evidence.derive", request, capture=args.capture,
                 transformation=args.transformation, config=config, document=document_digest)
    prior = _found(ledger, root, body, "derive")
    if prior is not None:
        return prior, 0
    # Outside any lock: read and verify the source, transform, capture the result.
    made = ledger.derive_evidence(root, args.capture, args.transformation, config, document)
    return _publish(ledger, root, body, "derive", lambda book: book,
                    lambda book: {"request_id": request, **made}), 0


def _delete(sub, parser, argv, ledger) -> tuple[dict, int]:
    """Explicit payload deletion (tombstones first) or an explicit metadata purge."""
    from ledgislate.services.execution import _body, _found, _publish
    from .commands import _request
    if sub == "delete":
        parser.add_argument("--capture", action="append", default=[], required=True)
        parser.add_argument("--policy", required=True)
        parser.add_argument("--request-id")
    else:
        parser.add_argument("--capture", required=True)
        parser.add_argument("--confirm-history-loss", action="store_true")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    if sub == "purge-metadata":
        if not args.confirm_history_loss:
            raise InvalidRequest("purging metadata loses history, idempotency and recovery for "
                                 "that capture; pass --confirm-history-loss to proceed")
        return ledger.purge_metadata(root, args.capture), 0
    captures = sorted(dict.fromkeys(args.capture))
    request = _request(args, ledger)
    body = _body("retention.delete", request, captures=captures, policy=args.policy)
    # Tombstones are durable before any byte is reclaimed; repeating the exact
    # request finishes reclamation idempotently and replays the receipt.
    result = ledger.delete_payloads(root, captures, args.policy)
    prior = _found(ledger, root, body, "delete")
    if prior is not None:
        return prior, 0
    return _publish(ledger, root, body, "delete", lambda book: book, lambda book: {
        "request_id": request, "policy": args.policy, "captures": captures,
        "reclaimed": result["reclaimed"], "kept_shared": result["kept_shared"]}), 0


def _clock(text, ledger) -> int:
    """An explicit UTC instant (seconds or ISO 8601 with offset), else the ledger clock."""
    if text is None:
        return ledger.now()
    if text.isdigit():
        return int(text)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise InvalidRequest("--at is UTC seconds or an ISO 8601 time with an offset") from None
    if moment.tzinfo is None:
        raise InvalidRequest("--at needs an explicit offset such as Z or +00:00")
    return int(moment.astimezone(timezone.utc).timestamp())


def _policy(ledger, root):
    import tomllib
    data = ledger.read_file(root, "ledgislate.toml")
    if data is None:
        return None
    try:
        config = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise InvalidRequest(f"ledgislate.toml is invalid: {error}") from None
    return parse_retention(config)


__all__ = ["run_retention"]
