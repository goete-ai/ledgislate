#!/usr/bin/env python3
"""20.04: audit task closure, sequences, gates and deliverable manifests.

Read-only. It asks the external Queuetie launcher for live state and reads
`TASKS.md` with the in-repo catalogue parser; it never writes tracker files.
The report covers:

1. Queuetie's `check --strict-evidence --generated` result and its warnings;
2. every task's live status and completion history. A completed task needs a
   latest completion message that records verification (tests, checks,
   commands, outcomes or stored evidence); one that does not is flagged.
   Reopen and correction cycles are counted, never rewritten;
3. every sequence and its gate. A completed gate with an unfinished member,
   or a completed task with an unfinished prerequisite, is a violation;
   unfinished work is listed as pending, never waived;
4. with `--previous-inputs` and `--current-inputs` (two `inputs.json` files from
   `tools/build_release.py`), every difference between the two deliverables,
   split into production and tracker-only changes.

It exits 0 only when the strict check passes and there are no violations or
flagged completions. Pending work is reported, not failed: closing it is the
job of its own task.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.validate_bundle import catalogue

DEFAULT_QUEUETIE = Path.home() / "project" / "queuetie" / "queuetie"
TRACKER = ("TASKS.md", "TODO.md", "DONE.md", "task-state.json")
# A completion message records verification when it names what was run or kept.
EVIDENCE = re.compile(
    r"\b(tests?|passed|failed|checks?|verified|verification|evidence|cap_[0-9a-f]{8,}"
    r"|report|discover|unittest|ran|run_\w+\.py|OK)\b", re.I)
MINIMUM_MESSAGE = 120


def queuetie(launcher: Path, root: Path, *argv: str) -> dict:
    done = subprocess.run([str(launcher), "--root", str(root), *argv, "--json"],
                          capture_output=True, text=True, timeout=600)
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"ok": False, "exit_code": done.returncode, "error": done.stderr.strip()[-2000:]}


def completion_review(history: list) -> dict:
    """The latest completion and whether its message records verification."""
    completions = [entry for entry in history if entry.get("operation") == "done"]
    reopens = [entry for entry in history if entry.get("operation") == "reopen"]
    if not completions:
        return {"completions": 0, "reopens": len(reopens), "flag": "no completion record"}
    message = completions[-1].get("message") or ""
    flag = None
    if len(message.strip()) < MINIMUM_MESSAGE:
        flag = f"completion message shorter than {MINIMUM_MESSAGE} characters"
    elif not EVIDENCE.search(message):
        flag = "completion message records no verification"
    return {"completions": len(completions), "reopens": len(reopens),
            "message_characters": len(message), "flag": flag,
            "evidence_markers": sorted({m.lower() for m in EVIDENCE.findall(message)})[:12]}


def manifest_differences(previous: dict, current: dict) -> dict:
    changes = {"production": [], "tracker_only": []}
    for name in sorted(set(previous) | set(current)):
        before, after = previous.get(name), current.get(name)
        if before == after:
            continue
        kind = ("added" if before is None else "removed" if after is None
                else "mode" if before["sha256"] == after["sha256"] else "content")
        row = {"path": name, "kind": kind}
        tracker = name in TRACKER and kind == "content"
        changes["tracker_only" if tracker else "production"].append(row)
    changes["unchanged"] = sum(1 for name in set(previous) & set(current)
                               if previous[name] == current[name])
    return changes


def audit(root: Path, launcher: Path, previous=None, current=None) -> dict:
    report = {"schema": 1, "root": str(root), "queuetie": str(launcher)}
    check = queuetie(launcher, root, "check", "--strict-evidence", "--generated")
    report["strict_check"] = {"ok": check.get("ok") is True,
                              "warnings": (check.get("data") or {}).get("warnings", []),
                              "error": check.get("error")}
    tasks, sequences = catalogue(root / "TASKS.md")
    rows = {}
    for ident in tasks:
        status = queuetie(launcher, root, "status", ident, "--history")
        data = status.get("data") or {}
        row = {"complete": data.get("complete"), "status": data.get("status"),
               "disposition": data.get("disposition")}
        if data.get("complete"):
            row.update(completion_review(data.get("history") or []))
        rows[ident] = row
    report["tasks"] = rows
    violations = []
    for ident, task in tasks.items():
        meta = task["metadata"]
        if rows[ident]["complete"]:
            for required in meta.get("requires", []):
                if required in rows and not rows[required]["complete"]:
                    violations.append(f"{ident} is complete but its prerequisite {required} is not")
    report["sequences"] = {}
    for name, items in sequences.items():
        gates = [item for item in items if item.startswith("G")]
        members = [item for item in items if not item.startswith("G")]
        pending = [item for item in items if not rows.get(item, {}).get("complete")]
        for gate in gates:
            if rows.get(gate, {}).get("complete") and any(
                    not rows.get(m, {}).get("complete") for m in members):
                violations.append(f"gate {gate} is complete with unfinished members")
        report["sequences"][name] = {"items": items, "gates": gates, "pending": pending}
    flagged = {ident: row["flag"] for ident, row in rows.items() if row.get("flag")}
    report["violations"] = violations
    report["flagged_completions"] = flagged
    report["pending"] = sorted(ident for ident, row in rows.items() if not row["complete"])
    report["counts"] = {"tasks": len(rows), "complete": sum(1 for r in rows.values() if r["complete"]),
                        "sequences": len(sequences),
                        "reopened": sum(1 for r in rows.values() if r.get("reopens"))}
    if previous is not None and current is not None:
        report["deliverables"] = manifest_differences(previous, current)
    report["ok"] = report["strict_check"]["ok"] and not violations and not flagged
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--queuetie", type=Path, default=DEFAULT_QUEUETIE)
    parser.add_argument("--previous-inputs", type=Path)
    parser.add_argument("--current-inputs", type=Path)
    parser.add_argument("--output", type=Path, help="write the JSON report here (outside the checkout)")
    args = parser.parse_args()
    if (args.previous_inputs is None) != (args.current_inputs is None):
        parser.error("--previous-inputs and --current-inputs go together")
    if not (args.queuetie.is_file()):
        parser.error(f"Queuetie launcher unavailable: {args.queuetie}")
    load = lambda path: json.loads(path.read_text()) if path else None  # noqa: E731
    report = audit(args.root.resolve(), args.queuetie, load(args.previous_inputs),
                   load(args.current_inputs))
    text = json.dumps(report, indent=1) + "\n"
    if args.output:
        args.output.write_text(text)
    summary = {key: report[key] for key in ("ok", "counts", "pending", "violations",
                                            "flagged_completions")}
    summary["strict_check"] = report["strict_check"]["ok"]
    if "deliverables" in report:
        summary["deliverables"] = {k: (v if k == "unchanged" else [r["path"] for r in v])
                                   for k, v in report["deliverables"].items()}
    print(json.dumps(summary, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
