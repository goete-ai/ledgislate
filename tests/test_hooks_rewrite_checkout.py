"""Task 14.06: owned post-checkout and post-rewrite forwarders with real Git.

Branch checkouts record label/tip hints; file checkouts record nothing. Git's
amend and rebase mappings are spooled first and imported through the lineage
service; a lost (failed) callback stays in the spool until `hooks replay`, and
converges with a manual import of the same bytes. Evidence, selections and
executions are unchanged, nothing runs a check, a nested hook does nothing,
and the forwarders cannot reach any maintenance or compaction code.
"""

import ast
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME, WrapperFixture


class RewriteHooks(WrapperFixture):
    def setUp(self):
        super().setUp()
        self.cli("hooks", "install", *self.here(), "--scope", "common", "--hook",
                 "post-checkout", "--hook", "post-rewrite")
        self.git(self.repo_path, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m",
                 "qualified base")
        self.evidence = self.snapshot()

    def native(self, *args, env=None, data=None):
        environment = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        completed = subprocess.run(["git", *args], cwd=self.repo_path, capture_output=True,
                                   text=True, timeout=120, input=data,
                                   env={**environment, **(env or {})})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return completed.stderr

    def commit(self, name):
        (self.repo_path / f"{name}.txt").write_text(name + "\n")
        self.native("add", ".")
        self.native("commit", "--quiet", "-m", name)
        return "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")

    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def lineage(self):
        ledger, root = self.ledger()
        return ledger.load_lineage(root)

    def hints(self):
        ledger, root = self.ledger()
        return ledger.load_checkout_hints(root)

    def spool(self):
        return self.cli("hooks", "spool")["result"]["entries"]

    def snapshot(self):
        """Everything a check result or selection depends on, for comparison."""
        case = self.stored()
        return (case.qualification, case.evidence, case.executions, case.tickets,
                case.preparations, case.actions, case.state)

    def transactions(self):
        return len(list((self.state / "transactions").iterdir()))

    def assert_evidence_unchanged(self):
        self.assertEqual(self.snapshot(), self.evidence)


class Checkouts(RewriteHooks):
    def test_branch_checkouts_record_label_and_tip_hints_only(self):
        tip = "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")
        before = self.transactions()
        self.native("checkout", "--quiet", "-b", "topic")
        self.assertEqual(self.transactions(), before + 1)  # One hint; no recursive callbacks.
        [hint] = self.hints()
        self.assertEqual((hint["old"], hint["new"], hint["label"]),
                         (tip, tip, "refs/heads/topic"))
        (self.repo_path / "src/app.py").write_text("edited\n")
        self.native("checkout", "--", "src/app.py")  # A file checkout moves no tip.
        self.native("checkout", "--quiet", "--detach")
        labels = [h["label"] for h in self.hints()]
        self.assertEqual(labels, ["refs/heads/topic", "detached"])
        self.native("checkout", "--quiet", "topic")
        self.native("checkout", "--quiet", "--detach")
        # Identical observations (same label and tips) collapse into one hint.
        self.assertEqual([h["label"] for h in self.hints()], ["refs/heads/topic", "detached"])
        self.assert_evidence_unchanged()


