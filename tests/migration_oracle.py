"""Migrate every state root the given suites leave behind (31.02).

    python3 tests/migration_oracle.py test_cli_recording test_reset_epochs ...

Every root a test creates or admits is recorded. When the test finishes, and
before its temporary directories are removed, a copy of each root that
verifies clean is upgraded to storage format 2 and migrated with
`migrate_cases`. The copy must then verify clean, hold only schema-2 current
records, and decode to exactly the cases the original decodes to. Roots that
do not verify clean before migration (tests damage roots on purpose) or hold
no case are counted, not migrated. A summary is printed; the run fails on any
difference.
"""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from ledgislate.domain.identity import TypedID  # noqa: E402
from ledgislate.storage import cases as stored, files  # noqa: E402

SEEN: dict[str, Path] = {}
TALLY = {"migrated": 0, "unclean": 0, "empty": 0, "differences": []}


def _remember(function):
    def wrapper(*args, **kwargs):
        root = function(*args, **kwargs)
        SEEN.setdefault(str(root.path), root.path)
        return root
    return wrapper


def _check(path: Path, work: Path) -> None:
    from ledgislate.storage.integrity import verify
    from ledgislate.storage.migration import migrate_cases
    from ledgislate.storage.versions import upgrade
    from ledgislate.storage.publication import _manifest, read_root
    if not path.is_dir() or not (path / "root.json").exists():
        return
    try:
        original = files.admit_root(path)
        if not verify(original)["ok"]:
            TALLY["unclean"] += 1
            return
        before = stored.load_every_case(original)
    except Exception:
        TALLY["unclean"] += 1
        return
    if not before.cases:
        TALLY["empty"] += 1
        return
    copy = work / f"root-{len(list(work.iterdir()))}"
    shutil.copytree(path, copy, symlinks=True)
    try:
        root = files.admit_root(copy)
        upgrade(root, TypedID("operation", "1" * 32))
        migrate_cases(root, TypedID("operation", "2" * 32))
        stored._DECODED.clear()
        stored._RECORDS.clear()
        after = stored.load_every_case(root)
        manifest = _manifest(root, read_root(root), stored._OS)
        schemas = {json.loads((copy / "projections" / (t.split(":", 1)[1] + ".json"))
                              .read_bytes())["schema"] for t in manifest["projections"].values()}
        report = verify(root)
        problem = ("cases differ" if (after.cases, after.selected) != (before.cases, before.selected)
                   else f"schemas {sorted(schemas)}" if schemas != {2}
                   else "verify: " + json.dumps(report["problems"][:2]) if not report["ok"]
                   else None)
    except Exception as error:  # Reported, never hidden.
        problem = f"{type(error).__name__}: {error}"
    if problem:
        TALLY["differences"].append({"root": str(path), "problem": problem})
    else:
        TALLY["migrated"] += 1


def main(modules: list[str]) -> int:
    work = Path(tempfile.mkdtemp(prefix="migration-oracle-"))
    files.create_root = _remember(files.create_root)
    files.admit_root = _remember(files.admit_root)
    original = unittest.TestCase.doCleanups

    def cleanups(test):
        for path in list(SEEN.values()):
            _check(path, work)
        SEEN.clear()
        return original(test)

    unittest.TestCase.doCleanups = cleanups
    suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    shutil.rmtree(work, ignore_errors=True)
    print(json.dumps({**TALLY, "differences": TALLY["differences"][:20],
                      "difference_count": len(TALLY["differences"]),
                      "tests": result.testsRun,
                      "failures": [str(t) for t, _ in result.failures + result.errors]},
                     indent=1))
    return 1 if TALLY["differences"] or not TALLY["migrated"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
