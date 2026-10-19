#!/usr/bin/env python3
"""G19.1: the release-acceptance gate, from source and from an installed wheel.

Runs the integrated acceptance sequence (one story through the public
boundary) and the members' modules that exercise the product: end-to-end
workflows (19.02), deterministic operation traces against the independent
model (19.01), the Git mode matrix (19.03), script/CLI equivalence and CLI
recording. They run first from the tested source tree, then from a wheel built
from the actual extracted sdist and installed offline outside every source
tree. The documentation and requirement-ownership audits (19.05, 19.01) read
the source tree itself and run from source; the abrupt-death matrix (19.04)
has its own maintained evidence. The report retains the exact Git version,
every inner command, log, interpreter, runtime identity and test inventory,
including failed attempts. Use a new absolute output directory outside this
source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_acceptance_gate", "test_end_to_end_workflows", "test_operation_traces",
           "test_git_mode_matrix", "test_scripting_equivalence", "test_cli_recording")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/scripting_equivalence.py", "tests/test_git_commit_wrapper.py",
    "tests/test_merge_wrapper.py", "tests/test_ff_squash.py", "tests/test_integration_cases.py",
    "tools/run_acceptance_gate_checks.py", "doc/acceptance-gate.md", "doc/workflows.md",
    "examples/MERGE-GATES.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G19.1", required=REQUIRED, modules=MODULES, timeout=7200)


if __name__ == "__main__":
    raise SystemExit(main())
