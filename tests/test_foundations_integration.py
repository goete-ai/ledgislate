"""Integrated executable foundations, with source/installed identities kept distinct.

Public checks cover the delivered introspection API and executable entry points.
The record/reset/action scenario deliberately calls the internal pure domain;
it makes no claim that ledger storage or public ledger operations exist yet.
"""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODE = os.environ.get("LEDGISLATE_FOUNDATIONS_MODE", "source")
RUNTIME_ROOT = Path(os.environ.get("LEDGISLATE_FOUNDATIONS_RUNTIME_ROOT", str(ROOT / "src")))
sys.path[:0] = [str(RUNTIME_ROOT), str(ROOT)]

from foundations_worker import module_origins, payload_identity
from tools.architecture.imports import check_imports
from tools.architecture.links import check_links
from tools.architecture.reports import PROBE
from tools.architecture.requirements import check_requirements
from tools.checks.isolation import TemporaryWorkspace
from tools.checks.process import ProcessBarrier, run_process


def _scenario(root: Path, checkpoint=None) -> dict:
    """Independent authored facts applied to the real domain, never the oracle."""
    from ledgislate.domain.actions import (
        ActionDescriptor, ObservationOrder, OutcomeClaim, OutcomeVerification,
        finalize_action, observe_action, prepare_action,
    )
    from ledgislate.domain.contracts import (
        Candidate, Gate, Projection, Qualification, Result, evaluate, record, reset,
    )
    from ledgislate.domain.errors import NotReady

    payload = b"independent exact action artifact\n"
    digest = hashlib.sha256(payload).hexdigest()
    projection = Projection((("artifact", digest),))
    initial = Qualification("integration-q", Candidate("candidate-1", digest),
                            "policy-1", (Gate("unit", 2, projection),))
    assert not evaluate(initial).ready
    first = Result("run-1", "unit", "candidate-1", 2, "passed", projection,
                   origin="integration:authored-production-input")
    ready = record(initial, first, expected_revision=0)
    assert evaluate(ready).ready
    action = prepare_action(ready, "action-1", ActionDescriptor(
        "fixture-artifact", "candidate-1", "fixture-bytes-v1",
        expected_external_state=(("destination", "absent"),),
        parameters=(("sha256", digest),)))
    trace = {"initial_ready": False, "recorded_ready": True,
             "prepared_revision": 1, "mode": MODE}
    (root / "prepared.json").write_text(json.dumps(trace), encoding="utf-8")
    if checkpoint:
        checkpoint("prepared")
    current = reset(ready, ("unit",), reason="Explicit barrier before late completion",
                    expected_revision=1)
    late = Result("late-run", "unit", "candidate-1", 2, "passed", projection,
                  origin="integration:late-epoch-2")
    current = record(current, late, expected_revision=2)
    assert not evaluate(current).ready
    assert current.gates[0].epoch == 3 and current.gates[0].selected is None
    assert [result.id for result in current.results] == ["run-1", "late-run"]
    assert initial.results == () and ready.results == (first,)
    trace.update({"after_reset_epoch": 3, "late_result_outcome": "passed",
                  "late_result_selected": None, "late_result_ready": False,
                  "retained_results": ["run-1", "late-run"]})
    (root / "late.json").write_text(json.dumps(trace), encoding="utf-8")
    if checkpoint:
        checkpoint("late-recorded")

    class FileVerifier:
        """Test adapter inspects an actual fixture file; not a product adapter."""
        calls = 0

        def verify(self, prepared, claim):
            self.calls += 1
            path = root / "external-artifact.bin"
            if not path.exists():
                return OutcomeVerification(prepared.id, prepared.descriptor, claim.outcome_id,
                                           "failed", True, (("destination", "absent"),),
                                           "Fixture verifier observed destination absent")
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            return OutcomeVerification(prepared.id, prepared.descriptor, claim.outcome_id,
                                       "succeeded", actual == digest,
                                       (("sha256", actual),),
                                       "Fixture verifier inspected actual artifact bytes")

    verifier = FileVerifier()
    claim = OutcomeClaim("fixture-outcome")
    failed = observe_action(action, claim, ready, verifier=verifier,
                            order=ObservationOrder(ready.id, ready.revision))
    assert failed.external_outcome == "failed" and failed.state == "aborted"
    try:
        finalize_action(failed)
    except NotReady as error:
        assert error.code == "not_ready"
    else:
        raise AssertionError("failed external action became finalized")
    (root / "external-artifact.bin").write_bytes(payload)
    stale = observe_action(action, claim, current, verifier=verifier,
                           order=ObservationOrder(current.id, current.revision))
    assert stale.external_outcome == "succeeded" and stale.state == "observed-unqualified"
    try:
        finalize_action(stale)
    except NotReady:
        pass
    else:
        raise AssertionError("reset permission finalized a late success")
    observed = observe_action(action, claim, ready, verifier=verifier,
                              order=ObservationOrder(ready.id, ready.revision))
    receipt = finalize_action(observed)
    assert receipt.state == "finalized" and verifier.calls == 3
    assert receipt.observation.prepared.qualification is ready
    trace.update({"failed_external_state": failed.state,
                  "success_after_reset_state": stale.state,
                  "verified_original_state": receipt.state,
                  "verification_calls": verifier.calls,
                  "runtime_origins": module_origins(RUNTIME_ROOT)})
    (root / "outcome.json").write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return trace