class Rewrites(RewriteHooks):
    def test_amend_mapping_is_imported_as_lineage_only(self):
        old = self.commit("first")
        stderr = self.native("commit", "--quiet", "--amend", "-m", "first, reworded")
        new = "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD")
        self.assertIn("recorded the amend mapping as lineage", stderr)
        self.assertIn("no check was cleared", stderr)
        [event] = self.lineage().events
        self.assertEqual((event.operation, event.source.kind, event.relations[0].edges()),
                         ("amend", "post-rewrite", ((old, new),)))
        self.assertEqual(self.spool(), [])
        self.assert_evidence_unchanged()

    def test_rebase_records_its_checkout_hint_and_mapping(self):
        self.native("checkout", "--quiet", "-b", "topic")
        first, second = self.commit("one"), self.commit("two")
        self.native("checkout", "--quiet", "main")
        self.commit("main moved")
        self.native("checkout", "--quiet", "topic")
        stderr = self.native("rebase", "--quiet", "main")
        self.assertIn("recorded the rebase mapping as lineage", stderr)
        [event] = self.lineage().events
        self.assertEqual([r.originals for r in event.relations], [(first,), (second,)])
        self.assertTrue(any(h["label"] in ("detached", "refs/heads/topic")
                            for h in self.hints()))
        self.assert_evidence_unchanged()

    def test_a_lost_callback_is_spooled_and_replayed_through_the_lineage_service(self):
        self.commit("first")  # Ensures the transaction history exists.
        transactions = self.state / "transactions"
        transactions.chmod(0o555)
        self.addCleanup(transactions.chmod, 0o755)
        stderr = self.native("commit", "--quiet", "--amend", "-m", "amended while broken")
        self.assertIn("the amend mapping is not recorded yet", stderr)
        self.assertIn("run 'ledgislate hooks replay'", stderr)
        [entry] = self.spool()
        self.assertEqual((entry["hook"], entry["state"], entry["command"]),
                         ("post-rewrite", "pending", "amend"))
        transactions.chmod(0o755)
        from ledgislate.storage.recovery import recover
        recover(self.ledger()[1])
        # A manual import of the same bytes and the replay converge on one event.
        manual = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "rewrite", "import", "--repository",
             str(self.repo_path), "--post-rewrite", "amend", "--state-root", str(self.state),
             "--json"], input=entry["input"].encode(), capture_output=True, timeout=60,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(manual.returncode, 0, manual.stderr)
        replay = self.cli("hooks", "replay")["result"]
        self.assertEqual([r["state"] for r in replay["replayed"]], ["imported"])
        self.assertEqual(len(self.lineage().events), 1)
        self.assertEqual(self.spool(), [])
        self.assert_evidence_unchanged()

    def test_refused_input_is_kept_and_only_discarded_explicitly(self):
        hook = self.repo_path / ".git" / "hooks" / "post-rewrite"
        bad = f"{'1' * 40} {'2' * 40} extra\n"
        completed = subprocess.run([str(hook), "amend"], cwd=self.repo_path, input=bad,
                                   capture_output=True, text=True, timeout=60,
                                   env=self.env)
        self.assertIn("was refused (invalid_request", completed.stderr)
        [entry] = self.spool()
        self.assertEqual(entry["state"], "refused")
        self.assertEqual(self.cli("hooks", "replay")["result"]["replayed"], [])
        self.cli("hooks", "discard", "--entry", entry["id"])
        self.assertEqual((self.spool(), self.lineage().events), ([], ()))


class Boundaries(RewriteHooks):
    def test_a_nested_hook_does_nothing(self):
        hook = self.repo_path / ".git" / "hooks" / "post-checkout"
        tip = self.git(self.repo_path, "rev-parse", "HEAD")
        before = self.transactions()
        completed = subprocess.run([str(hook), tip, tip, "1"], cwd=self.repo_path,
                                   capture_output=True, text=True, timeout=60,
                                   env={**self.env, "LEDGISLATE_HOOK_ACTIVE": "post-commit"})
        self.assertEqual((completed.returncode, completed.stderr), (0, ""))
        self.assertEqual((self.transactions(), self.hints()), (before, []))

    def test_forwarders_cannot_reach_checks_or_compaction(self):
        import ledgislate.cli.hooks as forwarders  # The runtime under test, source or installed.
        source = Path(forwarders.__file__)
        imported = set()
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module)
            elif isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
        forbidden = {"ledgislate.execution", "ledgislate.storage.lifetimes",
                     "ledgislate.storage.versions", "ledgislate.services.batches",
                     # No automatic retention work in hooks (16.06).
                     "ledgislate.storage.deletion", "ledgislate.storage.representations",
                     "ledgislate.storage.maintenance", "ledgislate.cli.maintenance",
                     "ledgislate.cli.retention"}
        self.assertEqual({m for m in imported if any(m.startswith(f) for f in forbidden)},
                         set())
        self.assertNotIn("subprocess", imported)  # Hooks start no process of their own.


if __name__ == "__main__":
    unittest.main()
