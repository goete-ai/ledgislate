"""Task 10.01: explicit execution against real captured inputs and publications.

Children record independent observations in disposable output files. These tests
do not infer test-suite completeness from an exit status, and never ask a later
CLI workflow to supply the production execution boundary being tested here.
"""

from dataclasses import replace
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files import execution as source_module
from ledgislate.adapters.files.workspace import capture_fileset, capture_workspace
from ledgislate.adapters.git.staged import capture_staged
from ledgislate.cli import main as cli_main
from ledgislate.domain.candidates import Inventory
from ledgislate.domain.cases import CaseBook, open_case, refresh_candidate
from ledgislate.domain.contracts import Gate, Projection, Qualification, evaluate, reset
from ledgislate.domain.errors import Conflict, InvalidRequest, StorageFailure, UnsupportedCapability
from ledgislate.domain.executions import Command
from ledgislate.domain.identity import canonical_json, digest_bytes, parse_id
from ledgislate.domain.tickets import issue_ticket
from ledgislate.execution import runner as runner_module
from ledgislate.services.policy import create_qualification
from ledgislate.storage.files import create_root
from ledgislate.wiring import FileLedger
from test_candidate_discovery import GitFixture, ident
from test_policy_revisions import gate, profile
from test_storage_files import listing
from platform_support import requires_execution_capture, requires_non_utf8_names


SOURCE = gate("check", inputs={"mode": "candidate"}) + profile(("check",))
REFUSAL = (InvalidRequest, Conflict, UnsupportedCapability)


class ExecutionFixture(GitFixture):
    """A real state root and one explicitly issued ticket per captured case."""

    def setUp(self):
        super().setUp()
        self.root = create_root(self.base / "state")
        self.ledger = FileLedger()

    def fresh_id(self, kind):
        return ident(kind, next(self.numbers))

    def publish(self, change, *, ledger=None):
        operation = self.fresh_id("operation")
        return (ledger or self.ledger).transact(
            self.root, operation, canonical_json({"fixture": str(operation)}), change)

    def open(self, candidate, *, environment=(), source=SOURCE, retain=True):
        case_id, ticket_id = self.fresh_id("qualification"), self.fresh_id("ticket")
        projection = Projection((("candidate", str(candidate.content_id)),),
                                candidate.inventory.complete)
        qualification = create_qualification(Qualification(
            str(case_id), candidate.admitted(), "unfrozen", (Gate("check", 0, projection),)),
            source, "commit")

        def change(book):
            value = open_case(book, qualification, "none:execution-" + str(case_id),
                              case_id=case_id)
            if retain:
                case = replace(value.get(case_id), candidates=(candidate,))
                value = self.with_case(value, case)
            value, _ = issue_ticket(value, case_id, "check", ticket_id=ticket_id,
                                    request=str(digest_bytes(canonical_json({
                                        "ticket": str(ticket_id)}))), environment=environment)
            return value

        book = self.publish(change)
        ticket = next(t for t in book.get(case_id).tickets if t.id == ticket_id)
        return case_id, ticket

    @staticmethod
    def with_case(book, case):
        return CaseBook(tuple(case if old.id == case.id else old for old in book.cases),
                        book.selected)

    def snapshot(self, *, retain=True, name="work"):
        work = self.base / name
        (work / "pkg").mkdir(parents=True)
        (work / "pkg" / "input.txt").write_bytes(b"captured\n")
        return work, capture_fileset(self.fresh_id("candidate"), work, ("pkg",),
                                     store=self.root if retain else None)

    def script(self, code, *arguments, **options):
        return Command((sys.executable, "-I", "-B", "-c", code,
                        *(str(value) for value in arguments)), **options)

    def result_path(self, name="observed.json"):
        return self.base / name

    def destination(self):
        return self.base / f"execution-{next(self.numbers)}"

    def run_private(self, case_id, ticket, command, *, destination=None, ledger=None):
        destination = destination or self.destination()
        return (ledger or self.ledger).run_candidate(
            self.root, case_id, ticket.id, command, destination=destination)

    def assert_finished(self, run, candidate, ticket, command, *, code=0):
        self.assertEqual((run.state, run.returncode, run.error), ("finished", code, None))
        self.assertEqual((run.ticket, run.command), (ticket, command))
        self.assertEqual((run.inputs.candidate, run.inputs.content_id),
                         (str(candidate.id), str(candidate.content_id)))
        self.assertIsInstance(run.started_at, int)
        self.assertIsInstance(run.ended_at, int)
        self.assertGreaterEqual(run.ended_at, run.started_at)
        self.assertRegex(run.request, r"\Asha256:[0-9a-f]{64}\Z")
        self.assertIsNotNone(run.receipt)
        self.assertEqual((run.receipt.candidate_id, run.receipt.epoch),
                         (str(candidate.id), ticket.epoch))
        facts = dict(run.receipt.facts)
        self.assertEqual(facts["request"], run.request)
        self.assertEqual(json.loads(facts["argv"]), list(command.argv))
        self.assertEqual(Path(facts["cwd"]), (Path(run.inputs.root) / command.cwd).resolve())
        self.assertEqual(facts["source_mode"], run.inputs.mode)
        self.assertEqual(json.loads(facts["environment"]),
                         [list(pair) for pair in command.effective_environment])
        self.assertEqual((facts["output_capture"], facts["process_completeness"]),
                         ("complete", "parent_only"))
        self.assertTrue(run.stdout.complete)
        self.assertTrue(run.stderr.complete)
        self.assertNotEqual(run.stdout.capture_id, run.stderr.capture_id)
        case_id = parse_id(ticket.qualification, "qualification")
        stored = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(stored.executions[-1], run)
        self.assertEqual(stored.qualification.results, ())
        self.assertIsNone(stored.qualification.gates[0].selected)
        self.assertFalse(evaluate(stored.qualification).ready)