def _checkpoint_scenario() -> None:
    from tools.checks.process import CheckpointClient
    with CheckpointClient.from_environment() as client:
        facts = _scenario(Path.cwd(), client.checkpoint)
    print(json.dumps(facts, sort_keys=True))


class FoundationsIntegration(unittest.TestCase):
    def setUp(self):
        self.workspace = TemporaryWorkspace(ROOT)
        self.workspace.__enter__()
        self.addCleanup(self.workspace.__exit__, None, None, None)
        output = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.artifacts = (Path(output) / self.id() if output else self.workspace.state / "artifacts")
        self.artifacts.mkdir(parents=True)
        self.counter = 0
        self.before = payload_identity(RUNTIME_ROOT)
        self.addCleanup(self.assert_runtime_unchanged)
        self.addCleanup(self.retain_workspace)

    def retain_workspace(self):
        shutil.copytree(self.workspace.workspace, self.artifacts / "workspace")

    def assert_runtime_unchanged(self):
        self.assertEqual(payload_identity(RUNTIME_ROOT), self.before)
        facts = {"mode": MODE, "runtime_root": str(RUNTIME_ROOT),
                 "before": self.before, "after": payload_identity(RUNTIME_ROOT),
                 "loaded": module_origins(RUNTIME_ROOT)}
        (self.artifacts / "runtime-identity.json").write_text(
            json.dumps(facts, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def process(self, command, *, environment=None):
        self.counter += 1
        return run_process(command, cwd=self.workspace.workspace,
                           env=self.workspace.env if environment is None else environment,
                           output_dir=self.artifacts / f"process-{self.counter}", timeout=30)

    def entrypoints(self):
        if MODE == "installed":
            yield "module", [sys.executable, "-I", "-B", "-m", "ledgislate"]
            yield "console", [str(Path(sys.executable).with_name("ledgislate"))]
        else:
            yield "module", [sys.executable, "-I", "-S", "-B", "-c",
                             "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                             "runpy.run_module('ledgislate',run_name='__main__')", str(RUNTIME_ROOT)]

    def test_public_api_and_executables_agree_with_typed_failure_envelopes(self):
        from ledgislate.api import v1 as api
        info = api.runtime_info()
        self.assertEqual(info.version, "0.1.1")
        self.assertEqual(info.capabilities, ("help", "version", "capabilities"))
        self.assertFalse(hasattr(api, "record"))
        with self.assertRaises(FrozenInstanceError):
            info.capabilities = ("fabricated",)
        for kind, entry in self.entrypoints():
            with self.subTest(entry=kind):
                result = self.process([*entry, "--json", "capabilities"])
                self.assertEqual(result.returncode, 0)
                self.assertEqual(Path(result.stderr).read_bytes(), b"")
                self.assertEqual(json.loads(Path(result.stdout).read_text()), {
                    "schema": 1, "command": "capabilities", "ok": True,
                    "outcome": "succeeded", "publication": None,
                    # Executables add the ledger commands wired by the composition root.
                    "result": {"version": info.version, "capabilities": list(info.capabilities)
                               + ["init", "begin", "select", "cases", "run",
                                  "import-report", "result", "commit-modes", "attempt",
                                  "record", "done", "check", "refresh", "reset",
                                  "impact", "rules", "status", "history",
                                  "evidence", "action", "completion", "apply",
                                  "request", "stage", "policy", "git", "close", "link",
                                  "hooks", "rewrite", "retention", "maintenance", "verify",
                                  "diagnose", "recover", "rebuild", "export", "import",
                                  "backup", "restore", "rebind", "migrate-cases"]},
                    "error": None})
                for command, error in (("defragment", api.UnsupportedCapability),
                                       ("--unknown", api.InvalidRequest)):
                    result = self.process([*entry, "--json", command])
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(Path(result.stdout).read_bytes(), b"")
                    envelope = json.loads(Path(result.stderr).read_text())
                    self.assertIs(envelope["ok"], False)
                    self.assertIsNone(envelope["result"])
                    self.assertEqual(envelope["error"]["code"], error.code)
                    self.assertTrue(envelope["error"]["message"])
        self.assertEqual(list(self.workspace.workspace.iterdir()), [])

    def test_independent_domain_record_reset_late_completion_and_action_failure(self):
        trace = _scenario(self.workspace.workspace)
        self.assertEqual(trace["failed_external_state"], "aborted")
        self.assertEqual(trace["success_after_reset_state"], "observed-unqualified")
        self.assertEqual(trace["verified_original_state"], "finalized")
        self.assertEqual(trace["verification_calls"], 3)

    def checkpoint_command(self):
        code = (
            "import os,sys;"
            "sys.path[:0]=[sys.argv[1],sys.argv[2],sys.argv[2]+'/tests'];"
            "os.environ['LEDGISLATE_FOUNDATIONS_RUNTIME_ROOT']=sys.argv[1];"
            "os.environ['LEDGISLATE_FOUNDATIONS_MODE']=sys.argv[3];"
            "from test_foundations_integration import _checkpoint_scenario;"
            "_checkpoint_scenario()")
        return [sys.executable, "-I", "-S", "-B", "-c", code, str(RUNTIME_ROOT), str(ROOT), MODE]

    def test_process_barriers_order_real_domain_transitions(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.checkpoint_command(), cwd=self.workspace.workspace,
                               env=self.workspace.env, output_dir=self.artifacts / "child") as child:
                barrier.wait_until("prepared")
                self.assertFalse((self.workspace.workspace / "late.json").exists())
                first = json.loads((self.workspace.workspace / "prepared.json").read_text())
                self.assertEqual(first["prepared_revision"], 1)
                barrier.release("prepared")
                barrier.wait_until("late-recorded")
                late = json.loads((self.workspace.workspace / "late.json").read_text())
                self.assertEqual(late["after_reset_epoch"], 3)
                self.assertIsNone(late["late_result_selected"])
                self.assertFalse(late["late_result_ready"])
                self.assertFalse((self.workspace.workspace / "outcome.json").exists())
                barrier.release("late-recorded")
                result = child.wait(timeout=30)
                self.assertEqual(result.returncode, 0, Path(result.stderr).read_text())
                barrier.wait_closed()
        actual = json.loads(Path(result.stdout).read_text())
        self.assertEqual(actual["failed_external_state"], "aborted")
        self.assertEqual(actual["success_after_reset_state"], "observed-unqualified")

    def test_kill_at_known_checkpoint_is_interrupted_without_later_transition(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.checkpoint_command(), cwd=self.workspace.workspace,
                               env=self.workspace.env, output_dir=self.artifacts / "child") as child:
                barrier.wait_until("prepared")
                child.kill()
                result = child.wait(timeout=30)
                barrier.wait_closed()
        self.assertEqual(result.returncode, -signal.SIGKILL)
        self.assertEqual(result.outcome, "interrupted")
        self.assertTrue((self.workspace.workspace / "prepared.json").is_file())
        self.assertFalse((self.workspace.workspace / "late.json").exists())
        self.assertFalse((self.workspace.workspace / "outcome.json").exists())

    def test_architecture_and_ownership_check_actual_payload_and_frozen_metadata(self):
        inspection = self.workspace.workspace / "static-inspection"
        (inspection / "src").mkdir(parents=True)
        shutil.copyfile(ROOT / "pyproject.toml", inspection / "pyproject.toml")
        shutil.copytree(RUNTIME_ROOT / "ledgislate", inspection / "src/ledgislate",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.assertEqual(payload_identity(inspection / "src"), self.before)
        imports = check_imports(inspection)
        self.assertTrue(imports["passed"])
        self.assertGreater(len(imports["modules"]), 10)
        self.assertEqual(imports["policy"]["runtime_dependencies"], [])
        links = check_links(ROOT)
        requirements = check_requirements(ROOT)
        self.assertTrue(links["ok"])
        self.assertTrue(requirements["ok"])
        self.assertEqual(requirements["requirements"], 36)
        facts = {"mode": MODE, "runtime_root": str(RUNTIME_ROOT),
                 "static_copy_identity": payload_identity(inspection / "src"),
                 "metadata_root": str(ROOT), "imports": imports,
                 "links": links, "requirements": requirements}
        (self.artifacts / "architecture.json").write_text(
            json.dumps(facts, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def test_public_report_probe_runs_actual_runtime_in_fresh_isolated_process(self):
        origin_probe = (
            "\nimport hashlib,pathlib\n"
            "root=pathlib.Path(sys.argv[1]).resolve()\n"
            "for name,module in tuple(sys.modules.items()):\n"
            " if name=='ledgislate' or name.startswith('ledgislate.'):\n"
            "  path=pathlib.Path(module.__file__).resolve()\n"
            "  assert path.is_relative_to(root/'ledgislate'), (name,str(path))\n"
            "  print(json.dumps({'module':name,'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}))\n")
        result = self.process([sys.executable, "-I", "-S", "-B", "-c", PROBE + origin_probe,
                               str(RUNTIME_ROOT)])
        self.assertEqual(result.returncode, 0, Path(result.stderr).read_text())
        self.assertEqual(Path(result.stderr).read_bytes(), b"")
        facts = [json.loads(line) for line in Path(result.stdout).read_text().splitlines()]
        self.assertTrue(facts[0]["ok"])
        self.assertEqual(len(facts[0]["checks"]), 9)
        self.assertIn("bypass_isolation", facts[0]["checks"])
        self.assertIn("ledger_value_types", facts[0]["checks"])
        self.assertIn("workflow_value_types", facts[0]["checks"])
        self.assertGreater(len(facts[1:]), 1)
        for origin in facts[1:]:
            relative = Path(origin["path"]).relative_to(RUNTIME_ROOT.resolve()).as_posix()
            self.assertEqual(origin["sha256"], self.before[relative]["sha256"])

    def test_workers_reject_uncaptured_interpreter_caches_before_import(self):
        for mode in ("source", "installed"):
            for cache in ("__pycache__", "orphan.pyc", "orphan.pyo"):
                with self.subTest(mode=mode, cache=cache):
                    name = mode + "-" + cache.replace(".", "-")
                    fixture = self.workspace.workspace / name
                    fixture.mkdir()
                    runtime = fixture / "src" if mode == "source" else fixture / "site-packages"
                    package = runtime / "ledgislate"
                    package.mkdir(parents=True)
                    (package / "__init__.py").write_text("raise AssertionError('must not import')\n")
                    if cache == "__pycache__":
                        (package / cache).mkdir()
                    else:
                        (package / cache).write_bytes(b"unadmitted compiled bytes")
                    identity = self.artifacts / (name + "-identity.json")
                    journal = self.artifacts / (name + "-events.jsonl")
                    result = self.process([
                        sys.executable, "-I", "-S", "-B", str(ROOT / "tests/foundations_worker.py"),
                        "--root", str(fixture), "--journal", str(journal), "--mode", mode,
                        "--runtime-root", str(runtime), "--identity-output", str(identity),
                        "test_foundations_integration"])
                    self.assertEqual(result.returncode, 1)
                    facts = json.loads(identity.read_text())
                    self.assertIs(facts["passed"], False)
                    self.assertIn("may not contain interpreter caches", facts["error"])
                    self.assertFalse(journal.exists())

    def test_installed_worker_rejects_source_package_in_its_test_root(self):
        fixture = self.workspace.workspace / "bad-installed-root"
        (fixture / "src").mkdir(parents=True)
        identity = self.artifacts / "rejected-worker-identity.json"
        result = self.process([sys.executable, "-I", "-S", "-B", str(ROOT / "tests/foundations_worker.py"),
                               "--root", str(fixture), "--journal", str(self.artifacts / "rejected-events.jsonl"),
                               "--mode", "installed", "--runtime-root", str(RUNTIME_ROOT),
                               "--identity-output", str(identity), "test_foundations_integration"])
        self.assertEqual(result.returncode, 1)
        facts = json.loads(identity.read_text())
        self.assertIs(facts["passed"], False)
        self.assertIn("must not contain a source package", facts["error"])
        self.assertFalse((self.artifacts / "rejected-events.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
