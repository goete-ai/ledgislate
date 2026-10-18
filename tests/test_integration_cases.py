"""Task 13.01: branch and destination-bound integration cases with real Git.

A branch case qualifies the source tip; an integration case qualifies the
proposed result against an exact destination tip, merge bases, mode and
strategy options. Ref names are labels only. Source evidence enters an
integration case only through an explicit `link`, and then only where the
integration's own inputs match what the source result actually qualified.
"""

import contextlib
import io
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger, main
from test_candidate_discovery import GitFixture
from test_cli_workspace import GATES, POLICY
from test_storage_files import listing

BOUND = '"inputs":{"mode":"declared","sets":["source","shared","integration"],' \
        '"context":["destination_tip","merge_bases","mode","strategy_options"]}'
CATALOGUE = GATES.replace('"inputs":{"mode":"declared","sets":["source","shared","integration"]}',
                          BOUND)
assert CATALOGUE.count(BOUND) == 1


class IntegrationFixture(GitFixture):
    def setUp(self):
        super().setUp()
        self.state = self.base / "state"
        self.path = self.repo("integration repository", commit=False)
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py", "doc/readme.md"):
            (self.path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.path / name).write_text(name + "\n")
        self.git(self.path, "add", ".")
        self.git(self.path, "commit", "--quiet", "-m", "base")
        self.git(self.path, "checkout", "--quiet", "-b", "feature")
        (self.path / "src/app.py").write_text("feature change\n")
        self.git(self.path, "commit", "--quiet", "-am", "feature work")
        self.git(self.path, "checkout", "--quiet", "main")
        self.advance("doc/readme.md", "destination docs\n")  # main moves on independently
        self.cli("init", "--state-root", str(self.state))
        (self.state / "GATES.md").write_text(CATALOGUE)
        (self.state / "ledgislate.toml").write_text(POLICY)
        self.log = self.base / "passed.log"
        self.log.write_text("ok\n")

    def advance(self, name, text, branch="main"):
        self.git(self.path, "checkout", "--quiet", branch)
        (self.path / name).write_text(text)
        self.git(self.path, "commit", "--quiet", "-am", "advance " + name)
        self.git(self.path, "checkout", "--quiet", "main")

    def cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        arguments = list(argv) if argv[0] == "init" else [*argv, "--state-root", str(self.state)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*arguments, "--json"])
        if expect is not None:  # None: either well-formed answer (check's 0 or 1).
            self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() if out.getvalue() else err.getvalue())

    def here(self, path=None):
        return ("--repository", str(path or self.path))

    def begin(self, request, *subject, path=None):
        return self.cli("begin", *self.here(path), "--profile", "commit", *subject,
                        "--request-id", request)["result"]

    def done(self, case, gate, request):
        return self.cli("done", "--qualification", case, "--gate", gate, "--file",
                        str(self.log), "--request-id", request)

    def gates(self, case, expect=1):
        rows = self.cli("check", "--qualification", case, expect=expect)["result"]["gates"]
        return {row["gate"]: row for row in rows}

    def stored(self, case):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(case, "qualification"))

    def tip(self, ref):
        return "sha1:" + self.git(self.path, "rev-parse", ref)

    def branch_case(self):
        case = self.begin("branch", "--branch", "feature")
        for gate in ("test/unit", "review/diff"):
            self.done(case["qualification"], gate, "branch-" + gate)
        return case