class CandidateExecution(ExecutionFixture):
    @requires_execution_capture
    def test_partial_staging_runs_staged_script_bytes_modes_and_links_without_checkout_changes(self):
        repo = self.repo()
        (repo / "data.txt").write_bytes(b"staged content\n")
        probe = ("import json, os, pathlib, stat, sys\n"
                 "p = pathlib.Path\n"
                 "p(sys.argv[1]).write_text(json.dumps({\n"
                 " 'data': p('data.txt').read_text(),\n"
                 " 'alias': p('alias').read_text(),\n"
                 " 'executable': bool(p('tool').stat().st_mode & stat.S_IXUSR),\n"
                 " 'git': p('.git').exists(), 'untracked': p('untracked.txt').exists(),\n"
                 " 'cwd': str(p.cwd())}))\n")
        (repo / "probe.py").write_text(probe)
        (repo / "tool").write_bytes(b"#!/bin/sh\nexit 0\n")
        (repo / "tool").chmod(0o755)
        (repo / "alias").symlink_to("data.txt")
        self.git(repo, "add", ".")
        (repo / "data.txt").write_bytes(b"unstaged content\n")
        (repo / "probe.py").write_text("raise AssertionError('working-tree script ran')\n")
        (repo / "untracked.txt").write_bytes(b"not captured\n")
        candidate = capture_staged(self.fresh_id("candidate"), repo)
        case_id, ticket = self.open(candidate)
        index = repo / ".git" / "index"
        before = listing(repo), index.read_bytes(), index.stat().st_mtime_ns
        output, destination = self.result_path(), self.destination()
        command = Command((sys.executable, "-I", "-B", "probe.py", str(output)))
        run = self.run_private(case_id, ticket, command, destination=destination)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual((listing(repo), index.read_bytes(), index.stat().st_mtime_ns), before)
        self.assertEqual(json.loads(output.read_text()), {
            "data": "staged content\n", "alias": "staged content\n", "executable": True,
            "git": False, "untracked": False, "cwd": str(destination)})
        self.assertEqual((run.inputs.mode, run.inputs.profile, run.drift), ("private", "raw", ()))
        self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o700)
        rows = {entry.path: entry for entry in run.inputs.inventory.entries}
        self.assertEqual(rows[b"data.txt"].identity,
                         str(digest_bytes(b"staged content\n")))
        self.assertEqual((rows[b"tool"].mode, rows[b"alias"].type), ("100755", "symlink"))

    @requires_execution_capture
    def test_private_snapshot_survives_changes_and_removal_of_original_source(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        (work / "pkg" / "input.txt").unlink()
        (work / "pkg" / "new.txt").write_bytes(b"after capture\n")
        before = listing(work)
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; "
                              "Path(sys.argv[1]).write_bytes(Path('pkg/input.txt').read_bytes())",
                              output)
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(output.read_bytes(), b"captured\n")
        self.assertEqual(listing(work), before)
        self.assertFalse((Path(run.inputs.root) / "pkg" / "new.txt").exists())

    @requires_execution_capture
    def test_ticket_runs_its_original_candidate_after_a_new_candidate_is_selected(self):
        repo = self.repo()
        (repo / "file.txt").write_bytes(b"original staged\n")
        self.git(repo, "add", ".")
        original = capture_staged(self.fresh_id("candidate"), repo)
        case_id, ticket = self.open(original)
        (repo / "file.txt").write_bytes(b"newly staged\n")
        self.git(repo, "add", ".")
        newer = capture_staged(self.fresh_id("candidate"), repo)
        self.publish(lambda book: refresh_candidate(
            book, case_id, newer,
            (("check", Projection((("candidate", str(newer.content_id)),))),),
            expected_revision=book.get(case_id).qualification.revision))
        before = listing(repo), (repo / ".git" / "index").read_bytes()
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; "
                              "Path(sys.argv[1]).write_bytes(Path('file.txt').read_bytes())", output)
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, original, ticket, command)
        self.assertEqual(output.read_bytes(), b"original staged\n")
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).candidates[-1], newer)
        self.assertEqual((listing(repo), (repo / ".git" / "index").read_bytes()), before)

    @requires_execution_capture
    def test_reset_does_not_rebind_the_ticket_or_clear_the_new_epoch(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)

        def resetting(book):
            case = book.get(case_id)
            return self.with_case(book, replace(case, qualification=reset(
                case.qualification, ("check",), reason="new attempt required",
                expected_revision=case.qualification.revision)))

        self.publish(resetting)
        command = self.script("pass")
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual((run.ticket.epoch, run.receipt.epoch), (0, 0))
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id)
                         .qualification.gates[0].epoch, 1)

    @requires_execution_capture
    def test_explicit_workspace_observes_the_original_checkout_at_weaker_consistency(self):
        repo = self.repo()
        (repo / "file.txt").write_bytes(b"workspace differs from index\n")
        candidate = capture_workspace(self.fresh_id("candidate"), repo)
        case_id, ticket = self.open(candidate)
        before = listing(repo), (repo / ".git" / "index").read_bytes()
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; "
                              "Path(sys.argv[1]).write_bytes(Path('file.txt').read_bytes())", output)
        run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                        workspace=repo, require_immutable=False)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(output.read_bytes(), b"workspace differs from index\n")
        self.assertEqual((listing(repo), (repo / ".git" / "index").read_bytes()), before)
        self.assertEqual((run.inputs.mode, run.inputs.root, run.drift),
                         ("workspace", str(repo), ()))
        self.assertEqual(run.after, run.inputs.inventory)
        self.assertEqual(dict(run.receipt.facts)["consistency"], "observation")

    @requires_execution_capture
    def test_workspace_drift_is_retained_despite_zero_exit(self):
        work, candidate = self.snapshot(retain=False)
        case_id, ticket = self.open(candidate)
        command = self.script("from pathlib import Path; "
                              "Path('pkg/input.txt').write_text('changed by command\\n')")
        run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                        workspace=work, require_immutable=False)
        self.assert_finished(run, candidate, ticket, command)
        self.assertNotEqual(run.after, run.inputs.inventory)
        self.assertTrue(run.drift)
        self.assertTrue(any("pkg/input.txt" in path for path in run.drift), run.drift)
        self.assertEqual(dict(run.receipt.facts)["consistency"], "observation")

    @requires_execution_capture
    def test_private_post_run_inventory_accounts_for_created_and_deleted_inputs(self):
        work, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        before = listing(work)
        command = self.script("from pathlib import Path; Path('pkg/input.txt').unlink(); "
                              "Path('pkg/generated.bin').write_bytes(b'generated output\\n')")
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(listing(work), before)
        self.assertTrue(run.after.complete)
        self.assertEqual(run.drift, ("pkg/generated.bin", "pkg/input.txt"))
        self.assertEqual([(entry.path, entry.type, entry.mode, entry.identity)
                          for entry in run.after.entries], [
            (b"pkg/generated.bin", "file", "100644", str(digest_bytes(b"generated output\n"))),
            (b"pkg/input.txt", "absent", "000000", "")])

    @requires_execution_capture
    def test_non_utf8_special_file_after_run_keeps_an_incomplete_replayable_receipt(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        destination = self.destination()
        command = self.script("import os; os.mkfifo(b'\\xff')")
        run = self.run_private(case_id, ticket, command, destination=destination)
        self.assert_finished(run, candidate, ticket, command)
        self.assertTrue(stat.S_ISFIFO(os.stat(os.fsencode(destination) + b"/\xff").st_mode))
        self.assertFalse(run.after.complete)
        self.assertTrue(run.after.unknown)
        diagnostics = "\n".join(run.after.unknown)
        self.assertIn("\\udcff", diagnostics)
        self.assertNotIn("\udcff", diagnostics)
        diagnostics.encode("utf-8")
        self.assertTrue(run.drift)
        self.assertEqual(dict(run.receipt.facts)["after_inventory"], str(run.after.content_id))
        before = listing(self.root.path)
        self.assertEqual(self.run_private(case_id, ticket, command, destination=destination), run)
        self.assertEqual(listing(self.root.path), before)

    @requires_execution_capture
    def test_workspace_observation_detects_newly_created_included_untracked_files(self):
        repo = self.repo()
        candidate = capture_workspace(self.fresh_id("candidate"), repo, untracked=True)
        case_id, ticket = self.open(candidate)
        index = repo / ".git" / "index"
        before = index.read_bytes(), index.stat().st_mtime_ns
        command = self.script("from pathlib import Path; "
                              "Path('new-untracked.txt').write_bytes(b'new input\\n')")
        run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                        workspace=repo, require_immutable=False)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
        self.assertTrue(run.after.complete)
        self.assertEqual(run.drift, ("new-untracked.txt",))
        self.assertNotIn(b"new-untracked.txt", {entry.path for entry in run.inputs.inventory.entries})
        generated = next(entry for entry in run.after.entries if entry.path == b"new-untracked.txt")
        self.assertEqual((generated.type, generated.mode, generated.identity),
                         ("file", "100644", str(digest_bytes(b"new input\n"))))

    def test_workspace_refuses_immutable_requirement_and_never_substitutes_for_staging(self):
        repo = self.repo()
        observed = capture_workspace(self.fresh_id("candidate"), repo)
        staged = capture_staged(self.fresh_id("candidate"), repo)
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output)
        for candidate, options in ((observed, {}), (staged, {"require_immutable": False})):
            with self.subTest(kind=candidate.kind):
                case_id, ticket = self.open(candidate)
                with self.assertRaises(REFUSAL):
                    self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                               workspace=repo, **options)
                self.assertFalse(output.exists())

    def test_workspace_cannot_be_redirected_to_an_unrelated_identical_directory(self):
        work, candidate = self.snapshot(retain=False)
        elsewhere = self.base / "unrelated"
        shutil.copytree(work, elsewhere)
        case_id, ticket = self.open(candidate)
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output)
        with self.assertRaises(REFUSAL):
            self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                       workspace=elsewhere, require_immutable=False)
        self.assertFalse(output.exists())

    def test_unretained_or_incomplete_candidate_cannot_start_private_execution(self):
        _, observed = self.snapshot(retain=False)
        incomplete = replace(observed, inventory=Inventory(observed.inventory.entries, False,
                                                           ("fixture source was unavailable",)))
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output)
        for candidate in (observed, incomplete):
            with self.subTest(complete=candidate.inventory.complete):
                case_id, ticket = self.open(candidate)
                with self.assertRaises(REFUSAL):
                    self.run_private(case_id, ticket, command)
                self.assertFalse(output.exists())

    def test_missing_ticket_and_missing_captured_candidate_refuse_before_invocation(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate, retain=False)
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output)
        for ticket_id in (self.fresh_id("ticket"), ticket.id):
            with self.subTest(ticket=ticket_id):
                with self.assertRaises(REFUSAL):
                    self.ledger.run_candidate(self.root, case_id, ticket_id, command,
                                               destination=self.destination())
                self.assertFalse(output.exists())

    def test_private_source_symlink_cannot_write_back_into_the_original_checkout(self):
        repo = self.repo()
        (repo / "escape").symlink_to(repo / "file.txt")
        self.git(repo, "add", ".")
        candidate = capture_staged(self.fresh_id("candidate"), repo)
        case_id, ticket = self.open(candidate)
        before = listing(repo), (repo / ".git" / "index").read_bytes()
        command = self.script("from pathlib import Path; Path('escape').write_text('overwritten')")
        with self.assertRaises(REFUSAL):
            self.run_private(case_id, ticket, command)
        self.assertEqual((listing(repo), (repo / ".git" / "index").read_bytes()), before)
        self.assertEqual((repo / "file.txt").read_bytes(), b"content\n")

    def test_private_destination_cannot_be_inside_source_or_state_root(self):
        work, candidate = self.snapshot()
        output = self.result_path()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output)
        for destination in (work / "execution", self.root.path / "execution"):
            with self.subTest(destination=destination):
                case_id, ticket = self.open(candidate)
                with self.assertRaises(REFUSAL):
                    self.run_private(case_id, ticket, command, destination=destination)
                self.assertFalse(output.exists())

    def test_materialization_failure_cannot_remove_a_destination_created_by_another_writer(self):
        _, candidate = self.snapshot()
        destination = self.destination()
        sentinel = destination / "another-writers-data"

        def competing_materialization(*arguments, **options):
            # The destination was absent when prepare checked it. Another
            # writer now wins mkdir before the materializer claims ownership.
            destination.mkdir(mode=0o700)
            sentinel.write_bytes(b"must survive the failed materializer\n")
            raise FileExistsError("another writer won destination creation")

        with mock.patch.object(source_module, "materialize", side_effect=competing_materialization):
            with self.assertRaisesRegex(FileExistsError, "another writer won"):
                source_module.CandidateExecutionSource(self.root).prepare(candidate, destination)
        self.assertTrue(destination.is_dir())
        self.assertEqual(sentinel.read_bytes(), b"must survive the failed materializer\n")


