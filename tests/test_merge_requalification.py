"""Task 13.05: explaining and requalifying merge-context changes, with real Git.

Only gates whose declared inputs stay equivalent are reused. Content-only gates
(the proposed tree) and action-context gates (destination tip, merge bases,
mode, options) can diverge. Neither a branch label nor a patch correspondence
preserves integration clearance. A merge performed on another host is only an
explicit imported observation and never claims local enforcement.
"""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_merge_wrapper import GATES, MergeFixture


class Requalification(MergeFixture):
    def qualified(self):
        self.integration()
        self.qualify("base")
        return self.stored(self.case).candidates[-1]

    def impact(self):
        rows = self.cli("impact", "--qualification", self.case, *self.here())["result"]["gates"]
        return {row["gate"]: (row["decision"], row["changed_inputs"]) for row in rows}

    def refresh(self, request, *subject):
        self.cli("refresh", "--qualification", self.case, *self.here(), *subject,
                 "--request-id", request)

    def applicability(self):
        rows = self.cli("check", "--qualification", self.case,
                        expect=None)["result"]["gates"]
        return {row["gate"]: row["applicability"] for row in rows}

    def test_target_only_change_is_explained_and_requalifies_only_what_changed(self):
        self.qualified()
        self.advance("doc/readme.md", "destination-only docs\n")
        explained = self.impact()
        self.assertEqual(explained["test/unit"], ("retained", []))
        self.assertEqual(explained["review/diff"][0], "stale")
        self.assertIn("candidate", explained["review/diff"][1])
        # The destination tip moved; the merge base did not, and is not blamed.
        self.assertEqual(explained["test/integration"], ("stale", ["context:destination_tip"]))
        self.refresh("docs")
        self.assertEqual(self.applicability(), {"test/unit": "current", "review/diff": "stale",
                                                "test/integration": "stale"})

    def test_identical_result_tree_with_changed_parents_diverges_by_gate_kind(self):
        first = self.qualified()
        self.git(self.path, "commit", "--quiet", "--allow-empty", "-m", "empty destination commit")
        self.refresh("parents")
        current = self.stored(self.case).candidates[-1]
        old, new = dict(first.context), dict(current.context)
        self.assertEqual(new["result_tree"], old["result_tree"])
        self.assertNotEqual(new["result_parents"], old["result_parents"])
        # Content-only gates keep their clearance; the action-context gate does not.
        self.assertEqual(self.applicability(), {"test/unit": "current",
                                                "review/diff": "current",
                                                "test/integration": "stale"})
        # The original candidate and its context remain in history.
        candidates = self.cli("history", "--qualification", self.case, "--kind",
                              "candidate")["result"]["events"]
        self.assertEqual([e["subject"] for e in candidates], [str(first.id), str(current.id)])

    def test_a_patch_correspondence_does_not_preserve_integration_clearance(self):
        first = self.qualified()
        feature = self.git(self.path, "rev-parse", "feature")
        self.git(self.path, "checkout", "--quiet", "-b", "replayed", "main")
        self.git(self.path, "cherry-pick", feature)  # The same patch on a new base.
        self.git(self.path, "checkout", "--quiet", "main")
        self.refresh("replayed", "--integrate", "replayed")
        new, old = dict(self.stored(self.case).candidates[-1].context), dict(first.context)
        self.assertEqual(new["result_tree"], old["result_tree"])  # Byte-identical result.
        self.assertNotEqual(new["source_tip"], old["source_tip"])
        self.assertEqual(self.applicability()["test/integration"], "stale")
        self.assertEqual(self.applicability()["review/diff"], "current")

    def test_deleted_and_reused_labels_never_carry_clearance(self):
        self.qualified()
        self.git(self.path, "branch", "-D", "feature")
        error = self.cli("refresh", "--qualification", self.case, *self.here(),
                         "--request-id", "gone", expect=2)["error"]
        self.assertIn("named explicitly", error["message"])
        self.assertEqual(set(self.applicability().values()), {"current"})  # Nothing moved.
        # Reusing the deleted name for another commit is a different source.
        self.git(self.path, "branch", "feature", "main~1")
        self.refresh("reused")
        context = dict(self.stored(self.case).candidates[-1].context)
        self.assertEqual(context["source_tip"], "sha1:" + self.git(self.path, "rev-parse", "main~1"))
        applicability = self.applicability()
        self.assertEqual((applicability["review/diff"], applicability["test/integration"]),
                         ("stale", "stale"))


