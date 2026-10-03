"""Account for real foundation rows and retain their executable input bytes.

This development runner does not implement task tracking or ledger publication.
Native Queuetie prerequisites are checked separately before accepting the gate.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sys
import traceback

from tools.checks.errors import UnavailableEnvironment
from tools.checks.isolation import capture_inputs, materialize_inputs, retain_inputs, TemporaryWorkspace
from tools.checks.process import ManagedProcess, cleanup_registered_processes, run_process
from tools.checks.reporting import read_events, summarize
from tools.checks.runner import _compare, _tracker_identity, _write_report
from tools.foundations.build import build_distribution, identity
from tools.foundations.inventory import expected_ids, SOURCE_MODULES, INSTALLED_MODULES
from tools.run_domain_checks import MUTANTS


# Generated src/*.egg-info is build output, not a runtime/build source input.
INPUTS = ("src/ledgislate", "tests", "tools", "spec", "doc", "examples", "README.md", "MANIFEST.in",
          "pyproject.toml", "TASKS.md", "TODO.md", "DONE.md", "verification/README.md")


def run_row(root: Path, runtime_root: Path, python: Path, output: Path, *, mode: str,
            modules: tuple[str, ...], expected: tuple[str, ...], environment: dict,
            timeout: float = 600) -> dict:
    """Execute a frozen row, retaining all test/runtime inputs and every outcome."""
    output.mkdir(parents=True, exist_ok=False)
    report = {"passed": False, "mode": mode, "expected_ids": list(expected), "status": "running"}
    path = output / "report.json"
    _write_report(path, report)
    process = None
    root_before = runtime_before = None
    worker_pid = None
    inherited = environment.get("LEDGISLATE_PROCESS_REGISTRY")
    registry = Path(inherited) if inherited else output / "process-registry"
    if not inherited:
        registry.mkdir()
    try:
        if mode not in ("source", "installed") or not expected or len(set(expected)) != len(expected):
            raise ValueError("row requires a runtime mode and nonempty unique expected inventory")
        root_before = capture_inputs(root, (".",))
        retain_inputs(root, root_before, output / "inputs")
        runtime_before = capture_inputs(runtime_root, ("ledgislate",))
        retain_inputs(runtime_root, runtime_before, output / "runtime-inputs")
        artifacts = output / "artifacts"
        artifacts.mkdir()
        environment = {**environment, "LEDGISLATE_CHECK_ARTIFACTS": str(artifacts),
                       "LEDGISLATE_PROCESS_REGISTRY": str(registry)}
        command = (str(python), "-I", "-S", "-B", str(root / "tests/foundations_worker.py"),
                   "--root", str(root), "--journal", str(output / "events.jsonl"),
                   "--mode", mode, "--runtime-root", str(runtime_root),
                   "--identity-output", str(output / "runtime-identity.json"), *modules)
        report.update(command=list(command), cwd=str(root), runtime_root=str(runtime_root))
        _write_report(path, report)
        with ManagedProcess(command, cwd=root, output_dir=output / "process", env=environment) as running:
            worker_pid = running.process.pid
            process = running.wait(timeout)
        report["process"] = asdict(process)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        (output / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        try:
            report["cleanup"] = (cleanup_registered_processes(registry, owner_pid=worker_pid)
                                 if inherited and worker_pid is not None else
                                 [] if inherited else cleanup_registered_processes(registry))
        except Exception as error:
            report["cleanup"] = [{"error": f"{type(error).__name__}: {error}"}]
        report["root_inputs"] = _compare(root, (".",), root_before) if root_before else {"unchanged": False}
        report["runtime_inputs"] = _compare(runtime_root, ("ledgislate",), runtime_before) if runtime_before else {"unchanged": False}
        unchanged = report["root_inputs"]["unchanged"] and report["runtime_inputs"]["unchanged"]
        report["tests"] = summarize(read_events(output / "events.jsonl"),
            returncode=process.returncode if process else None, expected_ids=expected,
            inputs_unchanged=unchanged, timed_out=process.timed_out if process else False)
        try:
            runtime = json.loads((output / "runtime-identity.json").read_text(encoding="utf-8"))
            payload = {name: {key: row[key] for key in ("sha256", "bytes")}
                       for name, row in (runtime_before or {}).items() if row["type"] == "file"}
            report["runtime_verified"] = (not runtime.get("error") and bool(payload)
                and runtime.get("mode") == mode and runtime.get("runtime_root") == str(runtime_root)
                # CPython on macOS may report the resolved Homebrew launcher.
                # Compare executable identity, but never resolve the command:
                # its venv path controls installation/site initialization.
                and Path(runtime["executable"]).samefile(python)
                and process is not None and runtime.get("returncode") == process.returncode
                and runtime.get("passed") is (process.returncode == 0)
                and runtime.get("before") == runtime.get("after") == payload
                and bool(runtime.get("loaded_after"))
                and all(value["sha256"] == payload[value["relative_path"]]["sha256"]
                        for value in runtime["loaded_after"].values()))
        except (OSError, ValueError, KeyError, TypeError) as error:
            report["runtime_verified"] = False
            report["runtime_error"] = str(error)
        report["passed"] = bool(report["tests"]["passed"] and report["runtime_verified"]
                                and not report.get("error") and not report["cleanup"])
        report["status"] = "passed" if report["passed"] else "nonpassing"
        _write_report(path, report)
    return report


def detected_mutation(row: dict, witness: str) -> bool:
    """An exact completed assertion failure detects a mutant; errors do not."""
    tests = row.get("tests", {})
    return bool(row.get("runtime_verified") and not row.get("error") and not row.get("cleanup")
                and row.get("process", {}).get("returncode") == 1
                and not row.get("process", {}).get("timed_out")
                and row.get("root_inputs", {}).get("unchanged")
                and row.get("runtime_inputs", {}).get("unchanged")
                and (tests.get("finished") or {}).get("tests_run") == 1
                and (tests.get("finished") or {}).get("successful") is False
                and not tests.get("protocol_errors") and not tests.get("missing_ids")
                and not tests.get("unexpected_ids") and not tests.get("fixtures")
                and all(event.get("outcome") in ("passed", "failed") for event in tests.get("subtests", []))
                and tests.get("discovered_ids") == [witness]
                and tests.get("outcomes") == {witness: "failed"})


def qualify(report: dict) -> bool:
    """Every required row must exist and pass; an empty result never qualifies."""
    return bool(report.get("build", {}).get("ok")
        and report.get("build", {}).get("source_unchanged")
        and set(report.get("rows", {})) == {"source", "installed"}
        and all(row.get("passed") is True for row in report["rows"].values())
        and set(report.get("negative_controls", {})) == {mutation[0] for mutation in MUTANTS}
        and all(row.get("detected") is True for row in report["negative_controls"].values())
        and report.get("inputs_unchanged") is True and report.get("tracker_unchanged") is True
        and report.get("build_sources_hidden") is True
        and report.get("artifacts_unchanged") is True
        and not report.get("cleanup") and not report.get("error") and not report.get("unavailable"))


def run_gate(root: Path, output: Path, build_python: Path, *, timeout: float = 600) -> dict:
    root, output = root.resolve(strict=True), output.resolve()
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    for name in INPUTS:
        selected = (root / name).resolve()
        if output == selected or output.is_relative_to(selected):
            raise ValueError("attempt output must be outside selected inputs")
    output.mkdir(parents=True, exist_ok=False)
    report = {"schema": 1, "passed": False, "status": "running", "rows": {}, "negative_controls": {},
        "scope": "G00.1 executable foundation verification; task completion additionally requires native Queuetie prerequisites",
        "command": [sys.executable, *sys.argv], "cwd": str(Path.cwd()),
        "environment": {"python": sys.version, "executable": sys.executable,
                        "platform": platform.platform(), "machine": platform.machine()},
        "started_at": datetime.now(timezone.utc).isoformat(),
        "limitations": ["Only the recorded interpreter/OS is executed; release qualification remains pending",
            "Internal domain and fixture verifier; no public ledger operations, Git action, durable publication or retention lifecycle claim",
            "Cooperative tests and process registry, not hostile-code containment"]}
    path = output / "report.json"
    _write_report(path, report)
    original = protected = None
    old_registry = os.environ.get("LEDGISLATE_PROCESS_REGISTRY")
    registry = output / "process-registry"
    registry.mkdir()
    os.environ["LEDGISLATE_PROCESS_REGISTRY"] = str(registry)
    try:
        protected = _tracker_identity(root)
        original = capture_inputs(root, INPUTS)
        retain_inputs(root, original, output / "inputs")
        report["inputs"] = original
        report["tracker_before"] = protected
        _write_report(path, report)
        if root != Path(__file__).resolve().parents[2]:
            raise ValueError("run the gate tool from the checkout whose inputs are being qualified")
        if os.name != "posix":
            raise UnavailableEnvironment("foundation process-group and signal scenarios require POSIX")
        if not build_python.is_file() or not os.access(build_python, os.X_OK):
            raise UnavailableEnvironment(f"required external build interpreter unavailable: {build_python}")
        with TemporaryWorkspace(root) as workspace:
            workspace.env["LEDGISLATE_PROCESS_REGISTRY"] = str(registry)
            frozen = workspace.workspace
            materialize_inputs(output / "inputs", original, frozen)
            try:
                git = shutil.which("git", path=workspace.env.get("PATH"))
                if not git:
                    raise UnavailableEnvironment("foundational isolated Git witnesses require Git")
                result = run_process((git, "--version"), cwd=frozen, env=workspace.env,
                                     output_dir=output / "git-version")
                report["environment"]["git"] = asdict(result)
                if result.returncode:
                    raise UnavailableEnvironment("Git version probe failed")
                inventories = {"source": expected_ids(frozen, SOURCE_MODULES),
                               "installed": expected_ids(frozen, INSTALLED_MODULES)}
                report["expected_ids"] = inventories
                _write_report(path, report)
                report["rows"]["source"] = run_row(frozen, frozen / "src", Path(sys.executable),
                    output / "source", mode="source", modules=SOURCE_MODULES,
                    expected=inventories["source"], environment=workspace.env, timeout=timeout)
                _write_report(path, report)
                if not report["rows"]["source"]["passed"]:
                    raise RuntimeError("required source row did not pass")
                report["build"] = build_distribution(frozen, workspace.root / "build", output / "build", build_python)
                _write_report(path, report)
                installed_root = workspace.root / "installed-tests"
                nonruntime = capture_inputs(frozen, tuple(name for name in INPUTS if name != "src/ledgislate"))
                retain_inputs(frozen, nonruntime, output / "installed-test-inputs")
                materialize_inputs(output / "installed-test-inputs", nonruntime, installed_root)
                # Remove all temporary build/source package paths during installed execution.
                source_paths = [frozen / "src", Path(report["build"]["build_source"]) / "src",
                                Path(report["build"]["extracted_root"]) / "src"]
                moved = []
                try:
                    for number, source in enumerate(source_paths):
                        target = workspace.state / f"hidden-source-{number}"
                        source.rename(target)
                        moved.append((source, target))
                    report["build_sources_hidden"] = all(not source.exists() for source in source_paths)
                    report["hidden_paths"] = [str(source) for source in source_paths]
                    report["rows"]["installed"] = run_row(installed_root, Path(report["build"]["runtime_root"]),
                        Path(report["build"]["installed_python"]), output / "installed", mode="installed",
                        modules=INSTALLED_MODULES, expected=inventories["installed"],
                        environment=workspace.env, timeout=timeout)
                finally:
                    for source, target in reversed(moved):
                        target.rename(source)
                _write_report(path, report)
                if not report["rows"]["installed"]["passed"]:
                    raise RuntimeError("required installed row did not pass")
                names = ("src/ledgislate", "tools/checks", "tests/foundations_worker.py",
                         "tests/test_domain_contracts.py", "tests/test_domain_actions.py")
                mutation_inputs = capture_inputs(frozen, names)
                retain_inputs(frozen, mutation_inputs, output / "domain-inputs")
                for invariant, filename, anchor, replacement, witness in MUTANTS:
                    if report["rows"]["source"]["tests"]["outcomes"].get(witness) != "passed":
                        raise RuntimeError(f"negative control lacks a passing baseline: {witness}")
                    mutant = workspace.root / invariant
                    # Only executable inputs for the chosen domain witness are needed.
                    materialize_inputs(output / "domain-inputs", mutation_inputs, mutant)
                    target = mutant / filename
                    before = target.read_text(encoding="utf-8")
                    if before.count(anchor) != 1:
                        raise RuntimeError(f"mutation anchor is not unique: {invariant}")
                    target.write_text(before.replace(anchor, replacement), encoding="utf-8")
                    row = run_row(mutant, mutant / "src", Path(sys.executable), output / invariant,
                        mode="source", modules=(witness,), expected=(witness,), environment=workspace.env, timeout=timeout)
                    report["negative_controls"][invariant] = {"file": filename, "anchor": anchor,
                        "replacement": replacement, "mutated_input": identity(target), "witness": witness,
                        "detected": detected_mutation(row, witness), "report": str(output / invariant / "report.json")}
                    _write_report(path, report)
                    if not report["negative_controls"][invariant]["detected"]:
                        raise RuntimeError(f"negative control did not produce its intended assertion failure: {invariant}")
            finally:
                report["frozen_inputs"] = _compare(frozen, INPUTS, original)
    except UnavailableEnvironment as error:
        report["unavailable"] = str(error)
    except BaseException as error:
        report["error"] = f"{type(error).__name__}: {error}"
        (output / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        try:
            report["cleanup"] = cleanup_registered_processes(registry)
        except Exception as error:
            report["cleanup"] = [{"error": f"{type(error).__name__}: {error}"}]
        if old_registry is None:
            os.environ.pop("LEDGISLATE_PROCESS_REGISTRY", None)
        else:
            os.environ["LEDGISLATE_PROCESS_REGISTRY"] = old_registry
        report["source_inputs"] = _compare(root, INPUTS, original) if original else {"unchanged": False}
        report["inputs_unchanged"] = bool(report["source_inputs"]["unchanged"] and report.get("frozen_inputs", {}).get("unchanged"))
        report["tracker_after"] = _tracker_identity(root)
        report["tracker_unchanged"] = protected is not None and protected == report["tracker_after"]
        try:
            report["artifacts_unchanged"] = bool(report.get("build")) and all(
                identity(Path(report["build"][name]["path"])) == {
                    key: report["build"][name][key] for key in ("bytes", "sha256")}
                for name in ("sdist", "wheel"))
        except (OSError, KeyError) as error:
            report["artifacts_unchanged"] = False
            report["artifact_error"] = str(error)
        report["passed"] = qualify(report)
        report["status"] = "passed" if report["passed"] else "unavailable" if report.get("unavailable") else "nonpassing"
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        _write_report(path, report)
    return report
