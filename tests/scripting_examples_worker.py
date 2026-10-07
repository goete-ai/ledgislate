"""Run copied examples using only an installed public Python API and CLI.

The launcher copies this worker outside the checkout. Fixture creation uses
``ledgislate init`` and ``begin``; only the documented catalogue and policy
configuration are written by the fixture. Private ledger state is never edited.
All imported claims below are synthetic assertions, not observed test execution.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from ledgislate.api import v1 as api

GATES = ("review/diff", "test/integration", "test/unit")
EXAMPLES: Path
FORBIDDEN_ROOT: Path
COMMAND_LOG: Path | None = None
POLICY = """schema = 1
[inputs]
unknown_changes = "invalidate-required"
global_sets = []
[input_sets.source]
include = ["src/**"]
[input_sets.tests]
include = ["test/**"]
"""

# The example is unchanged. Only its public apply call is paused, so a real
# competing reset can publish after validation and before lock-time validation.
# A pipe handshake fixes the ordering; no timing assumptions or private hooks.
APPLY_BARRIER = textwrap.dedent("""
    import runpy, sys
    from ledgislate.api.v1 import Batch
    original_apply = Batch.apply
    def pause_before_public_apply(self, *, expected_preview=None):
        print("PUBLIC_APPLY_READY", flush=True)
        if sys.stdin.readline() != "continue\\n":
            raise RuntimeError("apply barrier was not released")
        return original_apply(self, expected_preview=expected_preview)
    Batch.apply = pause_before_public_apply
    sys.argv = sys.argv[1:]
    runpy.run_path(sys.argv[0], run_name="__main__")
