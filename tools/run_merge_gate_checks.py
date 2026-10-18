#!/usr/bin/env python3
"""G13.1: the branch and merge sequence gate, from source and from an installed wheel.

Runs the integrated gate module and every member's focused modules (13.01-13.05)
with real Git, first from the tested source tree, then from a wheel built from
the actual extracted sdist and installed offline outside every source tree. The
report retains the exact Git executable and version, every inner command, log,
interpreter, runtime identity and test inventory, including failed attempts.
Use a new absolute output directory outside this source tree. Private-run rows
need Linux execution capture; a run elsewhere reports them as failures.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_merge_gate", "test_integration_cases", "test_candidate_integration",
           "test_integration_results", "test_merge_wrapper", "test_ff_squash",
           "test_merge_requalification")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/test_git_commit_wrapper.py", "tests/test_git_commit_metadata.py",
    "tools/run_merge_gate_checks.py", "doc/merge-gate.md", "doc/merge-wrapper.md",
    "doc/integration-candidates.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G13.1", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
