#!/usr/bin/env python3
"""Run an isolated required unittest row and retain exact inputs and outcomes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.checks.runner import run_suite


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--input", dest="inputs", required=True, action="append",
                        help="relative file/tree to capture completely; repeat for all test inputs")
    parser.add_argument("--module", action="append", default=[], help="explicit unittest module or case name")
    parser.add_argument("--expected-ids", type=Path, help="JSON array of required case IDs, independent of discovery")
    parser.add_argument("--require-command", action="append", default=[])
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()
    expected = None
    if args.expected_ids:
        expected = json.loads(args.expected_ids.read_text(encoding="utf-8"))
        if not isinstance(expected, list) or any(not isinstance(item, str) for item in expected):
            parser.error("--expected-ids must contain a JSON array of case IDs")
        expected = tuple(expected)
    report = run_suite(args.root, tuple(args.inputs), tuple(args.module), args.output_dir,
                       expected_ids=expected, timeout=args.timeout,
                       prerequisites=tuple(args.require_command))
    print(json.dumps({"passed": report["passed"], "status": report["status"],
                      "discovered": len(report["tests"]["discovered_ids"]),
                      "started": len(report["tests"]["started_ids"]),
                      "report": str(args.output_dir.resolve() / "report.json")}))
    return 0 if report["passed"] else 130 if report["status"] == "interrupted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
