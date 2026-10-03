"""Private subprocess entry point for the independent test journal."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

# ``python -I`` omits the script directory. Only the harness's explicit directory
# is admitted here; the caller's PYTHONPATH is never used to find this module.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.checks.reporting import run_unittest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    # An empty request still produces an auditable zero-discovery journal.
    parser.add_argument("modules", nargs="*")
    args = parser.parse_args()
    return run_unittest(args.root, args.modules, args.journal)


if __name__ == "__main__":
    raise SystemExit(main())
