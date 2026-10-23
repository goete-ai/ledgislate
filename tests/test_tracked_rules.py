"""Following repository-tracked input rules through explicit policy refresh (26.01)."""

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

from ledgislate.domain.coverage import parse_input_policy
from ledgislate.domain.identity import parse_id
from ledgislate.domain.tracked_rules import RulesRevision, rules_changes
from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture
from test_cli_workspace import POLICY

PATH = "ledgislate-rules.toml"
SELF = f'''
[[coverage.irrelevant]]
include = ["{PATH}"]
reason = "Tracked rules reach gates only through policy refresh."
'''
# The example's input rules, tracked in the repository; its settings stay behind.
RULES = (POLICY[:POLICY.index("[retention]")] + SELF).encode()
STATE = ('schema = 1\n[rules]\ntracked = "' + PATH + '"\n'
         + POLICY[POLICY.index("[retention]"):])


def blob_id(data: bytes) -> str:
    return "sha1:" + hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def policy(text: bytes):
    import tomllib
    return parse_input_policy(tomllib.loads(text.decode()))


class RulesChanges(unittest.TestCase):
    """Which rule edits demand less, named exactly."""

    def changes(self, old: bytes, new: bytes):
        return rules_changes(policy(old), policy(new))

    def test_broadening_names_no_narrowing(self):
        row = self.changes(RULES, RULES.replace(b'include = ["test/unit/**"]',
                                                b'include = ["test/unit/**", "test/data/**"]'))
        self.assertEqual((row["changed_sets"], row["narrowings"]), (["unit"], []))
        row = self.changes(RULES, RULES.replace(b'"invalidate-required"', b'"invalidate-all"'))
        self.assertEqual((row["unknown_changes"], row["narrowings"]),
                         (["invalidate-required", "invalidate-all"], []))
        self.assertEqual(self.changes(RULES, RULES)["narrowings"], [])

    def test_every_narrowing_kind(self):
        narrowed = (RULES.replace(b', "uv.lock"]', b']')
                    .replace(b'[input_sets.integration]\ninclude = ["test/integration/**"]\n', b'')
                    .replace(b'global_sets = ["git-materialization"]', b'global_sets = []')
                    .replace(b'include = ["doc/**"]', b'include = ["doc/**", "tools/**"]'))
        self.assertEqual(self.changes(RULES, narrowed)["narrowings"], [
            "global_set_removed:git-materialization", "input_set_narrowed:shared",
            "input_set_removed:integration", "irrelevant_added:tools/**"])
        relaxed = RULES.replace(b'"invalidate-required"', b'"invalidate-all"')
        self.assertEqual(self.changes(relaxed, RULES)["narrowings"],
                         ["fallback_relaxed:unknown_changes"])
        excluded = RULES.replace(b'include = ["src/**"]',
                                 b'include = ["src/**"]\nexclude = ["src/vendor/**"]')
        self.assertEqual(self.changes(RULES, excluded)["narrowings"],
                         ["input_set_narrowed:source"])

    def test_a_revision_is_strict(self):
        good = dict(path=PATH, blob=blob_id(RULES), candidate="candidate:x", text="",
                    request="r", reason="begin")
        RulesRevision(**good, narrowings=("input_set_removed:unit",))
        for bad in (("input_set_removed",), ("weakened:unit",),
                    ("irrelevant_added:b", "irrelevant_added:a")):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                RulesRevision(**good, narrowings=bad)
        with self.assertRaises(Exception):
            RulesRevision(**dict(good, reason=" "))


