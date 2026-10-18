"""Task 14.02: the installed pre-commit hook checks the effective commit candidate.

Real Git runs a real installed forwarder. A wrapped commit hands the hook its
action; a plain commit is checked only when `LEDGISLATE_QUALIFICATION` names a
case. The candidate is the index Git hands the hook, so `-a`, alternate-index
and hook-modified commits are judged as Git will commit them. A pass records
nothing and finalizes nothing; `--no-verify` is a documented bypass.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_git_commit_wrapper import WrapperFixture


class PreCommitFixture(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.cli("hooks", "install", "--repository", str(self.repo_path), "--scope", "common",
                 "--hook", "pre-commit")
        self.hook_path = self.repo_path / ".git" / "hooks" / "pre-commit"
        self.forward = self.hook_path.read_text().splitlines()[-1]

    def plain(self, *args, env=None):
        """A native `git commit` outside any wrapper; the hook still runs."""
        environment = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        return subprocess.run(["git", "commit", *args], cwd=self.repo_path, capture_output=True,
                              text=True, timeout=120, env={**environment, **(env or {})})

    def named(self):
        return {"LEDGISLATE_QUALIFICATION": self.case}

    def assert_untouched(self, case_before):
        case = self.stored()
        # A pre-commit check records nothing: no preparation, action or receipt.
        self.assertEqual((case.state, case.preparations, case.actions),
                         ("open", case_before.preparations, case_before.actions))

    def compose(self, before):
        """The manual composition 14.01 instructs: the person's hook, then ours."""
        self.hook_path.write_text("#!/bin/sh\n" + before + "\n" + self.forward + "\n")
        self.hook_path.chmod(0o755)


class Wrapped(PreCommitFixture):
    def test_wrapped_commit_passes_the_hook_check_and_only_the_wrapper_finalizes(self):
        envelope, stderr = self.wrapper("-m", "checked")
        result = envelope["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        self.assertIn(f"candidate ready for {self.case} action {result['action']}", stderr)
        self.assertIn("a pre-commit pass is not finalization", stderr)
        [record] = self.stored().actions  # One action: the hook added no record.
        self.assertEqual(record.intent.action_id, result["action"])

    def test_a_hook_modifying_the_index_after_preparation_is_refused(self):
        self.compose("echo 'added by a hook' > src/app.py && git add src/app.py")
        envelope, stderr = self.wrapper("-m", "modified", expect=1)
        result = envelope["result"]
        self.assertEqual((result["external_outcome"], result["ledger_outcome"]),
                         ("failed", "aborted"))
        self.assertIn("commit refused", stderr)
        self.assertIn("candidate_changed", stderr)
        self.assertIn("tree_differs", stderr)
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.stored().state, "open")

    def test_wrapped_alternate_index_is_the_checked_candidate(self):
        alternate = self.base / "alternate index"
        shutil.copyfile(self.repo_path / ".git" / "index", alternate)
        (self.repo_path / "src/app.py").write_text("only in the alternate index\n")
        subprocess.run(["git", "add", "src/app.py"], cwd=self.repo_path, check=True,
                       env={**self.env, "GIT_INDEX_FILE": str(alternate)})
        case = self.cli("begin", *self.here(), "--index", str(alternate), "--profile",
                        "commit", "--request-id", "begin-alt")["result"]["qualification"]
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", "--qualification", case, "--gate", gate, "--file",
                     str(self.log), "--request-id", "alt-" + gate)
        envelope, stderr = self.wrapper("-m", "alternate", request="alt", options=(
            "--index", str(alternate), "--qualification", case))
        self.assertEqual(envelope["result"]["ledger_outcome"], "finalized")
        self.assertIn(f"candidate ready for {case}", stderr)
        self.assertEqual(self.git(self.repo_path, "show", "HEAD:src/app.py"),
                         "only in the alternate index")

    def test_hand_off_for_another_state_root_is_not_checked_here(self):
        self.compose("echo 'added by a hook' > src/app.py && git add src/app.py")
        completed = self.plain("-m", "elsewhere", env={
            **self.named(), "LEDGISLATE_STATE_ROOT": str(self.base / "other state")})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("another state root; not checked here", completed.stderr)


