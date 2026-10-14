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


def catalogue(*, environment_dimensions=()):
    ids = ("test/unit", "test/integration", "report/generic", "review/diff")
    text = '## Profile commit — Commit checks\n\n<!-- profile: ' + json.dumps(
        {"id": "commit", "action": "git.commit", "gates": list(ids)}) + ' -->\n\n'
    for name in ids:
        fields = {"id": name, "required": True, "inputs": {"mode": "candidate"},
                  "evidence": {"accept": ["file", "execution"]}}
        if name.startswith("test/"):
            fields["inputs"] = {"mode": "declared", "sets": ["source", name.split("/")[1]]}
            fields["evidence"]["execution"] = "exit_zero"
        if name == "test/unit" and environment_dimensions:
            fields["inputs"]["context"] = list(environment_dimensions)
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


    def environment_case(self, *, extra=()):
        dimensions = ["environment:declared:variable:MODE", "environment:declared:toolchain:python",
            "environment:declared:platform:target", "environment:declared:runner:mode",
            "environment:declared:service:database", "environment:declared:data:corpus"]
        (self.state / "GATES.md").write_text(catalogue(environment_dimensions=dimensions))
        declarations = {"toolchain": {"python": "declared-python-A"}, "platform": {"target": "target-A"},
            "runner_flags": {"mode": "strict"}, "services": {"database": "service-A"},
            "data": {"corpus": "corpus-A"}}
        path = self.base / self.fresh("environment.json")
        path.write_text(json.dumps(declarations))
        started = self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
            "--request-id", self.fresh("begin-environment"), "--environment-file", str(path),
            "--env", "MODE=one", *extra)["result"]
        self.case = started["qualification"]
        self.q = self.ledger.qualification(self.case)
        return declarations, path, dimensions, started

    def run_environment(self, declarations, *, mode="one", gate="test/unit", extra_env=()):
        ticket = self.start(gate)
        environment = api.EnvironmentDeclarations(**{name: tuple(rows.items())
                                                     for name, rows in declarations.items()})
        return self.q.run(ticket["ticket"], api.Command((sys.executable, "-I", "-B", "-c",
            "import os; print(os.environ.get('MODE', 'missing'))"),
            environment=(("MODE", mode),) + extra_env), request_id=self.fresh("environment-run"),
            destination=self.base / self.fresh("environment-private"), environment=environment,
            auto_select=True).document()

    def test_declared_environment_binds_public_begin_run_and_refresh(self):
        declarations, path, dimensions, begun = self.environment_case()
        original_source = self.q.snapshot().candidate.content
        run = self.run_environment(declarations)
        self.assertTrue(run["selection"]["selected"])
        self.assertEqual(run["execution"]["environment_binding"]["matched"], sorted(dimensions))
        self.assertEqual(run["execution"]["environment_binding"]["changed"], [])
        facts = {row["dimension"]: row for row in run["execution"]["environment_snapshot"]["facts"]}
        self.assertEqual(facts["environment:declared:service:database"]["method"], "declaration_v1")
        self.assertNotIn("environment:observed:service:database", facts)
        self.assertEqual(facts["environment:observed:variable:MODE"]["method"], "launch_environment_v1")
        self.assertTrue(self.run_environment(declarations, gate="test/integration")["selection"]["selected"])
        count = len(self.q.snapshot().results)
        # Exercise every declared non-file category while source bytes remain identical.
        for category, name in (("toolchain", "python"), ("platform", "target"),
                               ("runner_flags", "mode"), ("services", "database"), ("data", "corpus")):
            with self.subTest(category=category):
                changed = deepcopy(declarations)
                changed[category][name] += "-changed"
                path.write_text(json.dumps(changed))
                self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
                    "--environment-file", str(path), "--env", "MODE=one", "--request-id", self.fresh("changed"))
                snapshot = self.q.snapshot()
                self.assertEqual(snapshot.candidate.content, original_source)
                self.assertEqual(snapshot.gate("test/unit").applicability, "stale")
                self.assertFalse(snapshot.gate("test/unit").ready)
                self.assertTrue(snapshot.gate("test/integration").ready)
                path.write_text(json.dumps(declarations))
                restored = self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
                    "--environment-file", str(path), "--env", "MODE=one",
                    "--request-id", self.fresh("restored"))["result"]
                self.assertTrue(self.q.snapshot().gate("test/unit").ready)
                self.assertEqual(restored["environment_identity"], begun["environment_identity"])
        self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
            "--environment-file", str(path), "--env", "MODE=two", "--request-id", self.fresh("variable"))
        self.assertEqual(self.q.snapshot().gate("test/unit").applicability, "stale")
        self.assertEqual(len(self.q.snapshot().results), count)  # Refresh never reruns a test.
        self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
            "--request-id", self.fresh("omitted"))
        self.assertEqual(self.q.snapshot().gate("test/unit").applicability, "unknown")
        self.assertTrue(self.q.snapshot().gate("test/integration").ready)

    def test_environment_mismatch_and_missing_claim_do_not_clear_exit_zero(self):
        declarations, _, dimensions, _ = self.environment_case()
        for variant, mode, expected in ((declarations, "two", "changed"),
                ({k: v for k, v in declarations.items() if k != "services"}, "one", "unknown")):
            with self.subTest(expected=expected):
                value = self.run_environment(variant, mode=mode)
                self.assertEqual(value["execution"]["returncode"], 0)
                self.assertEqual(value["evaluation"]["outcome"], "failed")
                self.assertFalse(value["selection"]["selected"])
                comparison = value["execution"]["environment_binding"]
                self.assertTrue(comparison[expected])
                self.assertFalse(self.q.snapshot().gate("test/unit").ready)
        self.assertTrue(self.run_environment(declarations)["selection"]["selected"])

    def test_environment_request_identity_and_redaction_are_public(self):
        sentinel = "synthetic-not-a-credential-G10"
        declarations, path, _, begun = self.environment_case(extra=("--env", "API_TOKEN=" + sentinel))
        self.assertNotIn(sentinel, json.dumps(begun))
        begin_args = ("begin", "--repository", str(self.repo), "--profile", "commit",
            "--request-id", begun["request_id"], "--environment-file", str(path),
            "--env", "MODE=one", "--env", "API_TOKEN=" + sentinel)
        self.assertEqual(self.cli(*begin_args)["result"]["environment_identity"],
                         begun["environment_identity"])
        args = ("refresh", "--qualification", self.case, "--repository", str(self.repo),
                "--environment-file", str(path), "--env", "MODE=one", "--request-id", "bound-refresh")
        first = self.cli(*args)["result"]
        self.assertEqual(self.cli(*args)["result"]["environment_identity"], first["environment_identity"])
        changed = deepcopy(declarations)
        changed["services"]["database"] = "service-B"
        path.write_text(json.dumps(changed))
        self.assertEqual(self.cli(*args, expect=2)["error"]["code"], "conflict")
        self.assertEqual(self.cli(*begin_args, expect=2)["error"]["code"], "conflict")
        for entry in self.state.rglob("*"):
            if entry.is_file():
                self.assertNotIn(sentinel.encode(), entry.read_bytes(), str(entry))
        # User-provided 'observed' facts and duplicate JSON keys are refused before publication.
        for raw in ('{"observed":{"service:database":"forged"}}',
                    '{"toolchain":{},"toolchain":{}}'):
            path.write_text(raw)
            before = tree_bytes(self.state)
            self.assertEqual(self.cli("refresh", "--qualification", self.case,
                "--repository", str(self.repo), "--environment-file", str(path),
                "--request-id", self.fresh("malformed"), expect=2)["error"]["code"], "invalid_request")
            self.assertEqual(tree_bytes(self.state), before)

    def test_partial_staging_materializes_original_bytes_without_checkout_changes(self):
        source = self.repo / "src/app.py"
        source.write_text("# staged version\n")
        self.git("add", "src/app.py")
        source.write_text("# unstaged version\n")
        self.cli("refresh", "--qualification", self.case, "--repository", str(self.repo),
                 "--request-id", "partial-staging")
        ticket = self.start()
        before = tree_bytes(self.repo)
        value = self.run_ticket(ticket["ticket"], code="from pathlib import Path; import sys; "
            "assert Path('src/app.py').read_text() == '# staged version\\n'; "
            "print('staged stdout'); print('separate stderr', file=sys.stderr)", auto=True)
        self.assertTrue(value["selection"]["selected"])
        execution = value["execution"]
        self.assertEqual(execution["candidate"], ticket["candidate"])
        self.assertEqual(execution["consistency"], "immutable")
        self.assertEqual(execution["source_binding"], "matched")
        self.assertEqual(execution["process_completeness"], "parent_only")
        self.assertNotEqual(execution["stdout"]["capture_id"], execution["stderr"]["capture_id"])
        self.assertEqual(tree_bytes(self.repo), before)
        with self.assertRaises(api.UnsupportedCapability):
            self.q.run(self.start()["ticket"], api.Command((sys.executable, "-V")),
                request_id="no-staged-workspace", workspace=self.repo, require_immutable=False,
                auto_select=True)
        self.assertEqual(tree_bytes(self.repo), before)

    def test_workspace_endpoint_equality_is_not_immutable_execution(self):
        case = self.cli("begin", "--context", "none:workspace-gate", "--path", str(self.repo),
            "--include", "src", "--include", "test", "--profile", "commit",
            "--request-id", "workspace-case")["result"]
        self.case = case["qualification"]
        self.q = self.ledger.qualification(self.case)
        ticket = self.start()
        with self.assertRaises(api.UnsupportedCapability):
            self.q.run(ticket["ticket"], api.Command((sys.executable, "-V")),
                request_id="immutable-required", workspace=self.repo, auto_select=True)
        code = ("from pathlib import Path; p=Path('src/app.py'); original=p.read_bytes(); "
                "p.write_bytes(b'transient edit'); p.write_bytes(original)")
        value = self.q.run(ticket["ticket"], api.Command((sys.executable, "-I", "-B", "-c", code)),
            request_id="cooperative", workspace=self.repo, require_immutable=False, auto_select=True).document()
        self.assertEqual(value["execution"]["consistency"], "observation")
        self.assertEqual(value["execution"]["source_binding"], "matched")
        self.assertEqual(value["execution"]["drift"], [])
        paths = [bytes.fromhex(row["path"]["$bytes"]).decode() for row in
                 value["execution"]["observation"]["inputs"]["inventory"]["entries"]]
        self.assertIn("src/app.py", paths)  # The file being changed is really a declared input.
        self.assertTrue(value["selection"]["selected"])
        drift = self.q.run(self.start()["ticket"], api.Command((sys.executable, "-I", "-B", "-c",
            "from pathlib import Path; Path('src/app.py').write_text('persistent edit')")),
            request_id="observed-drift", workspace=self.repo, require_immutable=False, auto_select=True).document()
        self.assertEqual(drift["execution"]["source_binding"], "changed")
        self.assertIn("src/app.py", drift["execution"]["drift"])
        self.assertFalse(drift["selection"]["selected"])
        self.assertFalse(self.q.snapshot().gate("test/unit").ready)

    def test_real_output_exhaustion_and_signals_never_auto_select(self):
        for code, limits, expected in (
                ("import os; os.write(1, b'x' * 65536)", api.CapturePolicy(max_output_bytes=64), "output"),
                ("import os,signal; os.kill(os.getpid(), signal.SIGTERM)", None, "signal")):
            with self.subTest(expected=expected):
                good = self.run_ticket(self.start()["ticket"], auto=True)
                self.assertTrue(good["selection"]["selected"])
                failed = self.run_ticket(self.start()["ticket"], code=code, limits=limits, auto=True)
                self.assertFalse(failed["selection"]["selected"])
                self.assertFalse(self.q.snapshot().gate("test/unit").ready)
                if expected == "output":
                    self.assertEqual(failed["execution"]["output_capture"], "incomplete")
                    self.assertTrue(failed["execution"]["stdout"]["truncated"])
                else:
                    self.assertEqual(failed["execution"]["signal"], 15)
                    self.assertEqual(failed["execution"]["returncode"], -15)

    def test_merged_shards_require_complete_original_ticket_bound_coverage(self):
        plan = {"inventory_complete": True, "shards": [
            {"id": "one", "expected": [["linux", "suite.test_first"]]},
            {"id": "two", "expected": [["linux", "suite.test_second"]]}]}
        for change in ("positive", "missing-shard", "duplicate-id", "wrong-candidate", "corrupt-digest", "truncated"):
            with self.subTest(change=change):
                start = self.start("report/generic", plan)
                value = report(start["report_binding"], plan)
                if change == "missing-shard":
                    value["shards"].pop()
                elif change == "duplicate-id":
                    value["shards"][1]["outcomes"].append(deepcopy(value["shards"][1]["outcomes"][0]))
                elif change == "wrong-candidate":
                    value["manifest"]["binding"]["candidate"] = "candidate:" + "0" * 32
                seal(value)
                if change == "corrupt-digest":
                    value["manifest"]["shards"][0]["digest"] = "sha256:" + "0" * 64
                raw = json.dumps(value).encode()
                if change == "truncated":
                    raw = raw[:-5]
                path = self.base / self.fresh("sharded.json")
                path.write_bytes(raw)
                result = self.q.import_report(start["ticket"], path, request_id=self.fresh("shards"),
                                              auto_select=True).document()
                self.assertEqual(result["selection"]["selected"], change == "positive")
                self.assertEqual(self.q.snapshot().gate("report/generic").ready, change == "positive")
                if change == "positive":
                    self.assertEqual(result["report"]["status"], "valid")
                    self.assertEqual(next(r for r in self.q.snapshot().results
                                         if r.id == result["result"]).provenance, "imported_report")
                else:
                    self.assertEqual(result["evaluation"]["outcome"], "failed")


if __name__ == "__main__":
    print(json.dumps({"worker": "execution-10.05-G10.1", "source": SOURCE,
                      "module": str(Path(ledgislate.__file__).resolve()),
                      "python": sys.executable}), flush=True)
    if "--journal" in sys.argv:
        import argparse
        import runpy
        parser = argparse.ArgumentParser()
        parser.add_argument("--journal", type=Path, required=True)
        parser.add_argument("--reporting", type=Path, required=True)
        args = parser.parse_args()
        # The caller explicitly copies and hashes this independent development
        # reporter. Installed rows never add the source checkout to sys.path.
        reporter = runpy.run_path(str(args.reporting.resolve(strict=True)))
        code = reporter["run_unittest"](Path(__file__).resolve().parent,
                                        ("__main__.Workflows",), args.journal)
        summary = reporter["summarize"](reporter["read_events"](args.journal), returncode=code)
        print(json.dumps({"counts": summary["counts"], "passed": summary["passed"],
                          "journal": str(args.journal)}), flush=True)
        raise SystemExit(code)
    unittest.main(verbosity=2)
