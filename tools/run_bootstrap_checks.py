#!/usr/bin/env python3
"""Verify task 00.01's source and isolated distribution, retaining each attempt.

This development check is not the planned runtime execution/reporting service.
Run with an interpreter containing build and setuptools; no Queuetie is imported.
"""
from __future__ import annotations

import argparse
import configparser
from datetime import datetime, timezone
from email.parser import BytesParser
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]

# Run discovery afresh for each environment; never reuse imported test modules.
SUITE_SCRIPT = r'''
import json, pathlib, sys, unittest
def flatten(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from flatten(test)
        else:
            yield test
suite = unittest.defaultTestLoader.discover(sys.argv[1], pattern='test_bootstrap.py')
ids = [test.id() for test in flatten(suite)]
class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.executed = []
        self.outcomes = []
    def startTest(self, test):
        self.executed.append(test.id())
        super().startTest(test)
    def record(self, test, outcome):
        self.outcomes.append({'id': test.id(), 'outcome': outcome})
    def addSuccess(self, test):
        super().addSuccess(test); self.record(test, 'passed')
    def addFailure(self, test, err):
        super().addFailure(test, err); self.record(test, 'failed')
    def addError(self, test, err):
        super().addError(test, err); self.record(test, 'error')
    def addSkip(self, test, reason):
        super().addSkip(test, reason); self.record(test, 'skipped')
    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err); self.record(test, 'expected_failure')
    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test); self.record(test, 'unexpected_success')
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err:
            self.record(test, 'subtest_failure')
result = unittest.TextTestRunner(verbosity=2, resultclass=Result).run(suite)
ok = (bool(ids) and len(ids) == len(set(ids)) and ids == result.executed
      and result.wasSuccessful() and len(result.outcomes) == len(ids)
      and all(row['outcome'] == 'passed' for row in result.outcomes))
pathlib.Path(sys.argv[2]).write_text(json.dumps({
    'ok': ok, 'discovered': ids, 'executed': result.executed,
    'outcomes': result.outcomes,
}, indent=2) + '\n', encoding='utf-8')
raise SystemExit(0 if ok else 1)
'''


def identity(path: Path) -> dict:
    data = path.read_bytes()
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def inputs() -> dict:
    paths = [ROOT/name for name in (
        "pyproject.toml", "MANIFEST.in", "README.md",
        "tests/test_bootstrap.py", "tests/bootstrap_probe.py",
        "tools/run_bootstrap_checks.py",
    )]
    paths += sorted((ROOT/"src").rglob("*.py"))
    paths += sorted((ROOT/"doc").glob("*.md"))
    return {str(path.relative_to(ROOT)): identity(path) for path in paths}


def extract_sdist(archive: Path, destination: Path) -> Path:
    """Extract only ordinary files/directories from our locally built sdist."""
    roots = set()
    with tarfile.open(archive) as source:
        for item in source:
            relative = PurePosixPath(item.name)
            if (relative.is_absolute() or ".." in relative.parts or not relative.parts
                    or not (item.isfile() or item.isdir())):
                raise ValueError(f"Unexpected sdist entry: {item.name!r}")
            roots.add(relative.parts[0])
            target = destination.joinpath(*relative.parts)
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(item) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    if len(roots) != 1:
        raise ValueError("Expected one source distribution root")
    return destination/roots.pop()


