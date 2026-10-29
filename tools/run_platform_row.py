#!/usr/bin/env python3
"""20.01: execute one runtime/platform row and retain its exact identities.

Run this tool with the row's interpreter. It snapshots the tracked and
unignored checkout files outside the source tree, then runs:

1. the installed workflows: ``tools/run_acceptance_gate_checks.py`` under
   ``--build-python`` (the same interpreter version with ``setuptools>=77``),
   which runs the acceptance modules from source and from a wheel built from
   the actual extracted sdist and installed offline;
2. full test discovery (every ``tests/test_*.py`` module) from the snapshot
   through the shared journal worker in ``tools/checks``, so every discovered
   case needs exactly one passing terminal outcome. Its installed-distribution
   tests get ``LEDGISLATE_INSTALLED_PYTHON`` set to step 1's virtual
   environment, so they use that exact wheel.

The report keeps the host, interpreter, Git, shell, filesystem and user
identities, every command and log, each case's actual outcome, and both
before/after input manifests. A row passes only if every case passed, the
installed workflows passed and the inputs did not change. A row whose only
nonpassing cases are skips declared by ``tests/platform_support.py`` as an
unsupported capability (execution capture off Linux; non-UTF-8 names where
the filesystem refuses them), where the row's own interpreter confirms that
this host refuses that capability, is reported as
``qualified_except_unsupported``: never as a plain pass. Other skips, a missing
build interpreter and failures stay explicit nonpassing results; the tool
never turns an unexecuted row into a pass. ``--module`` narrows the run for the
tool's own regressions; such a row is not a complete suite and never passes.
Use a new output directory outside the source tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.checks.reporting import read_events, summarize

SCHEMA = 1
REFUSAL_PROBE = ("import json, sys; sys.path[:0] = ['tests', 'src']\n"
                 "from platform_support import host_refusals\n"
                 "print(json.dumps(host_refusals()))")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked(root: Path) -> list[str]:
    """Tracked plus untracked-but-unignored files: the checkout's actual inputs."""
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others",
                             "--exclude-standard"], check=True, capture_output=True).stdout
    names = sorted({name for name in listed.decode("utf-8").split("\0") if name})
    return [name for name in names if os.path.lexists(root / name)]


def manifest(root: Path, names: list[str]) -> dict:
    rows = {}
    for name in names:
        path = root / name
        if path.is_symlink():
            rows[name] = {"link": os.readlink(path)}
        else:
            rows[name] = {"sha256": sha(path), "mode": oct(path.stat().st_mode & 0o777)}
    return rows


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()


def output_of(argv: list[str], **kwargs) -> str | None:
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=60, **kwargs)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"unavailable: {error}"
    return (done.stdout + done.stderr).strip()


def filesystem(path: Path) -> dict:
    """The filesystem type holding the snapshot and state roots."""
    if sys.platform.startswith("linux"):
        return {"type": output_of(["stat", "-f", "-c", "%T", str(path)]),
                "mount": output_of(["df", "-P", str(path)])}
    if sys.platform == "darwin":
        mount = output_of(["df", "-P", str(path)]) or ""
        point = mount.splitlines()[-1].split()[-1] if mount.count("\n") else ""
        detail = next((line for line in (output_of(["mount"]) or "").splitlines()
                       if f" on {point} (" in line), None)
        return {"type": detail.split("(", 1)[1].split(",", 1)[0] if detail else None,
                "mount": detail}
    return {"type": None, "mount": None}


def identities(git: str, snapshot: Path) -> dict:
    host = {"uname": platform.uname()._asdict(), "platform": platform.platform()}
    if sys.platform == "darwin":
        host["release"] = output_of(["sw_vers"])
    elif Path("/etc/os-release").is_file():
        host["release"] = Path("/etc/os-release").read_text(errors="replace")
    return {
        "host": host,
        "python": {"version": sys.version, "version_info": list(sys.version_info[:3]),
                   "implementation": platform.python_implementation(),
                   "executable": sys.executable, "resolved": os.path.realpath(sys.executable)},
        "git": {"executable": git, "resolved": os.path.realpath(git),
                "version": output_of([git, "--version"])},
        "shell": {"/bin/sh": os.path.realpath("/bin/sh")},
        "filesystem": filesystem(snapshot),
        "user": {"uid": os.getuid(), "euid": os.geteuid(),
                 # Permission-denial tests are not meaningful as root.
                 "permission_checks_meaningful": os.geteuid() != 0},
    }


