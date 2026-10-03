#!/usr/bin/env python3
"""Check maintained architecture contracts without changing the task tracker."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.architecture.imports import check_imports
from tools.architecture.links import check_links
from tools.architecture.reports import check_reports
from tools.architecture.requirements import check_requirements


CHECKS = {"imports": check_imports, "links": check_links,
          "requirements": check_requirements, "reports": check_reports}


def check(root: Path, names: tuple[str, ...] = tuple(CHECKS)) -> dict:
    if not names or len(set(names)) != len(names) or set(names) - CHECKS.keys():
        raise ValueError("Select a nonempty, unique set of architecture checks")
    rows = {}
    for name in names:
        try:
            rows[name] = {"ok": True, "facts": CHECKS[name](root)}
        except (ValueError, OSError, TypeError, KeyError, SyntaxError, RuntimeError) as error:
            rows[name] = {"ok": False, "error": f"{type(error).__name__}: {error}"}
            if isinstance(getattr(error, "report", None), dict):
                rows[name]["facts"] = error.report
    return {"schema": 1, "ok": all(row["ok"] for row in rows.values()),
            "scope": "Architecture and ownership checks, not sequence or release acceptance",
            "checks": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="append", choices=CHECKS, dest="checks")
    args = parser.parse_args()
    try:
        report = check(args.root, tuple(args.checks) if args.checks else tuple(CHECKS))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
