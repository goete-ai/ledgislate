"""`ledgislate backup|restore|rebind`: consistent backups and explicit rebinding (17.04).

`backup --output DIR` writes a coherent, verified copy of one generation into
a new directory while writers continue (see `storage.backups`). `restore
--backup DIR` builds a new state root (named by `--state-root`, which must
not exist) only from a backup whose files all match its inventory, verifies
it, and publishes a `backup.restore` receipt. That receipt records the
restore and cancels every preparation that was active at backup time.
`rebind --repository PATH [--relocate REPOSITORY]` explicitly confirms (or
relocates) one restored repository registration; until then commands refuse
to resolve it by path.
"""

from __future__ import annotations

from ledgislate.domain.cases import CaseBook
from ledgislate.domain.identity import canonical_json, digest_bytes, parse_id

from .commands import _parser, cancel_preparation, operation_for, state_root

REASON = ("restored from a backup: its external observations are stale; diagnose the "
          "repository and prepare again")


def run_backup(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("backup")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    return ledger.create_backup(root, args.output), 0


def run_restore(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("restore")
    parser.add_argument("--backup", required=True)
    args = parser.parse_args(argv)
    root, manifest = ledger.restore_backup(args.backup, state_root(args.state_root))
    repositories = ledger.mark_restored(root, manifest)
    imported = ledger.imported_cases(root)
    book = ledger.load_cases(root)
    stale = [(case.id, p.action_id) for case in book.cases if str(case.id) not in imported
             for p in case.preparations if p.state == "active"]

    def change(current):
        for case_id, action in stale:
            current = cancel_preparation(current, case_id, action, REASON)
        return current

    cancelled = [f"{case_id} {action}" for case_id, action in stale]
    receipt = ledger.restore_receipt(manifest, cancelled)
    request = "restore:" + digest_bytes(canonical_json(manifest)).hex
    ledger.transact(root, operation_for(request), canonical_json(
        {"restore": manifest["source"]}), change, receipt=lambda: receipt)
    return {"state_root": str(root.path), "backup": manifest["source"],
            "pending_at_backup": manifest["pending_at_backup"],
            "cancelled_preparations": cancelled, "rebind_required": repositories,
            "request_id": request,
            "note": "epochs, reset barriers and receipts are exactly as backed up; rebind each "
                    "repository explicitly before using it"}, 0


def run_rebind(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("rebind")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--relocate")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    relocate = None if args.relocate is None else parse_id(args.relocate, "repository")
    return ledger.rebind_repository(root, args.repository, relocate), 0


__all__ = ["run_backup", "run_rebind", "run_restore"]
