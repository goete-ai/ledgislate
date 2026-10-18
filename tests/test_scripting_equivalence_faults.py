"""Three real scripting paths under validation, publication and output faults.

The service, public Python builder and JSON command receive the same requests
against byte-identical copies of one real ledger. Faults interrupt the actual
filesystem publisher, including exact-request recovery. Assertions inspect the
visible generation as well as adapter results; an error is never assumed to
mean that nothing was published.

The installed launcher copies this file and ``scripting_equivalence.py`` outside
the checkout. ``--json-worker`` also exercises the real CLI with a closed pipe.
"""

from __future__ import annotations

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from copy import deepcopy
from dataclasses import asdict, dataclass
import errno
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
if (ROOT / "src").is_dir():
    sys.path.insert(0, str(ROOT / "src"))

from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.errors import LedgislateError, StorageFailure
from ledgislate.services import batches
from ledgislate.storage import cases as case_storage
from ledgislate.storage.publication import read_root
from ledgislate.storage.recovery import (ABANDON, CLEAN, CLEANUP, ROLL_FORWARD,
                                         diagnose, lookup as recovery_lookup)
from ledgislate.wiring import FileLedger
from scripting_equivalence import (INTERFACES, fixed_sources, make_fixture,
                                    python_batch, tree_digest)


def json_value(value):
    """Only convert tuple/dataclass transport shapes; retain every actual field."""
    return json.loads(json.dumps(value))


@dataclass
class Invocation:
    code: str | None
    message: str | None
    result: dict | None
    publication: dict | None
    exit_status: int | None = None
    stdout: str = ""
    stderr: str = ""


def invoke(interface, state, request, *, preview=False, expected_preview=None,
           stdout=None, engine=None):
    """Execute an adapter, preserving its typed error instead of fabricating one."""
    if interface == "json":
        arguments = ["apply", "--request", "-", "--state-root", str(state), "--json"]
        if preview:
            arguments.append("--preview")
        if expected_preview is not None:
            arguments += ["--expected-preview", expected_preview]
        output = stdout if stdout is not None else io.StringIO()
        errors = io.StringIO()
        raw = json.dumps(request, ensure_ascii=True).encode("utf-8")
        with io.TextIOWrapper(io.BytesIO(raw)) as incoming, patch("sys.stdin", incoming), \
                redirect_stdout(output), redirect_stderr(errors):
            status = cli_main(arguments, ledger=engine or FileLedger())
        out, err = output.getvalue(), errors.getvalue()
        envelope = json.loads(err if status else out)
        error = envelope["error"]
        return Invocation(None if error is None else error["code"],
                          None if error is None else error["message"],
                          envelope["result"], envelope["publication"], status, out, err)
    try:
        if interface == "service":
            ledger = engine or FileLedger()
            root = ledger.admit_root(str(state))
            parsed = batches.parse_request(json.dumps(request).encode("utf-8"))
            if preview:
                effects, fingerprint, readiness = batches.preview(ledger, root, parsed)
                result = {"request_id": parsed.request_id, "applied": False,
                          "fingerprint": fingerprint, "effects": batches.effects_json(effects),
                          "readiness": [{"qualification": q, "ready": r, "not_ready": list(g)}
                                        for q, r, g in readiness]}
                return Invocation(None, None, result, None)
            effects, fingerprint, published = batches.apply(
                ledger, root, parsed, expected_preview=expected_preview)
            result = {"request_id": parsed.request_id, "applied": True,
                      "state": published["state"], "fingerprint": fingerprint,
                      "effects": batches.effects_json(effects),
                      "bindings": published["receipt"]["bindings"]}
            publication = {key: published[key] for key in ("state", "generation", "sequence")}
            publication["request_id"] = parsed.request_id
        elif interface == "python":
            ledger = api.Ledger.open(str(state))
            proposal = python_batch(ledger, request)
            if preview:
                reviewed = proposal.preview()
                result = {"request_id": request["request_id"], "applied": False,
                          "fingerprint": reviewed.fingerprint,
                          "effects": batches.effects_json(reviewed.effects),
                          "readiness": [asdict(row) for row in reviewed.readiness]}
                return Invocation(None, None, json_value(result), None)
            receipt = proposal.apply(expected_preview=expected_preview)
            result = {"request_id": receipt.request_id, "applied": True,
                      "state": receipt.state, "fingerprint": receipt.fingerprint,
                      "effects": batches.effects_json(receipt.effects),
                      "bindings": [asdict(row) for row in receipt.bindings]}
            publication = {"state": receipt.state, "request_id": receipt.request_id,
                           "generation": receipt.generation, "sequence": receipt.sequence}
        else:
            raise AssertionError(f"unknown interface {interface}")
        return Invocation(None, None, json_value(result), publication)
    except LedgislateError as error:
        return Invocation(error.code, error.message, None, None)


