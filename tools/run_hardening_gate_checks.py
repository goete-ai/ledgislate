#!/usr/bin/env python3
"""G18.1: the hardening gate, from source and from an installed wheel.

Runs the integrated gate module (every workflow as a real `ledgislate` process)
and every member's focused modules (18.01-18.04), plus the affected integrity,
diagnosis and CLI regressions, first from the tested source tree, then from a
wheel built from the actual extracted sdist and installed offline outside every
source tree. The report retains the exact Git executable and version, every
inner command, log, interpreter, runtime identity and test inventory, including
failed attempts. Use a new absolute output directory outside this source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_hardening_gate", "test_hostile_inputs", "test_storage_performance",
           "test_lock_ordering", "test_pure_reads", "test_storage_integrity",
           "test_storage_repair", "test_cli_inspection", "test_cli_recording")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/test_git_commit_wrapper.py", "tests/test_storage_files.py",
    "tools/run_hardening_gate_checks.py", "doc/hardening-gate.md", "doc/security.md",
    "doc/performance.md", "doc/storage-and-recovery.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G18.1", required=REQUIRED, modules=MODULES, timeout=5400)


if __name__ == "__main__":
    raise SystemExit(main())
