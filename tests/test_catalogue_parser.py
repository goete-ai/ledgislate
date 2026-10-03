"""Authored bytes checked against production parsing, with independent expectations."""

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import CatalogueError, parse_catalogue


def gate(identity="unit", *, raw=None, title="Unit checks", box=" ", newline="\n", body=""):
    if raw is None:
        raw = json.dumps({"id": identity})
    return (f"- [{box}] **{identity} — {title}**{newline}"
            f"<!-- gate: {raw} -->{newline}{newline}{body}").encode("utf-8")


def profile(identity="commit", *, raw=None, title="Commit", newline="\n"):
    if raw is None:
        raw = json.dumps({"id": identity, "action": "git.commit", "gates": ["unit"]})
    return (f"## Profile {identity} — {title}{newline}"
            f"<!-- profile: {raw} -->{newline}").encode("utf-8")


class CatalogueParser(unittest.TestCase):
    def rejects(self, source):
        with self.assertRaises(CatalogueError) as error:
            parse_catalogue(source)
        self.assertGreaterEqual(error.exception.offset, 0)
        self.assertLessEqual(error.exception.offset, len(source))
        return error.exception

    def test_repository_example(self):
        source = (Path(__file__).resolve().parents[1] / "examples/GATES.md").read_bytes()
        document = parse_catalogue(source)
        self.assertEqual(document.source, source)
        self.assertEqual(tuple(g.id for g in document.gates),
                         ("test/unit", "test/integration", "review/diff"))
        self.assertEqual(document.profiles[0].gates, tuple(g.id for g in document.gates))
        self.assertEqual(document.profiles[0].action, "git.commit")
        self.assertEqual(document.gates[0].inputs.sets, ("source", "shared", "unit"))
        self.assertIn("full declared test obligation", document.gates[0].description)

    def test_conservative_defaults_and_checked_templates(self):
        for box in (" ", "x", "X"):
            with self.subTest(box=box):
                g = parse_catalogue(gate(box=box)).gates[0]
                self.assertEqual(g.template_checked, box != " ")
                self.assertTrue(g.required)
                self.assertEqual((g.requires, g.after, g.consumes), ((), (), ()))
                self.assertEqual(g.inputs.mode, "candidate")
                self.assertIsNone(g.inputs.sets)
                self.assertIsNone(g.evidence.accept)
                for attribute in ("ready", "done", "complete", "outcome", "result"):
                    self.assertFalse(hasattr(g, attribute))

    def test_crlf_unicode_spans_are_exact_bytes(self):
        source = b"\xef\xbb\xbf# Catalogue\r\n\r\n" + gate(
            title="Café e\u0301 日本 🧪", newline="\r\n", body="验收\r\nDeuxième ligne\r\n\r\n")
        document = parse_catalogue(source)
        g = document.gates[0]
        self.assertEqual(document.source, source)
        self.assertEqual(g.description, "验收\r\nDeuxième ligne")
        self.assertEqual(source[g.title_span.start:g.title_span.end].decode(), g.title)
        self.assertEqual(source[g.description_span.start:g.description_span.end].decode(), g.description)
        self.assertEqual(source[g.header_span.start:g.header_span.end],
                         "- [ ] **unit — Café e\u0301 日本 🧪**".encode())
        self.assertEqual(source[g.metadata_span.start:g.metadata_span.end], b'<!-- gate: {"id": "unit"} -->')
        self.assertEqual(source[g.span.start:g.span.end], source[g.header_span.start:g.description_span.end])

    def test_unicode_separators_are_not_markdown_lines(self):
        # Unicode line separator in prose does not manufacture a physical heading.
        for separator in ("\u2028", "\u0085"):
            with self.subTest(separator=separator):
                body = f"prefix{separator}- [ ] **fake — Hidden**{separator}ordinary text"
                self.assertEqual(parse_catalogue(gate(body=body)).gates[0].description, body)

    def test_bom_before_first_definition_and_lone_cr(self):
        source = b"\xef\xbb\xbf" + gate(newline="\r", body="a\rb\r")
        document = parse_catalogue(source)
        self.assertEqual(document.gates[0].header_span.start, 3)
        self.assertEqual(document.gates[0].description, "a\rb")

    def test_nested_values_are_immutable_and_detached(self):
        document = parse_catalogue(gate(raw='{"id":"unit","inputs":{"mode":"declared","sets":["src"]},"requires":["build"]}'))
        g = document.gates[0]
        with self.assertRaises(FrozenInstanceError):
            g.required = False
        with self.assertRaises(FrozenInstanceError):
            g.inputs.mode = "candidate"
        with self.assertRaises(TypeError):
            g.requires[0] = "another"
        self.assertIsInstance(document.gates, tuple)

    def test_backtick_tilde_fences_and_false_closers(self):
        for char in ("`", "~"):
            for indent in ("", " ", "   "):
                with self.subTest(char=char, indent=indent):
                    opening = (indent + char * 4 + "markdown\r\n").encode()
                    false_closes = (char * 3 + "\r\n" + ("~" if char == "`" else "`") * 4 + "\r\n").encode()
                    source = opening + gate("fake", raw="broken") + false_closes + profile(raw="bad")
                    source += (indent + char * 5 + " \t\r\n").encode() + gate()
                    document = parse_catalogue(source)
                    self.assertEqual(tuple(g.id for g in document.gates), ("unit",))
                    self.assertEqual(document.profiles, ())

    def test_unclosed_fence_extends_to_eof(self):
        source = b"```markdown\n" + gate(raw="invalid") + profile(raw="invalid")
        self.assertEqual(parse_catalogue(source).gates, ())
        self.assertEqual(parse_catalogue(source).profiles, ())

    def test_fenced_example_inside_description_is_preserved(self):
        body = "Acceptance.\n\n~~~\n" + gate("fake", raw="broken").decode() + "~~~\nEnd."
        document = parse_catalogue(gate(body=body))
        self.assertEqual(len(document.gates), 1)
        self.assertEqual(document.gates[0].description, body)

    def test_indented_examples_are_inert(self):
        fake = gate("fake", raw="bad") + profile(raw="bad")
        for indentation in (b"    ", b"\t", b" \t", b"   \t"):
            with self.subTest(indentation=indentation):
                source = b"".join(indentation + line for line in fake.splitlines(keepends=True)) + gate()
                self.assertEqual(tuple(g.id for g in parse_catalogue(source).gates), ("unit",))

    def test_ordinary_comments_hide_fences_and_fake_headings(self):
        source = b"<!-- ordinary\n```\n" + gate("fake", raw="invalid") + b"-->\n" + gate()
        document = parse_catalogue(source)
        self.assertEqual(tuple(g.id for g in document.gates), ("unit",))

    def test_reserved_comment_after_multiline_comment_close_rejects(self):
        self.rejects(b'<!-- ordinary comment\n--> <!-- gate: {"id":"hidden"} -->\n')

    def test_fence_closer_with_extra_content_is_not_a_closer(self):
        source = b"```\n``` trailing text\n" + gate("fake", raw="invalid") + b"```\n" + gate()
        self.assertEqual(tuple(g.id for g in parse_catalogue(source).gates), ("unit",))

    def test_ordinary_section_heading_ends_description(self):
        document = parse_catalogue(gate(body="Acceptance.\n\n## Unrelated\nKeep this.\n"))
        self.assertEqual(document.gates[0].description, "Acceptance.")
        self.assertLess(document.gates[0].span.end, document.source.index(b"## Unrelated"))

    def test_multiline_metadata_retains_original_spelling(self):
        raw = '{\r\n  "id": "unit",\r\n  "required": false\r\n}'
        source = gate(raw=raw, newline="\r\n")
        document = parse_catalogue(source)
        self.assertFalse(document.gates[0].required)
        self.assertEqual(document.source, source)

    def test_all_declared_dimensions_are_preserved(self):
        metadata = {"id": "unit", "required": False, "requires": ["build"], "after": ["prepare"],
                    "consumes": ["artifact/build"], "inputs": {"mode": "declared", "sets": ["src"],
                    "context": ["python-runtime"], "artifacts": ["wheel"]},
                    "evidence": {"accept": ["message", "file", "directory", "execution"]}}
        g = parse_catalogue(gate(raw=json.dumps(metadata))).gates[0]
        self.assertEqual((g.requires, g.after, g.consumes), (("build",), ("prepare",), ("artifact/build",)))
        self.assertEqual((g.inputs.sets, g.inputs.context, g.inputs.artifacts),
                         (("src",), ("python-runtime",), ("wheel",)))
        artifact = parse_catalogue(gate(raw='{"id":"unit","inputs":{"mode":"artifact","artifacts":["wheel"]}}')).gates[0]
        self.assertEqual(artifact.inputs.artifacts, ("wheel",))

    def test_explicit_empty_lists_differ_from_missing(self):
        g = parse_catalogue(gate(raw='{"id":"unit","inputs":{"mode":"candidate","context":[]},"evidence":{"accept":[]}}')).gates[0]
        self.assertEqual(g.inputs.context, ())
        self.assertIsNone(g.inputs.sets)
        self.assertEqual(g.evidence.accept, ())

    def test_namespaces_case_and_deferred_semantic_resolution(self):
        source = profile("unit", raw='{"id":"unit","action":"custom.action","gates":["absent"]}')
        source += gate("unit") + gate("Unit") + gate("a_b.c-d/9")
        document = parse_catalogue(source)
        self.assertEqual(len(document.gates), 3)
        self.assertEqual(document.profiles[0].gates, ("absent",))
        self.assertEqual(parse_catalogue(profile("1-release")).profiles[0].id, "1-release")
        self.assertEqual(parse_catalogue(profile(raw='{"id":"commit","action":"git.commit","gates":[]}')).profiles[0].gates, ())

    def test_duplicate_identities_reject_without_partial_document(self):
        for source in (gate() + gate(), profile() + profile()):
            with self.subTest(source=source):
                self.rejects(source)

    def test_invalid_gate_and_profile_identities(self):
        for identity in (".", "..", "a/../b", "/a", "a/", "a//b", "café", "a b", "a\\b"):
            with self.subTest(gate=identity):
                self.rejects(gate(identity))
        for identity in ("Commit", "a_b", "a/b", "-a", "a-", "a--b", "é"):
            with self.subTest(profile=identity):
                self.rejects(profile(identity))

    def test_heading_metadata_identity_must_agree(self):
        for source in (gate(raw='{}'), gate(raw='{"id":"other"}'), profile(raw='{"id":"other","action":"x","gates":[]}')):
            with self.subTest(source=source):
                self.rejects(source)

    def test_duplicate_json_keys_at_every_depth(self):
        for raw in ('{"id":"unit","id":"unit"}',
                    '{"id":"unit","inputs":{"mode":"candidate","mode":"candidate"}}',
                    '{"id":"unit","evidence":{"accept":[],"accept":[]}}',
                    '{"id":"unit","required":true,"requi\\u0072ed":false}'):
            with self.subTest(raw=raw):
                self.rejects(gate(raw=raw))

    def test_unknown_fields_at_every_depth(self):
        for raw in ('{"id":"unit","done":true}', '{"id":"unit","require":false}',
                    '{"id":"unit","inputs":{"mode":"candidate","exclude":[]}}',
                    '{"id":"unit","evidence":{"accept":[],"optional":true}}'):
            with self.subTest(raw=raw):
                self.rejects(gate(raw=raw))
        self.rejects(profile(raw='{"id":"commit","action":"git.commit","gates":[],"matrix":{}}'))

    def test_malformed_json_and_nonfinite_numbers(self):
        for raw in ('', '{', '{"id":"unit",}', '[{"id":"unit"}]', 'null', 'true', '42',
                    '{"id":"unit","required":NaN}', '{"id":"unit","required":Infinity}',
                    '{"id":"unit","required":-Infinity}', '{"id":"unit","required":1e9999}',
                    '{"id":"unit"} {"id":"other"}'):
            with self.subTest(raw=raw):
                self.rejects(gate(raw=raw))

    def test_wrong_types_never_default_into_permissive_values(self):
        for field, values in {"required": [None, 0, 1, "false", [], {}],
                              "requires": [None, "unit", {}, [1], [""], ["a", "a"]],
                              "after": [None, False], "consumes": [None, 42],
                              "inputs": [None, False, [], {}, {"mode": None}, {"mode": "unknown"}],
                              "evidence": [None, False, [], {}, {"accept": None}, {"accept": "file"}, {"accept": ["report"]}]}.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.rejects(gate(raw=json.dumps({"id": "unit", field: value})))

    def test_input_modes_require_complete_explicit_bindings(self):
        for inputs in ({"mode": "declared"}, {"mode": "declared", "sets": []},
                       {"mode": "artifact"}, {"mode": "artifact", "artifacts": []},
                       {"mode": "candidate", "sets": []}, {"mode": "candidate", "artifacts": []},
                       {"mode": "artifact", "artifacts": ["a"], "sets": ["s"]},
                       {"mode": "candidate", "context": ["has whitespace"]},
                       {"mode": "candidate", "context": ["a", "a"]}):
            with self.subTest(inputs=inputs):
                self.rejects(gate(raw=json.dumps({"id": "unit", "inputs": inputs})))

    def test_profile_requires_typed_action_and_gate_list(self):
        for data in ({"id": "commit"}, {"id": "commit", "action": "x"},
                     {"id": "commit", "action": None, "gates": []},
                     {"id": "commit", "action": "  ", "gates": []},
                     {"id": "commit", "action": "x", "gates": None},
                     {"id": "commit", "action": "x", "gates": ["a", "a"]}):
            with self.subTest(data=data):
                self.rejects(profile(raw=json.dumps(data)))

    def test_malformed_utf8_surrogates_and_controls(self):
        for source in (gate() + b"\xff", b"\xed\xa0\x80", gate() + b"\0", gate(raw='{"id":"unit","inputs":{"mode":"candidate","context":["\\ud800"]}}'),
                       profile(raw='{"id":"commit","action":"\\udfff","gates":[]}')):
            with self.subTest(source=source):
                self.rejects(source)

    def test_comment_delimiters_require_json_escapes(self):
        for token in ("<!--", "-->", "--!>", "a--b"):
            with self.subTest(token=token):
                self.rejects(profile(raw=json.dumps({"id": "commit", "action": token, "gates": []})))
        parsed = parse_catalogue(profile(raw='{"id":"commit","action":"\\u003c!\\u002d\\u002d\\u003e","gates":[]}'))
        self.assertEqual(parsed.profiles[0].action, "<!-->")

    def test_orphan_malformed_and_unterminated_reserved_structures(self):
        for source in (b'<!-- gate: {"id":"unit"} -->',
                       gate().replace(b"<!-- gate:", b"<!-- profile:"),
                       gate().replace(b" -->", b""),
                       gate().replace(b"<!-- gate:", b"prose <!-- gate:"),
                       gate().replace(b" -->", b" --> trailing"),
                       gate().replace(b"\n<!--", b"\nprose\n<!--"),
                       b"- [ ] unit\n", b"## Profile commit\n"):
            with self.subTest(source=source):
                self.rejects(source)

    def test_late_invalid_definition_rejects_whole_catalogue(self):
        self.rejects(gate("valid") + profile("valid") + gate("last", raw="{"))

    def test_error_positions_are_byte_positions(self):
        source = "# 日本\r\n".encode() + gate(raw='{"id":"unit","unknown":true}')
        error = self.rejects(source)
        self.assertEqual(error.offset, source.index(b"<!--"))
        self.assertEqual((error.line, error.column), (3, 1))

    def test_parser_performs_no_code_execution(self):
        document = parse_catalogue(profile(raw='{"id":"commit","action":"__import__(\\u0027os\\u0027).abort()","gates":[]}'))
        self.assertEqual(document.profiles[0].action, "__import__('os').abort()")


if __name__ == "__main__":
    unittest.main()
