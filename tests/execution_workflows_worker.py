"""Independent task 10.05 public-boundary scenarios, source or installed.

Invoke with an absolute src directory, or '-' for installed imports. All state,
repositories, execution destinations and sentinels are outside the checkout.
Only the versioned public API and CLI are used; report bytes and expected digests
are authored independently of the production report serializer.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import FrozenInstanceError
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

SOURCE = sys.argv.pop(1)
if SOURCE != "-":
    sys.path.insert(0, SOURCE)
from ledgislate.api import v1 as api
import ledgislate

CLI = ([str(Path(sys.executable).with_name("ledgislate"))] if SOURCE == "-" else
       [sys.executable, "-I", "-B", "-c",
        "import sys; sys.path.insert(0, sys.argv.pop(1)); "
        "from ledgislate.wiring import main; raise SystemExit(main())", SOURCE])
PLAN = {"inventory_complete": True, "shards": [{"id": "suite",
        "expected": [["linux", "suite.test_first"], ["linux", "suite.test_second"]]}]}
POLICY = '''schema = 1
[inputs]
unknown_changes = "invalidate-required"
[input_sets.source]
include = ["src/**"]
[input_sets.unit]
include = ["test/unit/**"]
[input_sets.integration]
include = ["test/integration/**"]
'''


def catalogue():
    ids = ("test/unit", "test/integration", "report/generic", "review/diff")
    text = '## Profile commit — Commit checks\n\n<!-- profile: ' + json.dumps(
        {"id": "commit", "action": "git.commit", "gates": list(ids)}) + ' -->\n\n'
    for name in ids:
        fields = {"id": name, "required": True, "inputs": {"mode": "candidate"},
                  "evidence": {"accept": ["file", "execution"]}}
        if name.startswith("test/"):
            fields["inputs"] = {"mode": "declared", "sets": ["source", name.split("/")[1]]}
            fields["evidence"]["execution"] = "exit_zero"
        if name == "report/generic":
            fields["evidence"]["report"] = {"no_skips": True, "complete_inventory": True,
                                              "required_rows": ["linux"]}
        text += f'- [ ] **{name} — Obligation {name}**\n<!-- gate: ' + json.dumps(fields) + ' -->\n\n'
        text += 'Require the declared checks. Do not infer any additional rule from this prose.\n\n'
    return text


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(data).hexdigest()


def report(binding, plan=PLAN):
    shards = []
    for planned in plan["shards"]:
        cases = deepcopy(planned["expected"])
        shards.append({"id": planned["id"], "binding": dict(binding), "expected": deepcopy(cases),
                       "discovered": deepcopy(cases), "executed": deepcopy(cases),
                       "outcomes": [{"instance": i, "outcome": "passed", "reason": ""} for i in cases],
                       "inventory_complete": True, "complete": True, "exit_status": 0})
    return seal({"format": "ledgislate.test-report", "schema_version": 1,
                 "manifest": {"binding": dict(binding), "complete": True, "shards": []},
                 "shards": shards})


def seal(value):
    value["manifest"]["shards"] = [{"id": s["id"], "digest": digest(s)} for s in value["shards"]]
    return value


def tree_bytes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


class Workflows(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="execution public ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_ALL": "C.UTF-8",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_TERMINAL_PROMPT": "0", "GIT_AUTHOR_NAME": "Test",
                    "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test",
                    "GIT_COMMITTER_EMAIL": "test@example.invalid"}
        self.repo = self.base / "repository"
        self.repo.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        for name in ("src/app.py", "test/unit/test_app.py", "test/integration/test_app.py"):
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# initial\n")
        self.git("add", ".")
        self.git("-c", "commit.gpgSign=false", "commit", "--quiet", "-m", "initial")
        self.state = self.base / "state"
        self.cli("init")
        (self.state / "GATES.md").write_text(catalogue())
        (self.state / "ledgislate.toml").write_text(POLICY)
        self.case = self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
                             "--request-id", "begin")["result"]["qualification"]
        self.ledger = api.Ledger.open(str(self.state))
        self.q = self.ledger.qualification(self.case)
        self.serial = 0

    def git(self, *args):
        p = subprocess.run(["git", *args], cwd=self.repo, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr.decode())
        return p.stdout.decode().strip()

    def fresh(self, prefix):
        self.serial += 1
        return f"{prefix}-{self.serial}"

    def cli_args(self, *args):
        return [*CLI, *args, "--state-root", str(self.state), "--json"]

    def launch_args(self, ticket, request, destination, code, *, auto=False, extra=()):
        return [*CLI, "run", "--json", "--state-root", str(self.state), "--qualification", self.case,
                "--ticket", ticket, "--request-id", request, "--destination", str(destination),
                *(["--auto-select"] if auto else []), *extra, "--",
                sys.executable, "-I", "-B", "-c", code]

    def decoded(self, p, expect=0):
        self.assertEqual(p.returncode, expect, (p.args, p.stdout, p.stderr))
        output = p.stdout if p.stdout else p.stderr
        value = json.loads(output)
        self.assertEqual(value["schema"], 1)
        if value["publication"] is not None:
            self.assertIn(value["publication"]["state"],
                          ("published", "replayed", "unknown") if value["error"] else ("published", "replayed"))
        return value

    def cli(self, *args, expect=0):
        p = subprocess.run(self.cli_args(*args), cwd=self.base, env=self.env,
                           capture_output=True, text=True, timeout=60)
        return self.decoded(p, expect)

    def start(self, gate="test/unit", plan=None):
        return self.q.start_attempt(gate, request_id=self.fresh("ticket"), report_plan=plan).document()

    def run_ticket(self, ticket, *, code="print('passed')", auto=False, request=None, limits=None):
        return self.q.run(ticket, api.Command((sys.executable, "-I", "-B", "-c", code)),
            request_id=request or self.fresh("run"), destination=self.base / self.fresh("private"),
            capture_policy=limits, auto_select=auto).document()

    def reset(self, gate):
        snapshot = self.q.snapshot()
        return self.ledger.batch(request_id=self.fresh("reset"), expected={self.case: snapshot.revision}).reset(
            qualification=self.case, gates=[gate], reason="new attempt",
            expected_epochs={gate: snapshot.gate(gate).epoch}).apply()

    def write_report(self, start, mutate=None):
        value = report(start["report_binding"])
        if mutate:
            mutate(value)
        path = self.base / self.fresh("report.json")
        path.write_text(json.dumps(seal(value)))
        return path

    def test_explicit_selection_and_distinct_observation_evaluation_choice(self):
        start = self.start()
        result = self.run_ticket(start["ticket"])
        self.assertEqual(result["evaluation"]["rule"], "exit_zero")
        self.assertEqual(result["evaluation"]["outcome"], "passed")
        self.assertFalse(result["selection"]["selected"])
        snapshot = self.q.snapshot()
        self.assertFalse(snapshot.gate("test/unit").ready)
        self.assertIsNone(snapshot.gate("test/unit").selected)
        kinds = [e.kind for e in self.q.history()]
        self.assertIn("execution", kinds)
        self.assertIn("outcome_evaluation", kinds)
        self.assertNotIn("result_choice", kinds)
        chosen = self.cli("result", "select", "--qualification", self.case, "--result", result["result"],
                          "--expect-revision", str(snapshot.revision), "--request-id", "choice")["result"]
        self.assertTrue(chosen["selected"])
        self.assertTrue(chosen["ready"])
        self.assertTrue(self.q.snapshot().gate("test/unit").ready)
        self.assertEqual([e.kind for e in self.q.history()].count("result_choice"), 1)
        # Replay acknowledges the original selection even after reset; it never reselects.
        self.reset("test/unit")
        again = self.cli("result", "select", "--qualification", self.case, "--result", result["result"],
                         "--expect-revision", str(snapshot.revision), "--request-id", "choice")["result"]
        self.assertEqual(again["result"], chosen["result"])
        self.assertFalse(self.q.snapshot().gate("test/unit").ready)

    def test_exit_zero_is_not_an_arbitrary_or_report_gate_clearance(self):
        for gate, plan in (("review/diff", None), ("report/generic", PLAN)):
            with self.subTest(gate=gate):
                start = self.start(gate, plan)
                data = self.run_ticket(start["ticket"], auto=True)
                self.assertIsNone(data["evaluation"]["rule"])
                self.assertIsNone(data["evaluation"]["outcome"])
                self.assertIsNone(data["result"])
                self.assertFalse(data["selection"]["selected"])
                self.assertFalse(self.q.snapshot().gate(gate).ready)
                self.assertEqual(self.q.attempt(start["ticket"]).document()["execution"]["returncode"], 0)

    def test_failed_and_interrupted_attempts_displace_old_success(self):
        for code, limits, expected in (
                ("import sys; print('failed'); sys.exit(7)", None, "failed"),
                ("import time; print('waiting',flush=True); time.sleep(20)",
                 api.CapturePolicy(timeout_ms=100, terminate_grace_ms=25), "interrupted")):
            with self.subTest(outcome=expected):
                good = self.run_ticket(self.start()["ticket"], auto=True)
                self.assertTrue(good["selection"]["selected"])
                failed = self.run_ticket(self.start()["ticket"], code=code, limits=limits, auto=True)
                self.assertEqual(failed["evaluation"]["outcome"], expected)
                self.assertFalse(failed["selection"]["selected"])
                self.assertFalse(self.q.snapshot().gate("test/unit").ready)
                with self.assertRaises(api.Conflict):
                    self.q.select_result(good["result"], request_id=self.fresh("old"),
                                         expected_revision=self.q.snapshot().revision)
                self.assertEqual(len(self.q.attempt(failed["ticket"]).document()["evaluations"]), 1)
                reinterpreted = self.q.evaluate_result(good["ticket"], source="execution",
                    source_id=good["execution"]["request"], request_id=self.fresh("old-evaluation"),
                    auto_select=True).document()
                self.assertEqual(reinterpreted["result"], good["result"])
                self.assertFalse(reinterpreted["selection"]["selected"])
                self.assertFalse(self.q.snapshot().gate("test/unit").ready)

    def test_run_exact_retry_and_inspection_never_execute_again(self):
        sentinel = self.base / "counter"
        code = f"from pathlib import Path; p=Path({str(sentinel)!r}); p.write_text(p.read_text()+'x' if p.exists() else 'x')"
        start = self.start()
        argv = self.launch_args(start["ticket"], "once", self.base / "private once", code, auto=True)
        first = self.decoded(subprocess.run(argv, cwd=self.base, env=self.env,
                                          capture_output=True, text=True, timeout=60))["result"]
        self.assertTrue(first["selection"]["selected"])
        before = tree_bytes(self.state)
        for _ in range(2):
            self.cli("attempt", "show", "--qualification", self.case, "--ticket", start["ticket"])
            self.cli("history", "--qualification", self.case)
            self.cli("evidence", "--qualification", self.case)
            self.cli("status", "--qualification", self.case)
            self.cli("check", "--qualification", self.case, expect=1)  # Other gates still pending.
            self.q.attempt(start["ticket"])
            self.q.snapshot()
        self.assertEqual(tree_bytes(self.state), before)
        self.assertEqual(sentinel.read_text(), "x")
        self.reset("test/unit")
        shutil.rmtree(self.repo)
        shutil.rmtree(self.base / "private once")
        replay = self.decoded(subprocess.run(argv, cwd=self.base, env=self.env,
                                           capture_output=True, text=True, timeout=60))["result"]
        for key in set(first) - {"publication"}:
            self.assertEqual(replay[key], first[key])
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(sentinel.read_text(), "x")
        self.assertFalse(self.q.snapshot().gate("test/unit").ready)
        # Different request bytes conflict before touching the deleted destination/source.
        changed = list(argv)
        changed[-1] = "raise RuntimeError('must not run')"
        error = self.decoded(subprocess.run(changed, cwd=self.base, env=self.env,
                                          capture_output=True, text=True, timeout=60), 2)
        self.assertEqual(error["error"]["code"], "conflict")
        self.assertEqual(sentinel.read_text(), "x")

    def test_late_live_process_after_reset_is_historical(self):
        ticket = self.start()["ticket"]
        ready, release = self.base / "ready", self.base / "release"
        code = (f"from pathlib import Path; import time; Path({str(ready)!r}).write_text('started'); "
                f"p=Path({str(release)!r})\nwhile not p.exists(): time.sleep(.01)\nprint('complete')")
        argv = self.launch_args(ticket, "late-live", self.base / "late-private", code, auto=True)
        child = subprocess.Popen(argv, cwd=self.base, env=self.env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        def finish_child():
            release.touch(exist_ok=True)
            try:
                child.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.communicate(timeout=10)
        self.addCleanup(finish_child)
        deadline = time.monotonic() + 15
        while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(ready.exists(), "real child did not reach synchronization point")
        observed = self.q.attempt(ticket).document()
        self.assertEqual(observed["execution"]["state"], "running")
        # Repeating an in-flight run is a conflict, not a second child.
        repeated = subprocess.run(argv, cwd=self.base, env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(self.decoded(repeated, 2)["error"]["code"], "conflict")
        self.reset("test/unit")
        release.write_text("go")
        out, err = child.communicate(timeout=30)
        result = self.decoded(subprocess.CompletedProcess(argv, child.returncode, out, err), 1)["result"]
        self.assertEqual(result["execution"]["epoch"], 0)
        self.assertEqual(result["evaluation"]["outcome"], "passed")
        self.assertFalse(result["selection"]["selected"])
        self.assertEqual(self.q.snapshot().gate("test/unit").epoch, 1)
        self.assertFalse(self.q.snapshot().gate("test/unit").ready)
        self.assertIn(result["result"], [r.id for r in self.q.snapshot().results])

    def test_public_report_import_binding_retry_and_manual_selection(self):
        plan_path = self.base / "plan.json"
        plan_path.write_text(json.dumps(PLAN))
        start = self.cli("attempt", "start", "--qualification", self.case, "--gate", "report/generic",
                         "--report-plan", str(plan_path), "--request-id", "report-start")["result"]
        binding = start["report_binding"]
        self.assertEqual(binding["ticket"], start["ticket"])
        self.assertEqual(binding["candidate"], start["candidate"])
        self.assertEqual(binding["plan"], digest(["ledgislate.report-plan.v1",
            {**PLAN, "run_id": start["ticket"]}]))
        path = self.write_report(start)
        args = ("import-report", "--qualification", self.case, "--ticket", start["ticket"],
                "--file", str(path), "--actor", "external CI", "--request-id", "import-once")
        result = self.cli(*args)["result"]
        self.assertEqual(result["report"]["status"], "valid")
        self.assertEqual(result["evaluation"]["rule"], "structured_report")
        self.assertFalse(result["selection"]["selected"])
        [row] = [r for r in self.q.snapshot().results if r.id == result["result"]]
        self.assertEqual(row.provenance, "imported_report")
        self.assertFalse(row.current)
        chosen = self.q.select_result(result["result"], request_id="choose-report",
                                     expected_revision=self.q.snapshot().revision).document()
        self.assertTrue(chosen["ready"])
        self.assertIsNone(self.q.attempt(start["ticket"]).document()["execution"])
        path.unlink()
        replay = self.cli(*args)["result"]
        for key in set(result) - {"publication"}:
            self.assertEqual(result[key], replay[key])
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(len(self.q.attempt(start["ticket"]).document()["reports"]), 1)
        other = self.start("report/generic", PLAN)
        chosen = self.cli("import-report", "--qualification", self.case,
            "--ticket", other["ticket"], "--file", str(self.write_report(other)),
            "--request-id", "auto-import", "--auto-select")["result"]
        self.assertTrue(chosen["selection"]["selected"])
        self.assertTrue(chosen["selection"]["ready"])

    def test_import_after_reset_does_not_rebind_an_old_report(self):
        start = self.start("report/generic", PLAN)
        path = self.write_report(start)
        self.reset("report/generic")
        result = self.q.import_report(start["ticket"], path, request_id="late-report", auto_select=True).document()
        self.assertEqual(result["report"]["status"], "valid")
        self.assertEqual(result["evaluation"]["outcome"], "passed")
        self.assertFalse(result["selection"]["selected"])
        snapshot = self.q.snapshot()
        self.assertEqual(snapshot.gate("report/generic").epoch, 1)
        self.assertFalse(snapshot.gate("report/generic").ready)
        self.assertEqual(next(r for r in snapshot.results if r.id == result["result"]).epoch, 0)
        self.assertFalse(next(r for r in snapshot.results if r.id == result["result"]).current)

    def test_structured_report_negative_controls_never_select_older_pass(self):
        def missing(value):
            value["shards"][0]["executed"].pop()
        def skipped(value):
            value["shards"][0]["outcomes"][0].update(outcome="skipped", reason="not available")
        def wrong_binding(value):
            value["manifest"]["binding"]["epoch"] += 1
        for mutate in (missing, skipped, wrong_binding):
            with self.subTest(mutate=mutate.__name__):
                good = self.start("report/generic", PLAN)
                old = self.q.import_report(good["ticket"], self.write_report(good),
                    request_id=self.fresh("good-report"), auto_select=True).document()
                self.assertTrue(old["selection"]["selected"])
                start = self.start("report/generic", PLAN)
                result = self.q.import_report(start["ticket"], self.write_report(start, mutate),
                    request_id=self.fresh("bad-report"), auto_select=True).document()
                self.assertEqual(result["report"]["status"], "invalid")
                self.assertEqual(result["evaluation"]["outcome"], "failed")
                self.assertFalse(self.q.snapshot().gate("report/generic").ready)
                with self.assertRaises(api.Conflict):
                    self.q.select_result(old["result"], request_id=self.fresh("old-selection"),
                                         expected_revision=self.q.snapshot().revision)

    def test_reimported_old_success_cannot_override_a_newer_failed_attempt(self):
        old = self.start("report/generic", PLAN)
        path = self.write_report(old)
        success = self.q.import_report(old["ticket"], path, request_id="original-success",
                                      auto_select=True).document()
        self.assertTrue(success["selection"]["selected"])
        failed = self.start("report/generic", PLAN)
        def fail(value):
            value["shards"][0]["outcomes"][0]["outcome"] = "failed"
        failure = self.q.import_report(failed["ticket"], self.write_report(failed, fail),
                                      request_id="newer-failure", auto_select=True).document()
        self.assertEqual(failure["evaluation"]["outcome"], "failed")
        reimported = self.q.import_report(old["ticket"], path, request_id="old-success-new-import",
                                         auto_select=True).document()
        self.assertEqual(reimported["evaluation"]["outcome"], "passed")
        self.assertFalse(reimported["selection"]["selected"])
        self.assertFalse(self.q.snapshot().gate("report/generic").ready)
        with self.assertRaises(api.Conflict):
            self.q.select_result(reimported["result"], request_id="choose-old-reimport",
                                 expected_revision=self.q.snapshot().revision)
        # A genuinely new ticket/report can recover; history is not erased.
        fresh = self.start("report/generic", PLAN)
        recovered = self.q.import_report(fresh["ticket"], self.write_report(fresh),
                                         request_id="fresh-success", auto_select=True).document()
        self.assertTrue(recovered["selection"]["selected"])
        self.assertTrue(self.q.snapshot().gate("report/generic").ready)

    def test_local_failed_run_cannot_be_laundered_by_imported_report(self):
        start = self.start("report/generic", PLAN)
        failed = self.run_ticket(start["ticket"], code="raise SystemExit(9)")
        self.assertEqual(failed["evaluation"]["outcome"], "failed")
        result = self.q.import_report(start["ticket"], self.write_report(start),
                                     request_id="launder", auto_select=True).document()
        self.assertEqual(result["report"]["status"], "invalid")
        self.assertFalse(result["selection"]["selected"])
        self.assertFalse(self.q.snapshot().gate("report/generic").ready)

    def test_integration_only_source_change_retains_unit_without_new_runs(self):
        for gate in ("test/unit", "test/integration"):
            result = self.run_ticket(self.start(gate)["ticket"], auto=True)
            self.assertTrue(result["selection"]["selected"])
        before = self.q.snapshot()
        (self.repo / "test/integration/test_app.py").write_text("# independent integration edit\n")
        self.git("add", ".")
        self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
                 "--request-id", "integration-edit")
        after = self.q.snapshot()
        self.assertTrue(after.gate("test/unit").ready)
        self.assertEqual(after.gate("test/unit").applicability, "current")
        self.assertFalse(after.gate("test/integration").ready)
        self.assertEqual(after.gate("test/integration").applicability, "stale")
        self.assertEqual(len(before.results), len(after.results))
        self.assertEqual([e.kind for e in self.q.history()].count("execution"), 2)
        (self.repo / "src/app.py").write_text("# shared source edit\n")
        self.git("add", ".")
        self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
                 "--request-id", "source-edit")
        self.assertFalse(self.q.snapshot().gate("test/unit").ready)

    def test_evaluate_retained_observation_is_explicit_and_does_not_rerun(self):
        start = self.start()
        sentinel = self.base / "counter"
        result = self.run_ticket(start["ticket"], code=f"from pathlib import Path; Path({str(sentinel)!r}).write_text('once')")
        request = result["execution"]["request"]
        chosen = self.cli("result", "evaluate", "--qualification", self.case, "--ticket", start["ticket"],
                          "--source", "execution", "--source-id", request, "--auto-select",
                          "--request-id", "interpret-once")["result"]
        self.assertEqual(chosen["evaluation"]["id"], result["evaluation"]["id"])
        self.assertEqual(chosen["result"], result["result"])
        self.assertTrue(chosen["selection"]["selected"])
        self.assertEqual(len(self.q.attempt(start["ticket"]).document()["evaluations"]), 1)
        self.assertEqual(sentinel.read_text(), "once")
        self.assertEqual([e.kind for e in self.q.history()].count("execution"), 1)

    def test_zero_case_report_and_unsupported_format_remain_failed_evidence(self):
        for raw in (b'{"format":"junit","schema_version":1}', b''):
            start = self.start("report/generic", PLAN)
            path = self.base / self.fresh("unsupported.json")
            path.write_bytes(raw)
            result = self.q.import_report(start["ticket"], path,
                request_id=self.fresh("unsupported"), auto_select=True).document()
            self.assertEqual(result["evaluation"]["outcome"], "failed")
            self.assertFalse(result["selection"]["selected"])
            self.assertEqual(self.q.attempt(start["ticket"]).document()["reports"][0]["capture"],
                             result["report"]["capture"])
        plan = {"inventory_complete": True, "shards": [{"id": "empty", "expected": []}]}
        start = self.start("report/generic", plan)
        path = self.base / "empty-plan-report.json"
        path.write_text(json.dumps(report(start["report_binding"], plan)))
        result = self.q.import_report(start["ticket"], path, request_id="empty-inventory",
                                     auto_select=True).document()
        self.assertEqual(result["report"]["status"], "invalid")
        self.assertFalse(result["selection"]["selected"])

    def test_receipt_and_command_are_immutable_and_detached(self):
        receipt = self.q.start_attempt("test/unit", request_id="receipt")
        original = receipt.document()
        copy = receipt.document()
        copy["ticket"] = "changed"
        copy["publication"]["state"] = "changed"
        self.assertEqual(receipt.document(), original)
        with self.assertRaises(FrozenInstanceError):
            receipt.json = "{}"
        command = api.Command((sys.executable, "-V"), environment=(("API_TOKEN", "secret"), ("LANG", "C")))
        self.assertNotIn("secret", repr(command))
        self.assertEqual(command.environment, (("LANG", "C"),))
        self.assertIn("API_TOKEN", command.redacted_environment)
        again = self.q.start_attempt("test/unit", request_id="receipt").document()
        self.assertEqual(again["ticket"], original["ticket"])
        self.assertEqual(again["publication"]["state"], "replayed")
        with self.assertRaises(api.Conflict):
            self.q.start_attempt("test/integration", request_id="receipt")

    def test_argv_boundary_keeps_program_json_flag_literal(self):
        ticket = self.start()["ticket"]
        argv = self.launch_args(ticket, "literal-json", self.base / "argv-root",
                                "import sys; print(repr(sys.argv[1:]))") + ["--json", "x y", "; touch NO"]
        result = self.decoded(subprocess.run(argv, cwd=self.base, env=self.env,
                                           capture_output=True, text=True, timeout=60))["result"]
        self.assertEqual(result["execution"]["argv"][-3:], ["--json", "x y", "; touch NO"])
        self.assertFalse((self.base / "NO").exists())


if __name__ == "__main__":
    print(json.dumps({"worker": "task-10.05", "source": SOURCE,
                      "module": str(Path(ledgislate.__file__).resolve()),
                      "python": sys.executable}), flush=True)
    unittest.main(verbosity=2)
