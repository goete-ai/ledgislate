#!/usr/bin/env python3
"""Task 00.02's focused, retained domain and mutation checks (stdlib only).

This is development evidence tooling, not the future general isolation/reporting
service. Mutants run in disposable copies; source files and trackers are not edited.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("test_domain_contracts", "test_domain_fixtures", "test_domain_replay", "test_domain_actions")
CONTRACTS = "src/ledgislate/domain/contracts.py"
ACTIONS = "src/ledgislate/domain/actions.py"
TEST = "test_domain_contracts.DomainContracts."
ACTION_TEST = "test_domain_actions.ActionContracts."
# Single exact source mutations. Baseline test IDs must pass first; each mutant
# must then produce an assertion failure, not an import/error/skip/zero-test pass.
MUTANTS = (
    ("INV-01", CONTRACTS, "elif gate.projection.entries != result.projection.entries:", "elif False:",
     TEST + "test_candidate_identity_is_not_projection_equality"),
    ("INV-02", CONTRACTS, "elif result.epoch != gate.epoch:", "elif False:",
     TEST + "test_epoch_barrier_beats_equal_inputs"),
    ("INV-03", CONTRACTS, "results=qualification.results + (result,),",
     'results=qualification.results + (replace(result, candidate_id=qualification.candidate.id, origin="rewritten"),),',
     TEST + "test_record_preserves_identity_and_provenance"),
    ("INV-04", CONTRACTS, "elif gate.required and qualification.candidate.unknown_inputs:", "elif False:",
     TEST + "test_unknown_required_input_cannot_qualify"),
    ("INV-05", CONTRACTS,
     "consumed.get(parent) != Selection(parent, gates[parent].selected,\n                                                      gates[parent].epoch)",
     "False", TEST + "test_consumes_binds_exact_result_identity"),
    ("INV-06", CONTRACTS, "    if targets - {g.id for g in qualification.gates}:",
     '    object.__setattr__(qualification, "revision", qualification.revision + 1)\n'
     "    if targets - {g.id for g in qualification.gates}:",
     TEST + "test_atomic_reset_rejection_preserves_every_input"),
    ("INV-07", ACTIONS, "if not bound or not verification.matches:", "if False:",
     ACTION_TEST + "test_unverified_outcome_cannot_finalize"),
    ("INV-08", ACTIONS, "@dataclass(frozen=True, slots=True)\nclass FinalizedAction:",
     "@dataclass(frozen=False, slots=True)\nclass FinalizedAction:",
     ACTION_TEST + "test_frozen_receipt_preserves_original_result_and_qualification"),
    ("INV-09", CONTRACTS, "elif result.id in unavailable:", "elif False:",
     TEST + "test_missing_evidence_never_becomes_available_by_inspection"),
    ("INV-10", CONTRACTS, "    admitted = {g.id: g for g in qualification.gates}",
     '    object.__setattr__(qualification, "revision", qualification.revision + 1)\n'
     "    admitted = {g.id: g for g in qualification.gates}", TEST + "test_inspection_is_read_only"),
    ("INV-11", CONTRACTS, "decisions[g.id].ready for g in gates.values() if g.required",
     "decisions[g.id].ready for g in list(gates.values())[:-1] if g.required",
     TEST + "test_last_required_gate_cannot_be_dropped"),
    ("INV-12", CONTRACTS, "    admitted = {g.id: g for g in qualification.gates}",
     '    open(".git/HEAD")\n    admitted = {g.id: g for g in qualification.gates}',
     TEST + "test_domain_needs_no_git_or_local_files"),
)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def digest(path):
    raw = path.read_bytes()
    return {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}


def input_paths():
    paths = set(ROOT.glob("src/**/*.py")) | set(ROOT.glob("doc/*.md"))
    paths.update(ROOT / name for name in (
        "README.md", "pyproject.toml", "MANIFEST.in", "tools/run_domain_checks.py",
        "spec/invalidation-cases.json", "spec/reference_model.py",
        "tests/test_bootstrap.py", "tests/bootstrap_probe.py",
    ))
    paths.update(ROOT / "tests" / f"{module}.py" for module in MODULES)
    return sorted(path.relative_to(ROOT).as_posix() for path in paths)


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def worker(report_path, names):
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "src"), str(ROOT)]
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    discovered = [test.id() for test in flatten(suite)]
    outcomes = {}

    class Result(unittest.TextTestResult):
        def startTest(self, test):
            outcomes[test.id()] = "started"
            super().startTest(test)

        def addSuccess(self, test):
            outcomes[test.id()] = "passed"
            super().addSuccess(test)

        def addFailure(self, test, err):
            outcomes[test.id()] = "failed"
            super().addFailure(test, err)

        def addError(self, test, err):
            outcomes[test.id()] = "error"
            super().addError(test, err)

        def addSkip(self, test, reason):
            outcomes[test.id()] = "skipped"
            super().addSkip(test, reason)

        def addSubTest(self, test, subtest, err):
            if err is not None:
                outcomes[test.id()] = "failed" if issubclass(err[0], AssertionError) else "error"
            super().addSubTest(test, subtest, err)

    result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2, resultclass=Result).run(suite)
    complete = (bool(discovered) and len(discovered) == len(set(discovered))
                and set(discovered) == set(outcomes) and result.testsRun == len(discovered)
                and "started" not in outcomes.values())
    passed = complete and result.wasSuccessful() and set(outcomes.values()) == {"passed"}
    write_json(report_path, {
        "discovered_ids": discovered, "executed_outcomes": outcomes,
        "tests_run": result.testsRun, "failures": len(result.failures),
        "errors": len(result.errors), "skips": len(result.skipped),
        "complete": complete, "passed": passed,
    })
    return 0 if passed else 1


def run_row(checkout, output, names):
    output.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-B", "tools/run_domain_checks.py", "--worker",
               str((output / "tests.json").resolve()), *names]
    result = subprocess.run(command, cwd=checkout, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    (output / "output.log").write_text(result.stdout, encoding="utf-8")
    row = {"command": command, "cwd": str(checkout), "exit_code": result.returncode}
    report = output / "tests.json"
    if report.is_file():
        row.update(json.loads(report.read_text(encoding="utf-8")))
    write_json(output / "command.json", row)
    return row


def run(output):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    names = input_paths()
    manifest = {name: digest(ROOT / name) for name in names}
    snapshot = output / "inputs"
    for name in names:
        # Retained bytes are evidence, not live documents with relative links.
        target = snapshot / (name + ".input")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    report = {
        "scope": "Task 00.02 pure production domain contracts, synthetic admitted inputs and trusted verifier test port",
        "command": [sys.executable, *sys.argv],
        "python": sys.version, "executable": sys.executable,
        "platform": platform.platform(), "machine": platform.machine(),
        "inputs": manifest, "replay_seeds": [7, 41, 20261003], "steps_per_seed": 200,
        "input_storage": "inputs/<original relative path>.input (verbatim bytes)",
        "fixture_ids": [f"I{i:02d}" for i in range(1, 41)],
        "not_run": ["real Git/actions", "durable publication/recovery", "retention lifecycle",
                    "installed distribution acceptance", "other interpreter/platform rows"],
        "rows": {}, "negative_controls": {}, "passed": False,
    }
    report_path = output / "report.json"
    write_json(report_path, report)
    try:
        if {name: digest(snapshot / (name + ".input")) for name in names} != manifest:
            raise RuntimeError("inputs changed while snapshotting")
        with tempfile.TemporaryDirectory(prefix="ledgislate-domain-") as directory:
            checkout = Path(directory) / "checkout"
            for name in names:
                target = checkout / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((snapshot / (name + ".input")).read_bytes())
            for label, tests in (("domain", MODULES), ("bootstrap", ("test_bootstrap",))):
                row = run_row(checkout, output / label, tests)
                report["rows"][label] = row
                write_json(report_path, report)
                if row.get("exit_code") != 0 or not row.get("passed"):
                    raise RuntimeError(f"{label} baseline failed; see retained output")
            for invariant, name, original, mutant, test in MUTANTS:
                path = checkout / name
                text = (snapshot / (name + ".input")).read_text(encoding="utf-8")
                if text.count(original) != 1:
                    raise RuntimeError(f"{invariant}: mutation anchor is not unique")
                changed = text.replace(original, mutant, 1)
                location = output / "negative-controls" / invariant
                location.mkdir(parents=True)
                path.write_text(changed, encoding="utf-8")
                (location / Path(name).name).write_text(changed, encoding="utf-8")
                try:
                    row = run_row(checkout, location, (test,))
                    row["mutation"] = {"path": name, "before": original, "after": mutant,
                                       "mutated_input": digest(path)}
                    row["detected"] = (row.get("exit_code") == 1 and row.get("complete")
                                       and row.get("tests_run") == 1 and row.get("failures", 0) > 0
                                       and row.get("errors") == 0 and row.get("skips") == 0
                                       and row.get("executed_outcomes") == {test: "failed"})
                    report["negative_controls"][invariant] = row
                    write_json(report_path, report)
                    if not row["detected"]:
                        raise RuntimeError(f"{invariant}: negative control did not produce the required assertion failure")
                finally:
                    path.write_text(text, encoding="utf-8")
            if {name: digest(checkout / name) for name in names} != manifest:
                raise RuntimeError("tests changed their captured inputs")
        if input_paths() != names or {name: digest(ROOT / name) for name in names} != manifest:
            raise RuntimeError("source inputs changed during verification")
        report["unchanged_inputs"] = True
        report["passed"] = True
    except BaseException as error:
        report["failure"] = f"{type(error).__name__}: {error}"
        raise
    finally:
        write_json(report_path, report)
    print(f"Passed domain/bootstrap checks and 12 detected negative controls; evidence: {output}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("tests", nargs="*")
    args = parser.parse_args()
    if args.worker:
        return worker(args.worker, args.tests)
    if not args.output_dir or args.tests:
        parser.error("--output-dir is required; use a new directory per attempt")
    return run(args.output_dir)


if __name__ == "__main__":
    raise SystemExit(main())
