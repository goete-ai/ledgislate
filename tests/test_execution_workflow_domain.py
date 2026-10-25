"""Task 10.05 publication seams and frozen-rule negative controls."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from ledgislate.domain.catalogue import parse_catalogue
from ledgislate.domain.codec import decode, encode
from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure
from ledgislate.domain.identity import parse_id
from ledgislate.domain.reports import ticket_report_binding
from ledgislate.services import execution
from ledgislate.wiring import FileLedger
from test_execution_runner import ExecutionFixture
from test_execution_reports import document
from test_policy_revisions import gate, profile
from platform_support import requires_execution_capture

EXIT_POLICY = gate("check", inputs={"mode": "candidate"},
                   evidence={"accept": ["execution"], "execution": "exit_zero"}) + profile(("check",))
REPORT_POLICY = gate("check", inputs={"mode": "candidate"},
                     evidence={"accept": ["file"], "report": {}}) + profile(("check",))
PLAN = {"inventory_complete": True, "shards": [{"id": "one", "expected": [["row", "case"]]}]}


class LostReply(FileLedger):
    def __init__(self, operation):
        super().__init__()
        self.lose_operation = operation
        self.lost = False

    def transact(self, root, operation, request, change, *, receipt=None):
        value = super().transact(root, operation, request, change, receipt=receipt)
        if operation == self.lose_operation and not self.lost:
            self.lost = True
            raise StorageFailure("injected lost reply after durable phase publication")
        return value


class WorkflowPublication(ExecutionFixture):
    def report_ticket(self):
        _, candidate = self.snapshot()
        case_id, _ = self.open(candidate, source=REPORT_POLICY)
        start = execution.start(self.ledger, self.root, case_id, "check", request_id="planned", plan=PLAN)
        ticket_id = parse_id(start["ticket"], "ticket")
        ticket = next(t for t in self.ledger.load_cases(self.root).get(case_id).tickets if t.id == ticket_id)
        path = self.base / "original.json"
        path.write_text(json.dumps(document(ticket.report_plan, ticket_report_binding(ticket))))
        return case_id, ticket_id, path

    @requires_execution_capture
    def test_each_lost_run_phase_retries_without_another_process(self):
        for phase in ("evaluation", "result", "selection", "complete"):
            with self.subTest(phase=phase):
                _, candidate = self.snapshot(name=phase)
                case_id, ticket = self.open(candidate, source=EXIT_POLICY)
                request = "lost-" + phase
                ledger = LostReply(execution._operation(request, phase))
                counter = self.base / (phase + ".counter")
                command = self.script("from pathlib import Path; import sys; p=Path(sys.argv[1]); "
                                      "p.write_text(p.read_text()+'x' if p.exists() else 'x')", counter)
                destination = str(self.destination())
                with self.assertRaisesRegex(StorageFailure, "injected lost reply"):
                    execution.run(ledger, self.root, case_id, ticket.id, command, request_id=request,
                                  destination=destination, auto_select=True)
                self.assertTrue(ledger.lost)
                self.assertEqual(counter.read_text(), "x")
                receipt = execution.run(self.ledger, self.root, case_id, ticket.id, command,
                    request_id=request, destination=destination, auto_select=True)
                self.assertTrue(receipt["selection"]["selected"])
                self.assertEqual(counter.read_text(), "x")
                case = self.ledger.load_cases(self.root).get(case_id)
                self.assertEqual((len(case.executions), len(case.evaluations),
                                  len(case.qualification.results), len(case.result_choices)), (1, 1, 1, 1))

    def test_lost_capture_reply_imports_original_bytes_after_path_deletion(self):
        case_id, ticket, path = self.report_ticket()
        ledger = LostReply(execution._operation("import-once", "capture"))
        with self.assertRaisesRegex(StorageFailure, "injected lost reply"):
            execution.import_report(ledger, self.root, case_id, ticket, str(path),
                                    request_id="import-once", auto_select=True)
        path.unlink()
        result = execution.import_report(self.ledger, self.root, case_id, ticket, str(path),
                                         request_id="import-once", auto_select=True)
        self.assertEqual(result["report"]["status"], "valid")
        self.assertTrue(result["selection"]["selected"])
        self.assertEqual(len(self.ledger.load_cases(self.root).get(case_id).reports), 1)

    def test_concurrent_exact_imports_share_one_capture_validation_and_choice(self):
        case_id, ticket, path = self.report_ticket()
        barrier = threading.Barrier(2)
        class RacingLedger(FileLedger):
            met_barrier = False
            def capture_report(self, root, path, max_bytes=None):
                ref = super().capture_report(root, path, max_bytes)
                if not self.met_barrier:
                    self.met_barrier = True
                    barrier.wait(timeout=15)
                return ref
        def importing():
            ledger = RacingLedger()
            # The shared publisher deliberately uses a nonblocking writer lock.
            # A contending caller repeats the exact request; it does not alter it
            # or suppress any domain/admission conflict.
            deadline = time.monotonic() + 20
            while True:
                try:
                    return execution.import_report(ledger, self.root, case_id, ticket, str(path),
                                                   request_id="concurrent", auto_select=True)
                except Conflict as error:
                    if "another writer holds the lock" not in error.message or time.monotonic() >= deadline:
                        raise
                    time.sleep(.01)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(importing) for _ in range(2)]
            results = [f.result(timeout=30) for f in futures]
        for result in results:
            self.assertTrue(result["selection"]["selected"])
        self.assertEqual({r["report"]["capture"] for r in results}, {results[0]["report"]["capture"]})
        case = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual((len(case.reports), len(case.evaluations), len(case.qualification.results),
                          len(case.result_choices)), (1, 1, 1, 1))

    @requires_execution_capture
    def test_unlaunchable_process_is_not_run_and_cannot_select_old_success(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate, source=EXIT_POLICY)
        first = execution.run(self.ledger, self.root, case_id, ticket.id, self.script("print('ok')"),
                              request_id="good", destination=str(self.destination()), auto_select=True)
        start = execution.start(self.ledger, self.root, case_id, "check", request_id="new")
        from ledgislate.domain.executions import Command
        result = execution.run(self.ledger, self.root, case_id, parse_id(start["ticket"], "ticket"),
            Command((str(self.base / "missing-executable"),)), request_id="cannot-launch",
            destination=str(self.destination()), auto_select=True)
        self.assertEqual(result["execution"]["state"], "launch_failed")
        self.assertEqual(result["evaluation"]["outcome"], "not_run")
        self.assertFalse(result["selection"]["selected"])
        with self.assertRaises(Conflict):
            execution.select(self.ledger, self.root, case_id, first["result"], request_id="old",
                expected_revision=self.ledger.load_cases(self.root).get(case_id).qualification.revision)

    @requires_execution_capture
    def test_legacy_ticket_cannot_acquire_a_new_exit_rule(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate, source=EXIT_POLICY)
        encoded = encode(ticket)
        encoded.pop("evidence_policy")
        legacy = decode(encoded)
        self.assertIsNone(legacy.evidence_policy)
        self.publish(lambda book: self.with_case(book, replace(book.get(case_id), tickets=(legacy,))))
        result = execution.run(self.ledger, self.root, case_id, ticket.id, self.script("print('zero')"),
                               request_id="legacy", destination=str(self.destination()), auto_select=True)
        self.assertIsNone(result["evaluation"]["rule"])
        self.assertIsNone(result["result"])
        self.assertFalse(result["selection"]["selected"])


class WorkflowDocuments(unittest.TestCase):
    def test_interpretation_rules_are_explicit_and_mutually_exclusive(self):
        for evidence in ({"accept": ["execution"], "execution": "success"},
                         {"accept": ["execution"], "execution": None},
                         {"accept": ["execution"], "execution": "exit_zero", "report": {}},
                         {"accept": ["execution"], "execution": True}):
            with self.subTest(evidence=evidence), self.assertRaises(InvalidRequest):
                parse_catalogue(gate("check", evidence=evidence))
        original = parse_catalogue(EXIT_POLICY)
        self.assertEqual(original.gates[0].evidence.execution, "exit_zero")

    def test_json_duplicate_keys_and_unknown_plan_fields_are_not_ignored(self):
        from ledgislate.domain.identity import TypedID
        ticket = TypedID("ticket", "1" * 32)
        for data in (b'{"shards":[],"shards":[]}', b'[]', b'{"x":NaN}', b'\xff'):
            with self.subTest(data=data), self.assertRaises(InvalidRequest):
                execution.read_document(data)
        for plan in ({**PLAN, "unreviewed": True}, {"shards": [], "inventory_complete": "yes"},
                     {"shards": [{"id": "one", "expected": [["row"]]}], "inventory_complete": True}):
            with self.subTest(plan=plan), self.assertRaises(InvalidRequest):
                execution.report_plan(plan, ticket)

    def test_environment_document_preserves_only_the_typed_categories(self):
        env = execution.environment_declarations({"toolchain": {"python": "3.13"},
            "services": {"API_TOKEN": "never store", "db": "test-v1"}})
        self.assertNotIn("never store", repr(env))
        self.assertIn(("python", "3.13"), env.toolchain)
        self.assertIn(("db", "test-v1"), env.services)
        for value in ({"tools": {}}, {"platform": []}, {"redacted": "name"}):
            with self.subTest(value=value), self.assertRaises(InvalidRequest):
                execution.environment_declarations(value)


if __name__ == "__main__":
    unittest.main()