class Invocation(ExecutionFixture):
    @requires_execution_capture
    def test_argv_is_literal_and_environment_is_a_declared_overlay(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate, environment=(("MODE", "declared"),))
        output = self.result_path()
        literal = ("two words", "$MODE", "*.py", "; touch should-not-exist", "$(echo nope)", "")
        command = self.script(
            "import json, os, pathlib, sys; pathlib.Path(sys.argv[1]).write_text(json.dumps({"
            "'args': sys.argv[2:], 'mode': os.getenv('MODE'), 'base': os.getenv('BASE'), "
            "'empty': os.getenv('EMPTY'), 'ambient': os.getenv('EXECUTION_AMBIENT_SECRET')}))",
            output, *literal, base_environment=(("BASE", "base-only"), ("MODE", "base")),
            environment=(("MODE", "declared"), ("EMPTY", "")))
        with mock.patch.dict(os.environ, {"MODE": "ambient", "EXECUTION_AMBIENT_SECRET": "excluded"}):
            run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(command.effective_environment,
                         (("BASE", "base-only"), ("EMPTY", ""), ("MODE", "declared")))
        self.assertEqual(json.loads(output.read_text()), {
            "args": list(literal), "mode": "declared", "base": "base-only",
            "empty": "", "ambient": None})
        self.assertEqual(run.ticket.environment, (("MODE", "declared"),))
        self.assertFalse((Path(run.inputs.root) / "should-not-exist").exists())

    @requires_execution_capture
    def test_subdirectory_cwd_is_recorded_and_used_by_the_child(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        output, destination = self.result_path(), self.destination()
        command = self.script("import json, pathlib, sys; p=pathlib.Path; "
                              "p(sys.argv[1]).write_text(json.dumps([str(p.cwd()), "
                              "p('input.txt').read_text()]))", output, cwd="pkg")
        run = self.run_private(case_id, ticket, command, destination=destination)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(json.loads(output.read_text()), [str(destination / "pkg"), "captured\n"])

    @requires_execution_capture
    def test_workspace_cwd_replaced_after_claim_cannot_redirect_the_process_outside(self):
        work, candidate = self.snapshot(retain=False)
        run_directory = work / "run-dir"
        run_directory.mkdir()
        outside = self.base / "outside-cwd"
        outside.mkdir()
        case_id, ticket = self.open(candidate)
        original = self.ledger.load_cases(self.root).get(case_id)
        command = self.script("from pathlib import Path; Path('child-sentinel').touch()",
                              cwd="run-dir")
        actual_transact = runner_module.transact
        publications = []

        def replace_cwd_after_claim(root, operation, request, change, **options):
            result = actual_transact(root, operation, request, change, **options)
            publications.append(operation)
            if len(publications) == 1:
                # run-dir is outside the declared fileset coverage. Its
                # replacement cannot be caught by comparing pkg/input.txt.
                run_directory.rmdir()
                run_directory.symlink_to(outside, target_is_directory=True)
            return result

        with mock.patch.object(runner_module, "transact", side_effect=replace_cwd_after_claim):
            run = self.ledger.run_candidate(self.root, case_id, ticket.id, command,
                                            workspace=work, require_immutable=False)
        self.assertEqual(len(publications), 2)
        self.assertEqual((run.state, run.returncode, run.receipt), ("launch_failed", None, None))
        self.assertRegex(run.error, r"cwd.*(?:escap|changed)")
        self.assertEqual((run.ticket, run.command), (ticket, command))
        self.assertEqual((run.inputs.candidate, run.inputs.inventory, run.after, run.drift),
                         (str(candidate.id), candidate.inventory, candidate.inventory, ()))
        self.assertFalse((outside / "child-sentinel").exists())
        self.assertEqual((work / "pkg" / "input.txt").read_bytes(), b"captured\n")
        stored = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(stored.executions, (run,))
        self.assertEqual((stored.qualification, stored.candidates, stored.tickets),
                         (original.qualification, original.candidates, original.tickets))
        self.assertIsNone(stored.qualification.gates[0].selected)
        self.assertFalse(evaluate(stored.qualification).ready)

    @requires_non_utf8_names
    def test_unicode_cwd_alias_to_non_utf8_directory_refuses_before_publication_or_process(self):
        work = self.base / "non-utf8-cwd"
        work.mkdir()
        raw_root = os.fsencode(work)
        os.mkdir(raw_root + b"/\xff")
        with open(raw_root + b"/\xff/input.bin", "wb") as stream:
            stream.write(b"exact source bytes\n")
        os.symlink(b"\xff", raw_root + b"/alias")
        candidate = capture_fileset(self.fresh_id("candidate"), work, (b"\xff", b"alias"),
                                     store=self.root)
        case_id, ticket = self.open(candidate)
        source_before = listing(work)
        state_before = listing(self.root.path)
        book_before = self.ledger.load_cases(self.root)
        output = self.result_path("non-utf8-cwd-child")
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              output, cwd="alias")
        with self.assertRaisesRegex(UnsupportedCapability, "resolved cwd.*UTF-8"):
            self.run_private(case_id, ticket, command)
        self.assertFalse(output.exists())
        self.assertEqual(listing(work), source_before)
        self.assertEqual(listing(self.root.path), state_before)
        self.assertEqual(self.ledger.load_cases(self.root), book_before)
        self.assertEqual(book_before.get(case_id).executions, ())
        self.assertEqual(os.readlink(raw_root + b"/alias"), b"\xff")

    @requires_execution_capture
    def test_explicit_shell_is_a_recorded_executable(self):
        shell = shutil.which("sh")
        self.assertIsNotNone(shell, "this explicit-shell row requires a real POSIX shell")
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        output = self.result_path()
        command = Command((shell, "-c", 'printf "%s" "$VALUE" > "$1"',
                           "explicit-shell", str(output)), environment=(("VALUE", "a b;$HOME"),))
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(output.read_text(), "a b;$HOME")
        self.assertEqual(json.loads(dict(run.receipt.facts)["argv"]), list(command.argv))

    @requires_execution_capture
    def test_relative_executable_uses_the_private_materialization_and_its_mode(self):
        repo = self.repo()
        executable = repo / "runner"
        executable.write_text(f"#!{sys.executable}\nfrom pathlib import Path\nimport sys\n"
                              "Path(sys.argv[1]).write_bytes(Path('file.txt').read_bytes())\n")
        executable.chmod(0o755)
        self.git(repo, "add", ".")
        candidate = capture_staged(self.fresh_id("candidate"), repo)
        case_id, ticket = self.open(candidate)
        executable.write_text("not the staged executable\n")
        output = self.result_path()
        command = Command(("./runner", str(output)))
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(output.read_bytes(), b"content\n")

    @requires_execution_capture
    def test_nonzero_status_is_recorded_as_a_process_outcome_without_gate_selection(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        command = self.script("raise SystemExit(7)")
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command, code=7)

    @requires_execution_capture
    def test_missing_executable_is_a_retained_launch_failure_and_retry_does_not_launch(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        command = Command((str(self.base / "no-such-executable"),))
        destination = self.destination()
        run = self.run_private(case_id, ticket, command, destination=destination)
        self.assertEqual((run.state, run.returncode, run.receipt), ("launch_failed", None, None))
        self.assertTrue(run.error)
        self.assertIsInstance(run.ended_at, int)
        self.assertEqual(self.ledger.load_cases(self.root).get(case_id).executions[-1], run)
        self.assertEqual(self.run_private(case_id, ticket, command, destination=destination), run)

    def test_invalid_argv_cwd_and_environment_are_not_interpreted_or_executed(self):
        _, candidate = self.snapshot()
        output = self.result_path()
        valid = (sys.executable, "-I", "-B", "-c",
                 "from pathlib import Path; import sys; Path(sys.argv[1]).touch()", str(output))
        invalid = (((), {}), ("echo invalid", {}), (("",), {}), (("bad\x00exe",), {}),
                   (valid, {"cwd": "../outside"}), (valid, {"cwd": str(self.base)}),
                   (valid, {"cwd": "pkg/../pkg"}), (valid, {"cwd": "missing"}),
                   (valid, {"environment": (("X", "one"), ("X", "two"))}),
                   (valid, {"environment": (("A=B", "bad"),)}),
                   (valid, {"environment": (("X", "bad\x00value"),)}))
        for argv, options in invalid:
            with self.subTest(argv=argv, options=options):
                case_id, ticket = self.open(candidate)
                with self.assertRaises(REFUSAL):
                    self.run_private(case_id, ticket, Command(argv, **options))
                self.assertFalse(output.exists())


class Publication(ExecutionFixture):
    @requires_execution_capture
    def test_child_observes_published_intent_and_can_acquire_the_ledger_writer_lock(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        output = self.result_path()
        command = self.script(
            "import json, pathlib, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from ledgislate.wiring import FileLedger\n"
            "from ledgislate.domain.identity import parse_id\n"
            "from ledgislate.storage.files import acquire_writer_lock\n"
            "ledger=FileLedger(); root=ledger.admit_root(sys.argv[2])\n"
            "with acquire_writer_lock(root):\n"
            " case=ledger.load_cases(root).get(parse_id(sys.argv[3], 'qualification'))\n"
            " rows=[{'state': run.state, 'candidate': run.ticket.candidate, "
            "'ticket': str(run.ticket.id), 'receipt': run.receipt is not None} "
            "for run in case.executions]\n"
            "pathlib.Path(sys.argv[4]).write_text(json.dumps(rows))\n",
            ROOT / "src", self.root.path, case_id, output)
        run = self.run_private(case_id, ticket, command)
        self.assert_finished(run, candidate, ticket, command)
        self.assertEqual(json.loads(output.read_text()), [{
            "state": "running", "candidate": str(candidate.id),
            "ticket": str(ticket.id), "receipt": False}])

    @requires_execution_capture
    def test_exact_retry_replays_once_and_changed_command_or_destination_conflicts(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        counter, destination = self.result_path("counter"), self.destination()
        command = self.script("from pathlib import Path; import sys; p=Path(sys.argv[1]); "
                              "p.write_text(str(int(p.read_text())+1 if p.exists() else 1))", counter)
        first = self.run_private(case_id, ticket, command, destination=destination)
        self.assert_finished(first, candidate, ticket, command)
        shutil.rmtree(destination)
        before = listing(self.root.path)
        retry = self.run_private(case_id, ticket, command, destination=destination)
        self.assertEqual(retry, first)
        self.assertEqual(counter.read_text(), "1")
        self.assertFalse(destination.exists())
        self.assertEqual(listing(self.root.path), before)
        for requested, target in ((self.script("pass"), destination), (command, self.destination())):
            with self.subTest(command=requested, target=target):
                with self.assertRaises(Conflict):
                    self.run_private(case_id, ticket, requested, destination=target)
                self.assertEqual(counter.read_text(), "1")

    @requires_execution_capture
    def test_uncertain_terminal_publication_never_reexecutes_an_already_started_ticket(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        counter, destination = self.result_path("counter"), self.destination()
        command = self.script("from pathlib import Path; import sys; p=Path(sys.argv[1]); "
                              "p.write_text(str(int(p.read_text())+1 if p.exists() else 1))", counter)
        actual_transact = runner_module.transact
        publications = []

        def fail_terminal(root, operation, request, change, **options):
            publications.append(operation)
            if len(publications) == 2:
                raise StorageFailure("injected terminal publication failure")
            return actual_transact(root, operation, request, change, **options)

        with mock.patch.object(runner_module, "transact", side_effect=fail_terminal):
            with self.assertRaisesRegex(StorageFailure, "terminal publication failure"):
                self.run_private(case_id, ticket, command, destination=destination)
        self.assertEqual(len(publications), 2)
        self.assertEqual(counter.read_text(), "1")
        stored = self.ledger.load_cases(self.root).get(case_id).executions[-1]
        self.assertEqual((stored.state, stored.receipt, stored.returncode), ("running", None, None))
        with self.assertRaises(Conflict):
            self.run_private(case_id, ticket, command, destination=destination)
        self.assertEqual(counter.read_text(), "1")

    def test_catalogue_prose_status_and_check_never_invoke_a_command_or_publish_a_run(self):
        _, candidate = self.snapshot()
        sentinel = self.result_path("prose-was-executed")
        prose = f"Run this prose only if asked: touch '{sentinel}'\n\n```sh\ntouch '{sentinel}'\n```"
        source = gate("check", inputs={"mode": "candidate"}, text=prose) + profile(("check",))
        case_id, _ = self.open(candidate, source=source)
        before = listing(self.root.path)
        for name, expected in (("status", 0), ("check", 1)):
            with self.subTest(command=name):
                stdout, stderr = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    status = cli_main([name, "--qualification", str(case_id), "--state-root",
                                       str(self.root.path), "--json"], ledger=self.ledger)
                self.assertEqual(status, expected, (stdout.getvalue(), stderr.getvalue()))
                report = json.loads(stdout.getvalue())
                self.assertFalse(report["result"]["ready"])
                self.assertFalse(sentinel.exists())
                self.assertEqual(self.ledger.load_cases(self.root).get(case_id).executions, ())
        self.assertEqual(listing(self.root.path), before)


if __name__ == "__main__":
    unittest.main()
