#!/usr/bin/env python3
"""Read exact qualifications and gate reports through the installed Python API.

Only currently qualifying passing results are selected by default. --history
also includes failures and historical results, without changing their current
or provenance fields. Readiness and total counts always describe the whole case.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import sys

from ledgislate.api.v1 import InvalidRequest, Ledger, LedgislateError, StorageFailure


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InvalidRequest(message)


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--qualification", action="append", required=True)
    parser.add_argument("--gate", action="append", required=True)
    parser.add_argument("--history", action="store_true")
    try:
        args = parser.parse_args(argv)
        for name, values in (("qualification", args.qualification), ("gate", args.gate)):
            if len(set(values)) != len(values):
                raise InvalidRequest(f"duplicate --{name}; name each exact ID once")
            if any(not value.strip() or "*" in value or "?" in value for value in values):
                raise InvalidRequest(f"--{name} requires exact nonblank IDs, without wildcards")
        ledger = Ledger.open(args.state_root)
        qualifications = []
        for qualification in args.qualification:
            snapshot = ledger.qualification(qualification).snapshot()
            selected_gates = [snapshot.gate(gate) for gate in args.gate]
            results = [result for result in snapshot.results
                       if result.gate in args.gate and (args.history or result.current)]
            qualifications.append({
                "qualification": snapshot.id, "context": snapshot.context, "state": snapshot.state,
                "revision": snapshot.revision, "generation": snapshot.generation,
                "policy": snapshot.policy, "candidate": asdict(snapshot.candidate),
                "candidate_epoch": snapshot.candidate_epoch, "policy_epoch": snapshot.policy_epoch,
                "population_revision": snapshot.population_revision,
                "ready": snapshot.ready,
                "gates": [asdict(gate) for gate in selected_gates],
                "results": [asdict(result) for result in results],
                "counts": {"gates_total": len(snapshot.gates), "gates_selected": len(selected_gates),
                           "results_total": len(snapshot.results),
                           "results_current": sum(result.current for result in snapshot.results),
                           "results_selected": len(results)},
            })
        print(json.dumps({"schema": 1, "scope": "history" if args.history else "current",
                          "qualifications": qualifications}, ensure_ascii=True, indent=2))
        return 0
    except (LedgislateError, OSError, ValueError) as error:
        if not isinstance(error, LedgislateError):
            error = StorageFailure(str(error)) if isinstance(error, OSError) else InvalidRequest(str(error))
        print(json.dumps({"schema": 1, "error": {"code": error.code, "message": str(error)}},
                         ensure_ascii=True), file=sys.stderr)
        return 2 if error.code in {"invalid_request", "conflict", "not_ready", "unsupported_capability"} else 3


if __name__ == "__main__":
    raise SystemExit(main())
