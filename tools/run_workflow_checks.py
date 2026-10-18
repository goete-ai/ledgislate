#!/usr/bin/env python3
"""19.02: end-to-end workflows, from source and from an installed wheel.

Runs the end-to-end workflow module (the executed `doc/workflows.md` blocks,
two worktrees, whole batches with script/CLI agreement, reset races and
history after compaction), script/CLI equivalence, batch resets and CLI
recording. They run first from the tested source tree, then
from a wheel built from the actual extracted sdist and installed offline
outside every source tree. Execution capture and report import have their own
source-and-installed runner, `tools/run_execution_workflow_checks.py`, and
the copied examples run against an installed interpreter in
`tests/test_scripting_installed.py`. The report retains the exact Git
version, every inner command, log, interpreter, runtime identity and test
inventory, including failed attempts. Use a new absolute output directory
outside this source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

# test_batch_requests and test_scripting_equivalence_faults start the checkout's
# own source tree, so they run in the full suite; the faults also run installed
# in test_scripting_installed.
MODULES = ("test_end_to_end_workflows", "test_scripting_equivalence", "test_reset_batches",
           "test_cli_recording")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/scripting_equivalence.py", "tests/test_git_commit_wrapper.py",
    "tools/run_workflow_checks.py", "doc/workflows.md", "examples/README.md",
    "examples/MERGE-GATES.md",
    "examples/example-evidence/unit.json", "examples/example-evidence/integration/report.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="19.02", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
