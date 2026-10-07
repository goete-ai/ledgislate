#!/usr/bin/env python3
"""Preview or apply one exact reset batch using the installed public Python API.

Copy this script anywhere. Review its default JSON output before rerunning with
--apply --expected-preview FINGERPRINT. No source-tree imports are needed.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import sys

from ledgislate.api.v1 import Conflict, InvalidRequest, Ledger, LedgislateError, StorageFailure


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidRequest(message)


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--qualification", required=True)
    parser.add_argument("--request-id", required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--all", action="store_true")
    choice.add_argument("--gate", action="append", dest="gates")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-preview")
    try:
        args = parser.parse_args(argv)
        if args.apply and not args.expected_preview:
            raise InvalidRequest("--apply requires --expected-preview from a prior dry run")
        if args.expected_preview is not None and not args.apply:
            raise InvalidRequest("--expected-preview requires --apply")
        ledger = Ledger.open(args.state_root)
        snapshot = ledger.qualification(args.qualification).snapshot()
        selected = [gate.id for gate in snapshot.gates] if args.all else args.gates
        expected = snapshot.expected(selected)  # Includes consumed gates and population binding.
        batch = ledger.batch(request_id=args.request_id, expected={snapshot.id: expected})
        batch.reset(qualification=snapshot.id, gates=selected, reason=args.reason,
                    expected_epochs={gate: snapshot.gate(gate).epoch for gate in selected})
        preview = batch.preview()
        output = {"schema": 1, "request": batch.request(), "preview": asdict(preview)}
        if args.apply:
            if preview.fingerprint != args.expected_preview:
                raise Conflict("reviewed preview changed; inspect a new dry run before applying")
            output["receipt"] = asdict(batch.apply(expected_preview=args.expected_preview))
        print(json.dumps(output, ensure_ascii=True, indent=2))
        return 0
    except (LedgislateError, OSError, ValueError) as error:
        if not isinstance(error, LedgislateError):
            error = StorageFailure(str(error)) if isinstance(error, OSError) else InvalidRequest(str(error))
        print(json.dumps({"schema": 1, "error": {"code": error.code, "message": str(error)}},
                         ensure_ascii=True), file=sys.stderr)
        return 2 if error.code in {"invalid_request", "conflict", "not_ready", "unsupported_capability"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
