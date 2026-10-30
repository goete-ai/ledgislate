#!/usr/bin/env python3
"""20.02: build the source ZIP, sdist and wheel from frozen maintained inputs.

The maintained inputs are the checkout's tracked files (`git ls-files`). They
are copied once into a frozen tree outside the checkout; every artifact is built
from that copy:

1. a deterministic source ZIP, whose members must equal the distributed inputs
   byte for byte and mode for mode;
2. an sdist (`python -m build --sdist --no-isolation`), whose members must
   equal the same inputs, with only setuptools' generated metadata added;
3. a wheel built from the extracted sdist. It must carry exactly the runtime
   package and its metadata: no tests, tools, Queuetie, dependencies or
   license claim.

The wheel is installed offline (`pip --no-index --no-deps`) into a fresh venv
outside every source tree and smoke-tested there. Unless `--smoke-only`, the
complete test suite then runs from the extracted sdist, with
`LEDGISLATE_INSTALLED_PYTHON` naming that venv. The acceptance modules also run
against the installed wheel. The report retains every identity, command and
outcome; it passes only if every step passed and no input changed. Use a new
absolute output directory outside the checkout and a build interpreter with
`build` and `setuptools>=77`.
"""
from __future__ import annotations

import argparse
import ast
import base64
import configparser
import csv
from email.parser import BytesParser
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tomllib
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.checks.reporting import read_events, summarize
from tools.foundations.build import extract_sdist

SCHEMA = 1
# Maintained but deliberately not distributed: the local Codette agent-runner
# configuration (it names this machine's tool paths). Never tracker records.
EXCLUDED = frozenset({"codette.toml"})
# Never maintained inputs; their presence in any artifact is a defect.
FORBIDDEN_PARTS = frozenset({"__pycache__", "verification", ".git"})
FORBIDDEN_NAMES = frozenset({".task-lock", ".task-state.lock"})
FORBIDDEN_SUFFIXES = (".pyc", ".pyo")
# Every distribution must carry these maintained families.
REQUIRED_PREFIXES = ("src/ledgislate/", "tests/", "doc/", "spec/", "examples/", "tools/")
QUEUETIE_RECORDS = ("TASKS.md", "TODO.md", "DONE.md", "task-state.json",
                    "task-policy.json", "queuetie.toml")
# setuptools' sdist additions; nothing else may appear.
SDIST_GENERATED = ("PKG-INFO", "setup.cfg")
EGG_INFO = "src/ledgislate.egg-info/"
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
ACCEPTANCE = ("test_acceptance_gate", "test_end_to_end_workflows", "test_operation_traces",
              "test_git_mode_matrix", "test_scripting_equivalence", "test_cli_recording")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def forbidden(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return (bool(FORBIDDEN_PARTS.intersection(parts)) or parts[-1] in FORBIDDEN_NAMES
            or name.endswith(FORBIDDEN_SUFFIXES))


def row(path: Path) -> dict:
    raw = path.read_bytes()
    return {"bytes": len(raw), "sha256": digest(raw), "mode": oct(path.stat().st_mode & 0o777)}


def maintained(root: Path) -> dict[str, str]:
    """Tracked files and their Git modes; a tracked cache, lock or evidence file is refused.

    The mode is Git's (0644 or 0755), not the working tree's umask-dependent one.
    """
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z"], check=True,
                            capture_output=True).stdout.decode("utf-8")
    modes = {}
    for entry in filter(None, listed.split("\0")):
        meta, name = entry.split("\t", 1)
        mode = meta.split()[0]
        if mode not in ("100644", "100755"):
            raise ValueError(f"maintained input is not an ordinary file: {name} ({mode})")
        modes[name] = "0o755" if mode == "100755" else "0o644"
    names = sorted(modes)
    if any(forbidden(name) for name in names):
        raise ValueError("a cache, lock or evidence file is tracked: "
                         + ", ".join(name for name in names if forbidden(name)))
    for name in names:
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"maintained input is not an ordinary file: {name}")
    return {name: modes[name] for name in names}


def maintained_rows(root: Path, modes: dict) -> dict:
    return {name: {**row(root / name), "mode": mode} for name, mode in modes.items()}


