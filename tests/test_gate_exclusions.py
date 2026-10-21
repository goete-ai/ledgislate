"""Per-gate path exclusions with reasons (24.01)."""

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import CatalogueError, InputContract, InputExclusion
from ledgislate.domain.changes import diff
from ledgislate.domain.coverage import classify, parse_input_policy
from ledgislate.domain.selectors import parse_selector
from ledgislate.services.policy import capture_policy
from test_cli_recording import WAIVABLE, RecordingFixture
from test_cli_workspace import GATES, POLICY

UNIT_INPUTS = '"inputs":{"mode":"declared","sets":["source","shared","unit"]}'
DOCS = "Documentation never affects unit test outcomes."
MARKDOWN = "Markdown prose is not read by the unit tests."
EXCLUDING = UNIT_INPUTS[:-1] + (
    ',"exclude":[{"include":["docs/**"],"reason":"' + DOCS + '"},'
    '{"include":["**/*.md",".gitattributes"],"reason":"' + MARKDOWN + '"}]}')


def rule(*patterns, reason=DOCS):
    return InputExclusion(tuple(parse_selector(p) for p in patterns), reason)


def inventory(**files):
    return Inventory(tuple(InventoryEntry(path.encode(), "file", "100644", f"sha1:{ident:040x}")
                           for path, ident in sorted(files.items())), True)


class Classification(unittest.TestCase):
    def setUp(self):
        import tomllib
        self.policy = parse_input_policy(tomllib.loads(POLICY))
        unit = InputContract("declared", ("source", "shared", "unit"),
                             exclude=(rule("docs/**"), rule("**/*.md", ".gitattributes",
                                                            reason=MARKDOWN)))
        self.gates = {"unit": (unit, True),
                      "integration": (InputContract("declared", ("source", "integration")), True),
                      "review": (InputContract("candidate"), True)}
        self.base = dict(**{"src/app.py": 1, "src/README.md": 2, "test/unit/t.py": 3,
                            "test/support/notes.md": 4, ".gitattributes": 5, "Makefile": 6,
                            "docs/guide.md": 7, "doc/manual.txt": 8, "README.md": 9})

    def changed(self, path):
        after = dict(self.base, **{path: 100})
        return classify(diff(inventory(**self.base), inventory(**after)), self.policy,
                        self.gates)

    def states(self, found):
        return dict(found.gates)

    def test_directory_exclusion_names_the_rule_and_reason(self):
        found = self.changed("docs/guide.md")
        self.assertEqual(self.states(found), {"unit": "unaffected", "integration": "unknown",
                                              "review": "affected"})
        self.assertEqual(found.excluded, (("unit", b"docs/guide.md", "unit#exclude[0]", DOCS),))
        self.assertEqual(found.unknown, (b"docs/guide.md",))  # Still unclassified globally.

    def test_pattern_exclusion_at_any_depth(self):
        found = self.changed("README.md")
        self.assertEqual((self.states(found)["unit"], found.excluded),
                         ("unaffected", (("unit", b"README.md", "unit#exclude[1]", MARKDOWN),)))

    def test_declared_and_shared_inputs_are_never_excluded(self):
        for path in ("src/README.md", "test/support/notes.md"):
            with self.subTest(path=path):
                found = self.changed(path)
                self.assertEqual(self.states(found)["unit"], "affected")
                self.assertEqual(found.exclusion_overlaps, (("unit", path.encode(),
                                                             "unit#exclude[1]"),))
                self.assertEqual(found.excluded, ())

    def test_global_inputs_are_never_excluded(self):
        found = self.changed(".gitattributes")
        self.assertEqual(self.states(found), {"unit": "affected", "integration": "affected",
                                              "review": "affected"})
        self.assertEqual(found.exclusion_overlaps,
                         (("unit", b".gitattributes", "unit#exclude[1]"),))

    def test_unclassified_paths_keep_the_conservative_fallback(self):
        found = self.changed("Makefile")
        self.assertEqual(self.states(found)["unit"], "unknown")
        self.assertEqual(found.excluded, ())
        # A globally irrelevant path is irrelevant, not excluded.
        irrelevant = self.changed("doc/manual.txt")
        self.assertEqual((self.states(irrelevant)["unit"], irrelevant.excluded),
                         ("unaffected", ()))


