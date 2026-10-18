"""Task 15.04: reconciling missed observations and inspectable lineage with real Git.

Lineage views follow recorded relations forward and backward and show the
refs naming each commit now: labels are presentation, never identity, so a
rename or deletion leaves relations and receipts unchanged. Reconciliation
uses retained spool records, object verification and reflog hints with
explicit availability; garbage collection and reflog expiry never produce
continuity, ambiguous hints stay unresolved, and conflicting concurrent
imports record exactly one relation.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME
from test_rewrite_reuse import ReuseFixture


class ReconcileFixture(ReuseFixture):
    def lineage(self, commit):
        return self.cli("rewrite", "lineage", *self.here(), "--commit", commit)["result"]

    def reconcile(self, *options):
        return self.cli("rewrite", "reconcile", *self.here(), *options)["result"]

    def events(self):
        ledger = FileLedger()
        return ledger.load_lineage(ledger.admit_root(str(self.state))).events

    def amend(self, message, branch="feature"):
        self.git(self.path, "checkout", "--quiet", branch)
        self.git(self.path, "commit", "--quiet", "--amend", "-m", message)
        self.git(self.path, "checkout", "--quiet", "main")
        return self.tip(branch)

    def hint(self, result, original):
        return next(h for h in result["hints"] if h["original"] == original)


class Views(ReconcileFixture):
    def test_forward_backward_views_labels_rename_and_deletion(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        receipts = self.stored(source)
        first = self.tip("feature")
        second = self.amend("feature work, amended")
        self.mapping("amend", [{"originals": [first], "replacements": [second]}])
        self.git(self.path, "checkout", "--quiet", "feature")
        self.git(self.path, "rebase", "--quiet", "main")
        self.git(self.path, "checkout", "--quiet", "main")
        third = self.tip("feature")
        self.mapping("rebase", [{"originals": [second], "replacements": [third]}])
        forward = self.lineage(first)
        self.assertEqual([(e["from"], e["to"], e["operation"]) for e in forward["forward"]],
                         [(first, [second], "amend"), (second, [third], "rebase")])
        self.assertEqual(forward["objects"][first]["cases"], [source])
        self.assertTrue(forward["objects"][first]["orphaned"])  # No ref names it now.
        self.assertEqual(forward["objects"][third]["labels"], ["refs/heads/feature"])
        backward = self.lineage(third)
        self.assertEqual([e["to"] for e in backward["backward"]], [[second], [first]])
        self.assertTrue(all(e["verification"] == "verified" for e in backward["backward"]))
        # A rename changes the label only; a deletion orphans it. Identity stays.
        self.git(self.path, "branch", "-m", "feature", "renamed")
        self.assertEqual(self.lineage(third)["objects"][third]["labels"], ["refs/heads/renamed"])
        self.git(self.path, "branch", "-D", "renamed")
        after = self.lineage(third)
        self.assertTrue(after["objects"][third]["orphaned"])
        self.assertEqual([e["to"] for e in after["backward"]], [[second], [first]])
        self.assertEqual(self.stored(source), receipts)  # Receipts are never relabelled.

    def test_object_loss_makes_verification_unknown_but_keeps_the_claim(self):
        old = self.tip("feature")
        lost = self.commit_tree(self.tip("feature^{tree}")[5:], self.tip("main")[5:],
                                message="never referenced")
        self.mapping("rebase", [{"originals": [old], "replacements": ["sha1:" + lost]}])
        self.git(self.path, "reflog", "expire", "--expire=now", "--all")
        self.git(self.path, "gc", "--quiet", "--prune=now")
        view = self.lineage(old)
        self.assertEqual(view["forward"][0]["to"], ["sha1:" + lost])
        self.assertEqual(view["forward"][0]["verification"], "unknown")
        self.assertFalse(view["objects"]["sha1:" + lost]["present"])
        [relation] = self.reconcile()["relations"]
        self.assertEqual(relation["verification"], "unknown")
        self.assertEqual(len(self.events()), 1)  # The recorded claim stands as it was.


class Reconcile(ReconcileFixture):
    def test_a_missed_amend_is_recovered_only_from_an_unambiguous_applied_hint(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        new = self.amend("feature work, reworded")  # No hook and no mapping: missed.
        report = self.reconcile()
        hint = self.hint(report, old)
        self.assertEqual((hint["state"], hint["candidates"], hint["replacement_present"]),
                         ("unambiguous", [new], True))
        self.assertEqual(report["applied"], [])
        self.assertEqual(self.events(), ())  # A hint alone records nothing.
        applied = self.reconcile("--apply")
        self.assertEqual([a["hint"] for a in applied["applied"]], [old])
        [event] = self.events()
        self.assertEqual((event.source.kind, event.status, event.operation),
                         ("reflog", "claimed", "amend"))
        target = self.branch_case("feature", "after")
        reused = self.reuse(target, source, "after-reconcile")["result"]
        self.assertIn("test/unit", reused["reused"])
        self.assertEqual(self.reconcile("--apply")["applied"], [])  # Settled: nothing more.

    def test_expired_reflogs_never_fabricate_continuity(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        self.amend("feature work, reworded")
        self.git(self.path, "reflog", "expire", "--expire=now", "--all")
        report = self.reconcile("--apply")
        self.assertIn(self.hint(report, old)["state"], ("reflog_unavailable", "no_hint"))
        self.assertEqual((report["applied"], self.events()), ([], ()))

    def test_multiple_possible_mappings_stay_unresolved(self):
        source = self.branch_case("feature", "original")
        self.qualify(source, "original")
        old = self.tip("feature")
        first = self.amend("first rewording")
        self.git(self.path, "checkout", "--quiet", "feature")
        self.git(self.path, "reset", "--quiet", "--hard", old[5:])
        self.git(self.path, "checkout", "--quiet", "main")
        second = self.amend("second rewording")
        hint = self.hint(self.reconcile("--apply"), old)
        self.assertEqual((hint["state"], hint["candidates"]),
                         ("ambiguous", sorted([first, second])))
        self.assertEqual(self.events(), ())

    def test_retained_spool_records_are_reconciled(self):
        old = self.tip("feature")
        new = self.amend("feature work, reworded")
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        raw = f"{old[5:]} {new[5:]}\n"
        # A post-rewrite callback that was spooled but never imported.
        from ledgislate.cli.rewrite import default_request
        import hashlib
        repository = ledger.rewrite_repository(root, str(self.path))[0]
        request = default_request(repository, "post-rewrite", "post-rewrite:amend",
                                  "sha256:" + hashlib.sha256(raw.encode()).hexdigest())
        ledger.save_spool_entry(root, {
            "schema": 1, "id": request.split("-", 1)[1], "state": "pending",
            "hook": "post-rewrite", "repository": str(self.path), "command": "amend",
            "input": raw, "request": request, "reason": "lost", "recorded_at": 1})
        self.assertEqual(len(self.reconcile()["retained"]), 1)
        applied = self.reconcile("--apply")["applied"]
        self.assertEqual([a["request"] for a in applied], [request])
        [event] = self.events()
        self.assertEqual((event.source.kind, event.relations[0].edges()),
                         ("post-rewrite", ((old, new),)))
        self.assertEqual(self.cli("hooks", "spool")["result"]["entries"], [])

    def test_conflicting_concurrent_imports_record_exactly_one_relation(self):
        old = self.tip("feature")
        processes = []
        for index, target in enumerate(("1" * 40, "2" * 40)):
            path = self.base / f"conflict {index}.json"
            path.write_text(json.dumps({"ledgislate_rewrite_map": 1, "operation": "amend",
                                        "object_format": "sha1",
                                        "relations": [{"originals": [old],
                                                       "replacements": [target]}]}))
            processes.append(subprocess.Popen(
                [sys.executable, "-B", "-m", "ledgislate", "rewrite", "import", "--repository",
                 str(self.path), "--file", str(path), "--state-root", str(self.state),
                 "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={**os.environ, **self.env, "PYTHONPATH": RUNTIME}))
        codes = sorted(p.wait(timeout=120) for p in processes)
        self.assertEqual(codes[0], 0)
        errors = [json.loads(p.stderr.read().decode().splitlines()[-1])["error"]["code"]
                  for p in processes if p.returncode != 0]
        self.assertTrue(all(code == "conflict" for code in errors), errors)
        self.assertEqual(len(self.events()), 1)
        # Retrying the loser now meets the recorded relation and is refused again.
        if errors:
            loser = next(i for i, p in enumerate(processes) if p.returncode != 0)
            retry = self.cli("rewrite", "import", *self.here(), "--file",
                             str(self.base / f"conflict {loser}.json"), expect=2)
            self.assertEqual(retry["error"]["code"], "conflict")
            self.assertEqual(len(self.events()), 1)


if __name__ == "__main__":
    unittest.main()