class BranchIdentity(IntegrationFixture):
    def test_rename_and_delete_keep_identity_and_tip_movement_changes_context(self):
        case = self.branch_case()
        branch = case["qualification"]
        self.assertEqual((case["kind"], case["selected"]), ("git.branch", False))
        # The tip's parents and message identity are context too (15.03).
        message = self.git(self.path, "cat-file", "commit", "feature").split("\n\n", 1)[1]
        self.assertEqual(case["subject"], {
            "source_tip": self.tip("feature"), "tree": self.tip("feature^{tree}"),
            "parents": self.tip("feature^"),
            "message": "sha256:" + hashlib.sha256((message + "\n").encode()).hexdigest()})
        before = self.stored(branch)
        # A pass recorded for the integration-bound gate on a branch alone can
        # never be current: the branch has no destination tip or merge bases.
        self.done(branch, "test/integration", "branch-bound")
        before = self.stored(branch)
        gates = self.gates(branch)
        self.assertEqual({g: r["ready"] for g, r in gates.items()},
                         {"test/unit": True, "review/diff": True, "test/integration": False})
        self.assertEqual(gates["test/integration"]["applicability"], "unknown")
        self.git(self.path, "branch", "-m", "feature", "renamed")
        error = self.cli("refresh", "--qualification", branch, *self.here(),
                         "--request-id", "lost-label", expect=2)["error"]
        self.assertIn("named explicitly", error["message"])
        self.cli("refresh", "--qualification", branch, *self.here(), "--branch", "renamed",
                 "--request-id", "renamed")
        after = self.stored(branch)
        self.assertEqual((after.candidates[-1].content_id, after.candidates[-1].context),
                         (before.candidates[-1].content_id, before.candidates[-1].context))
        self.assertEqual(after.qualification.gates, before.qualification.gates)
        # Same subject: nothing new is recorded; the label stays as captured.
        self.assertEqual(after.candidates, before.candidates)
        self.assertEqual(dict(after.candidates[-1].provenance.facts)["source_ref"], "feature")
        tip = self.git(self.path, "rev-parse", "renamed")
        self.git(self.path, "branch", "-D", "renamed")  # The label is gone, not the subject.
        self.assertEqual(self.gates(branch)["test/unit"]["ready"], True)
        self.cli("refresh", "--qualification", branch, *self.here(), "--branch", "renamed",
                 "--request-id", "deleted", expect=2)
        self.git(self.path, "branch", "revived", tip)
        self.advance("src/app.py", "more feature work\n", branch="revived")
        self.cli("refresh", "--qualification", branch, *self.here(), "--branch", "revived",
                 "--request-id", "moved")
        moved = dict(self.stored(branch).candidates[-1].context)
        self.assertEqual(moved["source_tip"], self.tip("revived"))
        self.assertNotEqual(moved["source_tip"], "sha1:" + tip)
        self.assertEqual(self.gates(branch)["test/unit"]["applicability"], "stale")