class Catalogue(unittest.TestCase):
    def test_exclusions_are_part_of_the_frozen_contract(self):
        plain = capture_policy(GATES.encode(), "commit")
        excluding = capture_policy(GATES.replace(UNIT_INPUTS, EXCLUDING).encode(), "commit")
        contracts = {g.instance_id: g.contract for g in plain.gates}
        changed = {g.instance_id: g.contract for g in excluding.gates}
        self.assertNotEqual(contracts["test/unit"], changed["test/unit"])
        self.assertEqual(contracts["test/integration"], changed["test/integration"])
        unit = next(g for g in excluding.gates if g.instance_id == "test/unit")
        self.assertEqual([r.reason for r in unit.inputs.exclude], [DOCS, MARKDOWN])
        # Gates without exclusions keep the identity they had before 24.01.
        plain_unit = next(g for g in plain.gates if g.instance_id == "test/unit")
        self.assertEqual(len(plain_unit.aspects()["inputs"]), 4)

    def test_malformed_exclusions_are_refused(self):
        cases = (
            ('"inputs":{"mode":"candidate","exclude":[{"include":["docs/**"],"reason":"'
             + DOCS + '"}]}', "only valid in declared mode"),
            (UNIT_INPUTS[:-1] + ',"exclude":[{"include":["docs/**"],"reason":"short"}]}',
             "written reason"),
            (UNIT_INPUTS[:-1] + ',"exclude":[{"include":["docs/[a]"],"reason":"' + DOCS
             + '"}]}', "globs do not support"),
            (UNIT_INPUTS[:-1] + ',"exclude":[]}', "nonempty array"),
            (UNIT_INPUTS[:-1] + ',"exclude":[{"include":["x"],"reason":"' + DOCS
             + '","why":1}]}', "include array and a reason"))
        for replacement, message in cases:
            with self.subTest(message=message):
                source = GATES.replace(
                    '"inputs":{"mode":"candidate"}' if "candidate" in replacement
                    else UNIT_INPUTS, replacement)
                with self.assertRaisesRegex(CatalogueError, message):
                    capture_policy(source.encode(), "commit")