class Plain(PreCommitFixture):
    def test_named_case_passes_without_preparing_or_finalizing(self):
        before = self.stored()
        completed = self.plain("-m", "plain", env=self.named())
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"candidate ready for {self.case}", completed.stderr)
        self.assertNotEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assert_untouched(before)  # The commit exists; nothing accounted for it.

    def test_modified_staged_candidate_is_refused(self):
        before = self.stored()
        (self.repo_path / "src/app.py").write_text("changed after qualification\n")
        self.git(self.repo_path, "add", "src/app.py")
        completed = self.plain("-m", "drift", env=self.named())
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertIn("candidate_changed", completed.stderr)
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assert_untouched(before)

    def test_all_flag_selection_is_the_effective_candidate(self):
        (self.repo_path / "src/app.py").write_text("worktree only\n")  # Not staged.
        refused = self.plain("-a", "-m", "all", env=self.named())
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("candidate_changed", refused.stderr)
        # The same worktree, committing only the qualified staged index, passes.
        accepted = self.plain("-m", "staged only", env=self.named())
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(self.git(self.repo_path, "show", "HEAD:src/app.py"), "src/app.py")

    def test_alternate_index_is_checked_instead_of_the_default_index(self):
        alternate = self.base / "alternate index"
        shutil.copyfile(self.repo_path / ".git" / "index", alternate)
        (self.repo_path / "src/app.py").write_text("only in the alternate index\n")
        subprocess.run(["git", "add", "src/app.py"], cwd=self.repo_path, check=True,
                       env={**self.env, "GIT_INDEX_FILE": str(alternate)})
        self.git(self.repo_path, "checkout", "--", "src/app.py")  # Default index unchanged.
        refused = self.plain("-m", "alternate", env={**self.named(),
                                                     "GIT_INDEX_FILE": str(alternate)})
        self.assertEqual(refused.returncode, 1, refused.stderr)
        self.assertIn("candidate_changed", refused.stderr)
        accepted = self.plain("-m", "default", env=self.named())
        self.assertEqual(accepted.returncode, 0, accepted.stderr)

    def test_stale_evidence_is_not_ready(self):
        before = self.stored()
        (self.repo_path / "src/app.py").write_text("requalify me\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.cli("refresh", "--qualification", self.case, *self.here(), "--request-id", "r")
        completed = self.plain("-m", "stale", env=self.named())
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertIn("not_ready", completed.stderr)
        self.assertNotIn("candidate_changed", completed.stderr)
        self.assertEqual(self.stored().actions, before.actions)

    def test_no_context_and_no_verify_are_reported_or_documented_bypasses(self):
        (self.repo_path / "src/app.py").write_text("unqualified\n")
        self.git(self.repo_path, "add", "src/app.py")
        before = self.stored()
        bypassed = self.plain("--no-verify", "-m", "bypassed", env=self.named())
        self.assertEqual((bypassed.returncode, bypassed.stderr.count("ledgislate")), (0, 0))
        self.assert_untouched(before)  # Bypassed: never checked, never accounted for.
        (self.repo_path / "src/app.py").write_text("unqualified again\n")
        self.git(self.repo_path, "add", "src/app.py")
        unnamed = self.plain("-m", "unnamed")
        self.assertEqual(unnamed.returncode, 0, unnamed.stderr)
        self.assertIn("neither checked nor accounted for", unnamed.stderr)
        self.assert_untouched(before)

    def test_an_action_without_its_case_is_refused(self):
        completed = self.plain("-m", "half", env={"LEDGISLATE_ACTION": "some-action"})
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertIn("action_without_qualification", completed.stderr)


if __name__ == "__main__":
    unittest.main()
