"""Carrying current results forward into successor cases (23.02), on a real repository."""

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api import v1 as api
from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture
from test_cli_workspace import GATES

GATES3 = ("review/diff", "test/integration", "test/unit")


class Adoption(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.engine = FileLedger()
        self.root = self.engine.admit_root(str(self.state))

    def pass_all(self, case):
        for gate in GATES3:
            self.cli("done", "--qualification", case, "--gate", gate, "--message",
                     f"{gate} ok", "--request-id", f"{case}-{gate}")

    def git_commit(self, request, *git_args):
        """The wrapped `git commit`; ledger options precede the Git arguments."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["git", "commit", *self.here(), "--state-root", str(self.state),
                           "--json", "--request-id", request, "--", *git_args])
        self.assertEqual(status, 0, (out.getvalue(), err.getvalue()))
        done = json.loads(out.getvalue())["result"]
        self.assertEqual(done["ledger_outcome"], "finalized")
        return done

    def commit(self, case, request="commit"):
        """Qualify every gate, then commit through the wrapper (closes the case)."""
        self.pass_all(case)
        return self.git_commit(request, "-m", f"change {request}")

    def edit(self, path, text):
        (self.repo_path / path).write_text(text)
        self.git(self.repo_path, "add", path)

    def successor(self, predecessor, *argv, request="next"):
        return self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                        predecessor, "--request-id", request, *argv)

    def decisions(self, result):
        return {row["gate"]: (row["status"], row["reason"]) for row in result["adoption"]}

    def load(self, case_id):
        return self.engine.load_cases(self.root).get(parse_id(case_id, "qualification"))

    def test_integration_only_edit_adopts_unit_only(self):
        before = self.load(self.case)
        self.commit(self.case)
        predecessor = self.load(self.case)
        self.edit("test/integration/t.py", "integration changed")
        begun = self.successor(self.case)
        result = begun["result"]
        rows = {row["gate"]: row for row in result["adoption"]}
        self.assertEqual(self.decisions(result), {
            "test/unit": ("adopted", ""),
            "test/integration": ("stale", "inputs_changed"),
            "review/diff": ("stale", "inputs_changed")})
        self.assertEqual(rows["test/integration"]["changed_inputs"], ["test/integration/t.py"])
        unit = rows["test/unit"]
        original = next(r for r in predecessor.qualification.results
                        if r.id == unit["source_result"])
        self.assertEqual((unit["source_candidate"], unit["source_epoch"]),
                         (original.candidate_id, original.epoch))

        successor = result["qualification"]
        check = {g["gate"]: (g["applicability"], g["ready"])
                 for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}
        self.assertEqual(check, {"test/unit": ("current", True),
                                 "test/integration": ("missing", False),
                                 "review/diff": ("missing", False)})
        # The adopted selection keeps the original candidate, provenance and evidence.
        case = self.load(successor)
        adopted = next(r for r in case.qualification.results if r.id == unit["result"])
        self.assertEqual((adopted.candidate_id, adopted.projection, adopted.origin),
                         (original.candidate_id, original.projection, original.origin))
        source_row = next(e for e in predecessor.evidence if e.result_id == original.id)
        row = next(e for e in case.evidence if e.result_id == adopted.id)
        self.assertEqual((row.evidence, row.origin), (source_row.evidence, source_row.origin))
        self.assertNotEqual(case.qualification.candidate.id, original.candidate_id)
        # The predecessor, its receipts and action uses are unchanged.
        self.assertEqual(self.load(self.case), predecessor)
        self.assertNotEqual(before, predecessor)
        [(action, used)] = predecessor.action_uses
        uses = self.cli("action", "uses", "--action", action)["result"]
        self.assertEqual([u["qualification"] for u in uses["uses"]], [self.case])
        self.assertEqual(case.action_uses, ())

        # History and status name the origin of the adopted selection.
        history = self.cli("history", "--qualification", successor, "--kind",
                           "adoption")["result"]["events"]
        self.assertEqual([(e["subject"], dict(map(tuple, e["facts"]))["source_result"])
                          for e in history], [(unit["result"], original.id)])
        status = {g["gate"]: g for g in self.cli("status", "--qualification", successor)
                  ["result"]["gates"]}
        self.assertEqual(status["test/unit"]["adopted_from"],
                         {"case": self.case, "result": original.id,
                          "candidate": original.candidate_id, "epoch": original.epoch})
        self.assertIsNone(status["test/integration"]["adopted_from"])

        # The successor holds the evidence for retention while it is open.
        holds = self.cli("retention", "holds")["result"]
        capture = row.evidence[0].capture
        self.assertIn(f"open_case:{successor}", json.dumps(holds))
        self.assertIn(capture, json.dumps(holds))

        # Exact retry replays the original decisions; the successor stays current
        # only while its own inputs match.
        again = self.successor(self.case)
        self.assertEqual((again["publication"]["state"], again["result"]["adoption"]),
                         ("replayed", result["adoption"]))
        self.edit("test/unit/t.py", "unit changed later")
        self.cli("refresh", *self.here(), "--request-id", "refresh")
        unit_now = next(g for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]
                        if g["gate"] == "test/unit")
        self.assertEqual((unit_now["applicability"], unit_now["ready"]), ("stale", False))

    def test_unchanged_follow_up_and_exact_revert(self):
        self.commit(self.case)
        unchanged = self.successor(self.case, request="same")["result"]
        self.assertEqual(self.decisions(unchanged)["test/unit"], ("adopted", ""))
        self.assertEqual(self.decisions(unchanged)["test/integration"], ("adopted", ""))
        # An edit that is reverted before the next case leaves the inputs equal.
        self.edit("test/integration/t.py", "temporary")
        self.edit("test/integration/t.py", "test/integration/t.py")
        reverted = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                            self.case, "--no-select", "--request-id", "revert")["result"]
        self.assertEqual(self.decisions(reverted), self.decisions(unchanged))
        # The successor commits; its own action uses only its own selections,
        # and the predecessor's action keeps exactly its original uses.
        successor = unchanged["qualification"]
        self.cli("done", "--qualification", successor, "--gate", "review/diff", "--message",
                 "reviewed again", "--request-id", "review-2")
        self.git_commit("commit-2", "--allow-empty", "-m", "follow-up")
        first, second = self.load(self.case), self.load(successor)
        self.assertEqual(len(first.action_uses), 1)
        [(action, used)] = second.action_uses
        own = {r.id for r in second.qualification.results}
        self.assertTrue(set(used) <= own)
        self.assertFalse(set(used) & {r.id for r in first.qualification.results})
        self.assertEqual(self.cli("action", "uses", "--action", action)["result"]["matched"], 1)

    def test_reset_withdrawn_and_unfinalized_predecessors_adopt_nothing(self):
        self.pass_all(self.case)
        open_case = self.successor(self.case, request="from-open")["result"]
        self.assertEqual(set(self.decisions(open_case).values()), {("missing", "predecessor_open")})
        self.cli("select", "--qualification", self.case, *self.here())
        self.git_commit("commit", "-m", "c1")
        self.engine.withdraw_evidence(self.root, next(
            e.capture for row in self.load(self.case).evidence for e in row.evidence
            if row.result_id == next(g.selected for g in self.load(self.case).qualification.gates
                                     if g.id == "test/unit")), "wrong fixture", "w")
        result = self.successor(self.case, "--no-select", request="after-withdrawal")["result"]
        self.assertEqual(self.decisions(result)["test/unit"], ("missing", "withdrawn"))
        self.assertEqual(self.decisions(result)["test/integration"], ("adopted", ""))
        opted_out = self.successor(self.case, "--no-adopt", "--no-select",
                                   request="no-adopt")["result"]
        self.assertNotIn("adoption", opted_out)
        self.assertEqual(self.load(opted_out["qualification"]).adoptions, ())

    def test_observed_unqualified_action_passes_nothing_on(self):
        self.pass_all(self.case)
        self.cli("action", "prepare", *self.here(), "--action", "a1", "--request-id", "prep")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky",
                 "--request-id", "reset")
        self.git(self.repo_path, "commit", "--quiet", "-m", "unqualified")
        commit = self.git(self.repo_path, "rev-parse", "HEAD")
        observed = self.cli("action", "observe", *self.here(), "--action", "a1", "--commit",
                            commit)["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        before = self.load(self.case)
        result = self.successor(self.case, "--no-select")["result"]
        self.assertEqual(set(self.decisions(result).values()), {("missing", "predecessor_open")})
        self.assertEqual(self.load(result["qualification"]).qualification.results, ())
        self.assertEqual(self.load(self.case), before)

    def test_pass_after_a_reset_is_carried_with_its_epoch(self):
        self.pass_all(self.case)
        self.cli("reset", *self.here(), "--gate", "test/integration", "--reason", "flaky",
                 "--request-id", "reset")
        self.cli("done", *self.here(), "--gate", "test/integration", "--message", "rerun",
                 "--request-id", "rerun")
        self.git_commit("commit", "-m", "c1")
        result = self.successor(self.case)["result"]
        # The rerun after the reset is the current pass and is carried forward,
        # recording its own (reset) epoch; the reset-away pass is never adopted.
        rows = {row["gate"]: row for row in result["adoption"]}
        self.assertEqual((rows["test/integration"]["status"],
                          rows["test/integration"]["source_epoch"]), ("adopted", 1))
        reset_away = [r.id for r in self.load(self.case).qualification.results
                      if r.gate_id == "test/integration" and r.epoch == 0]
        self.assertNotIn(rows["test/integration"]["source_result"], reset_away)

    def test_policy_revision_between_cases(self):
        self.commit(self.case)
        (self.state / "GATES.md").write_text(GATES.replace("Run unit checks",
                                                           "Run the unit checks"))
        changed = self.successor(self.case, request="new-policy")["result"]
        self.assertEqual(set(self.decisions(changed).values()), {("stale", "policy_revision")})
        # Begun under the predecessor's own revision, results are adopted; the
        # new revision is then reconciled through the explicit refresh rules.
        same = self.successor(self.case, "--predecessor-policy", "--no-select",
                              request="old-policy")["result"]
        self.assertEqual(self.decisions(same)["test/unit"], ("adopted", ""))
        self.assertEqual(same["policy"], self.load(self.case).qualification.policy_id)
        target = same["qualification"]
        dry = self.cli("policy", "refresh", "--qualification", target, "--reason",
                       "new wording", "--dry-run")["result"]
        self.cli("policy", "refresh", "--qualification", target, "--reason", "new wording",
                 "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                 dry["expected_policy"], "--request-id", "policy")
        refreshed = self.load(target)
        self.assertNotEqual(refreshed.qualification.policy_id, same["policy"])
        # The ordinary refresh rules decide what the adopted result is worth now.
        unit = next(g for g in self.cli("status", "--qualification", target)["result"]["gates"]
                    if g["gate"] == "test/unit")
        self.assertEqual(unit["adopted_from"]["case"], self.case)
        for argv in (("--successor-of", self.case, "--predecessor-policy", "--catalogue",
                      str(self.state / "GATES.md")),
                     ("--no-adopt",), ("--predecessor-policy",)):
            with self.subTest(argv=argv):
                error = self.cli("begin", *self.here(), "--profile", "commit", *argv,
                                 "--request-id", "refused", expect=2)
                self.assertEqual(error["error"]["code"], "invalid_request")

    def test_adoption_through_the_python_api_and_batch_protocol(self):
        self.commit(self.case)
        self.edit("test/integration/t.py", "integration changed")
        successor = self.successor(self.case, "--no-adopt")["result"]["qualification"]
        ledger = api.Ledger.open(str(self.state))
        revision = ledger.qualification(successor).snapshot().revision
        batch = ledger.batch(request_id="adopt", expected={successor: revision})
        batch.adopt(qualification=successor, predecessor=self.case)
        preview = batch.preview()
        [effect] = preview.effects
        facts = dict(effect.facts)
        self.assertEqual((effect.operation, facts["from"], facts["test/unit"].split(":")[0],
                          facts["test/integration"]), ("adopt", self.case, "adopted",
                                                       "stale:inputs_changed"))
        self.assertEqual(ledger.qualification(successor).snapshot().revision, revision)
        receipt = batch.apply(expected_preview=preview.fingerprint)
        self.assertEqual((receipt.state, receipt.effects), ("published", preview.effects))
        self.assertEqual(batch.apply().state, "replayed")
        snapshot = ledger.qualification(successor).snapshot()
        self.assertEqual(snapshot.gate("test/unit").applicability, "current")
        events = [e for e in ledger.qualification(successor).history() if e.kind == "adoption"]
        self.assertEqual([dict(e.facts)["source_case"] for e in events], [self.case])

        # The same request as JSON through `ledgislate apply`, for another successor.
        other = self.successor(self.case, "--no-adopt", "--no-select",
                               request="next-2")["result"]["qualification"]
        body = {"schema": 1, "request_id": "adopt-json", "expected": {other: 0},
                "operations": [{"op": "adopt", "qualification": other, "from": self.case,
                                "gates": ["test/unit"]}]}
        path = self.base / "adopt.json"
        path.write_text(json.dumps(body))
        applied = self.cli("apply", "--request", str(path))["result"]
        self.assertEqual(applied["effects"][0]["facts"][0], ["from", self.case])
        self.assertEqual([g for g, _ in (tuple(f) for f in applied["effects"][0]["facts"][1:])],
                         ["test/unit"])
        # Adoption names the case's own predecessor only; it is not a search.
        wrong = dict(body, request_id="wrong", operations=[dict(
            body["operations"][0], **{"from": other})])
        path.write_text(json.dumps(wrong))
        self.assertEqual(self.cli("apply", "--request", str(path), expect=2)["error"]["code"],
                         "invalid_request")


if __name__ == "__main__":
    unittest.main()