def distributed(manifest: dict) -> dict:
    """The inputs every distribution must carry, with its required families checked."""
    chosen = {name: value for name, value in manifest.items() if name not in EXCLUDED}
    for prefix in REQUIRED_PREFIXES:
        if not any(name.startswith(prefix) for name in chosen):
            raise ValueError(f"maintained inputs lack the required family {prefix}")
    missing = [name for name in QUEUETIE_RECORDS if name not in chosen]
    if missing:
        raise ValueError("maintained inputs lack Queuetie records: " + ", ".join(missing))
    return chosen


def write_zip(source: Path, inputs: dict, prefix: str, target: Path) -> None:
    """Deterministic: sorted members, one fixed time, modes kept, no directories."""
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(inputs):
            info = zipfile.ZipInfo(f"{prefix}/{name}", date_time=ZIP_TIME)
            info.external_attr = (stat.S_IFREG | int(inputs[name]["mode"], 8)) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so the mode bits are meaningful.
            archive.writestr(info, (source / name).read_bytes())


def zip_members(archive: Path, prefix: str) -> dict:
    members = {}
    with zipfile.ZipFile(archive) as stream:
        for info in stream.infolist():
            name = info.filename
            mode = info.external_attr >> 16
            if (info.is_dir() or not name.startswith(prefix + "/") or name in members
                    or not stat.S_ISREG(mode)):
                raise ValueError(f"unexpected ZIP member: {name}")
            raw = stream.read(info)
            members[name[len(prefix) + 1:]] = {"bytes": len(raw), "sha256": digest(raw),
                                               "mode": oct(mode & 0o777)}
    return members


def sdist_members(archive: Path, prefix: str) -> dict:
    members = {}
    with tarfile.open(archive) as stream:
        for member in stream.getmembers():
            if member.isdir():
                continue
            if not member.isfile() or not member.name.startswith(prefix + "/"):
                raise ValueError(f"unexpected sdist member: {member.name}")
            raw = stream.extractfile(member).read()
            members[member.name[len(prefix) + 1:]] = {"bytes": len(raw), "sha256": digest(raw),
                                                      "mode": oct(member.mode & 0o777)}
    return members


def compare(kind: str, members: dict, inputs: dict, generated=lambda name: False) -> dict:
    """Equal bytes and modes for every input; only declared generated extras."""
    missing = sorted(set(inputs) - set(members))
    changed = sorted(name for name in set(inputs) & set(members) if members[name] != inputs[name])
    extra = sorted(name for name in set(members) - set(inputs) if not generated(name))
    bad = sorted(name for name in members if forbidden(name) or name in EXCLUDED)
    result = {"kind": kind, "members": len(members), "missing": missing, "changed": changed,
              "unexpected": extra, "forbidden": bad}
    result["ok"] = not (missing or changed or extra or bad)
    return result


def sdist_generated(name: str) -> bool:
    return name in SDIST_GENERATED or name.startswith(EGG_INFO)


def metadata_problems(raw: bytes, version: str) -> list[str]:
    """No dependency, no license claim, exact identity and supported Python."""
    metadata = BytesParser().parsebytes(raw)
    problems = []
    for key, value in (("Name", "ledgislate"), ("Version", version),
                       ("Requires-Python", ">=3.11")):
        if metadata.get_all(key) != [value]:
            problems.append(f"{key} is {metadata.get_all(key)!r}, not {value!r}")
    for key in ("Requires-Dist", "License", "License-Expression", "License-File"):
        if metadata.get_all(key):
            problems.append(f"declares {key}: {metadata.get_all(key)!r}")
    if any(value.startswith("License ::") for value in metadata.get_all("Classifier") or []):
        problems.append("declares a license classifier")
    return problems


