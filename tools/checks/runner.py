"""Run a required unittest row over retained inputs in an isolated workspace.

The report is independent of the application being tested. An incomplete attempt
starts and remains nonpassing. This is cooperative verification, not a sandbox
for hostile test code or a durable Ledgislate publication implementation.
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

from .errors import InputChanged, ProtocolError, UnavailableEnvironment
from .isolation import capture_inputs, materialize_inputs, retain_inputs, TemporaryWorkspace
from .process import ManagedProcess, cleanup_registered_processes, run_process
from .reporting import read_events, summarize


HARNESS_ROOT = Path(__file__).resolve().parents[2]
TRACKER_FILES = ("TASKS.md", "TODO.md", "DONE.md", "task-state.json", "task-policy.json", "queuetie.toml")


def _write_report(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".pending")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
        stream.flush()
    os.replace(temporary, path)


def _tracker_identity(root: Path) -> dict:
    """Byte protection only: never interpret or recreate tracker semantics."""
    return {name: capture_inputs(root, (name,)) if (root / name).exists() or (root / name).is_symlink()
            else None for name in TRACKER_FILES}


def _compare(root: Path, paths: tuple[str, ...], expected: dict) -> dict:
    try:
        actual = capture_inputs(root, paths)
        return {"unchanged": actual == expected, "after": actual}
    except (OSError, RuntimeError, ValueError) as error:
        return {"unchanged": False, "error": f"{type(error).__name__}: {error}"}


def run_suite(source_root: Path, input_paths: tuple[str, ...], modules: tuple[str, ...],
              output_dir: Path, *, expected_ids: tuple[str, ...] | None = None,
              timeout: float = 120.0, prerequisites: tuple[str, ...] = ()) -> dict:
    """Retain and execute one complete required row; return its actual outcome.

    Selected directories are fully inventoried before/after, so newly added
    inputs count as drift. The harness itself is separately captured and frozen.
    A caller may bind an independent expected case inventory with expected_ids.
    Missing prerequisites are recorded as unavailable, never successful skips.
    """
    source_root = Path(source_root).resolve(strict=True)
    output_dir = Path(output_dir).resolve()
    if not source_root.is_dir() or not isinstance(input_paths, tuple) or not input_paths:
        raise ProtocolError("a source directory and nonempty tuple of input paths are required")
    if any(not isinstance(item, str) or not item.strip() for item in input_paths):
        raise ProtocolError("input paths must be nonblank strings")
    if not isinstance(modules, tuple) or any(not isinstance(item, str) or not item.strip() for item in modules):
        raise ProtocolError("modules must be a tuple of nonblank names")
    if not isinstance(prerequisites, tuple) or any(not isinstance(item, str) or not item for item in prerequisites):
        raise ProtocolError("prerequisites must be a tuple of command names")
    if expected_ids is not None and (not isinstance(expected_ids, tuple)
                                    or any(not isinstance(item, str) for item in expected_ids)):
        raise ProtocolError("expected IDs must be a tuple of strings")
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ProtocolError("timeout must be finite and positive")
    for name in input_paths:
        admitted = (source_root / name).resolve()
        if output_dir == admitted or (admitted.is_dir() and output_dir.is_relative_to(admitted)):
            raise ProtocolError("attempt output must be outside selected input trees")
    output_dir.mkdir(parents=True, exist_ok=False)
    report_path = output_dir / "report.json"
    report = {
        "schema": 1, "scope": "Isolated required unittest row; independent development evidence",
        "status": "running", "passed": False,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "request": {"source_root": str(source_root), "input_paths": input_paths,
                    "modules": modules, "expected_ids": expected_ids,
                    "timeout": timeout, "prerequisites": prerequisites},
        "environment": {"python": sys.version, "executable": sys.executable,
                        "platform": platform.platform(), "machine": platform.machine(),
                        "git": None},
        "controller": {"command": [sys.executable, *sys.argv], "cwd": str(Path.cwd())},
        "input_policy": "Complete selected trees; __pycache__ excluded and never materialized",
        "input_storage": "inputs/manifest.json and inputs/objects/<sha256>.input; harness-inputs uses the same layout",
        "limitations": ["Cooperative tests, not a hostile-code sandbox",
                        "No Git action qualification or durable ledger publication claim",
                        "Only the recorded interpreter/OS is executed"],
    }
    _write_report(report_path, report)
    inputs = harness_inputs = protected_before = None
    process = None
    unavailable = None
    execution_error = None
    interrupted = False
    worker_pid = None
    try:
        protected_before = _tracker_identity(source_root)
        report["protected_tracker_before"] = protected_before
        inputs = capture_inputs(source_root, input_paths)
        report["inputs"] = inputs
        _write_report(report_path, report)
        retain_inputs(source_root, inputs, output_dir / "inputs")
        harness_inputs = capture_inputs(HARNESS_ROOT, ("tools/checks",))
        report["harness_inputs"] = harness_inputs
        retain_inputs(HARNESS_ROOT, harness_inputs, output_dir / "harness-inputs")
        _write_report(report_path, report)
        with TemporaryWorkspace(source_root) as workspace:
            artifacts = output_dir / "artifacts"
            artifacts.mkdir()
            workspace.env["LEDGISLATE_CHECK_ARTIFACTS"] = str(artifacts)
            inherited_registry = os.environ.get("LEDGISLATE_PROCESS_REGISTRY")
            registry = Path(inherited_registry) if inherited_registry else output_dir / "process-registry"
            if not inherited_registry:
                registry.mkdir()
            workspace.env["LEDGISLATE_PROCESS_REGISTRY"] = str(registry)
            report["process_registry"] = {"path": str(registry), "root_controller": not bool(inherited_registry)}
            report["workspace"] = {name: str(getattr(workspace, name))
                                   for name in ("root", "workspace", "state", "home", "tmp")}
            materialize_inputs(output_dir / "inputs", inputs, workspace.workspace)
            frozen_harness = workspace.root / "harness"
            materialize_inputs(output_dir / "harness-inputs", harness_inputs, frozen_harness)
            try:
                report["prerequisites"] = []
                for command in prerequisites:
                    executable = shutil.which(command, path=workspace.env.get("PATH"))
                    report["prerequisites"].append({"command": command, "executable": executable})
                    if executable is None:
                        raise UnavailableEnvironment(f"required executable unavailable: {command}")
                git = shutil.which("git", path=workspace.env.get("PATH"))
                if git is not None:
                    version = run_process((git, "--version"), cwd=workspace.workspace,
                                          output_dir=output_dir / "git-version", env=workspace.env)
                    report["environment"]["git"] = {
                        **asdict(version),
                        "version": Path(version.stdout).read_text(encoding="utf-8", errors="replace").strip(),
                    }
                    if "git" in prerequisites and version.returncode != 0:
                        raise UnavailableEnvironment("required Git version probe failed")
                command = (sys.executable, "-I", "-S", "-B", str(frozen_harness / "tools/checks/worker.py"),
                           "--root", str(workspace.workspace), "--journal", str(output_dir / "events.jsonl"),
                           *modules)
                report["command"] = list(command)
                report["cwd"] = str(workspace.workspace)
                _write_report(report_path, report)
                with ManagedProcess(command, cwd=workspace.workspace, output_dir=output_dir / "process",
                                    env=workspace.env) as running:
                    worker_pid = running.process.pid
                    process = running.wait(timeout)
                report["process"] = asdict(process)
            finally:
                if not inherited_registry or worker_pid is not None:
                    report["process_cleanup"] = cleanup_registered_processes(
                        registry, owner_pid=worker_pid if inherited_registry else None)
                    if (report["process_cleanup"] and process is not None and process.returncode == 0
                            and not process.timed_out):
                        execution_error = "Worker left registered subprocesses active after reporting completion"
                report["workspace_inputs"] = _compare(workspace.workspace, input_paths, inputs)
                report["frozen_harness_inputs"] = _compare(frozen_harness, ("tools/checks",), harness_inputs)
    except UnavailableEnvironment as error:
        unavailable = str(error)
    except KeyboardInterrupt:
        interrupted = True
        execution_error = "Verification controller interrupted"
    except Exception as error:
        execution_error = f"{type(error).__name__}: {error}"
        (output_dir / "controller-error.log").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        if inputs is not None:
            report["source_inputs"] = _compare(source_root, input_paths, inputs)
        if harness_inputs is not None:
            report["source_harness_inputs"] = _compare(HARNESS_ROOT, ("tools/checks",), harness_inputs)
        try:
            after = _tracker_identity(source_root)
            report["protected_tracker_after"] = after
            report["tracker_unchanged"] = protected_before is not None and after == protected_before
        except (OSError, RuntimeError, ValueError) as error:
            report["tracker_unchanged"] = False
            report["tracker_check_error"] = str(error)
        unchanged = report["tracker_unchanged"] and all(report.get(key, {}).get("unchanged", False)
                    for key in ("source_inputs", "workspace_inputs", "source_harness_inputs", "frozen_harness_inputs"))
        report["inputs_unchanged"] = unchanged
        summary = summarize(read_events(output_dir / "events.jsonl"),
                            returncode=process.returncode if process else None,
                            expected_ids=expected_ids, inputs_unchanged=unchanged,
                            unavailable_reason=unavailable, timed_out=process.timed_out if process else False)
        report["tests"] = summary
        report["passed"] = summary["passed"] and execution_error is None and not interrupted
        report["status"] = "interrupted" if interrupted else "error" if execution_error else summary["status"]
        if execution_error is not None:
            report["controller_error"] = execution_error
        if unavailable is not None:
            report["unavailable_reason"] = unavailable
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        _write_report(report_path, report)
    return report
