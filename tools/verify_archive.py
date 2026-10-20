#!/usr/bin/env python3
"""20.03: verify the exact delivered source archive against its tested inputs.

Given the source ZIP from `tools/build_release.py` and the `inputs.json`
manifest of the build whose tests passed, this tool:

1. records the archive's size and SHA-256 in `<archive name>.sha256` and
   `record.json` in the output directory. The checksum stays outside the
   archive, so it never refers to itself;
2. checks every ZIP member's safety. There must be one root directory; paths
   must be relative, with no `..`, backslash or NUL; members must be ordinary
   0644/0755 files, with no links, devices, directories or duplicates, no names
   that collide when case is folded, and no encryption; only stored or
   deflated members are allowed, with verified CRCs and bounded sizes;
3. compares the members with the tested inputs. Every production input (runtime
   source, tests, fixtures, documentation, schemas, examples, tools,
   configuration) must match by bytes and mode, with nothing missing or
   added. Only the Queuetie closure records (`TRACKER`) may differ, and each
   difference is reported explicitly as tracker-only;
4. extracts the archive afresh into a new directory and checks that the files
   equal the members;
5. runs the final structural checks on that extraction. These are Queuetie's
   `check --strict-evidence --generated`, `tools/check_architecture.py`, the
   artifact-sensitive test modules, and an sdist and wheel built from a copy
   of the extraction. That wheel is installed offline outside every tree and
   smoke-tested. With `--complete`, the whole suite also runs from the
   extraction against that installation.

The report passes only if every step passed and neither the archive nor the
extraction changed. Use a new absolute output directory outside the checkout.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import stat
import subprocess
import sys
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_release import EXCLUDED, digest, forbidden, wheel_problems
from tools.checks.reporting import read_events, summarize

SCHEMA = 1
# Records a Queuetie closure (note, done, regenerated views) may change after
# the tested build. Everything else is a production input.
TRACKER = ("TASKS.md", "TODO.md", "DONE.md", "task-state.json")
# Modules whose results depend on the delivered tree itself.
ARTIFACT_MODULES = (
    "test_architecture_cli", "test_architecture_imports", "test_architecture_links",
    "test_architecture_reports", "test_architecture_requirements", "test_bootstrap",
    "test_bundle", "test_documentation_audit", "test_platform_matrix", "test_release_build",
    "test_requirement_crosswalk", "test_seed_plan", "test_self_hosting", "test_specification",
    "test_archive_verify", "test_closure_audit", "test_handoff")
MAX_MEMBER = 512 * 1024 * 1024
MAX_TOTAL = 2 * 1024 * 1024 * 1024
DEFAULT_QUEUETIE = Path.home() / "project" / "queuetie" / "queuetie"


def checksum_line(archive: Path) -> str:
    return f"{digest(archive.read_bytes())}  {archive.name}\n"


def member_problems(archive: Path) -> tuple[list[str], str | None]:
    """Every safety problem in the ZIP inventory, and its single root."""
    problems = []
    roots = set()
    folded = {}
    total = 0
    with zipfile.ZipFile(archive) as stream:
        infos = stream.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            problems.append("duplicate member names")
        for info in infos:
            name = info.filename
            parts = name.split("/")
            if (not name or name.startswith("/") or "\\" in name or "\0" in name
                    or any(part in ("", ".", "..") for part in parts)):
                problems.append(f"unsafe path: {name!r}")
                continue
            mode = info.external_attr >> 16
            if info.is_dir() or not stat.S_ISREG(mode) or (mode & 0o7777) not in (0o644, 0o755):
                problems.append(f"not an ordinary 0644/0755 file: {name} ({oct(mode)})")
            if info.flag_bits & 0x1:
                problems.append(f"encrypted member: {name}")
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                problems.append(f"unsupported compression: {name}")
            if info.file_size > MAX_MEMBER:
                problems.append(f"member too large: {name}")
            total += info.file_size
            roots.add(parts[0])
            key = name.casefold()
            if key in folded and folded[key] != name:
                problems.append(f"case-folding collision: {folded[key]} / {name}")
            folded[key] = name
        if total > MAX_TOTAL:
            problems.append("archive expands beyond the size bound")
        if not problems:
            bad = stream.testzip()
            if bad is not None:
                problems.append(f"CRC mismatch: {bad}")
    if len(roots) != 1:
        problems.append(f"expected one root directory, found {sorted(roots)}")
    root = next(iter(roots)) if len(roots) == 1 else None
    if root is not None and any(name == root for name in names):
        problems.append("the root is a file")
    return problems, root


def members(archive: Path, root: str) -> dict:
    rows = {}
    with zipfile.ZipFile(archive) as stream:
        for info in stream.infolist():
            raw = stream.read(info)
            rows[info.filename[len(root) + 1:]] = {
                "bytes": len(raw), "sha256": digest(raw),
                "mode": oct((info.external_attr >> 16) & 0o777)}
    return rows


def differences(actual: dict, tested: dict, texts=None) -> dict:
    """Production differences fail; tracker-only differences are reported."""
    expected = {name: row for name, row in tested.items() if name not in EXCLUDED}
    production, tracker = [], []
    for name in sorted(set(actual) | set(expected)):
        before, after = expected.get(name), actual.get(name)
        if before == after:
            continue
        change = {"path": name,
                  "kind": "added" if before is None else "missing" if after is None
                  else "mode" if before["sha256"] == after["sha256"] else "content",
                  "tested": before, "delivered": after}
        if name in TRACKER and before is not None and after is not None \
                and before["mode"] == after["mode"]:
            if texts is not None and name in texts:
                old, new = texts[name]
                change["diff"] = list(difflib.unified_diff(
                    old.decode("utf-8", "replace").splitlines(),
                    new.decode("utf-8", "replace").splitlines(), "tested", "delivered",
                    lineterm="", n=0))[:400]
            tracker.append(change)
        else:
            production.append(change)
    forbidden_members = sorted(name for name in actual if forbidden(name) or name in EXCLUDED)
    return {"ok": not production and not forbidden_members, "production": production,
            "tracker_only": tracker, "forbidden": forbidden_members,
            "unchanged_production": len([n for n in expected if n not in TRACKER
                                         and expected[n] == actual.get(n)])}


def extract(archive: Path, root: str, destination: Path) -> Path:
    """Extract an inventory already checked by ``member_problems``."""
    if destination.exists():
        raise ValueError("extraction needs a new directory")
    destination.mkdir(parents=True)
    with zipfile.ZipFile(archive) as stream:
        for info in stream.infolist():
            target = destination.joinpath(*PurePosixPath(info.filename).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with stream.open(info) as source, target.open("xb") as output:
                while chunk := source.read(1 << 20):
                    output.write(chunk)
            target.chmod((info.external_attr >> 16) & 0o777)
    return destination / root


def tree(root: Path) -> dict:
    rows = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or (path.exists() and not (path.is_file() or path.is_dir())):
            rows[path.relative_to(root).as_posix()] = {"nonordinary": True}
        elif path.is_file():
            raw = path.read_bytes()
            rows[path.relative_to(root).as_posix()] = {
                "bytes": len(raw), "sha256": digest(raw), "mode": oct(path.stat().st_mode & 0o777)}
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--tested-inputs", type=Path, required=True,
                        help="inputs.json of the build whose tests passed")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-python", type=Path, required=True,
                        help="interpreter with build and setuptools>=77")
    parser.add_argument("--expected-sha256", help="independently recorded archive checksum")
    parser.add_argument("--queuetie", type=Path, default=DEFAULT_QUEUETIE)
    parser.add_argument("--complete", action="store_true",
                        help="also run the whole suite from the extraction")
    parser.add_argument("--timeout", type=float, default=43200.0)
    args = parser.parse_args()
    output = args.output_dir.absolute()
    if (not args.output_dir.is_absolute() or output.exists() or output == ROOT
            or ROOT in output.parents):
        parser.error("use a new absolute output directory outside the source tree")
    for name in ("SIGINT", "SIGQUIT"):  # As in tools/run_platform_row.py.
        if signal.getsignal(getattr(signal, name)) == signal.SIG_IGN:
            signal.signal(getattr(signal, name),
                          signal.default_int_handler if name == "SIGINT" else signal.SIG_DFL)
    archive = args.archive.resolve(strict=True)
    tested = json.loads(args.tested_inputs.read_text())
    output.mkdir(parents=True)
    report = {"schema": SCHEMA, "task": "20.03", "passed": False, "status": "incomplete",
              "archive": str(archive), "tested_inputs": str(args.tested_inputs.resolve()),
              "tested_inputs_sha256": digest(args.tested_inputs.read_bytes()),
              "python": sys.version, "steps": {}, "commands": []}
    env = {key: value for key, value in os.environ.items() if key in ("PATH", "LANG", "LC_ALL", "TMPDIR")}
    home = output / "home"
    home.mkdir()
    env.update(HOME=str(home), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=1) + "\n")

    def step(name, value):
        report["steps"][name] = value
        save()
        print(json.dumps({name: value.get("ok")}), flush=True)
        if not value.get("ok"):
            raise RuntimeError(f"{name} failed")

    def run(name, argv, cwd, extra=None, timeout=3600):
        command = {"name": name, "argv": [str(a) for a in argv], "cwd": str(cwd),
                   "log": name + ".log", "exit_status": None, "timed_out": False}
        report["commands"].append(command)
        save()
        try:
            with (output / command["log"]).open("wb") as log:
                command["exit_status"] = subprocess.run(
                    command["argv"], cwd=cwd, env={**env, **(extra or {})}, stdout=log,
                    stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            command["timed_out"] = True
        save()
        return command

    try:
        identity = {"bytes": archive.stat().st_size, "sha256": digest(archive.read_bytes())}
        line = checksum_line(archive)
        (output / (archive.name + ".sha256")).write_text(line)
        step("checksum", {"ok": args.expected_sha256 in (None, identity["sha256"]), **identity,
                          "expected": args.expected_sha256, "file": archive.name + ".sha256"})

        problems, root = member_problems(archive)
        step("member_safety", {"ok": not problems, "problems": problems, "root": root})

        delivered = members(archive, root)
        texts = {}
        with zipfile.ZipFile(archive) as stream:
            for name in TRACKER:
                tested_path = Path(args.tested_inputs).parent / "frozen" / root / name
                if f"{root}/{name}" in stream.namelist() and tested_path.is_file():
                    texts[name] = (tested_path.read_bytes(), stream.read(f"{root}/{name}"))
        diff = differences(delivered, tested, texts)
        (output / "differences.json").write_text(json.dumps(diff, indent=1) + "\n")
        step("differences", {**{k: v for k, v in diff.items() if k != "tracker_only"},
                             "tracker_only": [{k: v for k, v in change.items() if k != "diff"}
                                              for change in diff["tracker_only"]]})

        extracted = extract(archive, root, output / "extracted")
        before = tree(extracted)
        step("fresh_extraction", {"ok": before == delivered, "path": str(extracted),
                                  "files": len(before)})

        queuetie = args.queuetie
        if not (queuetie.is_file() and os.access(queuetie, os.X_OK)):
            step("queuetie_check", {"ok": False, "reason": f"Queuetie launcher unavailable: {queuetie}"})
        checked = run("queuetie-check", [queuetie, "--root", extracted, "check",
                                         "--strict-evidence", "--generated", "--json"], output)
        step("queuetie_check", {"ok": checked["exit_status"] == 0})

        arch = run("check-architecture", [args.build_python, "-B", "tools/check_architecture.py"],
                   extracted)
        step("architecture", {"ok": arch["exit_status"] == 0})

        journal = output / "artifact-events.jsonl"
        modules = [m for m in ARTIFACT_MODULES if (extracted / "tests" / f"{m}.py").is_file()]
        tested_modules = run("artifact-tests", [sys.executable, "-B", extracted / "tools/checks/worker.py",
                                                "--root", extracted, "--journal", journal, *modules],
                             extracted, {"PATH": os.environ.get("PATH", "")})
        summary = summarize(read_events(journal) if journal.exists() else [],
                            returncode=tested_modules["exit_status"],
                            timed_out=tested_modules["timed_out"])
        step("artifact_tests", {"ok": summary["passed"] and len(modules) == len(ARTIFACT_MODULES),
                                "modules": modules, "counts": summary["counts"],
                                "rejection_reasons": summary["rejection_reasons"]})

        artifacts = output / "artifacts"
        # Build from a copy: the backend writes build/ and egg-info beside its source.
        build_source = output / "build-source"
        shutil.copytree(extracted, build_source)
        built = run("build", [args.build_python, "-I", "-B", "-m", "build", "--no-isolation",
                              "--outdir", artifacts, build_source], output)
        wheels = sorted(artifacts.glob("*.whl")) if artifacts.is_dir() else []
        runtime = {name[len("src/"):]: row["sha256"] for name, row in delivered.items()
                   if name.startswith("src/ledgislate/")}
        version = root.split("-", 1)[1]
        wheel_issues = wheel_problems(wheels[0], runtime, version) if len(wheels) == 1 else ["no wheel"]
        step("build", {"ok": built["exit_status"] == 0 and not wheel_issues,
                       "problems": wheel_issues,
                       "artifacts": {p.name: digest(p.read_bytes()) for p in sorted(artifacts.glob("*"))}
                       if artifacts.is_dir() else {}})

        outside = output / "outside"
        outside.mkdir()
        venv = output / "venv"
        run("create-venv", [args.build_python, "-I", "-B", "-m", "venv", venv], outside)
        python = venv / "bin" / "python"
        installed = run("install-wheel", [python, "-I", "-B", "-m", "pip", "--isolated", "install",
                                          "--no-index", "--no-deps", "--no-compile", wheels[0]], outside)
        console = venv / "bin" / "ledgislate"
        smoke = [run("smoke-version", [console, "--version"], outside),
                 run("smoke-capabilities", [console, "capabilities", "--json"], outside)]
        version_line = (output / "smoke-version.log").read_text().strip()
        step("install_smoke", {"ok": installed["exit_status"] == 0
                               and all(c["exit_status"] == 0 for c in smoke)
                               and version_line == f"ledgislate {version}", "version": version_line})

        if args.complete:
            journal = output / "complete-events.jsonl"
            names = sorted(path.stem for path in (extracted / "tests").glob("test_*.py"))
            complete = run("complete-suite", [sys.executable, "-B", extracted / "tools/checks/worker.py",
                                              "--root", extracted, "--journal", journal, *names],
                           extracted, {"LEDGISLATE_INSTALLED_PYTHON": str(python),
                                       "PATH": os.environ.get("PATH", "")}, timeout=args.timeout)
            summary = summarize(read_events(journal) if journal.exists() else [],
                                returncode=complete["exit_status"], timed_out=complete["timed_out"])
            refusals = json.loads(subprocess.run(
                [sys.executable, "-B", "-c", "import json,sys; sys.path[:0]=['tests','src']\n"
                 "from platform_support import host_refusals; print(json.dumps(host_refusals()))"],
                cwd=extracted, capture_output=True, text=True, check=True).stdout)
            confirmed = {reason for reason, refusal in refusals.items() if refusal}
            declared = {row["id"] for row in summary["outcome_rows"]
                        if row.get("outcome") == "skipped" and row.get("details")
                        and all(d.get("detail") in confirmed for d in row["details"])}
            nonpassing = {k for k, v in summary["outcomes"].items() if v != "passed"}
            step("complete_suite", {"ok": bool(summary["discovered_ids"]) and nonpassing <= declared
                                    and summary["finished"] is not None and not summary["protocol_errors"]
                                    and set(summary["outcomes"]) == set(summary["discovered_ids"]),
                                    "counts": summary["counts"], "declared_unsupported": len(declared)})

        step("unchanged", {"ok": tree(extracted) == before and {
            "bytes": archive.stat().st_size, "sha256": digest(archive.read_bytes())} == identity})
        report.update(passed=True, status="passed")
    except Exception as error:
        report.update(passed=False, status="failed", error=f"{type(error).__name__}: {error}")
        (output / "error.log").write_text(traceback.format_exc())
    finally:
        save()
    print(json.dumps({"passed": report["passed"], "status": report["status"],
                      "error": report.get("error"), "report": str(output / "report.json")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