def wheel_problems(wheel: Path, runtime: dict, version: str) -> list[str]:
    """Exactly the runtime package plus its dist-info, with a complete RECORD."""
    prefix = f"ledgislate-{version}.dist-info/"
    expected_meta = {prefix + name for name in
                     ("METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")}
    problems = []
    with zipfile.ZipFile(wheel) as stream:
        names = [info.filename for info in stream.infolist()]
        if len(names) != len(set(names)):
            problems.append("duplicate wheel members")
        payload = {name for name in names if not name.startswith(prefix)}
        if payload != set(runtime):
            problems.append(f"wheel payload differs from src/ledgislate: {sorted(payload ^ set(runtime))[:10]}")
        if set(names) - payload != expected_meta:
            problems.append(f"unexpected dist-info: {sorted((set(names) - payload) ^ expected_meta)}")
        for name in sorted(payload & set(runtime)):
            if digest(stream.read(name)) != runtime[name]:
                problems.append(f"wheel member differs from source: {name}")
        if prefix + "METADATA" in names:
            problems += metadata_problems(stream.read(prefix + "METADATA"), version)
        if prefix + "WHEEL" in names:
            meta = BytesParser().parsebytes(stream.read(prefix + "WHEEL"))
            if (meta.get_all("Root-Is-Purelib") != ["true"] or meta.get_all("Tag") != ["py3-none-any"]):
                problems.append("wheel is not pure Python py3-none-any")
        if prefix + "entry_points.txt" in names:
            points = configparser.ConfigParser(interpolation=None)
            points.read_string(stream.read(prefix + "entry_points.txt").decode())
            if points.sections() != ["console_scripts"] or dict(points["console_scripts"]) != {
                    "ledgislate": "ledgislate.wiring:main"}:
                problems.append("unexpected entry points")
        if prefix + "top_level.txt" in names and stream.read(prefix + "top_level.txt") != b"ledgislate\n":
            problems.append("unexpected top-level package")
        if prefix + "RECORD" in names:
            records = list(csv.reader(io.StringIO(stream.read(prefix + "RECORD").decode())))
            if {r[0] for r in records} != set(names):
                problems.append("RECORD does not cover the exact inventory")
            for name, hashed, size in records:
                if name == prefix + "RECORD" or name not in names:
                    continue
                raw = stream.read(name)
                expected = "sha256=" + base64.urlsafe_b64encode(
                    hashlib.sha256(raw).digest()).rstrip(b"=").decode()
                if hashed != expected or size != str(len(raw)):
                    problems.append(f"RECORD mismatch: {name}")
    return problems