def visible(state):
    """Authoritative generation, cases, tickets, origins and public snapshots."""
    engine = FileLedger()
    root = engine.admit_root(str(state))
    ledger = api.Ledger.open(str(state))
    return (read_root(root), engine.load_cases(root),
            tuple(ledger.qualification(row.id).snapshot() for row in ledger.cases()))


@contextmanager
def publication_fault(point):
    """Inject only the named checkpoint; use the real transaction and publisher."""
    reached = []

    def stop(current):
        if current == point:
            reached.append(current)
            raise StorageFailure(f"injected publication fault at {current}")

    def transact(engine, root, operation, request, change, *, receipt=None):
        published, book = case_storage.transact(
            root, operation, request, change, receipt=receipt, checkpoint=stop)
        engine.publications.append({"state": "replayed" if published.replayed else "published",
                                    "generation": str(published.pointer.generation),
                                    "sequence": published.pointer.sequence})
        return book

    with patch.object(FileLedger, "transact", transact):
        yield reached


@contextmanager
def recovery_fault(point):
    reached = []

    def stop(current):
        if current == point:
            reached.append(current)
            raise StorageFailure(f"injected recovery fault at {current}")

    def lookup(root, operation, request, **options):
        return recovery_lookup(root, operation, request, checkpoint=stop, **options)

    with patch.object(case_storage, "lookup", lookup):
        yield reached


class FailingOutput(io.StringIO):
    def __init__(self, when):
        super().__init__()
        self.when = when

    def write(self, text):
        if self.when == "write":
            raise BrokenPipeError(errno.EPIPE, "closed downstream pipe")
        return super().write(text)

    def flush(self):
        if self.when == "flush":
            raise OSError(errno.ENOSPC, "buffered output cannot be flushed")
        return super().flush()


