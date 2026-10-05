"""Observing and finalizing real Git commits against exact preparations."""

import contextlib
import errno
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger, main
from test_cli_envelopes import FailingStream
from test_cli_recording import RecordingFixture

GATES3 = ("review/diff", "test/integration", "test/unit")


class Observation(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.case_id = self.case
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")
        self.prepared = self.cli("action", "prepare", *self.here(), "--action", "a1",
                                 "--request-id", "prep")["result"]

    def commit(self, message="the action"):
        self.git(self.repo_path, "commit", "--quiet", "-m", message)
        return self.git(self.repo_path, "rev-parse", "HEAD")

    def observe(self, commit, expect=0, request=None):
        extra = ("--request-id", request) if request else ()
        return self.cli("action", "observe", *self.here(), "--action", "a1", "--commit",
                        commit, *extra, expect=expect)

    def finalize(self, expect=0, request="fin"):
        return self.cli("action", "finalize", *self.here(), "--action", "a1",
                        "--request-id", request, expect=expect)

    def stored(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case_id, "qualification"))

    def test_correct_commit_is_observed_and_finalized(self):
        commit = self.commit()
        observed = self.observe(commit)["result"]
        self.assertEqual((observed["observed"], observed["state"], observed["reasons"]),
                         ("observed", "observed", []))
        self.assertEqual(observed["result"]["commit"], "sha1:" + commit)
        self.assertEqual(observed["result"]["ref"], "refs/heads/main")
        final = self.finalize()["result"]
        self.assertEqual((final["state"], final["case_state"], final["already_finalized"]),
                         ("finalized", "closed_finalized", False))
        self.assertEqual(final["action_uses"],
                         [s["result"] for s in self.prepared["selected"]])
        self.assertEqual(final["receipt"]["request_id"], "fin")
        case = self.stored()
        self.assertEqual([p.state for p in case.preparations], ["consumed"])
        self.assertEqual(sorted((self.state / "holds").iterdir()), [])
        uses = self.cli("action", "uses", "--action", "a1")["result"]
        self.assertEqual(uses["matched"], 1)

    def test_claimed_ids_are_verified_not_trusted(self):
        missing = self.observe("0" * 40)["result"]
        self.assertEqual((missing["state"], missing["reasons"]), ("unresolved", ["object_missing"]))
        initial = self.git(self.repo_path, "rev-parse", "HEAD")
        elsewhere = self.observe(initial)["result"]
        self.assertEqual((elsewhere["state"], elsewhere["reasons"]),
                         ("unresolved", ["commit_is_prepared_head"]))
        self.git(self.repo_path, "commit", "--quiet", "--allow-empty", "-m", "side")
        side = self.git(self.repo_path, "rev-parse", "HEAD")
        self.git(self.repo_path, "reset", "--quiet", "--soft", "HEAD~1")
        detached = self.observe(side)["result"]  # Real, but not where the ref points.
        self.assertEqual((detached["state"], detached["reasons"]),
                         ("unresolved", ["ref_not_at_commit"]))
        self.assertEqual(self.finalize(expect=2)["error"]["code"], "not_ready")
        commit = self.commit()
        resolved = self.observe(commit[:12])["result"]  # An abbreviation is resolved, then checked.
        self.assertEqual(resolved["state"], "observed")
        self.assertEqual([o[1] for o in resolved["observations"]],
                         ["unresolved", "unresolved", "unresolved", "observed"])
        self.assertEqual(resolved["observations"][-1][0], "sha1:" + commit)
        self.assertEqual(self.observe("--upload-pack=x", expect=2)["error"]["code"],
                         "invalid_request")

    def test_different_tree_or_parents_cannot_be_finalized(self):
        (self.repo_path / "src" / "app.py").write_text("not what was qualified")
        self.git(self.repo_path, "add", ".")
        other = self.observe(self.commit())["result"]
        self.assertEqual((other["state"], other["reasons"]),
                         ("observed-unqualified", ["tree_differs"]))
        self.assertEqual(self.finalize(expect=2)["error"]["code"], "not_ready")
        self.assertEqual(self.stored().state, "open")

    def test_different_parents_cannot_be_finalized(self):
        self.git(self.repo_path, "stash", "--quiet")
        self.git(self.repo_path, "commit", "--quiet", "--allow-empty", "-m", "someone else")
        self.git(self.repo_path, "stash", "pop", "--quiet", "--index")
        result = self.observe(self.commit())["result"]
        self.assertEqual((result["state"], result["reasons"]),
                         ("observed-unqualified", ["parents_differ"]))

    def test_observation_after_reset_is_unqualified(self):
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky",
                 "--request-id", "r")
        result = self.observe(self.commit())["result"]
        self.assertEqual(result["state"], "observed-unqualified")
        self.assertIn("reset", result["reasons"])
        self.assertEqual(result["result"]["commit"][5:], self.git(self.repo_path, "rev-parse",
                                                                  "HEAD"))
        self.assertEqual(self.finalize(expect=2)["error"]["code"], "not_ready")

    def test_reset_after_observation_does_not_change_what_was_used(self):
        self.observe(self.commit())
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "later",
                 "--request-id", "r")
        final = self.finalize()["result"]
        self.assertEqual(final["state"], "finalized")
        self.assertEqual(final["action_uses"], [s["result"] for s in self.prepared["selected"]])

    def test_repeated_and_late_observations(self):
        commit = self.commit()
        first = self.observe(commit)["result"]
        again = self.observe(commit)["result"]
        self.assertEqual(first["observations"], again["observations"])
        self.finalize()
        late = self.observe(commit)["result"]  # A post-commit hook arriving late.
        self.assertEqual((late["state"], len(late["observations"]), late["reasons"]),
                         ("finalized", 1, ["already_observed"]))
        self.git(self.repo_path, "commit", "--quiet", "--allow-empty", "-m", "next")
        newer = self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertEqual(self.observe(newer, expect=2)["error"]["code"], "conflict")

    def test_output_loss_returns_the_original_receipt(self):
        self.observe(self.commit())
        out, err = FailingStream(BrokenPipeError(errno.EPIPE, "Broken pipe")), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["action", "finalize", *self.here(), "--action", "a1", "--request-id",
                           "lost", "--state-root", str(self.state), "--json"])
        self.assertEqual(status, 4)
        lost = json.loads(err.getvalue())
        self.assertEqual(lost["publication"]["state"], "published")
        replay = self.finalize(request="lost")
        self.assertEqual(replay["publication"]["state"], "replayed")
        self.assertEqual(replay["result"]["receipt"], lost["result"]["receipt"])
        other = self.finalize(request="another")["result"]
        self.assertEqual((other["already_finalized"], other["receipt"]["request_id"]),
                         (True, "lost"))
        self.assertEqual(len(self.stored().action_uses), 1)


if __name__ == "__main__":
    unittest.main()
