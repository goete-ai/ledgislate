#!/usr/bin/env python3
"""G10.1: qualify explicit execution through source and installed public boundaries.

Retain a fresh attempt outside the checkout. Source regressions run from frozen
inputs with case journals; public rows use the same independent worker before
and after a real sdist -> extracted sdist -> wheel -> offline install. No tracker
transitions, inherited credentials, dependency updates or platform inference.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.checks.isolation import capture_inputs
from tools.checks.reporting import read_events
from tools.checks.runner import run_suite
from tools.execution_checks import accounting_controls, input_paths, require_source, source_modules


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    output.mkdir(parents=True)
    report = {"schema": 1, "task": "G10.1", "ok": False, "commands": [], "errors": [],
              "environment": {"python": sys.version, "executable": sys.executable,
                              "platform": platform.platform(),
                              "uid": os.geteuid() if hasattr(os, "geteuid") else None,
                              "gid": os.getegid() if hasattr(os, "getegid") else None},
              "limitations": ["Only this recorded OS/interpreter was executed.",
                  "Workspace endpoint observations are not continuous immutable isolation.",
                  "Imported reports remain declarations, not locally observed test executions."]}

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    save()
    paths = input_paths(ROOT)
    before = capture_inputs(ROOT, paths)
    report["inputs"] = before
    modules = source_modules(ROOT)
    report["source_modules"] = modules
    save()
    try:
        source = run_suite(ROOT, paths, modules, output / "source", timeout=1800,
                           prerequisites=("git",))
        report["source"] = {"report": "source/report.json", "passed": source["passed"],
                            "status": source["status"], "tests": source["tests"]}
        require_source(source, modules)
    except Exception as error:
        report["errors"].append("source: " + type(error).__name__ + ": " + str(error))
    save()

    home = output / "home"
    home.mkdir()
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "LANG": "C.UTF-8",
           "LC_ALL": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
           "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1"}
    row = {"name": "source-and-installed-public", "argv": [sys.executable, "-I", "-B",
            str(ROOT / "tools/run_execution_workflow_checks.py"), "--output-dir", str(output / "public")],
           "cwd": str(ROOT), "log": "public.log", "exit_status": None}
    report["commands"].append(row)
    save()
    try:
        with (output / row["log"]).open("w", encoding="utf-8") as stream:
            result = subprocess.run(row["argv"], cwd=ROOT, env=env, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=900)
        row["exit_status"] = result.returncode
        public = json.loads((output / "public/report.json").read_text(encoding="utf-8"))
        report["public"] = {"report": "public/report.json", "ok": public["ok"],
                            "sdist": public.get("sdist"), "wheel": public.get("wheel")}
        if result.returncode or not public["ok"]:
            raise ValueError("source/installed public row failed; see public/report.json and logs")
        report["accounting_negative_controls"] = accounting_controls(
            read_events(output / "public/installed-public.jsonl"), tuple(public["public_expected_ids"]))
    except Exception as error:
        report["errors"].append("public: " + type(error).__name__ + ": " + str(error))
    try:
        report["inputs_unchanged"] = capture_inputs(ROOT, paths) == before and input_paths(ROOT) == paths
        if not report["inputs_unchanged"]:
            raise ValueError("execution gate inputs changed during verification")
    except Exception as error:
        report["errors"].append("identity: " + type(error).__name__ + ": " + str(error))
    report["ok"] = not report["errors"]
    save()
    print(json.dumps({"task": "G10.1", "ok": report["ok"], "report": str(output / "report.json"),
                      "source_modules": len(modules), "errors": report["errors"]}), flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
