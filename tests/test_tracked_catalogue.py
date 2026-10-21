"""Following a repository-tracked catalogue through explicit policy refresh (23.03)."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shlex
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger, main
from test_cli_recording import WAIVABLE, RecordingFixture
from test_cli_workspace import POLICY

TRACKING = '''
[catalogue]
tracked = "GATES.md"

[[coverage.irrelevant]]
include = ["GATES.md"]
reason = "The tracked catalogue reaches gates only through policy refresh."
'''
UNIT_TEXT = ("Satisfy the full declared test obligation and retain a truthful result for the "
             "captured inputs. Shared fixtures/configuration are inputs; the other independent "
             "test directory is not.\n\n- [ ] **test/integration")


def blob_id(data: bytes) -> str:
    return "sha1:" + hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class TrackedCatalogue(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.catalogue = WAIVABLE.encode()
        self.stage_catalogue(self.catalogue)
        (self.state / "ledgislate.toml").write_text(POLICY + TRACKING)
        (self.state / "GATES.md").write_text("not used while a tracked catalogue is followed")
        begun = self.cli("begin", *self.here(), "--profile", "commit", "--request-id",
                         "tracked-begin")["result"]
        self.case = begun["qualification"]
        self.begun = begun
        self.engine = FileLedger()
        self.root = self.engine.admit_root(str(self.state))

    def stage_catalogue(self, data: bytes):
        (self.repo_path / "GATES.md").write_bytes(data)
        self.git(self.repo_path, "add", "GATES.md")

    def refresh(self, request):
        return self.cli("refresh", *self.here(), "--request-id", request)["result"]

    def tracked(self, command="status", expect=0):
        return self.cli(command, *self.here(), expect=expect)["result"]["tracked_catalogue"]

    def policy_id(self, case=None):
        return self.engine.load_cases(self.root).get(
            parse_id(case or self.case, "qualification")).qualification.policy_id

    def gates(self, expect):
        return {g["gate"]: g["applicability"]
                for g in self.cli("check", *self.here(), expect=expect)["result"]["gates"]}

    def pass_all(self, prefix="pass"):
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", f"{prefix}-{gate}")

    def dry_run(self):
        return self.cli("policy", "refresh", *self.here(), "--reason", "follow the branch",
                        "--dry-run")["result"]

    def apply(self, dry, *argv, request="apply", expect=0):
        return self.cli("policy", "refresh", *self.here(), "--reason", "follow the branch",
                        "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                        dry["expected_policy"], *argv, "--request-id", request, expect=expect)

    def test_begin_reads_the_candidates_catalogue_and_records_it(self):
        self.assertEqual(self.begun["catalogue"], {"source": "tracked", "path": "GATES.md",
                                                   "blob": blob_id(self.catalogue)})
        row = self.tracked()
        self.assertEqual((row["state"], row["blob"], row["frozen_policy"], row["change"]["kind"]),
                         ("current", blob_id(self.catalogue), self.policy_id(), "identical"))
        self.assertEqual(self.tracked("check", expect=1)["state"], "current")

    def test_presentation_only_change_invalidates_nothing(self):
        self.pass_all()
        before = self.policy_id()
        self.stage_catalogue(self.catalogue.replace(b"Run unit checks", b"Run the unit checks"))
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["change"]["kind"]), ("presentation", "presentation"))
        self.assertEqual([(c["gate"], c["aspects"], c["recertify"]) for c in
                          row["change"]["changed"]], [("test/unit", ["title"], False)])
        gates = self.gates(expect=1)  # Only the whole-candidate review sees the new bytes.
        self.assertEqual((gates["test/unit"], gates["test/integration"]),
                         ("current", "current"))
        dry = self.dry_run()
        self.assertEqual((dry["change"]["kind"], dry["catalogue"]["source"]),
                         ("presentation", "tracked"))
        self.apply(dry)
        self.assertEqual(self.policy_id(), before)  # The semantic revision is unchanged.
        gates = self.gates(expect=1)
        self.assertEqual((gates["test/unit"], gates["test/integration"]), ("current", "current"))
        self.assertEqual(self.tracked()["state"], "current")

    def test_semantic_change_waits_for_refresh_and_stales_only_its_contracts(self):
        self.pass_all()
        before = self.policy_id()
        self.stage_catalogue(self.catalogue.replace(
            UNIT_TEXT.encode(), b"Run every unit test, including slow ones.\n\n"
            b"- [ ] **test/integration", 1))
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual(row["state"], "pending")
        self.assertEqual([(c["gate"], c["aspects"], c["recertify"]) for c in
                          row["change"]["changed"]], [("test/unit", ["description"], True)])
        # Reading it changed nothing: the frozen policy and the results stand.
        self.assertEqual(self.policy_id(), before)
        gates = self.gates(expect=1)
        self.assertEqual((gates["test/unit"], gates["test/integration"]), ("current", "current"))
        self.apply(self.dry_run())
        self.assertNotEqual(self.policy_id(), before)
        gates = self.gates(expect=1)
        self.assertEqual((gates["test/unit"], gates["test/integration"]), ("stale", "current"))
        history = self.cli("history", *self.here(), "--kind", "policy_refresh")["result"]
        [event] = history["events"]
        self.assertEqual(dict(map(tuple, event["facts"]))["from"], before)

    def test_narrowing_on_a_branch_needs_the_named_scope_decision(self):
        self.git(self.repo_path, "checkout", "--quiet", "-b", "narrow")
        weakened = self.catalogue.replace(
            b'{"id":"test/integration","required":true',
            b'{"id":"test/integration","required":false', 1)
        self.assertNotEqual(weakened, self.catalogue)
        self.stage_catalogue(weakened)
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["change"]["narrowings"]),
                         ("pending", ["requirement_weakened:test/integration"]))
        dry = self.dry_run()
        refused = self.apply(dry, request="no-decision", expect=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        self.assertEqual(self.policy_id(), dry["expected_policy"])
        self.apply(dry, "--accept-narrowing", "requirement_weakened:test/integration")
        self.assertEqual(self.policy_id(), dry["change"]["to"])
        self.assertEqual(self.tracked()["state"], "current")

    def test_missing_catalogue_at_the_candidate(self):
        self.pass_all()
        before = self.policy_id()
        self.git(self.repo_path, "rm", "--quiet", "--cached", "GATES.md")
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["change"]), ("missing", None))
        self.assertIn("GATES.md", row["detail"])
        self.assertEqual(self.policy_id(), before)
        self.assertEqual(self.cli("policy", "refresh", *self.here(), "--reason", "x",
                                  "--dry-run", expect=2)["error"]["code"], "invalid_request")
        error = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                         "--request-id", "no-catalogue", expect=2)["error"]
        self.assertEqual(error["code"], "invalid_request")
        self.assertIn("missing", error["message"])
        # An explicit file still works and is recorded as such.
        explicit = self.base / "gates.md"
        explicit.write_bytes(self.catalogue)
        begun = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                         "--catalogue", str(explicit), "--request-id", "explicit")["result"]
        self.assertEqual(begun["catalogue"], {"source": "file"})

    def test_a_commit_alone_resets_nothing(self):
        self.pass_all()
        recorded = {g["gate"]: g["selected"] for g in self.cli("status", *self.here())
                    ["result"]["gates"]}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["git", "commit", *self.here(), "--state-root", str(self.state),
                           "--json", "--request-id", "commit", "--", "-m", "with catalogue"])
        self.assertEqual(status, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["result"]["ledger_outcome"], "finalized")
        case = self.engine.load_cases(self.root).get(parse_id(self.case, "qualification"))
        self.assertEqual({g.id: g.selected for g in case.qualification.gates}, recorded)
        self.assertEqual({g.id: g.epoch for g in case.qualification.gates},
                         {g: 0 for g in recorded})
        # The next case reads the committed catalogue: same policy, so passes carry over.
        successor = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                             self.case, "--request-id", "next")["result"]
        self.assertEqual(successor["policy"], case.qualification.policy_id)
        self.assertEqual({row["gate"]: row["status"] for row in successor["adoption"]}
                         ["test/unit"], "adopted")

    def test_no_project_code_runs_and_the_repository_sets_no_limits(self):
        sentinel = self.base / "filter ran"
        command = f"touch {shlex.quote(str(sentinel))}; cat"
        (self.repo_path / ".gitattributes").write_text("GATES.md filter=evil diff=evil\n")
        self.git(self.repo_path, "config", "filter.evil.smudge", command)
        self.git(self.repo_path, "config", "filter.evil.clean", command)
        self.git(self.repo_path, "config", "diff.evil.textconv", command)
        # A repository-side configuration is never read.
        (self.repo_path / "ledgislate.toml").write_text(
            'schema = 1\n[catalogue]\ntracked = "GATES.md"\nmax_bytes = 999999999\n')
        self.assertEqual(self.tracked()["state"], "current")
        self.dry_run()
        self.assertFalse(sentinel.exists())
        # The state root's own limit applies, and no layer exceeds the built-in ceiling.
        (self.state / "ledgislate.toml").write_text(POLICY + TRACKING.replace(
            'tracked = "GATES.md"', 'tracked = "GATES.md"\nmax_bytes = 10'))
        row = self.tracked()
        self.assertEqual(row["state"], "unreadable")
        self.assertIn("10-byte limit", row["detail"])
        (self.state / "ledgislate.toml").write_text(POLICY + TRACKING.replace(
            'tracked = "GATES.md"', 'tracked = "GATES.md"\nmax_bytes = 999999999'))
        error = self.cli("status", *self.here(), expect=2)["error"]
        self.assertIn("exceeds the user ceiling", error["message"])

    def test_configuration_is_strict(self):
        for table, message in (
                ('[catalogue]\ntracked = "GATES.md"\n', "must be classified"),
                ('[catalogue]\ntracked = "../GATES.md"\n', "repository-relative"),
                ('[catalogue]\ntracked = "/GATES.md"\n', "repository-relative"),
                ('[catalogue]\ntracked = "GATES.md"\nfollow = true\n', "unknown")):
            with self.subTest(table=table):
                (self.state / "ledgislate.toml").write_text(POLICY + "\n" + table)
                error = self.cli("status", *self.here(), expect=2)["error"]
                self.assertEqual(error["code"], "invalid_request")
                self.assertIn(message, error["message"])
        # Without tracking, status reports nothing and the state root catalogue is used.
        (self.state / "ledgislate.toml").write_text(POLICY)
        self.assertNotIn("tracked_catalogue", self.cli("status", *self.here())["result"])


if __name__ == "__main__":
    unittest.main()
