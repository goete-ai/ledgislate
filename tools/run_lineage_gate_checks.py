#!/usr/bin/env python3
"""G15.1: the rewrite lineage sequence gate, from source and from an installed wheel.

Runs the integrated gate module and every member's focused modules (15.01-15.04)
with real Git and the owned post-rewrite forwarder, plus the affected hook and
branch-candidate regressions, first from the tested source tree, then from a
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

MODULES = ("test_lineage_gate", "test_domain_lineage", "test_rewrite_import",
           "test_rewrite_reuse", "test_rewrite_reconcile", "test_hooks_rewrite_checkout",
           "test_integration_cases", "test_candidate_integration", "test_merge_gate")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/test_hooks_install.py", "tests/test_git_commit_wrapper.py",
    "tests/test_merge_wrapper.py", "tests/test_ff_squash.py",
    "tools/run_lineage_gate_checks.py", "doc/lineage-gate.md", "doc/lineage.md",
    "doc/hooks.md", "doc/integration-candidates.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G15.1", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
