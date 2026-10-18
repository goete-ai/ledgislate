"""Resets and policy revisions meeting action preparation, observation and closure."""

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.cli import main as cli_main
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture, WAIVABLE

GATES3 = ("review/diff", "test/integration", "test/unit")


class ResetActions(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.pass_all()
        self.head = self.git(self.repo_path, "rev-parse", "HEAD")

    def pass_all(self, prefix="pass", case=None):
        where = ("--qualification", case) if case else self.here()
        for gate in GATES3:
            self.cli("done", *where, "--gate", gate, "--file", str(self.log),
                     "--request-id", f"{prefix}-{gate}")

    def prepare(self, expect=0):
        return self.cli("action", "prepare", *self.here(), "--action", "a1",
                        "--request-id", "prep", expect=expect)

    def commit(self):
        self.git(self.repo_path, "commit", "--quiet", "-m", "the action")
        return self.git(self.repo_path, "rev-parse", "HEAD")

    def observe(self, commit, expect=0):
        return self.cli("action", "observe", *self.here(), "--action", "a1", "--commit",
                        commit, expect=expect)

    def reset(self, gate="test/unit", expect=0, request="reset"):
        return self.cli("reset", "--qualification", self.case, "--gate", gate, "--reason",
                        "flaky runner", "--request-id", request, expect=expect)

    def stored(self, case=None):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(case or self.case, "qualification"))

    def test_reset_before_and_after_preparation(self):
        self.reset()
        self.assertEqual(self.prepare(expect=2)["error"]["code"], "not_ready")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "again")
        self.prepare()
        self.reset(request="reset-2")
        verify = self.cli("action", "verify", *self.here(), "--action", "a1", expect=1)["result"]
        self.assertIn("reset", verify["problems"])
        observed = self.observe(self.commit())["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        self.assertEqual(self.cli("action", "finalize", *self.here(), "--action", "a1",
                                  expect=2)["error"]["code"], "not_ready")
        # The commit happened; no reset pretends otherwise or rolls it back.
        self.assertNotEqual(self.git(self.repo_path, "rev-parse", "HEAD"), self.head)
        self.assertEqual(self.stored().state, "open")

    def test_reset_overlapping_observation(self):
        self.prepare()
        commit = self.commit()
        state, case = str(self.state), self.case

        class Racing(FileLedger):
            def action_adapter(self, kind):
                real = super().action_adapter(kind)

                class Wrapped:
                    def __getattr__(self, name):
                        return getattr(real, name)

                    def verify(self, *arguments, **options):
                        found = real.verify(*arguments, **options)
                        # A reset is published while the adapter is inspecting Git.
                        with contextlib.redirect_stdout(io.StringIO()):
                            cli_main(["reset", "--qualification", case, "--gate", "test/unit",
                                      "--reason", "overlap", "--state-root", state, "--json"],
                                     ledger=FileLedger())
                        return found
                return Wrapped()

        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = cli_main(["action", "observe", *self.here(), "--action", "a1", "--commit",
                               commit, "--state-root", state, "--json"], ledger=Racing())
        result = json.loads(out.getvalue())["result"]
        self.assertEqual((status, result["state"]), (0, "observed-unqualified"))
        self.assertIn("reset", result["reasons"])

    def test_reset_after_observation_keeps_the_ordered_finalization(self):
        self.prepare()
        self.observe(self.commit())
        self.reset()
        final = self.cli("action", "finalize", *self.here(), "--action", "a1",
                         "--request-id", "fin")["result"]
        self.assertEqual(final["state"], "finalized")
        retry = self.cli("action", "finalize", "--qualification", self.case, "--action", "a1",
                         "--request-id", "fin")
        self.assertEqual(retry["publication"]["state"], "replayed")
        other = self.cli("action", "finalize", "--qualification", self.case, "--action", "a1",
                         "--request-id", "fin-2")["result"]
        self.assertEqual((other["already_finalized"], other["receipt"]["request_id"]),
                         (True, "fin"))

    def test_policy_narrowing_needs_an_exact_decision(self):
        self.prepare()
        narrowed = self.base / "narrowed.md"
        narrowed.write_text(WAIVABLE.replace(',"review/diff"]', "]"))
        dry = self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                       str(narrowed), "--reason", "drop diff review", "--dry-run")["result"]
        self.assertEqual(dry["change"]["kind"], "semantic")
        self.assertEqual(dry["change"]["narrowings"], ["gate_removed:review/diff"])
        expect = ("--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                  dry["expected_policy"])
        base = ("policy", "refresh", "--qualification", self.case, "--catalogue",
                str(narrowed), "--reason", "drop diff review", *expect)
        self.assertEqual(self.cli(*base, "--request-id", "p0", expect=2)["error"]["code"],
                         "conflict")
        self.assertEqual(self.cli(*base, "--accept-narrowing", "gate_removed:test/unit",
                                  "--request-id", "p1", expect=2)["error"]["code"], "conflict")
        self.assertEqual(self.cli("policy", "refresh", "--qualification", self.case,
                                  "--catalogue", str(narrowed), "--reason", "x",
                                  expect=2)["error"]["code"], "invalid_request")
        applied = self.cli(*base, "--accept-narrowing", "gate_removed:review/diff",
                           "--request-id", "p2")["result"]
        self.assertEqual((applied["applied"], applied["policy"]),
                         (True, dry["change"]["to"]))
        verify = self.cli("action", "verify", *self.here(), "--action", "a1", expect=1)["result"]
        self.assertIn("policy_changed", verify["problems"])
        gates = [g["gate"] for g in self.cli("check", *self.here())["result"]["gates"]]
        self.assertEqual(gates, ["test/integration", "test/unit"])

    def test_contract_change_stales_results(self):
        changed = self.base / "changed.md"
        # Acceptance prose belongs to the contract: the first paragraph is test/unit's.
        changed.write_text(WAIVABLE.replace("Satisfy the full declared test obligation",
                                            "Satisfy the stricter declared test obligation", 1))
        dry = self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                       str(changed), "--reason", "stricter", "--dry-run")["result"]
        self.assertEqual(dry["change"]["kind"], "semantic")
        self.assertEqual([(c["gate"], c["recertify"]) for c in dry["change"]["changed"]],
                         [("test/unit", True)])
        self.assertEqual(dry["change"]["narrowings"], [])
        self.cli("policy", "refresh", "--qualification", self.case, "--catalogue", str(changed),
                 "--reason", "stricter", "--expect-revision", str(dry["expected_revision"]),
                 "--expect-policy", dry["expected_policy"], "--request-id", "c")
        check = {g["gate"]: g for g in self.cli("check", *self.here(),
                                                 expect=1)["result"]["gates"]}
        self.assertEqual(check["test/unit"]["applicability"], "stale")
        # 19.01: a result recorded under the new contract survives an unrelated
        # refresh; the refresh used to leave the old projection in place.
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "recertified")
        (self.repo_path / "test/integration/t.py").write_text("integration only\n")
        self.git(self.repo_path, "add", "test/integration/t.py")
        self.cli("refresh", *self.here(), "--request-id", "integration-edit")
        check = {g["gate"]: g for g in self.cli("check", *self.here(),
                                                 expect=1)["result"]["gates"]}
        self.assertEqual((check["test/unit"]["applicability"],
                          check["test/integration"]["applicability"]), ("current", "stale"))

    def test_closed_cases_require_a_successor(self):
        self.prepare()
        self.observe(self.commit())
        self.cli("action", "finalize", *self.here(), "--action", "a1", "--request-id", "fin")
        head = self.git(self.repo_path, "rev-parse", "HEAD")
        error = self.reset(expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertIn("successor", error["message"])
        dry = self.cli("policy", "refresh", "--qualification", self.case, "--reason", "late",
                       "--dry-run")["result"]
        self.assertEqual(self.cli("policy", "refresh", "--qualification", self.case,
                                  "--reason", "late", "--expect-revision",
                                  str(dry["expected_revision"]), "--expect-policy",
                                  dry["expected_policy"], expect=2)["error"]["code"],
                         "conflict")
        ledger = api.Ledger.open(str(self.state))
        revision = ledger.qualification(self.case).snapshot().revision
        with self.assertRaises(api.Conflict):
            ledger.batch(request_id="b", expected={self.case: revision}).reset(
                qualification=self.case, gates=["test/unit"], reason="late").apply()
        # A challenge is a new successor case, never an in-place reset.
        successor = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                             self.case, "--request-id", "successor")["result"]["qualification"]
        self.assertEqual(str(self.stored(successor).origin), self.case)
        self.pass_all("succ", case=successor)
        self.cli("reset", "--qualification", successor, "--gate", "test/unit", "--reason",
                 "challenge", "--request-id", "challenge")
        self.assertEqual(self.stored().state, "closed_finalized")
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD"), head)
        other = self.cli("begin", "--context", "none:elsewhere", "--path", str(self.base),
                         "--include", "unit.log", "--profile", "commit", "--successor-of",
                         self.case, expect=2)
        self.assertEqual(other["error"]["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
