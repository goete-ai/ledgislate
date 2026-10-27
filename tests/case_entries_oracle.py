"""Run test modules with every state root at storage format ENTRIES (31.01).

    python3 tests/case_entries_oracle.py test_cli_recording test_reset_epochs ...

Every root is treated as format `ENTRIES`, so every case write publishes a
schema-2 record. Each write is checked against the full-decode oracle: the
record and the new history files must rebuild exactly the schema-1 value the
write started from. Child processes apply the same patches through a
generated `usercustomize` whose directory is added to every child's
`PYTHONPATH`, even where a test builds the child's environment itself (as the
fault matrix does, with its own `sitecustomize`). Isolated children
(`python -I`) are not patched. Every checked write is logged; the run fails if
any write mismatched or if none was written.

The suites' own results need classifying, not just counting. Until 31.07,
`verify`, `diagnose`, `rebuild`, export, import and backups report schema-2
projections as an unknown schema, so tests that end with them fail at those
calls; a test that compares an isolated child's digests with its own fails
because the child stays at format 1. Any other difference from an ordinary run
is a defect of the layout.
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def enable(log: str) -> None:
    """Patch this interpreter: every root at format ENTRIES, every write checked."""
    sys.path[:0] = [str(ROOT / "src")]
    from ledgislate.storage import case_entries, format as formats
    original_version, original_encode = formats.storage_version, case_entries.encode

    def version(root, *, ops=formats._OS):
        return max(original_version(root, ops=ops), formats.ENTRIES)

    def encode(files, value, prior_value, prior):
        record = original_encode(files, value, prior_value, prior)
        from ledgislate.domain.identity import parse_canonical
        try:
            rebuilt = case_entries.rebuild(files, parse_canonical(record))
            problem = None if rebuilt == value else "rebuilt value differs"
        except Exception as error:  # Reported, never hidden.
            problem = f"{type(error).__name__}: {error}"
        with open(log, "a", encoding="utf-8") as out:
            out.write(json.dumps({"case": value.get("id"), "problem": problem}) + "\n")
        return record

    formats.CURRENT = formats.ENTRIES
    formats.storage_version = version
    case_entries.encode = encode


def main(modules: list[str]) -> int:
    work = Path(tempfile.mkdtemp(prefix="entries-oracle-"))
    log = work / "writes.jsonl"
    log.touch()
    (work / "usercustomize.py").write_text(
        f"import sys\nsys.path.insert(0, {str(ROOT / 'tests')!r})\n"
        f"import case_entries_oracle\ncase_entries_oracle.enable({str(log)!r})\n")
    def with_patches(environment):
        paths = [p for p in environment.get("PYTHONPATH", "").split(os.pathsep) if p]
        return {**environment, "PYTHONPATH": os.pathsep.join(paths + [str(work)])}

    os.environ.update(with_patches(os.environ))
    import subprocess
    original = subprocess.Popen.__init__

    def popen(process, *args, **kwargs):
        if kwargs.get("env") is not None:
            kwargs["env"] = with_patches(kwargs["env"])
        original(process, *args, **kwargs)

    subprocess.Popen.__init__ = popen
    enable(str(log))
    sys.path.insert(0, str(ROOT / "tests"))
    suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    problems = [row for row in rows if row["problem"]]
    print(json.dumps({"writes_checked": len(rows), "problems": problems[:20],
                      "problem_count": len(problems), "tests": result.testsRun,
                      "failures": [str(t) for t, _ in result.failures],
                      "errors": [str(t) for t, _ in result.errors]}, indent=1))
    return 1 if problems or not rows else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
