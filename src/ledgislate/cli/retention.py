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

SUBCOMMANDS = ("holds", "pin", "unpin", "pack", "recover-packs")


def run_retention(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'retention holds|pin|unpin|pack|recover-packs'")
    sub, argv = argv[0], argv[1:]
    parser = _parser(f"retention {sub}")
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