class FaultEquivalence(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate adapter faults ")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        with fixed_sources("fault-fixture"):
            self.fixture = make_fixture(self.base)
        self.copy_number = 0

    def copies(self):
        self.copy_number += 1
        roots = {}
        for interface in INTERFACES:
            root = self.base / f"case-{self.copy_number}-{interface}"
            shutil.copytree(self.fixture.state, root)
            roots[interface] = root
        return roots

    def reset(self, *gates, **extra):
        return {"op": "reset", "qualification": self.fixture.case,
                "gates": list(gates), "reason": "requalify exact inspected inputs", **extra}

    def record(self, gate="unit", **extra):
        return {"op": "record", "qualification": self.fixture.case, "gate": gate,
                "outcome": "failed", "actor": "script", "evidence": [], **extra}

    def request(self, name, *operations, expected=None):
        return {"schema": 1, "request_id": name,
                "expected": {self.fixture.case: self.fixture.snapshot().revision}
                if expected is None else expected, "operations": list(operations)}

    def assert_success(self, call):
        self.assertIsNone(call.code, call)
        if call.exit_status is not None:
            self.assertEqual(call.exit_status, 0, call)
        return call

    def assert_error(self, call, code, *, request=None, unknown=False):
        self.assertEqual(call.code, code, call)
        self.assertIsNone(call.result, call)
        if call.exit_status is not None:
            self.assertEqual(call.exit_status, 3 if code in
                             ("storage_failure", "integrity_failure", "pending_recovery")
                             else 2, call)
            if unknown:
                self.assertEqual(call.publication,
                                 {"state": "unknown", "request_id": request})

    def assert_equivalent(self, values):
        reference = values[INTERFACES[0]]
        for interface in INTERFACES[1:]:
            self.assertEqual(values[interface], reference, interface)

    def assert_rejected_everywhere(self, request, code):
        for preview in (True, False):
            observations = {}
            for interface, state in self.copies().items():
                with self.subTest(request=request["request_id"], preview=preview,
                                  interface=interface):
                    before = visible(state)
                    disk = tree_digest(state)
                    with fixed_sources("reject:" + request["request_id"]):
                        call = invoke(interface, state, request, preview=preview)
                    self.assert_error(call, code)
                    self.assertEqual(visible(state), before,
                                     "a rejected request changed the visible generation")
                    self.assertEqual(diagnose(FileLedger().admit_root(str(state))).state, CLEAN)
                    if preview:
                        self.assertEqual(tree_digest(state), disk, "preview wrote to the ledger")
                    observations[interface] = visible(state)
            self.assert_equivalent(observations)

    def test_validation_fences_and_error_categories_agree(self):
        snapshot = self.fixture.snapshot()
        requests = [
            (self.request("missing-expected", self.reset("unit"), expected={}), "invalid_request"),
            (self.request("empty-operations"), "invalid_request"),
            (self.request("wildcard", self.reset("unit*")), "invalid_request"),
            (self.request("duplicate-target", self.reset("unit", "unit")), "invalid_request"),
            (self.request("unknown-gate", self.reset("not-in-captured-population")), "invalid_request"),
            (self.request("invalid-outcome", self.record(outcome="success")), "invalid_request"),
            (self.request("stale-case", self.reset("unit"),
                          expected={self.fixture.case: snapshot.revision + 1}), "conflict"),
            (self.request("stale-epoch", self.reset("unit", expected_epochs={"unit": 99})), "conflict"),
            (self.request("missing-capture", self.record(evidence=[{
                "capture": "cap_" + "f" * 32, "kind": "message",
                "availability": "owned_original"}])), "invalid_request"),
            (self.request("foreign-import", self.record(outcome="passed",
                evidence=[{"message": "external report"}], **{"import": {
                    "run": "external-17", "epoch": 0, "candidate": "different-candidate"}})),
             "invalid_request"),
        ]
        for field, wrong in (("candidate_id", "different-candidate"),
                             ("policy_revision", "different-policy"),
                             ("population_revision", "sha256:" + "f" * 64)):
            expected = snapshot.expected(["unit"])
            expected[field] = wrong
            requests.append((self.request("fence-" + field, self.reset("unit"),
                                          expected={self.fixture.case: expected}), "conflict"))
        # Nine valid proposed changes cannot escape when the tenth sees a stale epoch.
        mixed = [self.reset("unit") for _ in range(9)]
        mixed.append(self.reset("unit", expected_epochs={"unit": 0}))
        requests.append((self.request("tenth-invalid", *mixed), "conflict"))
        for request, code in requests:
            self.assert_rejected_everywhere(request, code)

    def test_reset_cannot_launder_old_capture_ticket_or_import(self):
        before_request = self.request("before-reset", self.record(
            outcome="passed", evidence=[{"message": "report from original run"}]))
        with fixed_sources("before-reset"):
            self.assert_success(invoke("python", self.fixture.state, before_request))
        output, errors = io.StringIO(), io.StringIO()
        with fixed_sources("old-ticket"), redirect_stdout(output), redirect_stderr(errors):
            status = cli_main(["attempt", "start", "--qualification", self.fixture.case,
                               "--gate", "unit", "--request-id", "old-ticket",
                               "--state-root", str(self.fixture.state), "--json"], ledger=FileLedger())
        self.assertEqual(status, 0, errors.getvalue())
        ticket = json.loads(output.getvalue())["result"]["ticket"]
        snapshot = self.fixture.snapshot()
        old = next(row for row in snapshot.results if row.id == snapshot.gate("unit").selected)
        handle = old.evidence[0]
        cases = (
            self.request("old-capture", self.reset("unit"), self.record(outcome="passed", evidence=[{
                "capture": handle.capture, "kind": handle.kind,
                "availability": handle.availability}])),
            self.request("old-ticket", self.reset("unit"), {
                "op": "finish", "qualification": self.fixture.case, "ticket": ticket,
                "outcome": "passed", "actor": "script",
                "evidence": [{"message": "late original run"}]}),
            self.request("old-import", self.reset("unit"), self.record(outcome="passed",
                evidence=[{"message": "old external report"}], **{"import": {
                    "run": "original-external-run", "epoch": 0,
                    "candidate": snapshot.candidate.id}})),
        )
        for request in cases:
            self.assert_rejected_everywhere(request, "conflict")

    def test_changed_preview_input_is_a_conflict_without_partial_publication(self):
        self.fixture.report.write_text("reviewed exact report bytes\n", encoding="utf-8")
        request = self.request("changed-report", self.reset("unit"), self.record(
            outcome="passed", evidence=[{"file": str(self.fixture.report)}]))
        roots = self.copies()
        before, previews = {}, {}
        for interface, state in roots.items():
            before[interface] = visible(state)
            disk = tree_digest(state)
            with fixed_sources("changed-report"):
                previews[interface] = self.assert_success(
                    invoke(interface, state, request, preview=True)).result
            self.assertEqual(tree_digest(state), disk)
        self.assert_equivalent(previews)
        self.fixture.report.write_text("different bytes after review\n", encoding="utf-8")
        for interface, state in roots.items():
            with self.subTest(interface=interface), fixed_sources("changed-report"):
                call = invoke(interface, state, request,
                              expected_preview=previews[interface]["fingerprint"])
                self.assert_error(call, "conflict")
                self.assertIn("changed inputs", call.message)
                self.assertEqual(visible(state), before[interface])
                self.assertEqual(diagnose(FileLedger().admit_root(str(state))).state, CLEAN)

    def test_corrupt_generation_has_the_same_integrity_error_and_cannot_be_overwritten(self):
        request = self.request("damaged-generation", self.reset("unit"), self.record())
        repaired = {}
        for interface, state in self.copies().items():
            with self.subTest(interface=interface):
                root = FileLedger().admit_root(str(state))
                pointer = read_root(root)
                manifest = state / "generations" / f"{pointer.generation}.json"
                original = manifest.read_bytes()
                manifest.write_bytes(original + b"\n")  # A real digest mismatch on disk.
                damaged = tree_digest(state)
                for preview in (True, False):
                    call = invoke(interface, state, request, preview=preview)
                    self.assert_error(call, "integrity_failure")
                    self.assertEqual(tree_digest(state), damaged,
                                     "the adapter overwrote or repaired corrupt state implicitly")
                manifest.write_bytes(original)  # Undo only this test's deliberate alteration.
                call = self.assert_success(invoke(interface, state, request))
                repaired[interface] = (visible(state), call.result, call.publication)
        self.assert_equivalent(repaired)

    def test_publication_faults_have_equal_visible_states_and_exact_recovery(self):
        rows = (("intent:after:directory-sync", ABANDON, False),
                ("root:before:publish", ROLL_FORWARD, False),
                ("root:after:publish", CLEANUP, True),
                ("before:cleanup", CLEANUP, True),
                ("after:cleanup", CLEAN, True))
        for point, diagnosis, published in rows:
            request = self.request("fault:" + point, self.reset("unit"), self.record())
            observations, recovered = {}, {}
            for interface, state in self.copies().items():
                with self.subTest(point=point, interface=interface):
                    before = visible(state)
                    with fixed_sources("publication-fault"), publication_fault(point) as reached:
                        failed = invoke(interface, state, request)
                    self.assertEqual(reached, [point], "the intended publisher fault was not reached")
                    self.assert_error(failed, "storage_failure", request=request["request_id"],
                                      unknown=True)
                    root = FileLedger().admit_root(str(state))
                    self.assertEqual(diagnose(root).state, diagnosis)
                    current = api.Ledger.open(str(state)).qualification(self.fixture.case).snapshot()
                    initial = next(row for row in before[2] if row.id == self.fixture.case)
                    self.assertEqual(current.gate("unit").epoch,
                                     initial.gate("unit").epoch + int(published))
                    self.assertEqual(len(current.results), len(initial.results) + int(published))
                    if not published:
                        self.assertEqual(visible(state), before)
                    observations[interface] = (visible(state), diagnose(root))
                    if diagnosis != CLEAN:
                        unrelated = deepcopy(request)
                        unrelated["request_id"] += ":unrelated"
                        disk = tree_digest(state)
                        call = invoke(interface, state, unrelated)
                        self.assert_error(call, "pending_recovery",
                                          request=unrelated["request_id"], unknown=True)
                        self.assertEqual(tree_digest(state), disk,
                                         "an unrelated request performed someone else's recovery")
                    with fixed_sources("publication-retry"):
                        retry = self.assert_success(invoke(interface, state, request))
                    expected_state = "published" if diagnosis == ABANDON else "replayed"
                    self.assertEqual(retry.publication["state"], expected_state)
                    self.assertEqual(diagnose(root).state, CLEAN)
                    final = api.Ledger.open(str(state)).qualification(self.fixture.case).snapshot()
                    self.assertEqual(final.gate("unit").epoch, initial.gate("unit").epoch + 1)
                    self.assertEqual(len(final.results), len(initial.results) + 1)
                    self.assertEqual(read_root(root).sequence, before[0].sequence + 1)
                    disk = tree_digest(state)
                    again = self.assert_success(invoke(interface, state, request))
                    self.assertEqual(again.publication["state"], "replayed")
                    self.assertEqual(again.result, {**retry.result, "state": "replayed"})
                    self.assertEqual(tree_digest(state), disk, "receipt retry wrote a second effect")
                    recovered[interface] = (visible(state), again.result, again.publication)
            self.assert_equivalent(observations)
            self.assert_equivalent(recovered)

    def test_exact_retry_interrupted_during_recovery_retains_identity(self):
        request = self.request("recover-same-request", self.reset("unit"), self.record())
        final_states = {}
        for index, (interface, state) in enumerate(self.copies().items()):
            with self.subTest(interface=interface):
                with publication_fault("root:before:publish"):
                    self.assert_error(invoke(interface, state, request), "storage_failure",
                                      request=request["request_id"], unknown=True)
                root = FileLedger().admit_root(str(state))
                self.assertEqual(diagnose(root).state, ROLL_FORWARD)
                with recovery_fault("recover:root:after:publish") as reached:
                    call = invoke(interface, state, request)
                self.assertEqual(reached, ["recover:root:after:publish"])
                self.assert_error(call, "storage_failure", request=request["request_id"], unknown=True)
                self.assertEqual(diagnose(root).state, CLEANUP)
                # The same canonical request is recognizable at another public adapter.
                next_interface = INTERFACES[(index + 1) % len(INTERFACES)]
                receipt = self.assert_success(invoke(next_interface, state, request))
                self.assertEqual(receipt.publication["state"], "replayed")
                self.assertEqual(diagnose(root).state, CLEAN)
                final_states[interface] = (visible(state), receipt.result, receipt.publication)
        self.assert_equivalent(final_states)

    def test_reused_engine_does_not_report_a_prior_commands_publication(self):
        state = self.copies()["json"]
        engine = FileLedger()
        first = self.request("earlier-command", self.reset("integration"))
        self.assert_success(invoke("json", state, first, engine=engine))
        snapshot = api.Ledger.open(str(state)).qualification(self.fixture.case).snapshot()
        request = self.request("current-command", self.reset("unit"),
                               expected={self.fixture.case: snapshot.revision})
        with publication_fault("root:before:publish"):
            call = invoke("json", state, request, engine=engine)
        self.assert_error(call, "storage_failure", request="current-command", unknown=True)
        retried = self.assert_success(invoke("json", state, request, engine=engine))
        self.assertEqual(retried.publication["state"], "replayed")
        self.assertEqual(retried.publication["request_id"], "current-command")

    def test_write_and_flush_failures_preserve_the_same_receipt_and_visible_state(self):
        for failure in ("write", "flush"):
            request = self.request("output-" + failure, self.reset("unit"), self.record(
                outcome="passed", evidence=[{"message": "fresh exact report"}]))
            outcomes, observations = {}, {}
            roots = self.copies()
            for interface, state in roots.items():
                with self.subTest(failure=failure, interface=interface), fixed_sources("output:" + failure):
                    call = invoke(interface, state, request,
                                  stdout=FailingOutput(failure) if interface == "json" else None)
                    if interface == "json":
                        self.assertEqual((call.code, call.exit_status), ("output_failed", 4), call)
                        self.assertNotIn("Traceback", call.stderr)
                        self.assertEqual(call.publication["state"], "published")
                    else:
                        self.assert_success(call)
                    outcomes[interface] = (call.result, call.publication)
                    observations[interface] = visible(state)
                    disk = tree_digest(state)
                    replay = self.assert_success(invoke(interface, state, request))
                    self.assertEqual(replay.publication, {**call.publication, "state": "replayed"})
                    self.assertEqual(replay.result, {**call.result, "state": "replayed"})
                    self.assertEqual(tree_digest(state), disk)
            self.assert_equivalent(outcomes)
            self.assert_equivalent(observations)

    def test_real_closed_stdout_process_matches_service_and_python_receipts(self):
        request = self.request("closed-process-output", self.reset("unit"), self.record(
            outcome="passed", evidence=[{"message": "one real process report"}]))
        request_path = self.base / "pipe-request.json"
        request_path.write_text(json.dumps(request), encoding="utf-8")
        roots, outcomes, observations = self.copies(), {}, {}
        for interface in ("service", "python"):
            with fixed_sources("closed-pipe"):
                call = self.assert_success(invoke(interface, roots[interface], request))
            outcomes[interface] = (call.result, call.publication)
            observations[interface] = visible(roots[interface])
        arguments = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                     "--json-worker", str(roots["json"]), str(request_path), "closed-pipe"]
        environment = {key: value for key, value in os.environ.items()
                       if key in ("PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP",
                                  "TMP", "LANG", "LC_ALL", "TZ")}
        reader, writer = os.pipe()
        os.close(reader)
        try:
            result = subprocess.run(arguments, cwd=self.base, env=environment,
                                    stdout=writer, stderr=subprocess.PIPE, text=True, timeout=60)
        finally:
            os.close(writer)
        log_path = os.environ.get("LEDGISLATE_EQUIVALENCE_COMMAND_LOG")
        if log_path:
            with Path(log_path).open("a", encoding="utf-8") as log:
                log.write(json.dumps({"scenario": "closed-stdout-batch", "argv": arguments,
                                      "cwd": str(self.base), "exit_status": result.returncode,
                                      "stdout": None, "stderr": result.stderr,
                                      "stdout_disposition": "pipe with its reader closed"}) + "\n")
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)
        envelope = json.loads(result.stderr)
        self.assertEqual(envelope["error"]["code"], "output_failed")
        self.assertEqual(envelope["publication"]["request_id"], request["request_id"])
        outcomes["json"] = (envelope["result"], envelope["publication"])
        observations["json"] = visible(roots["json"])
        self.assert_equivalent(outcomes)
        self.assert_equivalent(observations)
        disk = tree_digest(roots["json"])
        retry = subprocess.run(arguments, cwd=self.base, env=environment,
                               capture_output=True, text=True, timeout=60)
        if log_path:
            with Path(log_path).open("a", encoding="utf-8") as log:
                log.write(json.dumps({"scenario": "closed-stdout-exact-retry", "argv": arguments,
                                      "cwd": str(self.base), "exit_status": retry.returncode,
                                      "stdout": retry.stdout, "stderr": retry.stderr}) + "\n")
        self.assertEqual(retry.returncode, 0, retry.stderr)
        replay = json.loads(retry.stdout)
        self.assertEqual(replay["publication"], {**envelope["publication"], "state": "replayed"})
        self.assertEqual(replay["result"], {**envelope["result"], "state": "replayed"})
        self.assertEqual(tree_digest(roots["json"]), disk)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--json-worker":
        _, _, state, request_path, seed = sys.argv
        with fixed_sources(seed):
            raise SystemExit(cli_main(["apply", "--request", request_path,
                                       "--state-root", state, "--json"], ledger=FileLedger()))
    unittest.main()