def verify_wheel(wheel: Path, source: Path, version: str) -> dict:
    expected = {path.relative_to(source/"src").as_posix(): path.read_bytes()
                for path in (source/"src/ledgislate").rglob("*.py")}
    metadata_dir = f"ledgislate-{version}.dist-info/"
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ValueError("Duplicate wheel entries")
        actual = {name for name in names if not name.startswith(metadata_dir)}
        if actual != set(expected):
            raise ValueError(f"Unexpected package payload: {actual ^ set(expected)}")
        for name, content in expected.items():
            if archive.read(name) != content:
                raise ValueError(f"Wheel source mismatch: {name}")
        metadata = BytesParser().parsebytes(archive.read(metadata_dir+"METADATA"))
        if (metadata["Name"] != "ledgislate" or metadata["Version"] != version
                or metadata["Requires-Python"] != ">=3.11"
                or metadata.get_all("Requires-Dist", [])):
            raise ValueError("Incorrect package metadata or runtime dependencies")
        entry_points = configparser.ConfigParser()
        entry_points.read_string(archive.read(metadata_dir+"entry_points.txt").decode())
        if dict(entry_points["console_scripts"]) != {"ledgislate": "ledgislate.cli:main"}:
            raise ValueError("Incorrect console entry point")
    return {"files": sorted(expected), "version": version,
            "requires_python": metadata["Requires-Python"], "runtime_dependencies": []}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists():
        parser.error("Use a new output directory to preserve previous attempts")
    output.mkdir(parents=True)
    report = {
        "schema": 1, "task": "00.01", "ok": False,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Bootstrap package and entry points; not ledger or platform qualification",
        "environment": {"python": sys.version, "executable": sys.executable,
                        "platform": platform.platform()},
        "commands": [],
        "not_executed": ["ledger services and Git actions", "release platform matrix",
                         "general runtime test-accounting service"],
    }
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("PYTHON")}
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    def run(name: str, command: list[str], cwd: Path, extra_env: dict | None = None):
        entry = {"name": name, "argv": command, "cwd": str(cwd)}
        report["commands"].append(entry)
        with (output/f"{name}.log").open("w", encoding="utf-8") as log:
            result = subprocess.run(command, cwd=cwd, env=environment | (extra_env or {}),
                                    stdout=log, stderr=subprocess.STDOUT, timeout=300)
        entry["returncode"] = result.returncode
        if result.returncode:
            raise RuntimeError(f"{name} failed; see {name}.log")

    try:
        report["inputs"] = inputs()
        report["build_tools"] = {name: importlib.metadata.version(name)
                                 for name in ("build", "setuptools", "pip", "packaging", "pyproject_hooks")}

        def check_inputs(tree: Path, hidden_source: Path | None = None):
            for name, expected in report["inputs"].items():
                path = (hidden_source/Path(name).relative_to("src")
                        if hidden_source is not None and name.startswith("src/") else tree/name)
                if identity(path) != expected:
                    raise ValueError(f"Test/build input changed: {tree.name}/{name}")

        with tempfile.TemporaryDirectory(prefix="ledgislate-package-") as directory:
            work = Path(directory)
            snapshot, artifacts, outside = work/"source", work/"artifacts", work/"outside"
            outside.mkdir()
            for name in report["inputs"]:
                target = snapshot/name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT/name, target)
                if identity(target) != report["inputs"][name]:
                    raise ValueError(f"Input changed while copying: {name}")

            def suite(name, python, source, test_root):
                run(name, [sys.executable, "-I", "-B", "-c", SUITE_SCRIPT,
                           str(test_root/"tests"), str(output/f"{name}.json")], outside,
                    {"LEDGISLATE_TEST_PYTHON": str(python), "LEDGISLATE_TEST_SOURCE": source})
                report[name] = json.loads((output/f"{name}.json").read_text())
                if not report[name]["ok"]:
                    raise RuntimeError(f"Incomplete {name} test accounting")

            suite("source-tests", sys.executable, str(snapshot/"src"), snapshot)
            check_inputs(snapshot)
            run("build-sdist", [sys.executable, "-I", "-B", "-m", "build", "--sdist",
                               "--no-isolation", "--outdir", str(artifacts), str(snapshot)], outside)
            check_inputs(snapshot)
            sdist, = artifacts.glob("*.tar.gz")
            report["sdist"] = {"filename": sdist.name, **identity(sdist)}
            extracted = extract_sdist(sdist, work/"extracted")
            check_inputs(extracted)
            run("build-wheel", [sys.executable, "-I", "-B", "-m", "build", "--wheel",
                               "--no-isolation", "--outdir", str(artifacts), str(extracted)], outside)
            check_inputs(extracted)
            wheel, = artifacts.glob("*.whl")
            # Read the expected version without importing the package under test.
            import ast
            version_tree = ast.parse((snapshot/"src/ledgislate/_version.py").read_text())
            version = ast.literal_eval(next(node.value for node in version_tree.body
                                            if isinstance(node, ast.Assign)))
            report["wheel"] = {"filename": wheel.name, **identity(wheel),
                               **verify_wheel(wheel, extracted, version)}
            installed = work/"installed"
            run("create-install-env", [sys.executable, "-I", "-B", "-m", "venv", str(installed)], outside)
            python = installed/"bin/python"
            run("install-wheel", [str(python), "-I", "-B", "-m", "pip", "--isolated",
                                  "install", "--no-index", "--no-deps", "--no-compile", str(wheel)], outside)
            # Hide both source packages to prove installed tests cannot fall back.
            (snapshot/"src").rename(work/"source-disabled")
            (extracted/"src").rename(work/"sdist-source-disabled")
            run("installed-identity", [str(python), "-I", "-B", "-c",
                "import importlib.metadata,json,ledgislate,sys;"
                "from ledgislate.api.v1 import runtime_info;"
                "info=runtime_info();"
                "assert ledgislate.__version__==importlib.metadata.version('ledgislate')==info.version;"
                "assert ledgislate.__file__.startswith(sys.prefix);"
                "assert importlib.metadata.requires('ledgislate') is None;"
                "print(json.dumps(dict(python=sys.version,executable=sys.executable,"
                "package_file=ledgislate.__file__,version=info.version,capabilities=info.capabilities)))"], outside)
            report["installed"] = json.loads((output/"installed-identity.log").read_text())
            suite("installed-tests", python, "", extracted)
            check_inputs(snapshot, work/"source-disabled")
            check_inputs(extracted, work/"sdist-source-disabled")
            report["build_and_test_inputs_unchanged"] = True
            report["ok"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        (output/"error.log").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        if "inputs" in report:
            try:
                report["inputs_unchanged"] = inputs() == report["inputs"]
            except OSError as exc:
                report["inputs_unchanged"] = False
                report["input_error"] = str(exc)
            report["ok"] = report["ok"] and report["inputs_unchanged"]
        (output/"result.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"ok": report["ok"], "output_dir": str(output), "error": report.get("error")}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
