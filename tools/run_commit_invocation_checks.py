#!/usr/bin/env python3
"""12.01: source and installed invocation checks from an offline sdist/wheel.

No dependency updates, remote fetches, tracker writes, or inherited credentials.
Use a new absolute output directory outside this source tree. All inner command
arrays, working directories, outcomes, logs and source identities are retained.
This is the selected invocation-capture check, not the later commit sequence gate.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_execution_workflow_checks import extract, manifest, sha


REQUIRED = ("tests/commit_invocation_worker.py", "tests/test_candidate_invocation.py",
            "tests/test_action_invocation.py", "tests/test_candidate_discovery.py",
            "tests/test_storage_files.py", "tests/test_cli_recording.py", "tests/test_cli_workspace.py",
            "tools/run_commit_invocation_checks.py", "doc/commit-invocations.md", "MANIFEST.in",
            "pyproject.toml", "examples/GATES.md", "examples/ledgislate.toml")
MODULES = ("test_candidate_invocation", "test_action_invocation")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="12.01", required=REQUIRED, modules=MODULES)


def check(output: Path, *, task: str, required: tuple[str, ...], modules: tuple[str, ...],
          timeout: int = 600) -> int:
    """Run `modules` from the real source tree and from an installed wheel.

    The wheel is built from the actual extracted sdist and installed offline.
    Both runs use identical test bytes copied outside every source tree.
    """
    output.mkdir(parents=True)
    outside, home, artifacts = (output / part for part in ("outside", "home", "distributions"))
    for path in (outside, home, artifacts):
        path.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "PIP_NO_INDEX": "1",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1"}
    report = {"schema": 1, "task": task, "ok": False, "commands": [], "modules": list(modules),
              "source_root": str(ROOT), "environment": {"python": sys.version,
                "executable": sys.executable, "platform": platform.platform(),
                "uid": os.geteuid() if hasattr(os, "geteuid") else None}}

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")

    def run(name, argv, cwd):
        row = {"name": name, "argv": [str(a) for a in argv], "cwd": str(cwd),
               "log": name + ".log", "exit_status": None, "outcome": None}
        report["commands"].append(row)
        print(json.dumps(row), flush=True)
        save()
        try:
            with (output / row["log"]).open("wb") as log:
                process = subprocess.run(row["argv"], cwd=cwd, env=env, stdout=log,
                                         stderr=subprocess.STDOUT, timeout=timeout)
            row.update(exit_status=process.returncode,
                       outcome="passed" if process.returncode == 0 else "failed")
        except (OSError, subprocess.TimeoutExpired) as error:
            row.update(reason=str(error), outcome="error")
            raise
        finally:
            save()
        print(name + ": " + row["outcome"], flush=True)
        if row["outcome"] != "passed":
            print((output / row["log"]).read_text(errors="replace"), flush=True)
            raise RuntimeError(name + " failed")

    try:
        report["setuptools"] = importlib.metadata.version("setuptools")
        if int(report["setuptools"].split(".")[0]) < 77:
            raise RuntimeError("the unchanged build requirement is setuptools>=77")
        expected = manifest(ROOT / "src/ledgislate")
        report["runtime_manifest"] = expected
        report["runtime_manifest_sha256"] = hashlib.sha256(json.dumps(expected, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()
        test_inputs = {p.relative_to(ROOT).as_posix(): sha(p) for p in (ROOT / "tests").glob("*.py")}
        # The sdist must retain all focused tests and their fixture dependencies.
        inputs = {name: sha(ROOT / name) for name in required}
        report["build_inputs"] = inputs
        snapshot = output / "snapshot"
        shutil.copytree(ROOT, snapshot, ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "*.pyc", "*.egg-info", ".venv", "build", "dist"))
        shutil.copytree(snapshot / "tests", outside / "tests")
        shutil.copytree(snapshot / "examples", outside / "examples")
        shutil.copytree(snapshot / "doc", outside / "doc")  # Executed documentation (19.02).
        worker = outside / "tests/commit_invocation_worker.py"
        run("git-version", ["git", "--version"], outside)
        report["git"] = {"version": (output / "git-version.log").read_text().strip(),
                         "executable": os.path.realpath(shutil.which("git") or "git")}
        selection = [part for name in modules for part in ("--module", name)]
        run("source-invocations", [sys.executable, "-I", "-B", worker, str(snapshot / "src"),
            "--report", output / "source-tests.json", *selection], outside)
        run("build-sdist", [sys.executable, "-I", "-B", "-c",
            "from setuptools.build_meta import build_sdist; build_sdist(" + repr(str(artifacts)) + ")"], snapshot)
        sdist, = artifacts.glob("*.tar.gz")
        extracted = extract(sdist, output / "extracted")
        if manifest(extracted / "src/ledgislate") != expected:
            raise ValueError("sdist runtime differs from tested source")
        for name, identity in inputs.items():
            if sha(extracted / name) != identity:
                raise ValueError("sdist omitted or changed " + name)
        run("build-wheel", [sys.executable, "-I", "-B", "-c",
            "from setuptools.build_meta import build_wheel; build_wheel(" + repr(str(artifacts)) + ")"], extracted)
        wheel, = artifacts.glob("*.whl")
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise ValueError("duplicate wheel entries")
            actual = {name[len("ledgislate/"):]: hashlib.sha256(archive.read(name)).hexdigest()
                      for name in names if name.startswith("ledgislate/")}
            if actual != expected:
                raise ValueError("wheel runtime differs from tested source")
        report["sdist"] = {"path": str(sdist), "sha256": sha(sdist)}
        report["wheel"] = {"path": str(wheel), "sha256": sha(wheel)}
        venv = output / "venv"
        run("create-venv", [sys.executable, "-I", "-B", "-m", "venv", venv], outside)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run("install-wheel", [python, "-I", "-B", "-m", "pip", "--isolated", "install", "--no-index",
                              "--no-deps", wheel], outside)
        (outside / "expected.json").write_text(json.dumps(expected))
        run("installed-identity", [python, "-I", "-B", "-c", '''import hashlib,json,pathlib,sys,ledgislate
root=pathlib.Path(ledgislate.__file__).resolve().parent
assert pathlib.Path(sys.prefix).resolve() in root.parents, (sys.prefix,str(root))
actual={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*.py'))}
assert actual==json.loads(pathlib.Path(sys.argv[1]).read_text()), 'installed runtime differs'
print(json.dumps({'module':str(root),'python':sys.executable,'files':len(actual),'verified':True}))''',
            outside / "expected.json"], outside)
        console = python.with_name("ledgislate.exe" if os.name == "nt" else "ledgislate")
        run("installed-console", [console, "commit-modes", "--json"], outside)
        # Installed tests are copied from the actual sdist, outside both source
        # trees. Their ROOT/src insertion cannot resolve a source package here.
        shutil.rmtree(outside / "tests")
        shutil.copytree(extracted / "tests", outside / "tests")
        shutil.rmtree(outside / "examples")
        shutil.copytree(extracted / "examples", outside / "examples")
        for name, identity in inputs.items():
            if name.startswith(("tests/", "examples/")) and sha(outside / name) != identity:
                raise ValueError("installed check input differs: " + name)
        run("installed-invocations", [python, "-I", "-B", worker, "-",
            "--report", output / "installed-tests.json", *selection], outside)
        for name in ("source", "installed"):
            report[name + "_tests"] = json.loads((output / (name + "-tests.json")).read_text())
        if report["source_tests"]["expected_ids"] != report["installed_tests"]["expected_ids"]:
            raise ValueError("source/installed check inventories differ")
        if manifest(ROOT / "src/ledgislate") != expected or any(sha(ROOT / p) != v for p, v in inputs.items()):
            raise ValueError("tested source changed during verification")
        if test_inputs != {p.relative_to(ROOT).as_posix(): sha(p) for p in (ROOT / "tests").glob("*.py")}:
            raise ValueError("test inputs changed during verification")
        report["ok"] = True
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        print(report["error"], file=sys.stderr, flush=True)
    finally:
        save()
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
