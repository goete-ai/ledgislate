"""Invocation capture through real CLI publication and existing action operations."""

import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.files.materialize import materialize
from ledgislate.domain.identity import parse_id
from ledgislate.storage.snapshots import snapshot
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_storage_files import listing

GATES = ("review/diff", "test/integration", "test/unit")


class InvocationActions(RecordingFixture):
    def select_invocation(self, argv=("-a",), *, index=None):
        self.git(self.repo_path, "commit", "--quiet", "-m", "fixtures")
        (self.repo_path / "src/app.py").write_text("selected staging\n")
        self.git(self.repo_path, "add", "src/app.py")
        (self.repo_path / "src/app.py").write_text("effective working bytes\n")
        extra = () if index is None else ("--index", str(index))
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                            json.dumps(argv), "--request-id", "invocation", *extra)["result"]["qualification"]
        return self.stored()

    def stored(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(parse_id(self.case, "qualification"))

    def clear(self):
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "pass-" + gate)

    def prepare(self, expect=0):
        return self.cli("action", "prepare", *self.here(), "--action", "a1",
                        "--request-id", "prepare-invocation", expect=expect)

    def test_begin_retains_effective_blobs_and_references_in_published_generation(self):
        case = self.select_invocation()
        candidate = case.candidates[-1]
        root = FileLedger().admit_root(str(self.state))
        self.assertEqual(candidate.provenance.adapter, "git.invocation")
        view = snapshot(root)
        self.assertEqual(view.problems, ())
        owned = json.loads(dict(candidate.provenance.facts)["owned_git_blobs"])
        transactions = "\n".join(p.read_text() for p in (self.state / "transactions").glob("*.json"))
        for digest in owned.values():
            self.assertIn(digest, transactions)
        shutil.rmtree(self.repo_path)
        materialize(candidate, self.base / "private", store=root)
        self.assertEqual((self.base / "private/src/app.py").read_text(), "effective working bytes\n")

    def test_refresh_keeps_invocation_and_invalidates_changed_working_input(self):
        self.select_invocation()
        self.clear()
        old = self.stored().candidates[-1]
        (self.repo_path / "src/app.py").write_text("later working bytes\n")
        self.cli("refresh", *self.here(), "--request-id", "fresh")
        current = self.stored().candidates[-1]
        self.assertNotEqual(old.content_id, current.content_id)
        self.assertEqual(dict(current.provenance.facts)["argv"], '["-a"]')
        self.assertTrue(all(not g[0] == "result" for g in self.check(1).values()))
        self.assertTrue(all(g.selected is not None for g in self.stored().qualification.gates),
                        "old results remain history, not hidden/deleted")

    def test_impact_observes_invocation_without_staging_or_publishing(self):
        self.select_invocation()
        self.clear()
        before = (listing(self.state), listing(self.repo_path))
        result = self.cli("impact", *self.here())["result"]
        self.assertTrue(all(row["decision"] == "retained" for row in result["gates"]), result)
        self.assertEqual((listing(self.state), listing(self.repo_path)), before)
        (self.repo_path / "src/app.py").write_text("impact changed work\n")
        before = (listing(self.state), listing(self.repo_path))
        result = self.cli("impact", *self.here())["result"]
        self.assertTrue(any(row["decision"] == "stale" for row in result["gates"]), result)
        self.assertEqual((listing(self.state), listing(self.repo_path)), before)

    def test_capture_race_refuses_publication_without_changing_the_case(self):
        self.select_invocation()
        before = self.stored()
        from ledgislate.adapters.git import invocation
        native = invocation.capture_invocation
        calls = []

        def raced(*args, **kwargs):
            result = native(*args, **kwargs)
            calls.append(result)
            if len(calls) == 1:
                (self.repo_path / "src/app.py").write_text("concurrent writer\n")
            return result

        with mock.patch.object(invocation, "capture_invocation", side_effect=raced):
            error = self.cli("refresh", *self.here(), "--request-id", "racing", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertEqual(self.stored(), before)
        self.assertEqual(len(calls), 2)

    def test_same_request_different_invocation_is_not_replayed_even_with_equal_tree(self):
        self.select_invocation()
        self.git(self.repo_path, "add", ".")
        self.cli("refresh", *self.here(), "--commit-args", "[]", "--request-id", "same")
        before = self.stored().candidates[-1]
        error = self.cli("refresh", *self.here(), "--commit-args", '["--all"]',
                         "--request-id", "same", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertEqual(self.stored().candidates[-1], before)

    def test_preparation_uses_effective_worktree_and_preflight_is_read_only(self):
        self.select_invocation()
        self.clear()
        self.prepare()
        result = self.cli("action", "verify", *self.here(), "--action", "a1")["result"]
        self.assertTrue(result["valid"])
        (self.repo_path / "src/app.py").write_text("changed after qualification\n")
        before = (listing(self.state), listing(self.repo_path))
        result = self.cli("action", "verify", *self.here(), "--action", "a1", expect=1)["result"]
        self.assertFalse(result["valid"])
        self.assertIn("candidate_changed", result["problems"])
        self.assertEqual((listing(self.state), listing(self.repo_path)), before)
        self.assertEqual(self.stored().action_uses, ())

    def test_prepare_does_not_launder_qualified_staged_bytes_into_all(self):
        self.clear()  # The fixture began with the legacy staged adapter.
        (self.repo_path / "src/app.py").write_text("untested working bytes\n")
        self.cli("refresh", *self.here(), "--commit-args", '["-a"]', "--request-id", "all")
        error = self.prepare(expect=2)["error"]
        self.assertEqual(error["code"], "not_ready")
        self.assertEqual(self.stored().preparations, ())

    def test_hook_modification_of_effective_index_is_observed_unqualified(self):
        self.select_invocation(("--only", "src/app.py"))
        self.clear()
        self.prepare()
        hook = self.repo_path / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nprintf 'changed by real hook\\n' > src/app.py\ngit add -- src/app.py\n")
        hook.chmod(0o755)
        self.git(self.repo_path, "commit", "--only", "src/app.py", "-m", "actual hook action")
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        observed = self.cli("action", "observe", *self.here(), "--action", "a1", "--commit",
                            commit, "--request-id", "observe-hook")["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        self.assertIn("tree_differs", observed["reasons"])
        self.assertEqual(self.cli("action", "finalize", *self.here(), "--action", "a1",
                                 "--request-id", "finish-hook", expect=2)["error"]["code"], "not_ready")
        self.assertEqual(self.stored().state, "open")
        self.assertEqual(self.stored().action_uses, ())

    def test_matching_native_commit_uses_existing_verification_and_finalization(self):
        self.select_invocation(("--include", "src/app.py"))
        self.clear()
        self.prepare()
        self.git(self.repo_path, "commit", "--include", "src/app.py", "-m", "real action")
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        observed = self.cli("action", "observe", *self.here(), "--action", "a1", "--commit",
                            commit, "--request-id", "observe")["result"]
        self.assertEqual(observed["state"], "observed")
        final = self.cli("action", "finalize", *self.here(), "--action", "a1",
                         "--request-id", "finish")["result"]
        self.assertEqual(final["state"], "finalized")

    def test_alternate_index_is_sticky_and_foreign_index_is_refused(self):
        alternate = self.base / "alternate index 雪"
        # The fixture's src files are staged but not yet in HEAD. Copy that
        # effective index; read-tree HEAD would intentionally omit those paths.
        shutil.copy2(self.repo_path / ".git/index", alternate)
        prior = self.select_invocation(index=alternate)
        (self.repo_path / "src/app.py").write_text("alternate refreshed working bytes\n")
        refreshed = self.cli("refresh", *self.here(), "--qualification", self.case,
                             "--request-id", "sticky")["result"]
        self.assertEqual(refreshed["qualification"], self.case)
        current = self.stored()
        self.assertEqual(len(current.candidates), len(prior.candidates) + 1)
        self.assertNotEqual(current.candidates[-1].id, prior.candidates[-1].id)
        self.assertEqual(dict(current.candidates[-1].provenance.facts)["index"], str(alternate))
        error = self.cli("refresh", *self.here(), "--qualification", self.case,
                         "--index", str(self.repo_path / ".git/index"),
                         "--request-id", "wrong-index", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")

    def test_capabilities_are_metadata_only_and_bad_argv_does_not_publish(self):
        before = listing(self.state)
        with mock.patch.object(FileLedger, "admit_root", side_effect=AssertionError("no discovery")):
            modes = self.cli("commit-modes")["result"]
        self.assertEqual(modes["modes"], ["staged", "all", "paths", "only", "include"])
        for document in ('"-a"', '{"all":true}', '[null]', '["--signoff"]', '["-a","--only","src/app.py"]'):
            self.cli("refresh", *self.here(), "--commit-args", document,
                     "--request-id", "refusal", expect=2)
        self.assertEqual(listing(self.state), before)


if __name__ == "__main__":
    unittest.main()
