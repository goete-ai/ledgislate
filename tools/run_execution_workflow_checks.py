#!/usr/bin/env python3
"""Task 10.05: build a real sdist/wheel and run isolated installed workflows.

Uses the already installed PEP-517 setuptools backend (>=77), stdlib venv and
its bundled pip. No network, dependency update, tracker transition or project
command with inherited credentials is performed. Retains build/test commands,
logs, input manifests and installed runtime identities in a new output directory.
"""
from __future__ import annotations

import argparse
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
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def manifest(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob("*.py")) if "__pycache__" not in p.parts}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(archive, directory):
    roots = set()
    with tarfile.open(archive) as source:
        for item in source:
            rel = PurePosixPath(item.name)
            if rel.is_absolute() or ".." in rel.parts or not rel.parts or not (item.isfile() or item.isdir()):
                raise ValueError("unsafe source distribution entry: " + item.name)
            roots.add(rel.parts[0])
            dest = directory.joinpath(*rel.parts)
            if item.isdir():
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with source.extractfile(item) as reader, dest.open("xb") as writer:
                    shutil.copyfileobj(reader, writer)
                dest.chmod(item.mode & 0o777)
    if len(roots) != 1:
        raise ValueError("source distribution must have exactly one root")
    return directory / roots.pop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output == ROOT or ROOT in output.parents or output.exists():
        parser.error("use a new output directory outside the source tree")
    output.mkdir(parents=True)
    artifacts, outside, home = output / "distributions", output / "outside", output / "home"
    for path in (artifacts, outside, home):
        path.mkdir()
    report = {"schema": 1, "task": "10.05", "ok": False, "commands": [],
              "environment": {"python": sys.version, "executable": sys.executable,
                              "platform": platform.platform()}, "source_root": str(ROOT)}
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1"}
    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    def run(name, argv, cwd):
        row = {"name": name, "argv": [str(a) for a in argv], "cwd": str(cwd),
               "log": name + ".log", "exit_status": None}
        report["commands"].append(row)
        print(json.dumps(row), flush=True)
        save()
        with (output / row["log"]).open("w") as log:
            result = subprocess.run(row["argv"], cwd=cwd, env=env, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=360)
        row["exit_status"] = result.returncode
        save()
        print(name + ": exit " + str(result.returncode), flush=True)
        if result.returncode:
            print((output / row["log"]).read_text(), flush=True)
            raise RuntimeError(name + " failed")
    try:
        report["setuptools"] = importlib.metadata.version("setuptools")
        if int(report["setuptools"].split(".")[0]) < 77:
            raise RuntimeError("the unchanged build requirement is setuptools>=77")
        expected = manifest(ROOT / "src" / "ledgislate")
        report["runtime_manifest"] = expected
        report["runtime_manifest_sha256"] = hashlib.sha256(json.dumps(expected, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()
        build_inputs = {p: sha(ROOT / p) for p in ("pyproject.toml", "MANIFEST.in",
                        "tests/execution_workflows_worker.py", "doc/execution-workflows.md")}
        report["build_inputs"] = build_inputs
        snapshot = output / "snapshot"
        shutil.copytree(ROOT, snapshot, ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "*.pyc", "*.egg-info", ".venv", "build", "dist"))
        run("build-sdist", [sys.executable, "-I", "-B", "-c",
            "from setuptools.build_meta import build_sdist; build_sdist(" + repr(str(artifacts)) + ")"], snapshot)
        sdist, = artifacts.glob("*.tar.gz")
        extracted = extract(sdist, output / "extracted")
        if manifest(extracted / "src" / "ledgislate") != expected:
            raise ValueError("sdist runtime differs from the tested source")
        for relative, identity in build_inputs.items():
            if sha(extracted / relative) != identity:
                raise ValueError("sdist omitted or changed " + relative)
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
                raise ValueError("wheel runtime differs from source")
            entry, = [name for name in names if name.endswith(".dist-info/entry_points.txt")]
            if "ledgislate = ledgislate.wiring:main" not in archive.read(entry).decode():
                raise ValueError("wheel does not expose the composition-root console script")
        report["sdist"] = {"path": str(sdist), "sha256": sha(sdist)}
        report["wheel"] = {"path": str(wheel), "sha256": sha(wheel)}
        venv = output / "venv"
        run("create-venv", [sys.executable, "-I", "-B", "-m", "venv", str(venv)], outside)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        console = python.with_name("ledgislate.exe" if os.name == "nt" else "ledgislate")
        run("install-wheel", [python, "-I", "-B", "-m", "pip", "--isolated", "install", "--no-index",
                              "--no-deps", str(wheel)], outside)
        (outside / "expected.json").write_text(json.dumps(expected))
        run("installed-identity", [python, "-I", "-B", "-c", '''import hashlib,json,pathlib,sys,ledgislate
root=pathlib.Path(ledgislate.__file__).resolve().parent
assert pathlib.Path(sys.prefix).resolve() in root.parents, (sys.prefix,str(root))
actual={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*.py'))}
assert actual==json.loads(pathlib.Path(sys.argv[1]).read_text()), 'installed runtime differs'
print(json.dumps({'module':str(root),'python':sys.executable,'files':len(actual),'verified':True}))''',
            outside / "expected.json"], outside)
        run("installed-console", [console, "version", "--json"], outside)
        worker = outside / "execution_workflows_worker.py"
        shutil.copy2(extracted / "tests" / worker.name, worker)
        run("installed-workflows", [python, "-I", "-B", worker, "-"], outside)
        print((output / "installed-workflows.log").read_text(), flush=True)
        if manifest(ROOT / "src" / "ledgislate") != expected or any(
                sha(ROOT / p) != identity for p, identity in build_inputs.items()):
            raise ValueError("tested source changed during verification")
        report["ok"] = True
        report["installed_python"] = str(python)
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        print(report["error"], file=sys.stderr)
    finally:
        save()
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
