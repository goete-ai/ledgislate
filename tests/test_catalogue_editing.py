"""Localized proposal checks use exact input/output bytes and stable identities."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import CatalogueError, parse_catalogue, replace_definition
from ledgislate.services.catalogue import propose_edit
from test_catalogue_parser import gate, profile


class CatalogueEditing(unittest.TestCase):
    def test_noop_is_byte_identical(self):
        source = b"\xef\xbb\xbf# Intro\r\n" + gate(newline="\r\n", body="é\r\n" ) + b"\r\n## Appendix\r\nkeep\r\n"
        self.assertEqual(propose_edit(source, "gate", "unit").after.source, source)

    def test_title_edit_preserves_every_unaddressed_byte(self):
        source = b"# intro\r\n" + gate(newline="\r\n", body="Acceptance\r\n") + b"\r\n" + gate("other")
        edit = propose_edit(source, "gate", "unit", title="日本 e\u0301 🧪")
        span = edit.before.gates[0].title_span
        self.assertEqual(edit.after.source,
                         source[:span.start] + "日本 e\u0301 🧪".encode() + source[span.end:])
        self.assertEqual(edit.before.source, source)
        with self.assertRaises(FrozenInstanceError):
            edit.after = edit.before

    def test_description_edit_preserves_section_and_mixed_endings(self):
        source = gate(newline="\r\n", body="Before.\r\n\r\n## Appendix\nKeep.\n") + gate("other")
        edit = propose_edit(source, "gate", "unit", description="Après.\r\n验收")
        span = edit.before.gates[0].description_span
        self.assertEqual(edit.after.source, source[:span.start] + "Après.\r\n验收".encode() + source[span.end:])
        self.assertEqual(edit.after.gates[0].description, "Après.\r\n验收")

    def test_add_description_to_empty_body(self):
        for suffix in (b"", b"\r\n## Appendix\r\nKeep.\r\n", b"\r\n" + gate("other", newline="\r\n")):
            with self.subTest(suffix=suffix):
                source = gate(newline="\r\n") + suffix
                edit = propose_edit(source, "gate", "unit", description="New acceptance.")
                self.assertEqual(edit.after.gates[0].description, "New acceptance.")
                self.assertIn(b"\r\nNew acceptance.", edit.after.source)
                self.assertTrue(edit.after.source.endswith(suffix) if suffix else True)

    def test_delete_description_only(self):
        source = gate(body="Remove me.\n\n## Appendix\nKeep.")
        edit = propose_edit(source, "gate", "unit", description="")
        self.assertEqual(edit.after.source, source.replace(b"Remove me.", b""))
        self.assertEqual(edit.after.gates[0].description, "")

    def test_metadata_replacement_is_local_and_detached(self):
        source = gate(newline="\r\n", body="Keep.\r\n") + b"\r\n" + gate("other")
        metadata = {"id": "unit", "requires": ["build"], "required": False}
        edit = propose_edit(source, "gate", "unit", metadata=metadata)
        span = edit.before.gates[0].metadata_span
        replacement = b'<!-- gate: {"id":"unit","requires":["build"],"required":false} -->'
        self.assertEqual(edit.after.source, source[:span.start] + replacement + source[span.end:])
        metadata["requires"].append("later")
        self.assertEqual(edit.after.gates[0].requires, ("build",))
        self.assertFalse(edit.after.gates[0].required)

    def test_emission_escapes_html_delimiters_and_retains_unicode(self):
        action = "a<!--b-->c--!>d&e日本"
        edit = propose_edit(profile(), "profile", "commit", metadata={"id": "commit", "action": action, "gates": []})
        self.assertEqual(edit.after.profiles[0].action, action)
        emitted = edit.after.source[edit.after.profiles[0].metadata_span.start:edit.after.profiles[0].metadata_span.end]
        self.assertNotIn(b"--", emitted[4:-3])
        self.assertNotIn(b"<", emitted[4:-3])
        self.assertIn(b"\\u0026", emitted)

    def test_combined_edit_preserves_other_definitions(self):
        source = profile() + b"\n" + gate(body="Acceptance.\n\n") + gate("other", body="Other.")
        edit = propose_edit(source, "gate", "unit", title="New", description="New acceptance.",
                            metadata={"id": "unit", "required": False})
        updated = edit.after.gates[0]
        self.assertEqual((updated.title, updated.description, updated.required), ("New", "New acceptance.", False))
        self.assertTrue(edit.after.source.endswith(gate("other", body="Other.")))
        self.assertTrue(edit.after.source.startswith(profile()))

    def test_stable_id_unknown_target_and_kind(self):
        for arguments in (("gate", "unit", {"metadata": {"id": "renamed"}}),
                          ("gate", "absent", {}), ("unknown", "unit", {})):
            with self.subTest(arguments=arguments), self.assertRaises(CatalogueError):
                propose_edit(gate(), arguments[0], arguments[1], **arguments[2])

    def test_title_injection_rejects(self):
        for title in ("", "  ", "first\nsecond", "first\rsecond", "<!--", "-->", "--!>", "bad\0"):
            with self.subTest(title=title), self.assertRaises(CatalogueError):
                propose_edit(gate(), "gate", "unit", title=title)

    def test_description_cannot_inject_or_hide_definitions(self):
        for body in (gate("new").decode().rstrip(), "Text.\n## Another section\nhidden", "```\nhide rest"):
            with self.subTest(body=body), self.assertRaises(CatalogueError):
                propose_edit(gate(body="before\n\n") + gate("other"), "gate", "unit", description=body)

    def test_fenced_description_example_is_safe(self):
        body = "Example:\n~~~\n" + gate("fake", raw="invalid").decode() + "~~~"
        edit = propose_edit(gate(), "gate", "unit", description=body)
        self.assertEqual(tuple(g.id for g in edit.after.gates), ("unit",))
        self.assertEqual(edit.after.gates[0].description, body)

    def test_malformed_later_input_prevents_any_proposal(self):
        source = gate(body="valid\n\n") + gate("bad", raw="invalid")
        with self.assertRaises(CatalogueError):
            propose_edit(source, "gate", "unit", title="Change")

    def test_forged_span_or_policy_values_are_not_trusted(self):
        document = parse_catalogue(gate())
        for forged in (replace(document, gates=(replace(document.gates[0], required=False),)),
                       replace(document, gates=()),
                       replace(document, gates=(replace(document.gates[0], title_span=replace(document.gates[0].title_span, start=0)),))):
            with self.subTest(forged=forged), self.assertRaises(CatalogueError):
                replace_definition(forged, "gate", "unit", title="Change")

    def test_invalid_output_metadata_rejects(self):
        for metadata in ({"id": "unit", "required": None}, {"id": "unit", "inputs": {}},
                         {"id": "unit", "evidence": {"accept": ["any"]}},
                         {"id": "unit", "requires": ["\ud800"]}, {"id": "unit", "required": float("nan")}):
            with self.subTest(metadata=metadata), self.assertRaises(CatalogueError):
                propose_edit(gate(), "gate", "unit", metadata=metadata)


if __name__ == "__main__":
    unittest.main()
