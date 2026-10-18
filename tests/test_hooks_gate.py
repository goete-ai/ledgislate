"""G14.1: optional hooks through the public boundary, with honest coverage.

One repository runs the whole sequence with real Git and real processes:

- install every forwarder beside a person's own hooks, refusing to compose
  an existing one;
- use: a wrapped commit checked before, at the ref update and after; a plain
  commit of a prepared action; an amend recorded as lineage; a checkout hint;
- faults: a modified candidate refused before commit, a rogue ref update
  refused at the ref transaction, a failed post-commit write spooled and
  replayed, and a held ledger lock that cannot deadlock a commit;
- coverage: `hooks status` claims only owned, unchanged hooks;
- uninstall: only unchanged owned files go, user hooks and Git configuration
  stay, and later commits are no longer seen.

A merge row runs an automatic merge with the merge hooks. Members' focused
modules (14.01-14.06) run beside this one and supply the remaining rows.
"""

import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.storage.files import acquire_writer_lock
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import WrapperFixture
from test_merge_wrapper import MergeFixture

OWNED = ("pre-commit", "post-commit", "pre-merge-commit", "post-merge",
         "reference-transaction", "post-checkout", "post-rewrite")


class Sequence(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.hooks_dir = self.repo_path / ".git" / "hooks"
        self.user_hook("pre-push", "exit 0\n")
        self.user_hook("commit-msg", "exit 0\n")
        self.config = self.git(self.repo_path, "config", "--list", "--local")

    def user_hook(self, name, body):
        path = self.hooks_dir / name
        path.write_text("#!/bin/sh\n# the person's own hook\n" + body)
        path.chmod(0o755)

    def hooks(self, sub, *options, expect=0):
        return self.cli("hooks", sub, *self.here(), *options, expect=expect)

    def native(self, *args, env=None, expect=0):
        environment = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        completed = subprocess.run(["git", *args], cwd=self.repo_path, capture_output=True,
                                   text=True, timeout=120, env={**environment, **(env or {})})
        self.assertEqual(completed.returncode, expect, completed.stderr)
        return completed.stderr

    def prepare(self, action, message):
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--action",
                 action, "--commit-args", json.dumps(["-m", message]),
                 "--request-id", "prepare-" + action)

    def token(self, action):
        return {"LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": action}

    def records(self):
        return {r.intent.action_id: r for r in self.stored().actions}

    def requalify(self, prefix):
        self.cli("refresh", "--qualification", self.case, *self.here(), "--request-id",
                 prefix + "-refresh")
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"{prefix}-{gate}")

    def test_install_use_faults_coverage_and_uninstall(self):
        # Install: an existing user hook refuses the whole request, untouched.
        refused = self.hooks("install", "--scope", "common", "--hook", "commit-msg",
                             "--hook", "pre-commit", expect=2)["error"]
        self.assertIn("add this line to your existing commit-msg hook", refused["message"])
        self.assertFalse((self.hooks_dir / "pre-commit").exists())
        installed = self.hooks("install", "--scope", "common",
                               *[a for h in OWNED for a in ("--hook", h)])["result"]
        self.assertEqual(installed["installed"], list(OWNED))

        # Fault before commit: a person's index change after preparation.
        (self.repo_path / "src/app.py").write_text("changed after qualification\n")
        self.git(self.repo_path, "add", "src/app.py")
        before = self.native("commit", "-m", "drifted", env={"LEDGISLATE_QUALIFICATION":
                                                             self.case}, expect=1)
        self.assertIn("candidate_changed", before)
        self.requalify("drift")

        # Use: a wrapped commit is checked before, at the ref update and after.
        envelope, stderr = self.wrapper("-m", "wrapped", request="wrapped")
        result = envelope["result"]
        self.assertEqual(result["ledger_outcome"], "finalized")
        for line in ("ledgislate pre-commit: candidate ready",
                     "matches prepared action " + result["action"],
                     f"commit {result['commit']} recorded for action {result['action']}"):
            self.assertIn(line, stderr)
        self.assertEqual(dict(self.records()[result["action"]].result.facts)["commit"],
                         result["commit"])

        # A fresh case for the plain commits that follow.
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--request-id",
                             "begin-2")["result"]["qualification"]
        (self.repo_path / "next.txt").write_text("next\n")
        self.git(self.repo_path, "add", "next.txt")
        self.requalify("second")

        # Fault at the ref update: a rogue writer inheriting the token is refused.
        self.prepare("plain", "plain")
        head = self.git(self.repo_path, "rev-parse", "HEAD")
        tree = self.git(self.repo_path, "rev-parse", "HEAD^{tree}")
        rogue = self.git(self.repo_path, "commit-tree", tree, "-p", head, "-m", "rogue")
        refused_ref = self.native("update-ref", "refs/heads/main", rogue, head,
                                  env=self.token("plain"), expect=128)
        self.assertIn("refused refs/heads/main", refused_ref)
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), head)

        # Fault after commit, under a held ledger lock: no deadlock, then replay.
        ledger = FileLedger()
        with acquire_writer_lock(ledger.admit_root(str(self.state))):
            after = self.native("commit", "-m", "plain", env=self.token("plain"))
        self.assertIn("ledger accounting is pending", after)
        replay = self.cli("hooks", "replay")["result"]
        self.assertEqual([r["state"] for r in replay["replayed"]], ["finalized"])
        self.assertEqual(self.records()["plain"].state, "finalized")

        # Lineage and hints only: an amend and a checkout change no evidence.
        evidence = (self.stored().qualification, self.stored().evidence)
        old = "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")
        self.native("commit", "--amend", "-m", "plain, reworded")
        self.native("checkout", "--quiet", "-b", "topic")
        root = ledger.admit_root(str(self.state))
        [event] = ledger.load_lineage(root).events
        self.assertEqual(event.relations[0].originals, (old,))
        self.assertEqual([h["label"] for h in ledger.load_checkout_hints(root)],
                         ["refs/heads/topic"])
        self.assertEqual((self.stored().qualification, self.stored().evidence), evidence)

        # Coverage: only owned, unchanged hooks are claimed.
        edited = self.hooks_dir / "post-checkout"
        edited.write_text(edited.read_text() + "# now mine\n")
        status = self.hooks("status")["result"]
        claimed = sorted(line.split(":", 1)[0] for line in status["accounting"])
        self.assertEqual(claimed, sorted(set(OWNED) - {"post-checkout"}))
        self.assertTrue(status["not_covered"])
        self.assertEqual(status["spool"], {"pending": 0, "unmatched": 1, "refused": 0})

        # Uninstall: unchanged owned files only; user hooks and config stay.
        removed = self.hooks("uninstall")["result"]
        self.assertEqual(sorted(removed["removed"]), sorted(set(OWNED) - {"post-checkout"}))
        self.assertEqual(removed["left_in_place"], ["post-checkout"])
        for name in ("pre-push", "commit-msg", "post-checkout"):
            self.assertTrue((self.hooks_dir / name).exists())
        self.assertEqual(self.git(self.repo_path, "config", "--list", "--local"), self.config)
        (self.repo_path / "later.txt").write_text("later\n")
        self.git(self.repo_path, "add", "later.txt")
        self.assertNotIn("ledgislate", self.native("commit", "-m", "unseen").replace(
            "ledgislate post-checkout", ""))


class MergeRow(MergeFixture):
    def test_automatic_merge_with_the_merge_hooks(self):
        self.cli("hooks", "install", "--repository", str(self.path), "--scope", "common",
                 *[a for h in OWNED for a in ("--hook", h)])
        self.integration()
        self.qualify("gate")
        command = [sys.executable, "-B", "-m", "ledgislate", "git", "merge", "--state-root",
                   str(self.state), "--repository", str(self.path), "--qualification", self.case,
                   "--request-id", "gate-merge", "--json", "--message", "Merge feature"]
        from test_git_commit_wrapper import RUNTIME
        completed = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                   stdin=subprocess.DEVNULL,
                                   env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        result = json.loads(completed.stdout)["result"]
        self.assertIn("ledgislate pre-merge-commit: candidate ready", completed.stderr)
        self.assertIn(f"ledgislate post-merge: commit {result['commit']} recorded",
                      completed.stderr)
        self.assertIn("refs/heads/main -> ", completed.stderr)  # Checked at the ref update.
        [record] = self.stored(self.case).actions
        self.assertEqual((record.state, dict(record.result.facts)["commit"]),
                         ("finalized", result["commit"]))


if __name__ == "__main__":
    unittest.main()