class ImportedMerges(MergeFixture):
    def setUp(self):
        super().setUp()
        # A hosting service: a bare origin and a separate clone that merges there.
        self.origin = self.base / "origin.git"
        self.git(self.base, "clone", "--quiet", "--bare", str(self.path), str(self.origin))
        self.git(self.path, "remote", "add", "origin", str(self.origin))
        self.git(self.path, "fetch", "--quiet", "origin")
        self.host = self.base / "host clone"
        self.git(self.base, "clone", "--quiet", str(self.origin), str(self.host))

    def host_merge(self, extra=None):
        self.git(self.host, "checkout", "--quiet", "main")
        self.git(self.host, "-c", "merge.renames=true", "merge", "--quiet", "--no-ff",
                 "--no-edit", "origin/feature")
        if extra:
            (self.host / "src/app.py").write_text(extra)
            self.git(self.host, "commit", "--quiet", "--amend", "-a", "--no-edit")
        self.git(self.host, "push", "--quiet", "origin", "main")
        self.git(self.path, "fetch", "--quiet", "origin")
        return self.git(self.path, "rev-parse", "refs/remotes/origin/main")

    def prepare(self, action):
        self.integration()
        self.qualify(action)
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--kind",
                 "git.merge", "--action", action, "--request-id", action + "-prepare")

    def observe(self, action, merged, *extra, expect=0):
        return self.cli("action", "observe", "--qualification", self.case, *self.here(),
                        "--action", action, "--commit", merged, *extra,
                        "--request-id", action + "-observe", expect=expect)

    def test_hosted_merge_is_an_explicit_imported_observation_never_local_enforcement(self):
        self.prepare("hosted")
        local = self.git(self.path, "rev-parse", "main")
        merged = self.host_merge()
        # The prepared local ref did not move: without an import nothing matches.
        local_view = self.observe("hosted", merged)["result"]
        self.assertEqual((local_view["state"], local_view["reasons"]),
                         ("unresolved", ["ref_not_at_commit"]))
        refused = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                           "--action", "hosted", "--commit", merged, "--ref",
                           "refs/remotes/origin/main", "--request-id", "silent", expect=2)
        self.assertIn("--imported-from", refused["error"]["message"])
        imported = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                            "--action", "hosted", "--commit", merged, "--ref",
                            "refs/remotes/origin/main", "--imported-from", "host:pr-7",
                            "--request-id", "imported")["result"]
        self.assertEqual((imported["state"], imported["observation"]), ("observed", "imported"))
        final = self.cli("action", "finalize", "--qualification", self.case, "--action",
                         "hosted", "--request-id", "final")["result"]
        self.assertEqual({k: final["receipt"][k] for k in ("observation", "imported_from",
                                                           "local_enforcement")},
                         {"observation": "imported", "imported_from": "host:pr-7",
                          "local_enforcement": "none"})
        self.assertEqual(self.git(self.path, "rev-parse", "main"), local)  # Nothing local ran.

    def test_a_hosted_merge_of_other_content_is_not_qualified(self):
        self.prepare("altered")
        merged = self.host_merge(extra="changed on the host\n")
        result = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                          "--action", "altered", "--commit", merged, "--ref",
                          "refs/remotes/origin/main", "--imported-from", "host:pr-8",
                          "--request-id", "imported")["result"]
        self.assertEqual(result["state"], "observed-unqualified")
        self.assertIn("tree_differs", result["reasons"])
        self.assertEqual(self.cli("action", "finalize", "--qualification", self.case,
                                  "--action", "altered", "--request-id", "final",
                                  expect=2)["error"]["code"], "not_ready")


if __name__ == "__main__":
    unittest.main()