class IntegrationCases(IntegrationFixture):
    def test_integration_binds_exact_tips_bases_mode_and_strategy_options(self):
        case = self.begin("merge", "--integrate", "feature", "--into", "main")
        subject = case["subject"]
        base = self.tip("main~1")
        self.assertEqual((case["kind"], case["selected"]), ("git.integration", False))
        self.assertEqual({k: subject[k] for k in ("source_tip", "destination_tip", "merge_bases",
                                                   "mode", "strategy_options")},
                         {"source_tip": self.tip("feature"), "destination_tip": self.tip("main"),
                          "merge_bases": base, "mode": "merge", "strategy_options": "[]"})
        self.assertNotIn("source_ref", subject)  # Labels are provenance, not identity.
        squash = self.begin("squash", "--integrate", "feature", "--into", "main",
                            "--mode", "squash")["subject"]
        self.assertEqual(squash["result_tree"], subject["result_tree"])
        self.assertNotEqual(squash["result_parents"], subject["result_parents"])
        options = self.begin("options", "--integrate", "feature", "--into", "main",
                             "--strategy-option", "ignore-space-change",
                             "--strategy-option", "diff-algorithm=patience")["subject"]
        self.assertEqual(options["strategy_options"], '["ignore-space-change", "diff-algorithm=patience"]')
        for extra, code in ((("--strategy-option", "renormalize"), "unsupported_capability"),
                            (("--mode", "fast-forward", "--strategy-option", "ours"), "invalid_request"),
                            (("--mode", "fast-forward"), "conflict")):
            with self.subTest(extra=extra):
                error = self.cli("begin", *self.here(), "--profile", "commit", "--integrate",
                                 "feature", "--into", "main", *extra,
                                 "--request-id", "refused-" + "-".join(extra), expect=2)["error"]
                self.assertEqual(error["code"], code)

    def test_source_evidence_is_linked_explicitly_and_only_where_inputs_match(self):
        branch = self.branch_case()["qualification"]
        integration = self.begin("integration", "--integrate", "feature",
                                 "--into", "main")["qualification"]
        # Nothing flows across by itself: every gate starts missing.
        self.assertEqual({g: r["applicability"] for g, r in self.gates(integration).items()},
                         {g: "missing" for g in ("test/unit", "review/diff", "test/integration")})
        linked = self.cli("link", "--qualification", integration, "--from", branch,
                          "--gate", "test/unit", "--request-id", "link-unit")["result"]
        source = self.stored(branch)
        original = next(g.selected for g in source.qualification.gates if g.id == "test/unit")
        self.assertEqual((linked["applicability"], linked["source_result"],
                          linked["source_candidate"]),
                         ("current", original, str(source.candidates[-1].id)))
        again = self.cli("link", "--qualification", integration, "--from", branch,
                         "--gate", "test/unit", "--request-id", "link-unit")
        self.assertEqual(again["publication"]["state"], "replayed")
        # The destination moved docs, so the proposed result tree differs from
        # the reviewed branch tree: whole-candidate review is not reusable.
        refused = self.cli("link", "--qualification", integration, "--from", branch,
                           "--gate", "review/diff", "--request-id", "link-review",
                           expect=2)["error"]
        self.assertIn("not current for this case's inputs", refused["message"])
        unknown = self.cli("link", "--qualification", integration, "--from", branch,
                           "--gate", "test/integration", "--request-id", "link-bound",
                           expect=2)["error"]
        self.assertIn("no current passing result", unknown["message"])
        gates = self.gates(integration)
        self.assertEqual((gates["test/unit"]["ready"], gates["test/integration"]["ready"]),
                         (True, False))  # Source branch checks alone do not qualify it.
        for gate in ("review/diff", "test/integration"):
            self.done(integration, gate, "integration-" + gate)
        self.assertTrue(self.cli("check", "--qualification", integration)["result"]["ready"])
        events = self.cli("history", "--qualification", integration, "--kind", "link")["result"]
        [event] = events["events"]
        facts = dict(map(tuple, event["facts"]))
        self.assertEqual((facts["source_case"], facts["source_result"], facts["gate"]),
                         (branch, original, "test/unit"))
        evidence = self.cli("evidence", "--qualification", integration, "--gate",
                            "test/unit")["result"]["evidence"]
        self.assertEqual(evidence[0]["provenance"], "manual_assertion")  # Original provenance.

    def test_destination_advancement_stales_bound_and_changed_inputs_only(self):
        branch = self.branch_case()["qualification"]
        integration = self.begin("integration", "--integrate", "feature",
                                 "--into", "main")["qualification"]
        self.cli("link", "--qualification", integration, "--from", branch, "--gate",
                 "test/unit", "--request-id", "link-unit")
        for gate in ("review/diff", "test/integration"):
            self.done(integration, gate, "integration-" + gate)
        self.advance("doc/readme.md", "destination docs again\n")
        self.cli("refresh", "--qualification", integration, *self.here(), "--request-id", "docs")
        context = dict(self.stored(integration).candidates[-1].context)
        self.assertEqual(context["destination_tip"], self.tip("main"))
        gates = self.gates(integration)
        self.assertEqual({g: r["applicability"] for g, r in gates.items()},
                         {"test/unit": "current", "review/diff": "stale",
                          "test/integration": "stale"})
        self.advance("test/unit/t.py", "destination changed unit tests\n")
        self.cli("refresh", "--qualification", integration, *self.here(), "--request-id", "unit")
        self.assertEqual(self.gates(integration)["test/unit"]["applicability"], "stale")

    def test_a_reset_gate_cannot_be_cleared_by_linked_evidence(self):
        branch = self.branch_case()["qualification"]
        integration = self.begin("integration", "--integrate", "feature",
                                 "--into", "main")["qualification"]
        self.cli("reset", "--qualification", integration, "--gate", "test/unit", "--reason",
                 "runner was wrong", "--request-id", "reset")
        error = self.cli("link", "--qualification", integration, "--from", branch, "--gate",
                         "test/unit", "--request-id", "late-link", expect=2)["error"]
        self.assertIn("reset", error["message"])
        self.assertEqual(self.stored(integration).links, ())


class Worktrees(IntegrationFixture):
    def test_distinct_worktrees_share_subject_identity_and_are_not_touched(self):
        other = self.base / "second worktree"
        self.git(self.path, "worktree", "add", "--quiet", str(other), "feature")
        first = self.begin("from-main", "--branch", "feature")
        second = self.begin("from-worktree", "--branch", "feature", path=other)
        self.assertEqual(first["subject"], second["subject"])
        self.assertEqual(first["candidate_content"], second["candidate_content"])
        self.assertNotEqual(first["context"], second["context"])  # Separate case contexts.
        before = (listing(other), listing(self.path))
        merged = self.begin("integration-from-worktree", "--integrate", "feature", "--into",
                            "main", path=other)
        self.assertEqual(merged["subject"]["source_tip"], first["subject"]["source_tip"])
        # merge-tree may add tree objects, but no ref, index or work tree moves.
        after = (listing(other), listing(self.path))
        self.assertEqual([p for p in after[0] if "objects" not in str(p)],
                         [p for p in before[0] if "objects" not in str(p)])
        self.assertEqual(self.git(other, "rev-parse", "HEAD"), self.git(self.path, "rev-parse", "feature"))
        self.assertEqual(self.git(other, "status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