class EndToEnd(RecordingFixture):
    def setUp(self):
        super().setUp()
        (self.state / "GATES.md").write_text(WAIVABLE.replace(UNIT_INPUTS, EXCLUDING))
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", "excluding")["result"]["qualification"]
        for gate in ("test/unit", "test/integration"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok",
                     "--request-id", f"pass-{gate}")

    def edit(self, path, text="changed"):
        target = self.repo_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        self.git(self.repo_path, "add", path)

    def applicability(self):
        return {g["gate"]: g["applicability"]
                for g in self.cli("check", *self.here(), expect=1)["result"]["gates"]}

    def test_impact_status_and_check_name_the_rule(self):
        self.edit("docs/guide.md")
        impact = {g["gate"]: g for g in self.cli("impact", *self.here())["result"]["gates"]}
        self.assertEqual(impact["test/unit"]["decision"], "retained")
        self.assertEqual(impact["test/unit"]["excluded"], [
            {"path": "docs/guide.md", "rule": "test/unit#exclude[0]", "reason": DOCS}])
        self.assertIn("docs/guide.md excluded by test/unit#exclude[0] (" + DOCS + ")",
                      impact["test/unit"]["explanation"])
        self.assertEqual((impact["test/integration"]["decision"],
                          impact["test/integration"]["unclassified"]),
                         ("unknown", ["docs/guide.md"]))
        self.cli("refresh", *self.here(), "--request-id", "r1")
        states = self.applicability()
        self.assertEqual((states["test/unit"], states["test/integration"]), ("current", "unknown"))
        status = {g["gate"]: g for g in self.cli("status", *self.here())["result"]["gates"]}
        self.assertEqual(status["test/unit"]["exclusions"], [
            {"path": "docs/guide.md", "rule": "test/unit#exclude[0]", "reason": DOCS}])
        self.assertEqual(status["test/integration"]["exclusions"], [])
        # A declared input of the gate is never excluded, even if a pattern matches it.
        self.edit("src/NOTES.md")
        self.cli("refresh", *self.here(), "--request-id", "r2")
        self.assertEqual(self.applicability()["test/unit"], "stale")

    def test_policy_refresh_adds_or_removes_an_exclusion(self):
        (self.state / "GATES.md").write_text(WAIVABLE)  # Without the exclusion.
        self.edit("docs/guide.md")
        self.cli("refresh", *self.here(), "--request-id", "r1")

        def refresh(request):
            dry = self.cli("policy", "refresh", *self.here(), "--reason", "exclusions",
                           "--dry-run")["result"]
            self.cli("policy", "refresh", *self.here(), "--reason", "exclusions",
                     "--expect-revision", str(dry["expected_revision"]), "--expect-policy",
                     dry["expected_policy"], "--request-id", request)
            return dry["change"]

        change = refresh("remove")
        self.assertEqual([(c["gate"], c["aspects"], c["recertify"]) for c in change["changed"]],
                         [("test/unit", ["inputs"], True)])
        # The new contract stales the old pass; a new pass then sees docs as unknown.
        self.assertEqual(self.applicability()["test/unit"], "stale")
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "rerun",
                 "--request-id", "rerun")
        self.edit("docs/guide.md", "changed again")
        self.cli("refresh", *self.here(), "--request-id", "r2")
        self.assertEqual(self.applicability()["test/unit"], "unknown")
        (self.state / "GATES.md").write_text(WAIVABLE.replace(UNIT_INPUTS, EXCLUDING))
        refresh("add")
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "rerun 2",
                 "--request-id", "rerun-2")
        self.edit("docs/guide.md", "changed a third time")
        self.cli("refresh", *self.here(), "--request-id", "r3")
        self.assertEqual(self.applicability()["test/unit"], "current")

    def test_rule_fixtures_through_rules_test(self):
        fixture = {"gates": {
            "unit": {"sets": ["source", "unit"], "exclude": [
                {"include": ["docs/**"], "reason": DOCS},
                {"include": [{"prefix": "src/"}], "reason": "Overlaps the declared source set."}]},
            "integration": {"sets": ["source", "integration"]}},
            "cases": [{"name": "docs only",
                       "before": {"docs/a.md": {"identity": "sha1:" + "1" * 40}},
                       "after": {"docs/a.md": {"identity": "sha1:" + "2" * 40}},
                       "expected": {"unit": "unaffected", "integration": "unknown"}},
                      {"name": "source",
                       "before": {"src/a.py": {"identity": "sha1:" + "1" * 40}},
                       "after": {"src/a.py": {"identity": "sha1:" + "2" * 40}},
                       "expected": {"unit": "affected", "integration": "affected"}}]}
        path = self.base / "rules.json"
        path.write_text(json.dumps(fixture))
        result = self.cli("rules", "test", "--cases", str(path))["result"]
        self.assertEqual((result["cases"], result["failed"]), (2, []))
        self.assertEqual(result["exclusions"], [
            {"case": "docs only", "gate": "unit", "path": "docs/a.md",
             "rule": "unit#exclude[0]", "reason": DOCS},
            {"case": "source", "gate": "unit", "path": "src/a.py", "rule": "unit#exclude[1]",
             "reason": "overlaps a declared input of the gate; it stays an input"}])
        fixture["cases"][0]["expected"]["unit"] = "unknown"
        path.write_text(json.dumps(fixture))
        failed = self.cli("rules", "test", "--cases", str(path), expect=1)["result"]["failed"]
        self.assertEqual(failed, [{"case": "docs only",
                                   "mismatches": ["unit: expected unknown, got unaffected"]}])
        fixture["gates"]["unit"]["exclude"] = [{"include": ["docs/**"]}]
        path.write_text(json.dumps(fixture))
        self.assertEqual(self.cli("rules", "test", "--cases", str(path), expect=2)["error"]
                         ["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