def default_signals() -> dict:
    """Give children ordinary SIGINT/SIGQUIT handling and say what was inherited.

    A background job of a non-interactive shell starts with SIGINT and SIGQUIT
    ignored, and an ignored disposition survives exec into every test process.
    Interruption tests would then measure the launcher, not the product.
    """
    inherited = {}
    for name in ("SIGINT", "SIGQUIT"):
        number = getattr(signal, name)
        inherited[name] = "ignored" if signal.getsignal(number) == signal.SIG_IGN else "default"
        if inherited[name] == "ignored":
            signal.signal(number, signal.default_int_handler if name == "SIGINT"
                          else signal.SIG_DFL)
    return {"inherited": inherited, "children": "default"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-python", type=Path,
                        help="the same interpreter version with setuptools>=77, for the "
                             "installed workflows; without it that part is not executed")
    parser.add_argument("--git", type=Path, help="absolute Git executable placed first on PATH")
    parser.add_argument("--module", action="append", default=[],
                        help="run only these modules; such a row is never a complete-suite pass")
    parser.add_argument("--timeout", type=float, default=10800.0,
                        help="seconds allowed for each of the two runs")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    if args.git is not None and not (args.git.is_absolute() and os.access(args.git, os.X_OK)):
        parser.error("--git must be an absolute executable")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)
    # The snapshot has no history; tests that read an earlier commit read it here.
    env["LEDGISLATE_GIT_HISTORY"] = str(ROOT)
    if args.git is not None:
        env["PATH"] = str(args.git.parent) + os.pathsep + env.get("PATH", "")
    git = shutil.which("git", path=env.get("PATH")) or "git"
    output.mkdir(parents=True)
    snapshot = output / "snapshot"
    names = tracked(ROOT)
    before = manifest(ROOT, names)
    report = {"schema": SCHEMA, "task": "20.01", "passed": False, "status": "incomplete",
              "source_root": str(ROOT),
              "head": subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "-q",
                                      "HEAD"], capture_output=True, text=True).stdout.strip()
              or None,
              "dirty": bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                                           check=True, capture_output=True).stdout),
              "tool_sha256": sha(Path(__file__)), "inputs_sha256": digest(before),
              "input_count": len(names), "commands": [], "rows": {}}

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=1) + "\n")

    def run(name, argv, cwd):
        row = {"name": name, "argv": [str(a) for a in argv], "cwd": str(cwd),
               "log": name + ".log", "exit_status": None, "timed_out": False}
        report["commands"].append(row)
        save()
        print(json.dumps(row), flush=True)
        try:
            with (output / row["log"]).open("wb") as log:
                row["exit_status"] = subprocess.run(row["argv"], cwd=cwd, env=env, stdout=log,
                                                    stderr=subprocess.STDOUT,
                                                    timeout=args.timeout).returncode
        except subprocess.TimeoutExpired:
            row["timed_out"] = True
        save()
        return row

    for name in names:
        source, target = ROOT / name, snapshot / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            os.symlink(os.readlink(source), target)
        else:
            shutil.copy2(source, target)
    if manifest(snapshot, names) != before:
        raise SystemExit("the snapshot differs from the checkout")
    report["identities"] = identities(git, snapshot)
    report["identities"]["signals"] = default_signals()
    save()

    if args.build_python is None:
        report["rows"]["installed_workflows"] = {
            "passed": False, "status": "not_executed",
            "reason": "no --build-python with setuptools>=77 was supplied"}
    else:
        probe = output_of([str(args.build_python), "-c",
                           "import sys; print('%d.%d.%d' % sys.version_info[:3])"])
        if probe != "%d.%d.%d" % sys.version_info[:3]:
            report["rows"]["installed_workflows"] = {
                "passed": False, "status": "not_executed",
                "reason": f"--build-python is {probe!r}, not this row's interpreter"}
        else:
            installed = output / "installed"
            row = run("installed-workflows", [args.build_python, "-B",
                      snapshot / "tools/run_acceptance_gate_checks.py",
                      "--output-dir", installed], snapshot)
            inner = installed / "report.json"
            detail = json.loads(inner.read_text()) if inner.is_file() else {}
            report["rows"]["installed_workflows"] = {
                "passed": row["exit_status"] == 0 and detail.get("ok") is True,
                "status": "passed" if row["exit_status"] == 0 and detail.get("ok") else "failed",
                "report": str(inner), "error": detail.get("error"),
                "wheel": detail.get("wheel"), "build_python": str(args.build_python),
                "setuptools": detail.get("setuptools")}
    save()

    discovered = sorted(path.stem for path in (snapshot / "tests").glob("test_*.py"))
    modules = args.module or discovered
    report["complete_suite"] = modules == discovered
    journal = output / "events.jsonl"
    installed_python = output / "installed/venv/bin/python"
    if report["rows"]["installed_workflows"]["passed"] and installed_python.is_file():
        # The installed-distribution tests use the exact wheel just built and
        # installed from this snapshot.
        env["LEDGISLATE_INSTALLED_PYTHON"] = str(installed_python)
    report["installed_python"] = env.get("LEDGISLATE_INSTALLED_PYTHON")
    full = run("full-discovery", [sys.executable, "-B", snapshot / "tools/checks/worker.py",
                                  "--root", snapshot, "--journal", journal, *modules], snapshot)
    events = read_events(journal) if journal.exists() else []
    summary = summarize(events, returncode=full["exit_status"], timed_out=full["timed_out"])
    report["rows"]["full_discovery"] = {
        "passed": summary["passed"], "status": summary["status"], "modules": modules,
        "counts": summary["counts"], "discovered": len(summary["discovered_ids"]),
        "nonpassing": {test: outcome for test, outcome in summary["outcomes"].items()
                       if outcome != "passed"},
        "missing_terminal": sorted(set(summary["discovered_ids"]) - set(summary["outcomes"])),
        "rejection_reasons": summary["rejection_reasons"],
        "protocol_errors": summary["protocol_errors"]}
    full_row = report["rows"]["full_discovery"]
    # A skip with a declared reason counts as an unsupported capability only
    # when the row's own interpreter confirms that this host refuses it.
    probe = output_of([sys.executable, "-B", "-c", REFUSAL_PROBE], cwd=snapshot)
    try:
        refusals = json.loads(probe)
        if not isinstance(refusals, dict):
            raise ValueError(probe)
    except (TypeError, ValueError):
        refusals, full_row["refusal_probe_error"] = {}, probe
    full_row["host_refusals"] = refusals
    confirmed = {reason for reason, refusal in refusals.items()
                 if isinstance(reason, str) and reason.startswith("unsupported capability: ")
                 and isinstance(refusal, str) and refusal}
    declared = {event["id"]: event["details"][0]["detail"] for event in summary["outcome_rows"]
                if event.get("outcome") == "skipped" and event.get("details")
                and all(d.get("outcome") == "skipped" and d.get("detail") in confirmed
                        for d in event["details"])}
    full_row["declared_unsupported"] = dict(sorted(declared.items()))
    full_row["qualified_except_unsupported"] = bool(
        not summary["passed"] and declared and set(full_row["nonpassing"]) == set(declared)
        and not full_row["missing_terminal"] and not summary["protocol_errors"]
        and not summary["fixtures"] and not summary["timed_out"]
        and summary["finished"] is not None and summary["discovered_ids"])
    save()

    unchanged = manifest(ROOT, names) == before and tracked(ROOT) == names \
        and manifest(snapshot, names) == before
    report["inputs_unchanged"] = unchanged
    report["passed"] = unchanged and report["complete_suite"] and all(
        row["passed"] for row in report["rows"].values())
    # Everything else passed and only the declared, host-confirmed unsupported
    # capability was not executed: a qualified row, never a plain pass.
    report["qualified_except_unsupported"] = (
        not report["passed"] and unchanged and report["complete_suite"]
        and full_row["qualified_except_unsupported"]
        and report["rows"]["installed_workflows"]["passed"])
    report["status"] = ("passed" if report["passed"] else "qualified_except_unsupported"
                        if report["qualified_except_unsupported"] else "failed")
    save()
    print(json.dumps({"passed": report["passed"], "status": report["status"],
                      "inputs_unchanged": unchanged,
                      "rows": {k: {"status": v["status"], **({"counts": v["counts"]}
                                    if "counts" in v else {})}
                               for k, v in report["rows"].items()},
                      "report": str(output / "report.json")}), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
