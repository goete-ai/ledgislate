#!/usr/bin/env python3
"""G14.1: the optional hooks sequence gate, from source and from an installed wheel.

Runs the integrated gate module and every member's focused modules (14.01-14.06)
with real Git and the installed forwarders, plus the affected wrapper and
rewrite regressions, first from the tested source tree, then from a wheel built
from the actual extracted sdist and installed offline outside every source
tree. The report retains the exact Git executable and version, every inner
command, log, interpreter, runtime identity and test inventory, including
failed attempts. Use a new absolute output directory outside this source tree.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.run_commit_invocation_checks import REQUIRED as INVOCATION_INPUTS, check

MODULES = ("test_hooks_gate", "test_hooks_install", "test_hooks_pre_commit",
           "test_hooks_post_commit", "test_hooks_merge", "test_hooks_reference_transaction",
           "test_hooks_rewrite_checkout", "test_git_commit_wrapper", "test_git_commit_races",
           "test_merge_wrapper", "test_rewrite_import")
REQUIRED = INVOCATION_INPUTS + tuple(f"tests/{name}.py" for name in MODULES) + (
    "tests/test_integration_cases.py", "tests/test_ff_squash.py",
    "tools/run_hooks_gate_checks.py", "doc/hooks-gate.md", "doc/hooks.md",
    "doc/commit-wrapper.md", "doc/merge-wrapper.md", "doc/lineage.md")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if output.exists() or output == ROOT or ROOT in output.parents:
        parser.error("use a new output directory outside the source tree")
    return check(output, task="G14.1", required=REQUIRED, modules=MODULES, timeout=3600)


if __name__ == "__main__":
    raise SystemExit(main())
