"""Epoch barriers under real concurrent processes, late results and retries."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import CaseBook, open_case
from ledgislate.domain.contracts import Candidate, Gate, Projection, Qualification, evaluate
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.history import results_of
from ledgislate.domain.identity import canonical_json, new_id
from ledgislate.domain.provenance import Origin, origin_from_request
from ledgislate.domain.resets import apply_reset, preview_reset
from ledgislate.domain.results import EvidenceRef, record_result
from ledgislate.domain.tickets import issue_ticket
from ledgislate.services.policy import create_qualification
from ledgislate.storage.cases import load_cases, transact
from ledgislate.storage.files import create_root
from test_policy_revisions import gate, profile
from test_qualification_cases import MAIN
from tools.checks.process import ProcessBarrier, run_process

WORKER = str(Path(__file__).resolve().parent / "case_worker.py")
CASE = new_id("qualification", b"\x07" * 16)
SOURCE = gate("unit") + gate("integration") + profile(("unit", "integration"))
NOTE = EvidenceRef("cap-log", "message", "owned_original")


def op(number):
    return new_id("operation", number.to_bytes(16, "big"))


class Epochs(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-epochs-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")
        empty = Qualification(str(CASE), Candidate("candidate", "content"), "unfrozen",
                              tuple(Gate(n, 0, Projection((("src", "v1"),)))
                                    for n in ("unit", "integration")))
        q = create_qualification(empty, SOURCE, "commit")
        transact(self.root, op(1), b'{"open":1}',
                 lambda book: open_case(book, q, MAIN, case_id=CASE))
        self.count = 0

    def reset(self, number, request_id, gate_name="unit", reason="wrong environment"):
        def change(book):
            preview = preview_reset(book, CASE, (gate_name,), reason=reason)
            return apply_reset(book, CASE, preview, reason=reason, request_id=request_id)
        return transact(self.root, op(number), canonical_json({"reset": request_id}), change)

    def state(self, gate_name="unit"):
        q = load_cases(self.root).get(CASE).qualification
        return {g.gate_id: (g.applicability, g.outcome) for g in evaluate(q).gates}[gate_name]

    def worker(self, *arguments, barrier=None):
        self.count += 1
        options = {"cwd": self.base, "output_dir": self.base / f"process-{self.count}"}
        command = [sys.executable, "-B", WORKER, str(self.root.path), "start", *map(str, arguments)]
        return barrier.spawn(command, **options) if barrier else run_process(command, timeout=60,
                                                                             **options)

    def test_run_started_before_reset_cannot_clear_the_new_epoch(self):
        with ProcessBarrier() as barrier:
            with self.worker("unit", 1, "late-pass", "pause", barrier=barrier) as child:
                barrier.wait_until("started", timeout=30)
                self.reset(10, "reset-1")
                barrier.release("started", timeout=30)
                result = child.wait(timeout=60)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(Path(result.stdout).read_text()), {"applicability": "missing"})
        self.assertEqual(self.state(), ("missing", None))
        case = load_cases(self.root).get(CASE)
        self.assertEqual([(e.subject, dict(e.facts)["epoch"]) for e in results_of(case, "unit")],
                         [("late-pass", "0")])
        ticket = new_id("ticket", (2).to_bytes(16, "big"))
        fresh = self.worker("unit", 2, "fresh-pass")
        self.assertEqual(json.loads(Path(fresh.stdout).read_text()), {"applicability": "current"})
        self.assertEqual(self.state(), ("current", "passed"))
        self.assertEqual(ticket.kind, "ticket")

    def test_run_finished_before_reset_is_cleared_by_it(self):
        done = self.worker("unit", 1, "early-pass")
        self.assertEqual(json.loads(Path(done.stdout).read_text()), {"applicability": "current"})
        self.reset(10, "reset-1")
        self.assertEqual(self.state(), ("missing", None))

    def test_reattaching_identical_old_bytes_cannot_bypass_the_epoch(self):
        self.worker("unit", 1, "original")
        self.reset(10, "reset-1")
        imported = origin_from_request({"kind": "imported_report", "run": "ci-1",
                                        "candidate": "candidate", "epoch": 0})

        def reattach(book):
            book = issue_ticket(book, CASE, "unit", ticket_id=new_id("ticket", b"\x09" * 16),
                                request="reattach")[0]
            return record_result(book, CASE, new_id("ticket", b"\x09" * 16), result_id="reattached",
                                 outcome="passed", evidence=(NOTE,), origin=imported)

        with self.assertRaisesRegex(InvalidRequest, "different candidate or epoch"):
            transact(self.root, op(11), b'{"reattach":1}', reattach)
        self.assertEqual(self.state(), ("missing", None))
        manual = Origin("manual_assertion", actor="agent")

        def new_assertion(book):
            book = issue_ticket(book, CASE, "unit", ticket_id=new_id("ticket", b"\x0a" * 16),
                                request="new")[0]
            return record_result(book, CASE, new_id("ticket", b"\x0a" * 16), result_id="new-cycle",
                                 outcome="passed", evidence=(NOTE,), origin=manual)

        transact(self.root, op(12), b'{"assert":1}', new_assertion)
        self.assertEqual(self.state(), ("current", "passed"))
        history = results_of(load_cases(self.root).get(CASE), "unit")
        self.assertEqual([(e.subject, dict(e.facts)["epoch"], dict(e.facts)["evidence"])
                          for e in history],
                         [("original", "0", "cap-log"), ("new-cycle", "1", "cap-log")])

    def test_duplicate_reset_requests_increment_once(self):
        first, _ = self.reset(10, "reset-1")
        again, _ = self.reset(10, "reset-1")
        self.assertTrue(again.replayed)
        self.assertEqual(again.pointer, first.pointer)
        epochs = {g.id: g.epoch for g in load_cases(self.root).get(CASE).qualification.gates}
        self.assertEqual(epochs, {"unit": 1, "integration": 0})
        self.reset(11, "reset-2")
        epochs = {g.id: g.epoch for g in load_cases(self.root).get(CASE).qualification.gates}
        self.assertEqual(epochs["unit"], 2)

    def test_independent_gate_is_untouched(self):
        self.worker("integration", 1, "int-pass")
        self.reset(10, "reset-1")
        self.assertEqual(self.state("integration"), ("current", "passed"))


if __name__ == "__main__":
    unittest.main()
