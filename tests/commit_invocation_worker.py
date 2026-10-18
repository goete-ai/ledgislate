"""Independent complete accounting for selected source/installed commit tests.

The caller copies tests outside source, supplies an absolute src path or '-' for
an installed runtime, and uses -I. Focused modules and fixture bytes are
unchanged; expected test names come from their AST, not from unittest discovery.
Without --module this runs the 12.01 selection; G12.1 names its full set.
"""
import argparse
import ast
import json
from pathlib import Path
import sys
import unittest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="absolute src directory, or - for installed")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--module", action="append", default=[],
                        help="test module to account for (repeatable)")
    args = parser.parse_args()
    tests = Path(__file__).resolve().parent
    if args.source != "-":
        if not Path(args.source).is_absolute():
            parser.error("source is an absolute path")
        sys.path.insert(0, args.source)
    else:
        if (tests.parent / "src").exists():
            parser.error("installed checks need tests outside the source tree")
    import ledgislate
    runtime = Path(ledgislate.__file__).resolve()
    expected_root = Path(sys.prefix).resolve() if args.source == "-" else Path(args.source).resolve()
    if not runtime.is_relative_to(expected_root):
        raise RuntimeError(f"unexpected runtime {runtime}; expected {expected_root}")
    modules = tuple(args.module) or ("test_candidate_invocation", "test_action_invocation")
    expected = []
    for name in modules:
        module = ast.parse((tests / (name + ".py")).read_text())
        for cls in module.body:
            if isinstance(cls, ast.ClassDef):
                expected.extend(name + "." + cls.name + "." + m.name for m in cls.body
                                if isinstance(m, ast.FunctionDef) and m.name.startswith("test_"))
    expected.sort()
    sys.path.insert(0, str(tests))
    suite = unittest.defaultTestLoader.loadTestsFromNames(modules)

    def ids(node):
        if isinstance(node, unittest.TestSuite):
            return [value for child in node for value in ids(child)]
        return [node.id()]

    discovered = sorted(ids(suite))
    if discovered != expected or not expected:
        raise RuntimeError(f"test inventory mismatch: {discovered!r} != {expected!r}")
    executed = []

    class RecordedResult(unittest.TextTestResult):
        def startTest(self, test):
            executed.append(test.id())
            super().startTest(test)

    result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
    ok = result.wasSuccessful() and not result.skipped and sorted(executed) == expected
    report = {"ok": ok, "runtime": str(runtime), "python": sys.executable,
              "expected_ids": expected, "discovered_ids": discovered, "executed_ids": executed,
              "tests_run": result.testsRun, "failures": [(t.id(), e) for t, e in result.failures],
              "errors": [(t.id(), e) for t, e in result.errors],
              "skipped": [(t.id(), reason) for t, reason in result.skipped]}
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"ok": ok, "tests": result.testsRun, "runtime": str(runtime)}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
