"""Execution output references preserve history without freezing case updates."""

from dataclasses import replace
from pathlib import Path
import sys
from unittest import mock
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.contracts import reset
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.identity import canonical_json, digest_bytes
from ledgislate.domain.tickets import issue_ticket
from ledgislate.execution import runner as runner_module
from ledgislate.storage.cases import save_cases
from ledgislate.storage.snapshots import snapshot
from test_execution_runner import ExecutionFixture
from platform_support import requires_execution_capture


class ExecutionRetention(ExecutionFixture):
    def output_path(self, output):
        return self.root.path / "objects" / "sha256" / output.object_id.split(":")[1]

    def captured_run(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        command = self.script("import os; os.write(1, b'shared stdout'); "
                              "os.write(2, b'shared stderr')")
        run = self.run_private(case_id, ticket, command)
        self.assertEqual((run.state, run.output_capture), ("finished", "complete"))
        self.assertEqual(snapshot(self.root).problems, ())
        return case_id, ticket, command, run

    def missing_object_problem(self, object_id):
        problems = snapshot(self.root, verify_objects=True).problems
        self.assertTrue(any(problem.subject == "object" and problem.name == object_id
                            and problem.kind == "missing" for problem in problems), problems)

    def reset_case(self, book, case_id):
        case = book.get(case_id)
        return self.with_case(book, replace(case, qualification=reset(
            case.qualification, ("check",), reason="new attempt after unavailable old log",
            expected_revision=case.qualification.revision)))

    def check_reset_after_log_loss(self, *, use_save_cases):
        case_id, ticket, _, run = self.captured_run()
        self.output_path(run.stdout).unlink()
        self.missing_object_problem(run.stdout.object_id)
        if use_save_cases:
            before = self.ledger.load_cases(self.root)
            after = self.reset_case(before, case_id)
            operation, generation = self.fresh_id("operation"), self.fresh_id("generation")
            save_cases(self.root, before, after, operation=operation, generation=generation,
                       request=canonical_json({"reset": str(operation)}))
            updated = self.ledger.load_cases(self.root)
        else:
            updated = self.publish(lambda book: self.reset_case(book, case_id))
        case = updated.get(case_id)
        self.assertEqual(case.qualification.gates[0].epoch, ticket.epoch + 1)
        self.assertEqual(case.executions, (run,))
        self.assertFalse(self.output_path(run.stdout).exists())
        # Successful publication of a reset does not repair, erase or relabel
        # the historical missing-object observation.
        self.missing_object_problem(run.stdout.object_id)

    @requires_execution_capture
    def test_transact_can_reset_after_historical_output_loss(self):
        self.check_reset_after_log_loss(use_save_cases=False)

    @requires_execution_capture
    def test_save_cases_can_reset_after_historical_output_loss(self):
        self.check_reset_after_log_loss(use_save_cases=True)

    def check_new_capture_requires_object(self, *, same_bytes):
        case_id, _, command, first = self.captured_run()
        ticket_id = self.fresh_id("ticket")
        published = self.publish(lambda book: issue_ticket(
            book, case_id, "check", ticket_id=ticket_id,
            request=str(digest_bytes(str(ticket_id).encode())))[0])
        ticket = published.get(case_id).tickets[-1]
        if not same_bytes:
            command = self.script("import os; os.write(1, b'new stdout'); "
                                  "os.write(2, b'new stderr')")
        original_transact = runner_module.transact
        calls, removed = [], []

        def remove_new_output_before_publication(root, operation, request, change, **options):
            calls.append(operation)
            if len(calls) != 2:
                return original_transact(root, operation, request, change, **options)

            def missing_output(book):
                after = change(book)
                output = after.get(case_id).executions[-1].stdout
                removed.append(output)
                self.output_path(output).unlink()
                return after

            return original_transact(root, operation, request, missing_output, **options)

        with mock.patch.object(runner_module, "transact",
                               side_effect=remove_new_output_before_publication):
            with self.assertRaisesRegex(InvalidRequest, "unstaged evidence"):
                self.run_private(case_id, ticket, command)
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(removed), 1)
        self.assertNotEqual(removed[0].capture_id, first.stdout.capture_id)
        self.assertEqual(removed[0].object_id == first.stdout.object_id, same_bytes)
        stored = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(stored.executions[0], first)
        self.assertEqual(stored.executions[-1].state, "running")
        self.assertIsNone(stored.executions[-1].stdout)

    @requires_execution_capture
    def test_new_output_promotion_requires_its_available_object(self):
        self.check_new_capture_requires_object(same_bytes=False)

    @requires_execution_capture
    def test_new_capture_of_same_bytes_still_requires_its_available_object(self):
        self.check_new_capture_requires_object(same_bytes=True)


if __name__ == "__main__":
    unittest.main()