""")


def catalogue(execution_only: bool = False) -> str:
    lines = ["# Installed example acceptance catalogue", "",
             "## Profile commit — Qualify the synthetic candidate", "",
             '<!-- profile: ' + json.dumps({"id": "commit", "action": "git.commit",
                                             "gates": list(GATES)}) + ' -->', ""]
    for gate in GATES:
        accepted = (["execution"] if execution_only and gate == "test/unit"
                    else ["message", "file"])
        lines += [f"- [ ] **{gate} — Synthetic example obligation**", "",
                  '<!-- gate: ' + json.dumps({"id": gate, "required": True,
                                              "requires": [], "after": [], "consumes": [],
                                              "inputs": {"mode": "candidate"},
                                              "evidence": {"accept": accepted}}) + ' -->', ""]
    return "\n".join(lines)


def tree_digest(root: Path) -> dict[str, tuple]:
    """Read-only snapshots used to prove queries and rejected previews write nothing."""
    result = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[relative] = ("symlink", os.readlink(path))
        elif path.is_file():
            result[relative] = ("file", path.stat().st_mode & 0o777,
                                hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            result[relative] = ("directory", path.stat().st_mode & 0o777)
    return result


class InstalledWorkflows(unittest.TestCase):
    def log_command(self, argv, expected, returncode, stdout, stderr, input_text=None):
        """Optional exact child-command receipts for the enclosing acceptance report."""
        if COMMAND_LOG is None:
            return
        def text(value):
            return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")
        stdout, stderr = text(stdout), text(stderr)
        row = {"scenario": self._testMethodName, "argv": argv,
               "cwd": str(self.caller), "expected_exit_status": expected,
               "exit_status": returncode,
               "stdout_sha256": hashlib.sha256(stdout.encode("utf-8")).hexdigest(),
               "stderr_sha256": hashlib.sha256(stderr.encode("utf-8")).hexdigest()}
        if stderr:
            row["stderr_excerpt"] = stderr[:600]
        if input_text is not None:
            encoded = input_text.encode("utf-8")
            row["stdin_sha256"] = hashlib.sha256(encoded).hexdigest()
            row["stdin_bytes"] = len(encoded)
        with COMMAND_LOG.open("a", encoding="utf-8") as log:
            log.write(json.dumps(row, ensure_ascii=True, separators=(",", ":")) + "\n")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="example scenario ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.state = self.base / "state"
        self.source = self.base / "source"
        (self.source / "src").mkdir(parents=True)
        (self.source / "test").mkdir()
        (self.source / "src/app.py").write_text("candidate fixture\n", encoding="utf-8")
        (self.source / "test/check.txt").write_text("test input fixture\n", encoding="utf-8")
        self.caller = self.base / "unrelated caller"
        self.caller.mkdir()
        self.env = {key: value for key, value in os.environ.items()
                    if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP", "TMP",
                               "LANG", "LC_ALL", "TZ")}
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.env["HOME"] = str(self.base / "empty home")
        Path(self.env["HOME"]).mkdir()
        self.cli("init")
        (self.state / "ledgislate.toml").write_text(POLICY, encoding="utf-8")
        self.qualification = self.begin("initial")
        self.ledger = api.Ledger.open(str(self.state))
        self.incoming = self.base / "incoming reports"
        self.incoming.mkdir()
        self.report_path = self.incoming / "report.json"
        self.report = self.report_for(self.snapshot())
        self.write_report(self.report)

    def cli(self, *arguments, expect: int = 0, input_text: str | None = None):
        argv = [sys.executable, "-I", "-B", "-m", "ledgislate", *map(str, arguments),
                "--state-root", str(self.state), "--json"]
        try:
            run = subprocess.run(argv, cwd=self.caller, env=self.env, input=input_text,
                                 capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as error:
            self.log_command(argv, expect, None, error.stdout, error.stderr, input_text)
            raise
        self.log_command(argv, expect, run.returncode, run.stdout, run.stderr, input_text)
        self.assertEqual(run.returncode, expect, (argv, run.stdout, run.stderr))
        self.assertNotIn("Traceback", run.stderr)
        return json.loads(run.stdout if run.returncode == 0 else run.stderr)

    def begin(self, request_id: str, *, execution_only: bool = False):
        path = self.base / f"catalogue-{request_id}.md"
        path.write_text(catalogue(execution_only), encoding="utf-8")
        return self.cli("begin", "--context", "none:temporary-examples", "--path",
                        self.source, "--include", "src", "--include", "test",
                        "--catalogue", path, "--profile", "commit", "--no-select",
                        "--request-id", f"begin-{request_id}")["result"]["qualification"]

    def snapshot(self, qualification: str | None = None):
        return self.ledger.qualification(qualification or self.qualification).snapshot()

    def report_for(self, snapshot):
        rows = []
        for gate in ("test/unit", "test/integration"):
            name = gate.replace("/", "-") + ".log"
            (self.incoming / name).write_text(
                f"Synthetic imported assertion for {gate}; not observed execution.\n",
                encoding="utf-8")
            rows.append({"gate_id": gate, "epoch": snapshot.gate(gate).epoch,
                         "ticket_id": f"external-ticket-{gate}", "outcome": "passed",
                         "summary": f"Synthetic external assertion for {gate}.",
                         "evidence": [{"kind": "file", "path": name}]})
        return {"schema": 1, "run_id": "synthetic-external-run", "fixture": True,
                "qualification_id": snapshot.id, "candidate_id": snapshot.candidate.id,
                "results": rows}

    def write_report(self, report):
        self.report_path.write_text(json.dumps(report, ensure_ascii=True), encoding="utf-8")

    def example_argv(self, name: str, *arguments):
        command = ([shutil.which("node"), str(EXAMPLES / name)] if name.endswith(".mjs")
                   else [sys.executable, "-I", "-B", str(EXAMPLES / name)])
        return [*command, "--state-root", str(self.state), *map(str, arguments)]

    def example(self, name: str, *arguments, expect: int = 0):
        before = tree_digest(self.caller)
        argv = self.example_argv(name, *arguments)
        try:
            run = subprocess.run(argv, cwd=self.caller, env=self.env,
                                 capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as error:
            self.log_command(argv, expect, None, error.stdout, error.stderr)
            raise
        self.log_command(argv, expect, run.returncode, run.stdout, run.stderr)
        self.assertEqual(run.returncode, expect, (argv, run.stdout, run.stderr))
        self.assertEqual(tree_digest(self.caller), before, "Example wrote in caller directory")
        self.assertNotIn("Traceback", run.stderr)
        if expect:
            self.assertEqual(run.stdout, "", "Rejected input emitted a success document")
            return json.loads(run.stderr)
        self.assertEqual(run.stderr, "")
        return json.loads(run.stdout)

    def import_args(self, request_id: str = "import-1", qualification: str | None = None):
        return ("--qualification", qualification or self.qualification,
                "--report", self.report_path, "--request-id", request_id)

    def reset_args(self, request_id: str = "reset-1", *, all_gates: bool = False):
        return ("--qualification", self.qualification, "--request-id", request_id,
                "--reason", "Repeat the exact selected obligations",
                *( ("--all",) if all_gates else ("--gate", "test/unit") ))

    def imported(self, request_id: str = "import-1"):
        preview = self.example("import_results.py", *self.import_args(request_id))
        applied = self.example("import_results.py", *self.import_args(request_id),
                               "--apply", "--expected-preview",
                               preview["preview"]["fingerprint"])
        self.assertEqual(applied["receipt"]["state"], "published")
        return preview, applied

    def test_public_installed_origin_and_no_checkout_imports(self):
        origin = Path(api.__file__).resolve()
        self.assertFalse(origin.is_relative_to(FORBIDDEN_ROOT), str(origin))
        self.assertIn("site-packages", origin.parts, f"Not a packaged installation: {origin}")
        self.assertFalse(Path.cwd().resolve().is_relative_to(FORBIDDEN_ROOT))
        for path in EXAMPLES.glob("*.py"):
            with self.subTest(script=path.name):
                source = path.read_text(encoding="utf-8")
                self.assertNotIn("sys.path", source)
                tree = ast.parse(source)
                imports = [node.module or "" for node in ast.walk(tree)
                           if isinstance(node, ast.ImportFrom)]
                imports += [alias.name for node in ast.walk(tree)
                            if isinstance(node, ast.Import) for alias in node.names]
                self.assertTrue(all(not name.startswith("ledgislate.") or
                                    name.startswith("ledgislate.api.v1") for name in imports),
                                imports)

    def test_import_preview_is_read_only_and_preserves_declared_identity(self):
        before = tree_digest(self.state)
        report_bytes = self.report_path.read_bytes()
        old = self.snapshot()
        output = self.example("import_results.py", *self.import_args())
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.report_path.read_bytes(), report_bytes)
        self.assertEqual(output["schema"], 1)
        request = output["request"]
        self.assertEqual(request["expected"][self.qualification],
                         old.expected(["test/unit", "test/integration"]))
        self.assertEqual(len(request["operations"]), 2)
        for declared, operation in zip(self.report["results"], request["operations"]):
            self.assertEqual(operation["op"], "record")
            self.assertEqual(operation["qualification"], self.qualification)
            self.assertEqual(operation["gate"], declared["gate_id"])
            self.assertEqual(operation["import"], {"run": self.report["run_id"],
                              "candidate": self.report["candidate_id"],
                              "epoch": declared["epoch"]})
            files = [item["file"] for item in operation["evidence"] if "file" in item]
            self.assertIn(str((self.incoming / declared["evidence"][0]["path"]).resolve()),
                          files)
            messages = [item["message"] for item in operation["evidence"] if "message" in item]
            self.assertEqual(messages, [report_bytes.decode("utf-8")])
            self.assertIn(declared["ticket_id"], messages[0])
            self.assertIn(declared["summary"], messages[0])
        self.assertFalse(output["preview"]["readiness"][0]["ready"])
        self.assertEqual(self.snapshot(), old)

    def test_import_applies_with_imported_provenance_and_replays_exact_request(self):
        preview, applied = self.imported()
        self.assertEqual(applied["request"], preview["request"])
        self.assertEqual(applied["receipt"]["fingerprint"], preview["preview"]["fingerprint"])
        after = self.snapshot()
        self.assertEqual(len(after.results), 2)
        self.assertEqual({r.provenance for r in after.results}, {"imported_report"})
        self.assertEqual({r.candidate for r in after.results}, {self.report["candidate_id"]})
        self.assertTrue(all(r.current and r.epoch == 0 for r in after.results))
        self.assertFalse(after.ready, "An unreported required review remains missing")
        history = [dict(row.facts) for row in
                   self.ledger.qualification(self.qualification).history() if row.kind == "result"]
        self.assertEqual({r["provenance"] for r in history}, {"imported_report"})
        self.assertNotIn("captured_execution", json.dumps(history))
        request_file = self.base / "reviewed-import-request.json"
        request_file.write_text(json.dumps(preview["request"]), encoding="utf-8")
        # Retry is the saved request, not a fresh snapshot reconstructed by a script.
        self.report_path.unlink()
        for path in self.incoming.glob("*.log"):
            path.unlink()
        replay = self.cli("apply", "--request", request_file)["result"]
        self.assertEqual(replay["state"], "replayed")
        self.assertEqual(replay["fingerprint"], applied["receipt"]["fingerprint"])
        self.assertEqual(replay["effects"], applied["receipt"]["effects"])
        self.assertEqual(self.snapshot(), after)

    def test_import_changed_file_after_review_requires_another_preview(self):
        output = self.example("import_results.py", *self.import_args())
        before = tree_digest(self.state)
        (self.incoming / self.report["results"][0]["evidence"][0]["path"]).write_text(
            "changed after review\n", encoding="utf-8")
        error = self.example("import_results.py", *self.import_args(), "--apply",
                             "--expected-preview", output["preview"]["fingerprint"], expect=2)
        self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.snapshot().results, ())

    def test_import_stale_candidate_and_epoch_are_refused(self):
        old = self.snapshot()
        report = copy.deepcopy(self.report)
        report["candidate_id"] = "cand_" + "0" * 32
        self.write_report(report)
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(), expect=2)
        self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(tree_digest(self.state), before)
        self.write_report(self.report)
        self.cli("reset", "--qualification", self.qualification, "--gate", "test/unit",
                 "--reason", "New epoch needs a new run", "--request-id", "epoch-change")
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(), expect=2)
        self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.snapshot().candidate, old.candidate)
        self.assertEqual(self.snapshot().results, ())

    def test_import_report_from_before_candidate_refresh_is_refused(self):
        output = self.example("import_results.py", *self.import_args())
        (self.source / "src/app.py").write_text("new candidate bytes\n", encoding="utf-8")
        self.cli("refresh", "--qualification", self.qualification, "--path", self.source,
                 "--include", "src", "--include", "test", "--request-id", "refresh-input")
        self.assertNotEqual(self.snapshot().candidate.id, self.report["candidate_id"])
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(), "--apply",
                             "--expected-preview", output["preview"]["fingerprint"], expect=2)
        self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.snapshot().results, ())

    def test_import_mixed_invalid_final_row_is_atomic_before_capture(self):
        report = copy.deepcopy(self.report)
        report["results"][-1]["gate_id"] = "no/such/gate"
        self.write_report(report)
        before = tree_digest(self.state)
        for extra in ((), ("--apply", "--expected-preview", "sha256:" + "0" * 64)):
            with self.subTest(mode="apply" if extra else "preview"):
                error = self.example("import_results.py", *self.import_args(), *extra, expect=2)
                self.assertEqual(error["error"]["code"], "invalid_request")
                self.assertEqual(tree_digest(self.state), before)
                self.assertEqual(self.snapshot().results, ())

    def test_import_unknown_malformed_and_untrusted_report_claims(self):
        mutations = [
            (("schema",), True), (("schema",), 2), (("force",), True),
            (("run_id",), " "), (("candidate_id",), " "),
            (("fixture",), "yes"), (("results",), []),
            (("results", 0, "epoch"), True), (("results", 0, "epoch"), -1),
            (("results", 0, "epoch"), "0"), (("results", 0, "epoch"), 0.0),
            (("results", 0, "ticket_id"), " "), (("results", 0, "outcome"), "ok"),
            (("results", 0, "evidence"), []),
            (("results", 0, "provenance"), "captured_execution"),
            (("provenance",), "captured_execution"),
            (("results", 0, "evidence", 0, "kind"), "execution"),
            (("results", 0, "evidence", 0, "trusted"), True),
        ]
        before = tree_digest(self.state)
        for path, value in mutations:
            with self.subTest(path=path, value=value):
                report = copy.deepcopy(self.report)
                target = report
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                self.write_report(report)
                error = self.example("import_results.py", *self.import_args(), expect=2)
                self.assertEqual(error["error"]["code"], "invalid_request")
                self.assertEqual(tree_digest(self.state), before)
        for field in ("run_id", "candidate_id", "qualification_id"):
            with self.subTest(missing=field):
                report = copy.deepcopy(self.report)
                del report[field]
                self.write_report(report)
                self.example("import_results.py", *self.import_args(), expect=2)
                self.assertEqual(tree_digest(self.state), before)
        duplicated = copy.deepcopy(self.report)
        duplicated["results"].append(copy.deepcopy(duplicated["results"][0]))
        self.write_report(duplicated)
        self.example("import_results.py", *self.import_args(), expect=2)
        self.assertEqual(tree_digest(self.state), before)
        # JSON duplicate keys must be rejected, not silently overwritten.
        raw = json.dumps(self.report)
        self.report_path.write_text(raw[:-1] + ', "run_id": "replacement-run"}', encoding="utf-8")
        self.example("import_results.py", *self.import_args(), expect=2)
        self.assertEqual(tree_digest(self.state), before)
        surrogate = copy.deepcopy(self.report)
        surrogate["run_id"] = "\ud800"
        invalid_json = {
            "invalid UTF-8": raw.encode("utf-8") + b"\xff",
            "NaN": raw.replace('"schema": 1', '"schema": NaN', 1).encode("utf-8"),
            "lone surrogate": json.dumps(surrogate, ensure_ascii=True).encode("utf-8"),
        }
        for name, data in invalid_json.items():
            with self.subTest(invalid_json=name):
                self.report_path.write_bytes(data)
                self.example("import_results.py", *self.import_args(), expect=2)
                self.assertEqual(tree_digest(self.state), before)

    def test_import_unknown_qualification_and_cross_case_report_refused(self):
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(
            qualification="qual_" + "0" * 32), expect=2)
        self.assertEqual(error["error"]["code"], "invalid_request")
        self.assertEqual(tree_digest(self.state), before)
        other = self.begin("other")
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(qualification=other), expect=2)
        self.assertEqual(error["error"]["code"], "invalid_request")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.snapshot(other).results, ())

    def test_missing_report_and_missing_evidence_are_explicit_errors(self):
        before = tree_digest(self.state)
        (self.incoming / self.report["results"][0]["evidence"][0]["path"]).unlink()
        error = self.example("import_results.py", *self.import_args(), expect=3)
        self.assertEqual(error["error"]["code"], "storage_failure")
        self.assertEqual(tree_digest(self.state), before)
        self.report_path.unlink()
        error = self.example("import_results.py", *self.import_args(), expect=3)
        self.assertEqual(error["error"]["code"], "storage_failure")
        self.assertEqual(tree_digest(self.state), before)

    def test_import_cannot_satisfy_execution_only_obligation(self):
        other = self.begin("execution-only", execution_only=True)
        self.write_report(self.report_for(self.snapshot(other)))
        before = tree_digest(self.state)
        error = self.example("import_results.py", *self.import_args(qualification=other), expect=2)
        self.assertEqual(error["error"]["code"], "invalid_request")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(self.snapshot(other).results, ())
        self.assertFalse(self.snapshot(other).gate("test/unit").ready)

    def test_python_selective_and_all_resets_with_reviewed_previews(self):
        self.imported()
        old = self.snapshot()
        before = tree_digest(self.state)
        preview = self.example("make_reset_batch.py", *self.reset_args())
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(preview["request"]["operations"][0]["gates"], ["test/unit"])
        self.assertEqual(preview["request"]["expected"][self.qualification],
                         old.expected(["test/unit"]))
        applied = self.example("make_reset_batch.py", *self.reset_args(), "--apply",
                               "--expected-preview", preview["preview"]["fingerprint"])
        self.assertEqual(applied["receipt"]["state"], "published")
        after = self.snapshot()
        self.assertEqual(after.gate("test/unit").epoch, 1)
        self.assertFalse(after.gate("test/unit").ready)
        self.assertEqual(after.gate("test/integration").epoch, 0)
        self.assertTrue(after.gate("test/integration").ready)
        self.assertEqual(len(after.results), len(old.results))
        all_args = self.reset_args("all-reset", all_gates=True)
        all_preview = self.example("make_reset_batch.py", *all_args)
        self.assertEqual(all_preview["request"]["operations"][0]["gates"], list(GATES))
        self.example("make_reset_batch.py", *all_args, "--apply", "--expected-preview",
                     all_preview["preview"]["fingerprint"])
        self.assertEqual({g.id: g.epoch for g in self.snapshot().gates},
                         {"test/unit": 2, "test/integration": 1, "review/diff": 1})

    def test_mutation_examples_refuse_unreviewed_apply_and_bad_targets(self):
        before = tree_digest(self.state)
        self.example("import_results.py", *self.import_args(), "--apply", expect=2)
        for name in ("make_reset_batch.py", "make_reset_batch.mjs"):
            with self.subTest(script=name):
                self.example(name, *self.reset_args(), "--apply", expect=2)
                for extra in (("--gate", "missing"), ("--gate", "test/unit")):
                    self.example(name, *self.reset_args(), *extra, expect=2)
                self.example(name, "--qualification", self.qualification, "--reason", "why",
                             "--request-id", "no-scope", expect=2)
                self.example(name, *self.reset_args(), "--all", expect=2)
        self.assertEqual(tree_digest(self.state), before)

    def test_scoped_selection_preserves_history_and_reports_whole_case_counts(self):
        self.imported()
        args = ("--qualification", self.qualification, "--gate", "test/unit")
        before = tree_digest(self.state)
        output = self.example("select_reports.py", *args)
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(output["scope"], "current")
        row = output["qualifications"][0]
        self.assertEqual(row["qualification"], self.qualification)
        self.assertEqual([gate["id"] for gate in row["gates"]], ["test/unit"])
        self.assertEqual([result["gate"] for result in row["results"]], ["test/unit"])
        self.assertEqual(row["counts"], {"gates_total": 3, "gates_selected": 1,
                          "results_total": 2, "results_current": 2, "results_selected": 1})
        self.assertFalse(row["ready"], "A scoped display must preserve whole-case readiness")
        self.cli("reset", "--qualification", self.qualification, "--gate", "test/unit",
                 "--reason", "retain imported history", "--request-id", "selection-reset")
        before = tree_digest(self.state)
        current = self.example("select_reports.py", *args)["qualifications"][0]
        historical = self.example("select_reports.py", *args, "--history")
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(current["results"], [])
        self.assertEqual(historical["scope"], "history")
        [result] = historical["qualifications"][0]["results"]
        self.assertEqual((result["epoch"], result["current"], result["provenance"]),
                         (0, False, "imported_report"))
        self.assertEqual(historical["qualifications"][0]["gates"][0]["epoch"], 1)
        self.assertEqual(current["counts"]["results_current"], 1)
        other = self.begin("selector-second")
        before = tree_digest(self.state)
        both = self.example("select_reports.py", *args, "--qualification", other)
        self.assertEqual([row["qualification"] for row in both["qualifications"]],
                         [self.qualification, other])
        self.assertEqual(tree_digest(self.state), before)
        for extra in (("--gate", "missing"), ("--gate", "test/unit"),
                      ("--qualification", self.qualification),
                      ("--qualification", "qual_" + "0" * 32)):
            with self.subTest(extra=extra):
                self.example("select_reports.py", *args, *extra, expect=2)
                self.assertEqual(tree_digest(self.state), before)

    def test_node_producer_matches_python_and_applies_through_installed_cli(self):
        args = self.reset_args("second-language")
        before = tree_digest(self.state)
        python = self.example("make_reset_batch.py", *args)
        javascript = self.example("make_reset_batch.mjs", *args)
        self.assertEqual(tree_digest(self.state), before)
        self.assertEqual(javascript["request"]["operations"], python["request"]["operations"])
        # The CLI resolver deliberately binds all gates for this second-language
        # producer. It retains that conservative read set for selective resets.
        self.assertEqual(javascript["request"]["expected"][self.qualification],
                         self.snapshot().expected(GATES))
        self.assertEqual(python["request"]["expected"][self.qualification],
                         self.snapshot().expected(["test/unit"]))
        self.assertEqual(javascript["preview"]["effects"], python["preview"]["effects"])
        self.assertEqual(javascript["preview"]["readiness"], python["preview"]["readiness"])
        cli_preview = self.cli("apply", "--request", "-", "--preview",
                               input_text=json.dumps(javascript["request"]))["result"]
        self.assertEqual(cli_preview["fingerprint"], javascript["preview"]["fingerprint"])
        applied = self.example("make_reset_batch.mjs", *args, "--apply", "--expected-preview",
                               javascript["preview"]["fingerprint"])
        self.assertEqual(applied["receipt"]["state"], "published")
        self.assertEqual(applied["receipt"]["fingerprint"], javascript["preview"]["fingerprint"])
        self.assertEqual(self.snapshot().gate("test/unit").epoch, 1)
        request_path = self.base / "javascript-request.json"
        request_path.write_text(json.dumps(javascript["request"]), encoding="utf-8")
        replay = self.cli("apply", "--request", request_path)["result"]
        self.assertEqual(replay["state"], "replayed")
        self.assertEqual(replay["fingerprint"], applied["receipt"]["fingerprint"])
        all_args = self.reset_args("node-all", all_gates=True)
        all_preview = self.example("make_reset_batch.mjs", *all_args)
        self.assertEqual(all_preview, self.example("make_reset_batch.py", *all_args))
        self.assertEqual(all_preview["request"]["operations"][0]["gates"], list(GATES))
        self.example("make_reset_batch.mjs", *all_args, "--apply", "--expected-preview",
                     all_preview["preview"]["fingerprint"])
        self.assertEqual({gate.id: gate.epoch for gate in self.snapshot().gates},
                         {"test/unit": 2, "test/integration": 1, "review/diff": 1})

    def test_reset_racing_reviewed_requests_are_refused_by_both_languages(self):
        for name in ("make_reset_batch.py", "make_reset_batch.mjs"):
            with self.subTest(script=name):
                args = self.reset_args("stale-" + name)
                preview = self.example(name, *args)
                self.cli("reset", "--qualification", self.qualification, "--gate", "test/unit",
                         "--reason", "Competing reset", "--request-id", "race-" + name)
                after_racer = self.snapshot()
                before = tree_digest(self.state)
                error = self.example(name, *args, "--apply", "--expected-preview",
                                     preview["preview"]["fingerprint"], expect=2)
                self.assertEqual(error["error"]["code"], "conflict")
                self.assertEqual(self.snapshot(), after_racer)
                self.assertEqual(tree_digest(self.state), before)

    def test_import_reset_race_after_validation_cannot_publish_or_relabel(self):
        preview = self.example("import_results.py", *self.import_args("import-race"))
        argv = [sys.executable, "-I", "-B", "-c", APPLY_BARRIER,
                str(EXAMPLES / "import_results.py"), "--state-root", str(self.state),
                *map(str, self.import_args("import-race")), "--apply", "--expected-preview",
                preview["preview"]["fingerprint"]]
        process = subprocess.Popen(argv, cwd=self.caller, env=self.env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        logged = False
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                self.assertTrue(selector.select(timeout=20), "Script never reached public apply")
                self.assertEqual(process.stdout.readline().strip(), "PUBLIC_APPLY_READY")
            self.cli("reset", "--qualification", self.qualification, "--gate", "test/unit",
                     "--reason", "Reset while importer waits to publish", "--request-id", "racer")
            after_racer = self.snapshot()
            after_history = self.ledger.qualification(self.qualification).history()
            stdout, stderr = process.communicate("continue\n", timeout=20)
            self.log_command(argv, 2, process.returncode, "PUBLIC_APPLY_READY\n" + stdout, stderr)
            logged = True
            self.assertEqual(process.returncode, 2, (stdout, stderr))
            self.assertEqual(stdout, "")
            self.assertNotIn("Traceback", stderr)
            self.assertEqual(json.loads(stderr)["error"]["code"], "conflict")
            self.assertEqual(self.snapshot(), after_racer)
            self.assertEqual(self.ledger.qualification(self.qualification).history(), after_history)
            self.assertEqual(after_racer.results, ())
            self.assertEqual(after_racer.gate("test/unit").epoch, 1)
            self.assertEqual(after_racer.gate("test/integration").epoch, 0)
        finally:
            if process.poll() is None:
                process.kill()
            stdout, stderr = process.communicate()
            if not logged:
                self.log_command(argv, 2, process.returncode, stdout, stderr)


def main():
    global EXAMPLES, FORBIDDEN_ROOT, COMMAND_LOG
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--forbidden-root", type=Path, required=True)
    parser.add_argument("--command-log", type=Path)
    args = parser.parse_args()
    EXAMPLES = args.examples.resolve()
    FORBIDDEN_ROOT = args.forbidden_root.resolve()
    COMMAND_LOG = args.command_log.resolve() if args.command_log else None
    print(json.dumps({"installed_api": str(Path(api.__file__).resolve()),
                      "python": sys.executable, "examples": str(EXAMPLES),
                      "example_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                         for path in sorted(EXAMPLES.iterdir())}}), flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(InstalledWorkflows)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
