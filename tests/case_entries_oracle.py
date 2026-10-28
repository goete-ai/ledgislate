"""Run test modules with every state root at storage format ENTRIES (31.01).

    python3 tests/case_entries_oracle.py test_cli_recording test_reset_epochs ...

Every root is treated as format `ENTRIES`, so every case write publishes a
schema-2 record. Each write is checked against the full-decode oracle: the
record and the new history files must rebuild exactly the schema-1 value the
write started from. Child processes apply the same patches through a
generated `sitecustomize` whose directory is put first on every child's
`PYTHONPATH`, even where a test builds the child's environment itself; it then
runs the next `sitecustomize` on the path, such as the fault matrix's own.
(`usercustomize` would not do: a virtual environment never loads it.)
Isolated children (`python -I`) are not patched. Every checked write is
logged; the run fails if any write mismatched or if none was written.

The suites' own results need classifying, not just counting. Expected
differences from an ordinary run, all from the harness itself:

- a test that compares an isolated child's digests with its own fails,
  because the child stays at format 1;
- a test asserting that a child imports no storage module fails, because the
  generated `sitecustomize` imports storage.

Any other difference is a defect of the layout. (Before 31.07, `verify`,
`diagnose`, `rebuild`, export, import and backups also reported schema-2
projections as an unknown schema.)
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

    def encode(files, value, prior_value, prior, located=None, derived=None):
        record = original_encode(files, value, prior_value, prior, located, derived)
        from ledgislate.domain.identity import parse_canonical
        try:
            rebuilt = case_entries.rebuild(files, parse_canonical(record))
            problem = None if rebuilt == value else "rebuilt value differs"
            if problem is None:
                problem = current_differs(case_entries.current_value(
                    files, parse_canonical(record)), value,
                    parse_canonical(record).get("derived"))
        except Exception as error:  # Reported, never hidden.
            problem = f"{type(error).__name__}: {error}"
        with open(log, "a", encoding="utf-8") as out:
            out.write(json.dumps({"case": value.get("id"), "problem": problem}) + "\n")
        return record

    formats.CURRENT = formats.ENTRIES
    formats.storage_version = version
    case_entries.encode = encode


def current_differs(partial: dict | None, value: dict, derived: dict | None) -> str | None:
    """Whether the partial case of located rows assesses unlike the whole (31.08),
    or the record's kept derivations differ from the whole case's (31.09).

    Compared: readiness under two clocks and two evidence states, satisfaction,
    clearing captures, the weight limit report with its latest executions, the
    latest candidate and rules, the selected results' adoptions, and `status`'s
    gate revisions, expectation fields and weights.
    """
    if partial is None:
        return "no located rows"
    from dataclasses import asdict
    from ledgislate.domain.cases import CaseBook
    from ledgislate.domain.readiness import assess, clearing_captures
    from ledgislate.domain.weights import case_weight_limit, latest_executions
    from ledgislate.storage.cases import _decode_cases
    whole = _decode_cases(((value["id"], value),)).cases[0]
    part = _decode_cases(((value["id"], partial),)).cases[0]
    if clearing_captures(part) != clearing_captures(whole):
        return "clearing captures differ"
    withdrawn = {capture: "withdrawn" for capture in clearing_captures(whole)}
    for now in (0, 2 ** 40):
        for evidence in ({}, withdrawn):
            if (assess(CaseBook((part,)), part.id, now=now, evidence=evidence)
                    != assess(CaseBook((whole,)), whole.id, now=now, evidence=evidence)):
                return f"assessment differs (now={now}, evidence={bool(evidence)})"
    report = case_weight_limit(whole)
    if (asdict(case_weight_limit(part)), latest_executions(part, case_weight_limit(part))) != (
            asdict(report), latest_executions(whole, report)):
        return "weight limit report differs"
    if (part.candidates[-1:], part.rules[-1:]) != (whole.candidates[-1:], whole.rules[-1:]):
        return "latest candidate or rules differ"
    selected = {g.selected for g in whole.qualification.gates}
    if part.adoptions != tuple(a for a in whole.adoptions if a.result in selected):
        return "selected adoptions differ"
    from ledgislate.domain.current import summary
    if derived != summary(whole):
        return "kept status derivations differ"
    return None


def main(modules: list[str]) -> int:
    work = Path(tempfile.mkdtemp(prefix="entries-oracle-"))
    log = work / "writes.jsonl"
    log.touch()
    (work / "sitecustomize.py").write_text(
        "import importlib.machinery, importlib.util, os, sys\n"
        f"sys.path.insert(0, {str(ROOT / 'tests')!r})\n"
        f"import case_entries_oracle\ncase_entries_oracle.enable({str(log)!r})\n"
        "here = os.path.dirname(os.path.abspath(__file__))\n"
        "others = [p for p in sys.path if os.path.abspath(p or '.') != here]\n"
        "spec = importlib.machinery.PathFinder.find_spec('sitecustomize', others)\n"
        "if spec is not None:\n"
        "    spec.loader.exec_module(importlib.util.module_from_spec(spec))\n")

    def with_patches(environment):
        paths = [p for p in environment.get("PYTHONPATH", "").split(os.pathsep)
                 if p and p != str(work)]
        return {**environment, "PYTHONPATH": os.pathsep.join([str(work)] + paths)}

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
