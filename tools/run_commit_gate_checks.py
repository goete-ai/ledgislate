#!/usr/bin/env python3
"""G12.1: the commit sequence gate, from source and from an installed wheel.

Runs the integrated gate module and every member's focused commit tests
(12.01-12.05) through the public CLI and wrapper processes with real Git:
first from the tested source tree, then from a wheel built from the actual
extracted sdist and installed offline, outside every source tree. The report
retains the exact Git executable and version, every inner command, log,
interpreter, runtime identity and test inventory, including failed attempts.
Use a new absolute output directory outside this source tree. This checks the
commit sequence only; it does not infer any other platform or sequence.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_commit_gate", "test_candidate_invocation", "test_action_invocation",
           "test_git_commit_wrapper", "test_git_commit_metadata", "test_git_commit_amend",
           "test_git_commit_races")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES[3:]) + (
    "tests/test_commit_gate.py", "tools/run_commit_gate_checks.py", "doc/commit-gate.md",
    "doc/commit-wrapper.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G12.1", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
