"""Strict authored matrix and profile fields, before semantic resolution."""

from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import CatalogueError, parse_catalogue, replace_definition


def gate(metadata=None, *, raw=None, newline="\n"):
    if raw is None:
        raw = json.dumps({"id": "unit", **(metadata or {})}, ensure_ascii=True)
        raw = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("--", "\\u002d\\u002d")
    return (f"- [ ] **unit — Unit tests**{newline}"
            f"<!-- gate: {raw} -->{newline}{newline}"
            f"Run the authored checks.{newline}").encode("utf-8")


def profile(metadata=None, *, raw=None, newline="\n"):
    if raw is None:
        raw = json.dumps({"id": "commit", "action": "git.commit", "gates": ["unit"],
                          **(metadata or {})}, ensure_ascii=True)
    return (f"## Profile commit — Commit checks{newline}"
            f"<!-- profile: {raw} -->{newline}{newline}"
            f"Qualify the change.{newline}").encode("utf-8")


class ProfileSchema(unittest.TestCase):
    def test_missing_fields_preserve_previous_conservative_defaults(self):
        document = parse_catalogue(gate() + profile())
        self.assertIsNone(document.gates[0].matrix)
        self.assertTrue(document.gates[0].required)
        self.assertEqual(document.profiles[0].requirements, ())
        self.assertFalse(document.profiles[0].allow_empty)

    def test_matrix_sorts_axes_and_values_without_rewriting_source(self):
        source = gate({"matrix": {"python": ["3.14", "3.11"],
                                  "os": ["windows", "linux"], "arch_64-bit": ["arm64"]}})
        document = parse_catalogue(source)
        self.assertEqual(document.source, source)
        self.assertEqual(document.gates[0].matrix,
                         (("arch_64-bit", ("arm64",)), ("os", ("linux", "windows")),
                          ("python", ("3.11", "3.14"))))
        reordered = parse_catalogue(gate({"matrix": {"os": ["linux", "windows"],
                                                     "arch_64-bit": ["arm64"],
                                                     "python": ["3.11", "3.14"]}}))
        self.assertEqual(reordered.gates[0].matrix, document.gates[0].matrix)

    def test_matrix_values_preserve_unicode_and_delimiter_like_strings(self):
        values = ["é", "e\u0301", "🧪", "<value>", "<!--", "a,b=c[]%"]
        source = gate({"matrix": {"flavor": values}})
        document = parse_catalogue(source)
        self.assertEqual(document.gates[0].matrix,
                         (("flavor", ("<!--", "<value>", "a,b=c[]%", "e\u0301", "é", "🧪")),))
        self.assertEqual(document.source, source)

    def test_nested_schema_values_are_immutable_and_detached(self):
        authored = {"matrix": {"os": ["linux"]}}
        document = parse_catalogue(gate(authored) + profile({"requirements": {"unit": "required"}}))
        authored["matrix"]["os"].append("windows")
        self.assertEqual(document.gates[0].matrix, (("os", ("linux",)),))
        with self.assertRaises(FrozenInstanceError):
            document.gates[0].matrix = None
        with self.assertRaises(TypeError):
            document.gates[0].matrix[0][1][0] = "windows"
        with self.assertRaises(FrozenInstanceError):
            document.profiles[0].allow_empty = True
        with self.assertRaises(TypeError):
            document.profiles[0].requirements[0] = ("unit", "disabled")

    def test_explicit_matrix_must_be_nonempty_object(self):
        for value in (None, False, True, 0, 1, "os", [], ["linux"], {}):
            with self.subTest(value=value), self.assertRaises(CatalogueError):
                parse_catalogue(gate({"matrix": value}))

    def test_matrix_axis_names_follow_strict_ascii_grammar(self):
        for name in ("", "OS", "1os", "_os", "-os", "o.s", "os/name", "os name", "é", "o\n"):
            with self.subTest(name=name), self.assertRaises(CatalogueError):
                parse_catalogue(gate({"matrix": {name: ["linux"]}}))

    def test_matrix_values_are_nonempty_distinct_strings_without_whitespace(self):
        for values in (None, False, 0, "linux", {}, {"values": ["linux"]}, [],
                       [None], [True], [1], [[]], [{}], [""], [" "], ["linux", "linux"],
                       ["has space"], ["has\ttab"], ["has\nline"], ["has\rline"],
                       ["a\u0085b"], ["a\u00a0b"], ["a\u2028b"], ["a\u0000b"],
                       ["a\u007fb"], ["\ud800"]):
            with self.subTest(values=values), self.assertRaises(CatalogueError):
                parse_catalogue(gate({"matrix": {"os": values}}))

    def test_profile_requirements_are_sorted_and_allow_empty_is_explicit(self):
        source = profile({"gates": ["unit", "build", "docs"],
                          "requirements": {"unit": "required", "docs": "disabled", "build": "optional"},
                          "allow_empty": True})
        document = parse_catalogue(source)
        self.assertEqual(document.profiles[0].requirements,
                         (("build", "optional"), ("docs", "disabled"), ("unit", "required")))
        self.assertTrue(document.profiles[0].allow_empty)
        self.assertEqual(document.source, source)
        explicit = parse_catalogue(profile({"requirements": {}, "allow_empty": False})).profiles[0]
        self.assertEqual(explicit.requirements, ())
        self.assertFalse(explicit.allow_empty)

    def test_profile_semantic_membership_and_downgrade_checks_are_deferred(self):
        # Syntax parsing cannot resolve membership against this document's policy.
        source = gate() + profile({"gates": ["missing"],
                                   "requirements": {"unit": "optional", "other": "disabled"},
                                   "allow_empty": True})
        document = parse_catalogue(source)
        self.assertTrue(document.gates[0].required)
        self.assertEqual(document.profiles[0].gates, ("missing",))
        self.assertEqual(document.profiles[0].requirements,
                         (("other", "disabled"), ("unit", "optional")))
        self.assertEqual(parse_catalogue(profile({"gates": [], "allow_empty": True})).profiles[0].gates, ())

    def test_profile_requirements_reject_wrong_types_ids_and_dispositions(self):
        for value in (None, False, 1, "required", [], ["unit"],
                      {"": "required"}, {"é": "required"}, {"a//b": "required"},
                      {"unit": None}, {"unit": False}, {"unit": 1}, {"unit": []},
                      {"unit": {}}, {"unit": ""}, {"unit": "Required"},
                      {"unit": "required "}, {"unit": "waived"}):
            with self.subTest(value=value), self.assertRaises(CatalogueError):
                parse_catalogue(profile({"requirements": value}))

    def test_allow_empty_requires_actual_boolean(self):
        for value in (None, 0, 1, "false", "true", [], {}):
            with self.subTest(value=value), self.assertRaises(CatalogueError):
                parse_catalogue(profile({"allow_empty": value}))

    def test_duplicate_json_keys_remain_invalid_at_new_schema_depths(self):
        sources = (
            gate(raw='{"id":"unit","matrix":{"os":["linux"],"os":["windows"]}}'),
            gate(raw='{"id":"unit","matrix":{"os":["linux"],"o\\u0073":["windows"]}}'),
            gate(raw='{"id":"unit","matrix":{"os":["linux"]},"matrix":{"os":["windows"]}}'),
            profile(raw='{"id":"commit","action":"git.commit","gates":["unit"],'
                        '"requirements":{"unit":"required","unit":"disabled"}}'),
            profile(raw='{"id":"commit","action":"git.commit","gates":[],"allow_empty":true,"allow_empty":false}'),
        )
        for source in sources:
            with self.subTest(source=source), self.assertRaises(CatalogueError):
                parse_catalogue(source)

    def test_new_fields_are_not_accepted_on_wrong_definition_kind(self):
        for metadata in ({"requirements": {}}, {"allow_empty": True}):
            with self.subTest(metadata=metadata), self.assertRaises(CatalogueError):
                parse_catalogue(gate(metadata))
        with self.assertRaises(CatalogueError):
            parse_catalogue(profile({"matrix": {"os": ["linux"]}}))

    def test_localized_metadata_edits_preserve_unaddressed_crlf_unicode_bytes(self):
        source = "# Café\r\n\r\n".encode() + gate({"matrix": {"os": ["linux"]}}, newline="\r\n")
        source += b"\r\n" + profile({"requirements": {"unit": "required"}}, newline="\r\n")
        document = parse_catalogue(source)
        span = document.gates[0].metadata_span
        edited = replace_definition(document, "gate", "unit", metadata={
            "id": "unit", "matrix": {"os": ["windows", "linux"], "flavor": ["<!--"]}})
        new_span = edited.gates[0].metadata_span
        self.assertEqual(edited.source[:new_span.start], source[:span.start])
        self.assertEqual(edited.source[new_span.end:], source[span.end:])
        self.assertEqual(edited.gates[0].matrix,
                         (("flavor", ("<!--",)), ("os", ("linux", "windows"))))
        self.assertEqual(edited.profiles[0].requirements, (("unit", "required"),))
        final = replace_definition(edited, "profile", "commit", metadata={
            "id": "commit", "action": "git.commit", "gates": ["unit"],
            "requirements": {"unit": "required"}, "allow_empty": True})
        self.assertTrue(final.profiles[0].allow_empty)
        self.assertEqual(final.gates[0].matrix, edited.gates[0].matrix)
        self.assertEqual(replace_definition(final, "gate", "unit").source, final.source)

    def test_invalid_schema_replacement_leaves_original_document_unchanged(self):
        source = gate({"matrix": {"os": ["linux"]}}) + profile()
        document = parse_catalogue(source)
        for kind, identity, metadata in (
                ("gate", "unit", {"id": "unit", "matrix": {"os": []}}),
                ("profile", "commit", {"id": "commit", "action": "git.commit", "gates": [], "allow_empty": 1})):
            with self.subTest(kind=kind), self.assertRaises(CatalogueError):
                replace_definition(document, kind, identity, metadata=metadata)
            self.assertEqual(document.source, source)

    def test_forged_new_field_values_cannot_bypass_edit_validation(self):
        document = parse_catalogue(gate({"matrix": {"os": ["linux"]}}) + profile())
        forged = (
            replace(document, gates=(replace(document.gates[0], matrix=None),)),
            replace(document, profiles=(replace(document.profiles[0], requirements=(("unit", "disabled"),)),)),
            replace(document, profiles=(replace(document.profiles[0], allow_empty=True),)),
        )
        for value in forged:
            with self.subTest(document=value), self.assertRaises(CatalogueError):
                replace_definition(value, "gate", "unit", title="A safe new title")


if __name__ == "__main__":
    unittest.main()
