"""Exact action preparations with pinned evidence, in real repositories and state roots."""

from dataclasses import replace
import contextlib
import io
import json
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli import main as cli_main
from ledgislate.domain.identity import parse_id
from ledgislate.domain.preparations import problems
from ledgislate.services.policy import propose_refresh
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_cli_workspace import GATES

GATES3 = ("review/diff", "test/integration", "test/unit")


class Preparations(RecordingFixture):
    def pass_all(self):
        for gate in GATES3:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"pass-{gate}")

    def prepare(self, *extra, expect=0, action="commit-1"):
        return self.cli("action", "prepare", *self.here(), "--action", action, *extra,
                        expect=expect)

    def verify(self, expect, action="commit-1"):
        return self.cli("action", "verify", *self.here(), "--action", action,
                        expect=expect)["result"]

    def holds(self):
        folder = self.state / "holds"
        return sorted(p.name for p in folder.iterdir()) if folder.exists() else []

    def stored(self):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case_id, "qualification"))

    def setUp(self):
        super().setUp()
        self.case_id = self.case
        self.head = self.git(self.repo_path, "rev-parse", "HEAD")

    def test_prepare_freezes_facts_pins_evidence_and_changes_nothing_else(self):
        self.pass_all()
        result = self.prepare("--request-id", "p1")["result"]
        self.assertEqual((result["state"], result["kind"], result["expires"] - result["prepared_at"]),
                         ("active", "git.commit", 600))
        self.assertEqual([s["gate"] for s in result["selected"]], list(GATES3))
        self.assertEqual({e["epoch"] for e in result["epochs"]}, {0})
        self.assertEqual(dict(map(tuple, result["expected_external_state"])),
                         {"head": "sha1:" + self.head, "ref": "refs/heads/main"})
        self.assertEqual(len(result["pins"]), 3)
        self.assertEqual(self.holds(), [result["pin"] + ".json"])
        hold = json.loads((self.state / "holds" / self.holds()[0]).read_text())
        self.assertEqual(sorted(a for a, _ in hold["attachments"]), result["pins"])
        self.assertEqual(self.verify(0)["problems"], [])
        case = self.stored()
        self.assertEqual((case.state, case.action_uses), ("open", ()))
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(case.preparations[0].intent.selected,
                         tuple((s["gate"], s["result"]) for s in result["selected"]))

    def test_not_ready_and_stale_input_cannot_be_prepared(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "ok")
        error = self.prepare(expect=2)["error"]
        self.assertEqual(error["code"], "not_ready")
        self.assertEqual(self.holds(), [])
        self.pass_all()
        (self.repo_path / "test" / "integration" / "t.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        # Preparation refreshes the candidate first; the edit stales integration.
        self.assertEqual(self.prepare("--request-id", "stale", expect=2)["error"]["code"],
                         "not_ready")
        self.assertEqual(self.holds(), [])
        self.assertEqual(self.stored().preparations, ())

    def test_stale_input_after_preparation_invalidates_it(self):
        self.pass_all()
        self.prepare()
        (self.repo_path / "src" / "app.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        result = self.verify(1)
        self.assertEqual((result["valid"], result["problems"]), (False, ["candidate_changed"]))

    def test_missing_evidence_cannot_be_pinned(self):
        self.pass_all()
        for path in (self.state / "objects" / "sha256").iterdir():
            if path.read_bytes() == b"12 passed\n":
                path.unlink()
        error = self.prepare(expect=2)["error"]
        self.assertEqual(error["code"], "not_ready")
        self.assertIn("cannot be pinned", error["message"])
        self.assertEqual(self.holds(), [])

    def test_expiry(self):
        self.pass_all()
        # Whole-second clocks: validity is checked by the other tests, not here,
        # since a one-second lifetime may already have passed under load.
        self.prepare("--ttl", "1")
        time.sleep(2.1)
        self.assertEqual(self.verify(1)["problems"], ["expired"])
        self.assertEqual(self.prepare("--ttl", "0", action="x", expect=2)["error"]["code"],
                         "invalid_request")

    def test_duplicate_requests(self):
        self.pass_all()
        first = self.prepare("--request-id", "same")
        again = self.prepare("--request-id", "same")
        self.assertEqual(again["publication"]["state"], "replayed")
        self.assertEqual(first["result"], again["result"])
        self.assertEqual(len(self.stored().preparations), 1)
        error = self.prepare("--request-id", "other", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertEqual(self.holds(), [first["result"]["pin"] + ".json"])

    def test_ref_drift(self):
        self.pass_all()
        self.prepare()
        self.git(self.repo_path, "commit", "--quiet", "-m", "someone else committed")
        problems = self.verify(1)["problems"]
        self.assertIn("external_state_changed", problems)

    def test_reset_after_and_during_preparation(self):
        self.pass_all()
        self.prepare()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky",
                 "--request-id", "r")
        self.assertEqual(self.verify(1)["problems"], ["reset", "selection_changed"])

        # A reset that lands while a second preparation is pinning, outside any lock.
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "again")
        state = str(self.state)

        class Racing(FileLedger):
            def pin(self, root, request, captures, expires):
                token = super().pin(root, request, captures, expires)
                with contextlib.redirect_stdout(io.StringIO()):
                    cli_main(["reset", "--qualification", case, "--gate", "test/integration",
                              "--reason", "concurrent", "--state-root", state, "--json"],
                             ledger=FileLedger())
                return token

        case = self.case_id
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = cli_main(["action", "prepare", *self.here(), "--action", "commit-2",
                               "--state-root", state, "--json"], ledger=Racing())
        self.assertEqual((status, json.loads(err.getvalue())["error"]["code"]), (2, "not_ready"))
        self.assertEqual([p.action_id for p in self.stored().preparations], ["commit-1"])
        self.assertEqual(len(self.holds()), 1)  # Only the first preparation's pin.

    def test_cancellation(self):
        self.pass_all()
        prepared = self.prepare()["result"]
        cancelled = self.cli("action", "cancel", *self.here(), "--action", "commit-1",
                             "--reason", "superseded", "--request-id", "c")["result"]
        self.assertEqual((cancelled["state"], cancelled["reason"]), ("cancelled", "superseded"))
        self.assertEqual(self.holds(), [])
        self.assertEqual(self.verify(1)["problems"], ["cancelled"])
        retry = self.cli("action", "cancel", *self.here(), "--action", "commit-1", "--reason",
                         "superseded", "--request-id", "c")
        self.assertEqual(retry["publication"]["state"], "replayed")
        self.assertEqual(self.prepare("--request-id", "new", expect=2)["error"]["code"],
                         "conflict")
        self.assertEqual(self.cli("action", "cancel", *self.here(), "--action", "nothing",
                                  "--reason", "x", expect=2)["error"]["code"], "invalid_request")
        self.assertTrue(prepared["pin"])

    def test_policy_change_invalidates(self):
        self.pass_all()
        self.prepare()
        case = self.stored()
        q = case.qualification
        # Removing the review waiver is a semantic policy revision.
        refreshed = propose_refresh(q, GATES.encode(), reason="no review waivers",
                                    expected_revision=q.revision, expected_policy_id=q.policy_id)
        self.assertNotEqual(refreshed.policy_id, q.policy_id)
        found = problems(replace(case, qualification=refreshed), case.preparations[0],
                         now=case.preparations[0].prepared_at)
        self.assertIn("policy_changed", found)

if __name__ == "__main__":
    unittest.main()