class TrackedRules(RecordingFixture):
    def setUp(self):
        super().setUp()
        self.rules = RULES
        self.stage(self.rules)
        (self.state / "ledgislate.toml").write_text(STATE)
        begun = self.cli("begin", *self.here(), "--profile", "commit", "--request-id",
                         "tracked-begin")["result"]
        self.case, self.begun = begun["qualification"], begun
        self.engine = FileLedger()
        self.root = self.engine.admit_root(str(self.state))

    def stage(self, data: bytes):
        (self.repo_path / PATH).write_bytes(data)
        self.git(self.repo_path, "add", PATH)

    def refresh(self, request):
        return self.cli("refresh", *self.here(), "--request-id", request)["result"]

    def tracked(self, command="status", expect=0):
        return self.cli(command, *self.here(), expect=expect)["result"]["tracked_rules"]

    def stored(self, case=None):
        return self.engine.load_cases(self.root).get(parse_id(case or self.case,
                                                               "qualification"))

    def gates(self):
        return {g["gate"]: g["applicability"]
                for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}

    def pass_all(self, prefix="pass"):
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", f"{prefix}-{gate}")

    def dry_run(self):
        return self.cli("policy", "refresh", *self.here(), "--reason", "follow the rules",
                        "--dry-run")["result"]

    def apply(self, dry, *argv, request="apply", expect=0):
        return self.cli("policy", "refresh", *self.here(), "--reason", "follow the rules",
                        "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                        dry["expected_policy"], *argv, "--request-id", request, expect=expect)

    def rule_events(self):
        return [dict(map(tuple, e["facts"])) for e in
                self.cli("history", *self.here(), "--kind", "rules")["result"]["events"]]

    def test_begin_freezes_the_candidates_rules_and_status_names_them(self):
        frozen = {"source": "tracked", "path": PATH, "blob": blob_id(self.rules),
                  "candidate": self.begun["candidate"]}
        self.assertEqual(self.begun["rules"], frozen)
        row = self.tracked()
        self.assertEqual((row["state"], row["frozen"], row["blob"], row["change"]),
                         ("current", frozen, blob_id(self.rules), None))
        self.assertEqual(self.tracked("check", expect=1)["state"], "current")
        [revision] = self.stored().rules
        self.assertEqual((revision.text.encode(), revision.reason), (self.rules, "begin"))
        self.assertEqual(self.rule_events(), [{
            "path": PATH, "blob": blob_id(self.rules), "candidate": self.begun["candidate"],
            "reason": "begin", "narrowings": ""}])
        # The state root's settings still apply; its rules are the repository's.
        (self.state / "ledgislate.toml").write_text(STATE + '[input_sets.extra]\ninclude = ["x"]\n')
        error = self.cli("status", *self.here(), expect=2)["error"]
        self.assertIn("declares no rules of its own", error["message"])

    def test_a_rules_change_waits_for_refresh_and_is_recorded(self):
        self.pass_all()
        broader = self.rules.replace(b'include = ["test/integration/**"]',
                                     b'include = ["test/integration/**", "test/unit/**"]')
        self.stage(broader)
        refreshed = self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["blob"], row["frozen"]["blob"]),
                         ("pending", blob_id(broader), blob_id(self.rules)))
        self.assertEqual((row["change"]["changed_sets"], row["change"]["narrowings"]),
                         (["integration"], []))
        # Until refresh the frozen rules classify every change: nothing went stale.
        self.assertEqual(self.gates(), {"review/diff": "stale", "test/integration": "current",
                                        "test/unit": "current"})
        dry = self.dry_run()
        self.assertEqual((dry["change"]["kind"], dry["rules"]["blob"],
                          dry["rules"]["from"]["blob"], dry["rules"]["candidate"]),
                         ("identical", blob_id(broader), blob_id(self.rules),
                          refreshed["candidate"]))
        self.assertTrue(self.apply(dry)["result"]["applied"])
        # Broadening stales exactly the gates whose inputs changed.
        self.assertEqual(self.gates(), {"review/diff": "stale", "test/integration": "stale",
                                        "test/unit": "current"})
        self.assertEqual(self.tracked()["state"], "current")
        events = self.rule_events()
        self.assertEqual([(e["blob"], e["reason"], e["candidate"]) for e in events],
                         [(blob_id(self.rules), "begin", self.begun["candidate"]),
                          (blob_id(broader), "follow the rules", refreshed["candidate"])])
        # Applying again is a replay of the same request, and a fresh dry run is current.
        self.assertTrue(self.apply(dry)["result"]["applied"])
        self.assertIsNone(self.dry_run()["rules"]["change"])

    def test_narrowing_needs_the_named_decision(self):
        self.git(self.repo_path, "checkout", "--quiet", "-b", "narrow")
        narrower = (self.rules.replace(b', "uv.lock"]', b']')
                    .replace(b'include = ["doc/**"]', b'include = ["doc/**", "tools/**"]'))
        self.stage(narrower)
        self.refresh("r1")
        names = ["input_set_narrowed:shared", "irrelevant_added:tools/**"]
        self.assertEqual(self.tracked()["change"]["narrowings"], names)
        dry = self.dry_run()
        before = self.stored().qualification.revision
        for argv, request in (((), "none"), (("--accept-narrowing", names[0]), "partial"),
                              (("--accept-narrowing", names[0], "--accept-narrowing", names[1],
                                "--accept-narrowing", "input_set_removed:unit"), "extra")):
            with self.subTest(request=request):
                refused = self.apply(dry, *argv, request=request, expect=2)["error"]
                self.assertEqual(refused["code"], "conflict")
                self.assertIn("narrowed rules", refused["message"])
        self.assertEqual(self.stored().qualification.revision, before)
        self.apply(dry, "--accept-narrowing", names[1], "--accept-narrowing", names[0])
        self.assertEqual(self.tracked()["state"], "current")
        self.assertEqual(self.rule_events()[-1]["narrowings"], ",".join(names))
        self.assertEqual(self.stored().rules[-1].narrowings, tuple(names))

    def test_rules_arriving_through_a_merge(self):
        self.git(self.repo_path, "commit", "--quiet", "-m", "base")
        self.refresh("r0")
        self.pass_all()
        self.git(self.repo_path, "checkout", "--quiet", "-b", "rules")
        merged = self.rules.replace(b'include = ["test/unit/**"]',
                                    b'include = ["test/unit/**", "test/data/**"]')
        self.stage(merged)
        self.git(self.repo_path, "commit", "--quiet", "-m", "rules")
        self.git(self.repo_path, "checkout", "--quiet", "main")
        self.git(self.repo_path, "merge", "--quiet", "--no-ff", "-m", "merge rules", "rules")
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["blob"], row["change"]["changed_sets"]),
                         ("pending", blob_id(merged), ["unit"]))
        gates = self.gates()
        self.assertEqual((gates["test/unit"], gates["test/integration"]), ("current", "current"))
        self.apply(self.dry_run())
        self.assertEqual(self.rule_events()[-1]["blob"], blob_id(merged))
        # No file under test/data exists, so the unit projection and its pass are unchanged.
        gates = self.gates()
        self.assertEqual((gates["test/unit"], gates["test/integration"]), ("current", "current"))

    def test_missing_or_invalid_rules_at_the_checked_out_revision(self):
        before = self.stored().rules
        self.git(self.repo_path, "rm", "--quiet", "--cached", PATH)
        self.refresh("r1")
        row = self.tracked()
        self.assertEqual((row["state"], row["change"]), ("missing", None))
        self.assertIn(PATH, row["detail"])
        self.assertEqual(self.cli("policy", "refresh", *self.here(), "--reason", "x",
                                  "--dry-run", expect=2)["error"]["code"], "invalid_request")
        error = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                         "--request-id", "no-rules", expect=2)["error"]
        self.assertIn("missing", error["message"])
        self.assertEqual(self.stored().rules, before)
        for text, message in ((b"schema = 1\n[inputs\n", "invalid"),
                              (POLICY[:POLICY.index("[retention]")].encode(),
                               f"must classify {PATH}"),
                              (self.rules.replace(b'"src/**"', b'"[bad"'), ""),
                              (self.rules.replace(b'[input_sets.integration]\ninclude = '
                                                  b'["test/integration/**"]\n', b''),
                               "undefined input set: integration")):
            with self.subTest(message=message):
                self.stage(text)
                self.refresh("invalid-" + message[:4])
                row = self.tracked()
                self.assertEqual(row["state"], "invalid")
                self.assertIn(message, row["detail"])
        self.assertEqual(self.stored().rules, before)

    def test_machine_local_settings_in_the_tracked_file_are_refused(self):
        for table in ("[retention]\nclock = \"utc\"\n", "[execution]\n",
                      "[workspace]\nmax_bytes = 1\n", '[catalogue]\ntracked = "GATES.md"\n',
                      '[rules]\ntracked = "other.toml"\n'):
            with self.subTest(table=table):
                self.stage(self.rules + b"\n" + table.encode())
                self.refresh("local-refresh-" + table[1:5])
                row = self.tracked()
                self.assertEqual(row["state"], "invalid")
                self.assertIn("stay in the state root", row["detail"])
                error = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                                 "--request-id", "local-" + table[1:5], expect=2)["error"]
                self.assertIn("stay in the state root", error["message"])

    def test_a_commit_alone_resets_nothing_and_the_successor_adopts(self):
        self.pass_all()
        recorded = {g["gate"]: g["selected"] for g in self.cli("status", *self.here())
                    ["result"]["gates"]}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["git", "commit", *self.here(), "--state-root", str(self.state),
                           "--json", "--request-id", "commit", "--", "-m", "with rules"])
        self.assertEqual(status, 0, err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["result"]["ledger_outcome"], "finalized")
        case = self.stored()
        self.assertEqual({g.id: g.selected for g in case.qualification.gates}, recorded)
        self.assertEqual(len(case.rules), 1)
        successor = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                             self.case, "--request-id", "next")["result"]
        self.assertEqual(successor["rules"]["blob"], blob_id(self.rules))
        adopted = {row["gate"]: row["status"] for row in successor["adoption"]}
        self.assertEqual((adopted["test/unit"], adopted["test/integration"]),
                         ("adopted", "adopted"))
        # --predecessor-policy also keeps the predecessor's frozen rules.
        kept = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                        self.case, "--predecessor-policy", "--no-select",
                        "--request-id", "kept")["result"]
        self.assertEqual(kept["rules"]["source"], "predecessor")

    def test_no_project_code_runs_and_the_repository_sets_no_limits(self):
        sentinel = self.base / "filter ran"
        command = f"touch {shlex.quote(str(sentinel))}; cat"
        (self.repo_path / ".gitattributes").write_text(f"{PATH} filter=evil diff=evil\n")
        self.git(self.repo_path, "config", "filter.evil.smudge", command)
        self.git(self.repo_path, "config", "filter.evil.clean", command)
        self.git(self.repo_path, "config", "diff.evil.textconv", command)
        self.assertEqual(self.tracked()["state"], "current")
        self.dry_run()
        self.assertFalse(sentinel.exists())
        (self.state / "ledgislate.toml").write_text(STATE.replace(
            f'tracked = "{PATH}"', f'tracked = "{PATH}"\nmax_bytes = 10'))
        row = self.tracked()
        self.assertEqual(row["state"], "unreadable")
        self.assertIn("10-byte limit", row["detail"])
        (self.state / "ledgislate.toml").write_text(STATE.replace(
            f'tracked = "{PATH}"', f'tracked = "{PATH}"\nmax_bytes = 99999999'))
        self.assertIn("exceeds the user ceiling",
                      self.cli("status", *self.here(), expect=2)["error"]["message"])

    def test_rules_test_takes_a_rules_file(self):
        cases = self.base / "rules.json"
        same = {"src/app.py": {"identity": "sha1:" + "a" * 40},
                "test/unit/t.py": {"identity": "sha1:" + "b" * 40}}
        edited = dict(same, **{"test/unit/t.py": {"identity": "sha1:" + "d" * 40}})
        cases.write_text(json.dumps({
            "gates": {"unit": {"sets": ["source", "shared", "unit"]},
                      "integration": {"sets": ["source", "shared", "integration"]}},
            "cases": [{"name": "unit edit", "before": same, "after": edited,
                       "expected": {"unit": "affected", "integration": "unaffected"}}]}))
        error = self.cli("rules", "test", "--cases", str(cases), expect=2)["error"]
        self.assertIn("--rules", error["message"])
        self.assertEqual(self.cli("rules", "test", "--cases", str(cases), "--rules",
                                  str(self.repo_path / PATH))["result"]["failed"], [])

    def test_unfollowing_keeps_the_frozen_rules(self):
        (self.state / "ledgislate.toml").write_text(POLICY)
        row = self.tracked()
        self.assertEqual((row["state"], row["frozen"]["blob"]),
                         ("not_followed", blob_id(self.rules)))


if __name__ == "__main__":
    unittest.main()
