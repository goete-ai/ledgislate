#!/usr/bin/env python3
"""G16.1: the staged retention sequence gate, from source and from an installed wheel.

Runs the integrated gate module and every member's focused modules (16.01-16.06)
with real Git, a wrapped commit and real processes (killed maintenance), plus the
affected evidence and hook regressions, first from the tested
source tree, then from a wheel built from the actual extracted sdist and installed
offline outside every source tree. The report retains the exact Git executable and
version, every inner command, log, interpreter, runtime identity and test
inventory, including failed attempts. Use a new absolute output directory outside
this source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_retention_gate", "test_domain_retention", "test_retention_reads",
           "test_retention_holds", "test_storage_representations", "test_retention_derivatives",
           "test_retention_deletion", "test_retention_maintenance", "test_evidence_inspection",
           "test_evidence_lifetimes", "test_evidence_references", "test_evidence_capture",
           "test_hooks_rewrite_checkout")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/test_git_commit_wrapper.py", "tests/test_hooks_install.py",
    "tools/run_retention_gate_checks.py", "doc/retention-gate.md", "doc/retention.md",
    "doc/evidence.md", "doc/storage-and-recovery.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G16.1", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
