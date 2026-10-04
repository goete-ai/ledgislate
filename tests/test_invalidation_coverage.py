"""Change classification, global inputs and the unknown-change fallback."""

from pathlib import Path
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ledgislate.domain.candidates import Inventory, InventoryEntry
from ledgislate.domain.catalogue import InputContract
from ledgislate.domain.changes import diff
from ledgislate.domain.coverage import classify, parse_input_policy
from ledgislate.domain.errors import InvalidRequest

POLICY = parse_input_policy(tomllib.loads((ROOT / "examples" / "ledgislate.toml").read_text()))
GATES = {"test/unit": (InputContract("declared", ("source", "shared", "unit")), True),
         "test/integration": (InputContract("declared", ("source", "shared", "integration")),
                              True),
         "lint/optional": (InputContract("declared", ("source",)), False),
         "review/diff": (InputContract(), True)}
BASE = {b"src/a.py": "a", b"test/unit/t.py": "b", b"test/integration/t.py": "c",
        b"test/support/fix.py": "d", b"pyproject.toml": "e", b"uv.lock": "f",
        b"scripts/verify_all.py": "1", b"doc/guide.md": "2", b".gitattributes": "3"}


def inv(files):
    return Inventory(tuple(InventoryEntry(p, "file", "100644", "sha1:" + h * 40)
                           for p, h in sorted(files.items())), True)


def exposure(change, policy=POLICY):
    return dict(classify(diff(inv(BASE), inv(BASE | change)), policy, GATES).gates)


class Classification(unittest.TestCase):
    def test_integration_only_change_leaves_unit_unaffected(self):
        self.assertEqual(exposure({b"test/integration/t.py": "9"}), {
            "test/unit": "unaffected", "test/integration": "affected",
            "lint/optional": "unaffected", "review/diff": "affected"})

    def test_shared_inputs_runner_scripts_and_lockfiles_affect_both_tests(self):
        for path in (b"src/a.py", b"test/support/fix.py", b"scripts/verify_all.py",
                     b"uv.lock", b"pyproject.toml"):
            with self.subTest(path=path):
                result = exposure({path: "9"})
                self.assertEqual((result["test/unit"], result["test/integration"]),
                                 ("affected", "affected"))

    def test_global_inputs_affect_every_declared_gate_despite_exclusions(self):
        result = exposure({b".gitattributes": "9"})
        self.assertEqual(result, {"test/unit": "affected", "test/integration": "affected",
                                  "lint/optional": "affected", "review/diff": "affected"})

    def test_unknown_root_configuration_is_never_silently_ignored(self):
        result = exposure({b"new-test-config.ini": "a"})
        self.assertEqual(result, {"test/unit": "unknown", "test/integration": "unknown",
                                  "lint/optional": "unaffected", "review/diff": "affected"})
        details = classify(diff(inv(BASE), inv(BASE | {b"new-test-config.ini": "a"})), POLICY,
                           GATES)
        self.assertEqual(details.unknown, (b"new-test-config.ini",))
        strict = parse_input_policy(tomllib.loads(
            (ROOT / "examples" / "ledgislate.toml").read_text().replace(
                '"invalidate-required"', '"invalidate-all"')))
        self.assertEqual(exposure({b"new-test-config.ini": "a"}, strict)["lint/optional"],
                         "unknown")

    def test_explicit_irrelevant_paths_keep_their_reason(self):
        details = classify(diff(inv(BASE), inv(BASE | {b"doc/guide.md": "9"})), POLICY, GATES)
        self.assertEqual(details.unknown, ())
        self.assertEqual(details.irrelevant[0][0], b"doc/guide.md")
        self.assertIn("Documentation", details.irrelevant[0][1])
        self.assertEqual(dict(details.gates)["test/unit"], "unaffected")
        self.assertEqual(dict(details.gates)["review/diff"], "affected")

    def test_incomplete_inventories_make_required_gates_unknown(self):
        partial = Inventory(inv(BASE).entries, False, ("drift",))
        result = dict(classify(diff(inv(BASE), partial), POLICY, GATES).gates)
        self.assertEqual((result["test/unit"], result["lint/optional"]), ("unknown", "unaffected"))

    def test_overlapping_coverage_and_invalid_policies(self):
        text = (ROOT / "examples" / "ledgislate.toml").read_text()
        overlapping = parse_input_policy(tomllib.loads(text.replace(
            'include = ["doc/**"]', 'include = ["doc/**", "src/**"]')))
        # Irrelevance never suppresses a declared input; the overlap is reported.
        result = classify(diff(inv(BASE), inv(BASE | {b"src/a.py": "9"})), overlapping, GATES)
        self.assertEqual(dict(result.gates)["test/unit"], "affected")
        self.assertEqual(result.overlapping, ((b"src/a.py", ("source",)),))
        for broken in (text.replace("schema = 1", "schema = 2"),
                       text.replace('unknown_changes = "invalidate-required"',
                                    'unknown_changes = "ignore"'),
                       text.replace('global_sets = ["git-materialization"]',
                                    'global_sets = ["missing"]'),
                       text.replace('reason = "Documentation', 'why = "Documentation'),
                       text.replace(
                           'reason = "Documentation is not an executable test input in this '
                           'example; full diff review still includes it."', 'reason = "no"'),
                       text + '\n[input_sets.bad]\ninclude = ["[ab]"]\n',
                       text + '\n[input_sets.bad]\nexclude = ["x"]\n',
                       text + '\n[surprise]\nx = 1\n'):
            with self.assertRaises(InvalidRequest):
                parse_input_policy(tomllib.loads(broken))
        with self.assertRaisesRegex(InvalidRequest, "undefined sets"):
            classify(diff(inv(BASE), inv(BASE)), POLICY,
                     {"g": (InputContract("declared", ("nope",)), True)})

    def test_irrelevance_and_global_changes_are_policy_revisions(self):
        text = (ROOT / "examples" / "ledgislate.toml").read_text()
        base = dict(POLICY.rule_identities())
        widened = dict(parse_input_policy(tomllib.loads(text.replace(
            'include = ["doc/**"]', 'include = ["doc/**", "examples/**"]'))).rule_identities())
        self.assertTrue(all(base[name] != widened[name] for name in base))
        self.assertEqual(sorted(base), ["git-materialization", "integration", "shared",
                                        "source", "unit"])


if __name__ == "__main__":
    unittest.main()