def declaration_problems(pyproject: bytes) -> list[str]:
    data = tomllib.loads(pyproject.decode("utf-8"))
    problems = []
    if data.get("build-system", {}).get("requires") != ["setuptools>=77"]:
        problems.append(f"build requirements are {data.get('build-system', {}).get('requires')!r}")
    project = data.get("project", {})
    if project.get("dependencies") != []:
        problems.append(f"runtime dependencies are {project.get('dependencies')!r}")
    if project.get("optional-dependencies"):
        problems.append("optional dependencies are declared")
    if project.get("requires-python") != ">=3.11":
        problems.append(f"requires-python is {project.get('requires-python')!r}")
    for key in ("license", "license-files"):
        if key in project:
            problems.append(f"declares {key}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-python", type=Path, required=True,
                        help="interpreter with build and setuptools>=77")
    parser.add_argument("--source-root", type=Path, default=ROOT,
                        help="checkout to freeze, such as a detached release-tag worktree")
    parser.add_argument("--archive-only", action="store_true",
                        help="stop after the source ZIP (for a tracker-only closure rebuild "
                             "checked by tools/verify_archive.py); such a report never passes")
    parser.add_argument("--smoke-only", action="store_true",
                        help="skip the complete suites; such a report never passes")
    parser.add_argument("--timeout", type=float, default=43200.0)
    args = parser.parse_args()
    root = args.source_root.resolve()
    output = args.output_dir.absolute()
    if (not args.output_dir.is_absolute() or output.exists()
            or any(output == source or source in output.parents for source in (ROOT, root))):
        parser.error("use a new absolute output directory outside the source tree")
    for name in ("SIGINT", "SIGQUIT"):  # As in tools/run_platform_row.py.
        if signal.getsignal(getattr(signal, name)) == signal.SIG_IGN:
            signal.signal(getattr(signal, name),
                          signal.default_int_handler if name == "SIGINT" else signal.SIG_DFL)
    output.mkdir(parents=True)
    modes = maintained(root)
    names = sorted(modes)
    manifest = maintained_rows(root, modes)
    inputs = distributed(manifest)
    runtime = {name[len("src/"):]: value["sha256"] for name, value in inputs.items()
               if name.startswith("src/ledgislate/")}
    version = next(ast.literal_eval(node.value) for node in ast.parse(
        (root / "src/ledgislate/_version.py").read_text()).body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "__version__")
    prefix = f"ledgislate-{version}"
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
                          capture_output=True, text=True).stdout.strip() or None
    dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, check=True).stdout
    report = {"schema": SCHEMA, "task": "20.02", "passed": False, "status": "incomplete",
              "source_root": str(root), "head": head, "tracked_changes": bool(dirty),
              "build_driver": {"path": str(Path(__file__).resolve()), **row(Path(__file__))},
              "version": version, "maintained": len(manifest),
              "maintained_sha256": digest(json.dumps(manifest, sort_keys=True).encode()),
              "excluded_from_distributions": sorted(EXCLUDED & set(manifest)),
              "distributed": len(inputs), "python": sys.version, "build_python": str(args.build_python),
              "steps": {}, "commands": []}
    (output / "inputs.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    env = {key: value for key, value in os.environ.items()
           if key in ("PATH", "LANG", "LC_ALL", "TMPDIR")}
    home = output / "home"
    home.mkdir()
    env.update(HOME=str(home), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
               PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               LEDGISLATE_GIT_HISTORY=str(root))

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=1) + "\n")

    def step(name, value):
        report["steps"][name] = value
        save()
        print(json.dumps({name: value.get("ok", value)}, default=str)[:300], flush=True)
        if not value.get("ok"):
            raise RuntimeError(f"{name} failed")

    def run(name, argv, cwd, extra=None, timeout=1800):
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
        step("declarations", {"problems": declaration_problems((root / "pyproject.toml").read_bytes()),
                              "ok": not declaration_problems((root / "pyproject.toml").read_bytes())})
        frozen = output / "frozen" / prefix
        for name in names:
            (frozen / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, frozen / name)
            (frozen / name).chmod(int(modes[name], 8))
        step("frozen", {"ok": {name: row(frozen / name) for name in names} == manifest,
                        "path": str(frozen)})
        artifacts = output / "artifacts"
        artifacts.mkdir()
        source_zip = artifacts / f"{prefix}-source.zip"
        write_zip(frozen, inputs, prefix, source_zip)
        step("zip", {**compare("zip", zip_members(source_zip, prefix), inputs),
                     "path": str(source_zip), **row(source_zip)})

        if args.archive_only:
            report["status"] = "archive_only"
            save()
            print(json.dumps({"passed": False, "status": "archive_only", "archive": str(source_zip)}))
            return 1

        built = run("build-sdist", [args.build_python, "-I", "-B", "-m", "build", "--sdist",
                                    "--no-isolation", "--outdir", artifacts, frozen], output)
        sdists = sorted(artifacts.glob("*.tar.gz"))
        if built["exit_status"] != 0 or len(sdists) != 1:
            step("sdist", {"ok": False, "reason": "build failed; see build-sdist.log"})
        sdist = sdists[0]
        members = sdist_members(sdist, prefix)
        sdist_result = compare("sdist", members, inputs, sdist_generated)
        sdist_result["metadata_problems"] = metadata_problems(
            tarfile.open(sdist).extractfile(f"{prefix}/PKG-INFO").read(), version)
        sdist_result["ok"] = sdist_result["ok"] and not sdist_result["metadata_problems"]
        step("sdist", {**sdist_result, "path": str(sdist), **row(sdist),
                       "generated": sorted(name for name in members if sdist_generated(name))})

        extracted = extract_sdist(sdist, output / "extracted")
        built = run("build-wheel", [args.build_python, "-I", "-B", "-m", "build", "--wheel",
                                    "--no-isolation", "--outdir", artifacts, extracted], output)
        wheels = sorted(artifacts.glob("*.whl"))
        if built["exit_status"] != 0 or len(wheels) != 1:
            step("wheel", {"ok": False, "reason": "build failed; see build-wheel.log"})
        wheel = wheels[0]
        problems = wheel_problems(wheel, runtime, version)
        step("wheel", {"ok": not problems, "problems": problems, "path": str(wheel), **row(wheel)})

        outside = output / "outside"
        outside.mkdir()
        venv = output / "venv"
        run("create-venv", [args.build_python, "-I", "-B", "-m", "venv", venv], outside)
        python = venv / "bin" / "python"
        installed = run("install-wheel", [python, "-I", "-B", "-m", "pip", "--isolated", "install",
                                          "--no-index", "--no-deps", "--no-compile", wheel], outside)
        identity = run("installed-identity", [python, "-I", "-B", "-c", (
            "import hashlib,importlib.metadata,importlib.util,json,pathlib,sys,ledgislate\n"
            "root=pathlib.Path(ledgislate.__file__).resolve().parent\n"
            "assert pathlib.Path(sys.prefix).resolve() in root.parents, root\n"
            "assert importlib.metadata.requires('ledgislate') is None\n"
            "assert importlib.util.find_spec('queuetie') is None\n"
            "assert importlib.util.find_spec('tools') is None\n"
            "files={'ledgislate/'+p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()"
            " for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}\n"
            "print(json.dumps(files))")], outside)
        actual = json.loads((output / "installed-identity.log").read_text().splitlines()[-1]) \
            if identity["exit_status"] == 0 else None
        step("install", {"ok": installed["exit_status"] == 0 and actual == runtime,
                         "venv": str(venv), "files": len(actual or {})})

        console = venv / "bin" / "ledgislate"
        state = output / "smoke-state"
        smoke = [run("smoke-version", [console, "--version"], outside),
                 run("smoke-capabilities", [console, "capabilities", "--json"], outside),
                 run("smoke-init", [console, "init", "--state-root", state, "--json"], outside),
                 run("smoke-verify", [console, "verify", "--state-root", state, "--json"], outside)]
        version_line = (output / "smoke-version.log").read_text().strip()
        step("smoke", {"ok": all(c["exit_status"] == 0 for c in smoke)
                       and version_line == f"ledgislate {version}",
                       "version": version_line})

        if args.smoke_only:
            report["status"] = "smoke_only"
            save()
            print(json.dumps({"passed": False, "status": "smoke_only"}))
            return 1

        # The complete suite from the extracted sdist; its installed-distribution
        # tests use the venv holding this exact wheel.
        modules = sorted(path.stem for path in (extracted / "tests").glob("test_*.py"))
        journal = output / "complete-events.jsonl"
        complete = run("complete-suite", [sys.executable, "-B", extracted / "tools/checks/worker.py",
                                          "--root", extracted, "--journal", journal, *modules],
                       extracted, {"LEDGISLATE_INSTALLED_PYTHON": str(python), "HOME": str(home),
                                   "PATH": os.environ.get("PATH", "")}, timeout=args.timeout)
        summary = summarize(read_events(journal) if journal.exists() else [],
                            returncode=complete["exit_status"], timed_out=complete["timed_out"])
        nonpassing = {test: outcome for test, outcome in summary["outcomes"].items()
                      if outcome != "passed"}
        refusals = json.loads(subprocess.run(
            [sys.executable, "-B", "-c", "import json,sys; sys.path[:0]=['tests','src']\n"
             "from platform_support import host_refusals; print(json.dumps(host_refusals()))"],
            cwd=extracted, capture_output=True, text=True, check=True).stdout)
        confirmed = {reason for reason, refusal in refusals.items() if refusal}
        declared = {row["id"] for row in summary["outcome_rows"]
                    if row.get("outcome") == "skipped" and row.get("details")
                    and all(d.get("detail") in confirmed for d in row["details"])}
        step("complete_suite", {
            "ok": bool(summary["discovered_ids"]) and set(nonpassing) <= declared
                  and not summary["protocol_errors"] and summary["finished"] is not None
                  and not summary["timed_out"]
                  and set(summary["outcomes"]) == set(summary["discovered_ids"]),
            "discovered": len(summary["discovered_ids"]), "counts": summary["counts"],
            "declared_unsupported": sorted(declared), "host_refusals": refusals,
            "undeclared_nonpassing": {k: v for k, v in nonpassing.items() if k not in declared},
            "strict_pass": summary["passed"]})

        # The acceptance modules against the installed exact wheel.
        tests_copy = outside / "tests"
        shutil.copytree(extracted / "tests", tests_copy)
        shutil.copytree(extracted / "examples", outside / "examples")
        shutil.copytree(extracted / "doc", outside / "doc")
        selection = [part for name in ACCEPTANCE for part in ("--module", name)]
        accepted = run("installed-acceptance", [python, "-I", "-B", tests_copy / "commit_invocation_worker.py",
                                                "-", "--report", output / "installed-acceptance.json",
                                                *selection], outside, timeout=args.timeout)
        step("installed_acceptance", {"ok": accepted["exit_status"] == 0, "modules": list(ACCEPTANCE)})

        unchanged = (maintained_rows(root, maintained(root)) == manifest
                     and {name: row(frozen / name) for name in names} == manifest
                     and all(row(Path(report["steps"][kind]["path"])) == {
                         key: report["steps"][kind][key] for key in ("bytes", "sha256", "mode")}
                         for kind in ("zip", "sdist", "wheel")))
        step("unchanged", {"ok": unchanged})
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
