"""`ledgislate export|import`: portable qualification records (17.03).

`export` writes a new archive of the named cases (or `--all`), with their
capture records, tombstones, derivations, policy revisions and, unless
`--metadata-only`, payloads. Its manifest declares the scope, the source and
an integrity inventory, and lists every payload left out.

`import` validates the whole archive before writing anything. It publishes
new cases with an import receipt that keeps their source identities, reports
identical cases already present, and refuses conflicting histories, hostile
members and incomplete archives. It never selects an imported case or matches
it to a local repository; `--attach QUALIFICATION --repository PATH` (or
`--context`) explicitly rebinds one imported case's context. Imported cases
stay read-only and can never clear local gates or enforce local actions.
"""

from __future__ import annotations

from ledgislate.domain.cases import CaseBook
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import canonical_json, parse_id

from .commands import _parser, _request, context_of, operation_for, state_root


def run_export(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("export")
    parser.add_argument("--qualification", action="append", default=[])
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    if bool(args.qualification) == args.all:
        raise InvalidRequest("name cases with --qualification, or export --all")
    root = ledger.admit_root(state_root(args.state_root))
    cases = None if args.all else [str(parse_id(q, "qualification")) for q in args.qualification]
    size, manifest = ledger.export_to(root, args.output, cases, args.metadata_only)
    return {"output": args.output, "bytes": size, "source": manifest["source"],
            "scope": manifest["scope"], "captures": len(manifest["captures"]),
            "members": len(manifest["inventory"]),
            "absent_payloads": manifest["absent_payloads"], "note": manifest["note"]}, 0


def run_import(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("import")
    parser.add_argument("--archive", required=True)
    parser.add_argument("--attach")
    parser.add_argument("--repository")
    parser.add_argument("--index")
    parser.add_argument("--context")
    parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    root = ledger.admit_root(state_root(args.state_root))
    attach = {}
    if args.attach is not None:
        attach[str(parse_id(args.attach, "qualification"))] = context_of(args, ledger, root)
    elif args.repository is not None or args.context is not None:
        raise InvalidRequest("--repository/--context only name the context for --attach; "
                             "imported cases are never matched to a repository implicitly")
    data = ledger.read_path(args.archive)
    plan = ledger.plan_import(root, data, attach)
    request = args.request_id if args.request_id is not None else (
        "import:" + plan["archive"].split(":")[1])
    if not request.strip():
        raise InvalidRequest("--request-id is nonblank")
    body = canonical_json({"import": plan["archive"], "attach": attach})
    found = ledger.lookup_request(root, operation_for(request), body)
    if found is not None:  # The exact request replays its original receipt.
        return _result(request, found["receipt"]), 0
    ledger.stage_import(root, plan)
    new = [case for case, _ in plan["new"].values()]
    receipt = ledger.import_receipt(plan)
    policies = tuple(data for name, data in sorted(plan["members"].items())
                     if name.startswith("policies/"))
    ledger.transact(root, operation_for(request), body,
                    lambda book: _added(book, new),
                    receipt=lambda: receipt, policies=policies,
                    unavailable=frozenset(plan["manifest"]["absent_payloads"]))
    return _result(request, receipt), 0


def _result(request, recorded) -> dict:
    return {"request_id": request, "archive": recorded["archive"],
            "source": recorded["source"], "scope": recorded["scope"],
            "imported": recorded["imported"], "already_present": recorded["already_present"],
            "absent_payloads": recorded["absent_payloads"],
            "source_loss_acknowledgements": recorded.get("source_loss_acknowledgements", []),
            "note": "imported cases stay imported and read-only; they are not selected for "
                    "any local repository"}


__all__ = ["run_export", "run_import"]


def _added(book, cases):
    """The book with imported cases added, selections unchanged (30.08)."""
    for case in cases:
        book = book.with_case(case)
    return book
