"""Independent literal/comment regressions at parser, edit and file boundaries."""

from dataclasses import replace
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.adapters.files import catalogue as files
from ledgislate.domain.catalogue import CatalogueError, parse_catalogue
from ledgislate.domain.errors import InvalidRequest
from ledgislate.services.catalogue import CatalogueEdit, propose_edit


def gate(identity, title, description="", newline="\n", metadata=None):
    metadata = '{"id":"' + identity + '"}' if metadata is None else metadata
    return (f"- [ ] **{identity} — {title}**{newline}"
            f"<!-- gate: {metadata} -->{newline}{newline}"
            f"{description}{newline}{newline}").encode("utf-8")


def profile(newline="\n", description=""):
    return (f"## Profile commit — Commit{newline}"
            '<!-- profile: {"id":"commit","action":"git.commit","gates":["second"]} -->'
            f"{newline}{newline}{description}{newline}{newline}").encode("utf-8")


class CatalogueLiterals(unittest.TestCase):
    def populated(self, description, newline="\n"):
        source = (gate("first", "Café 🧪", description, newline)
                  + gate("second", "第二", "Second acceptance.", newline)
                  + profile(newline, "Profile acceptance."))
        document = parse_catalogue(source)
        self.assertEqual(tuple(item.id for item in document.gates), ("first", "second"))
        self.assertEqual(tuple(item.id for item in document.profiles), ("commit",))
        self.assertEqual(document.source, source)
        self.assertEqual(document.gates[0].description, description)
        self.assertEqual(document.gates[1].description, "Second acceptance.")
        self.assertEqual(document.profiles[0].description, "Profile acceptance.")
        for definition in document.gates + document.profiles:
            for attribute in ("title", "description"):
                span = getattr(definition, attribute + "_span")
                self.assertEqual(source[span.start:span.end].decode("utf-8"),
                                 getattr(definition, attribute))
        return document

    def test_exact_audit_inline_fixture_retains_second_gate(self):
        # Exact bytes of audit-inline-comment-001/inline.md, independent of the
        # current implementation and of any generated tracker/evidence files.
        source = (
            '- [ ] **first — First**\n<!-- gate: {"id":"first"} -->\n\n'
            'Use the literal `<!--` marker.\n\n'
            '- [ ] **second — Second**\n<!-- gate: {"id":"second"} -->\n\n'
            'Second acceptance.\n'
        ).encode("utf-8")
        document = parse_catalogue(source)
        self.assertEqual(tuple(item.id for item in document.gates), ("first", "second"))
        self.assertEqual(document.gates[0].description, 'Use the literal `<!--` marker.')
        self.assertEqual(document.gates[1].description, "Second acceptance.")

    def test_exact_audit_escaped_fixture_retains_second_gate(self):
        source = (
            '- [ ] **first — First**\n<!-- gate: {"id":"first"} -->\n\n'
            'Use the literal \\<!-- marker.\n\n'
            '- [ ] **second — Second**\n<!-- gate: {"id":"second"} -->\n\n'
            'Second acceptance.\n'
        ).encode("utf-8")
        document = parse_catalogue(source)
        self.assertEqual(tuple(item.id for item in document.gates), ("first", "second"))
        self.assertEqual(document.gates[0].description, 'Use the literal \\<!-- marker.')
        self.assertEqual(document.gates[1].description, "Second acceptance.")

    def test_inline_code_run_lengths_preserve_unicode_descriptions_and_spans(self):
        for delimiter in ("`", "``", "```", "````"):
            for newline in ("\n", "\r\n"):
                with self.subTest(delimiter=delimiter, newline=newline):
                    self.populated(f"日本 e\u0301 {delimiter}<!--{delimiter} literal 🧪.", newline)

    def test_mixed_length_runs_inside_code_do_not_close_it(self):
        for description in (
                'Example ``one ` <!-- gate: broken --> two`` remains literal.',
                'Example `one `` <!-- profile: broken --> two` remains literal.',
                'Example ````one ` <!-- `` <!-- gate: broken --> ``` two```` literal.'):
            with self.subTest(description=description):
                self.populated(description)

    def test_reserved_metadata_examples_inside_inline_code_are_inert(self):
        for kind in ("gate", "profile"):
            for body in ("broken", '{"id":"fake"}', '{"id":"fake","id":"duplicate"}'):
                with self.subTest(kind=kind, body=body):
                    self.populated(f'Use `<!-- {kind}: {body} -->` as an example.')

    def test_odd_backslash_runs_escape_reserved_comment_openers(self):
        for count in (1, 3, 5):
            for kind in ("gate", "profile"):
                with self.subTest(count=count, kind=kind):
                    self.populated("Literal " + "\\" * count + f"<!-- {kind}: broken --> prose.")

    def test_odd_backslash_runs_escape_unclosed_ordinary_openers(self):
        for count in (1, 3, 5):
            with self.subTest(count=count):
                self.populated("Literal " + "\\" * count + "<!-- marker.")

    def test_even_backslash_runs_leave_real_comments_active(self):
        for count in (0, 2, 4):
            with self.subTest(count=count):
                source = ("Prose " + "\\" * count + "<!-- real comment\n").encode()
                source += gate("hidden", "Hidden", metadata="broken")
                source += b"-->\n" + gate("second", "Second") + profile()
                document = parse_catalogue(source)
                self.assertEqual(tuple(item.id for item in document.gates), ("second",))
                self.assertEqual(tuple(item.id for item in document.profiles), ("commit",))

    def test_unmatched_backticks_cannot_hide_reserved_comments(self):
        for delimiter in ("`", "``", "```"):
            with self.subTest(delimiter=delimiter), self.assertRaises(CatalogueError):
                parse_catalogue((f"Prose {delimiter} unfinished <!-- gate: broken -->\n").encode())

    def test_unmatched_backtick_does_not_disable_an_ordinary_comment(self):
        source = b"Prose ` unfinished <!-- comment\n"
        source += gate("hidden", "Hidden", metadata="broken")
        source += b"-->\n" + gate("second", "Second")
        self.assertEqual(tuple(item.id for item in parse_catalogue(source).gates), ("second",))

    def test_odd_escaped_backtick_openers_do_not_create_code_spans(self):
        for count in (1, 3):
            with self.subTest(count=count), self.assertRaises(CatalogueError):
                parse_catalogue(("Prose " + "\\" * count + "` <!-- gate: broken --> `\n").encode())

    def test_even_escaped_backtick_openers_still_create_code_spans(self):
        for count in (0, 2, 4):
            with self.subTest(count=count):
                self.populated("Prose " + "\\" * count + "` <!-- gate: broken --> ` literal.")

    def test_backslashes_inside_code_do_not_escape_the_closing_run(self):
        # Backslash escaping applies to prose, not to the contents of a code span.
        with self.assertRaises(CatalogueError):
            parse_catalogue(b"Prose `code\\` <!-- gate: broken --> `\n")

    def test_backticks_inside_real_comments_do_not_hide_the_closer(self):
        for body in ("`", "``", "` unmatched\n`` another run"):
            with self.subTest(body=body):
                source = ("<!-- ordinary " + body + " -->\n").encode()
                source += gate("second", "Second") + profile()
                document = parse_catalogue(source)
                self.assertEqual(tuple(item.id for item in document.gates), ("second",))
                self.assertEqual(tuple(item.id for item in document.profiles), ("commit",))

    def test_comment_closer_then_inline_literal_cannot_hide_real_orphan(self):
        for prefix in (b"<!-- ordinary --> ", b"<!-- ordinary\n--> "):
            with self.subTest(prefix=prefix), self.assertRaises(CatalogueError):
                parse_catalogue(prefix + b"`<!--` <!-- gate: broken -->\n")

    def test_comment_closer_then_inline_literal_preserves_following_definitions(self):
        for prefix in ("<!-- ordinary --> ", "<!-- ordinary\n--> "):
            with self.subTest(prefix=prefix):
                self.populated(prefix + "`<!--` and `<!-- profile: broken -->` remain prose.")

    def test_multiline_code_span_within_paragraph_is_opaque_and_lossless(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                description = newline.join(("日本 ``literal starts", "marker <!--",
                                             "gate example <!-- gate: broken -->",
                                             "profile example <!-- profile: broken -->",
                                             "still literal`` e\u0301 🧪."))
                self.populated(description, newline)

    def test_multiline_code_closer_is_followed_by_real_orphan_detection(self):
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline), self.assertRaises(CatalogueError):
                source = newline.join(("日本 ``literal starts", "marker <!--",
                                       "close`` <!-- gate: broken -->", ""))
                parse_catalogue(source.encode())

    def test_initial_bom_cannot_extend_code_past_an_atx_heading(self):
        source = b"# Heading ` <!-- gate: broken -->\ncontinuation `\n"
        for prefix in (b"", b"\xef\xbb\xbf"):
            with self.subTest(prefix=prefix), self.assertRaises(CatalogueError):
                parse_catalogue(prefix + source)

    def test_unicode_only_lines_are_not_ascii_blank_paragraph_boundaries(self):
        for middle in ("\u00a0", "\u0085", "\u2028"):
            with self.subTest(unicode_line=middle):
                description = "Prose ``open\n" + middle + "\nexample <!-- gate: broken -->\nclose``."
                self.populated(description)
        for middle in ("", " ", "\t", " \t"):
            with self.subTest(ascii_blank=middle), self.assertRaises(CatalogueError):
                source = "Prose ``open\n" + middle + "\nexample <!-- gate: broken -->\nclose``.\n"
                parse_catalogue(source.encode())

    def test_unicode_only_description_lines_are_content_not_metadata_spacing(self):
        for line in ("\u00a0", "\u0085", "\u2028"):
            with self.subTest(line=line):
                self.populated(line)
                self.populated(line + "\nAcceptance.\n" + line)
                document = parse_catalogue(profile(description=line))
                self.assertEqual(document.profiles[0].description, line)
                for source in (gate("first", "First"), profile()):
                    invalid = source.replace(b"\n", b"\n" + line.encode() + b"\n", 1)
                    with self.assertRaises(CatalogueError):
                        parse_catalogue(invalid)

    def test_mixed_equals_dashes_do_not_end_an_inline_code_paragraph(self):
        for middle in ("=--", "--=", "=-=", "-=-"):
            with self.subTest(middle=middle):
                self.populated("Prose ``open\n" + middle + "\nexample <!-- gate: broken -->\nclose``.")

    def test_inline_code_can_continue_within_list_and_quote_paragraphs(self):
        for opener, continuation in (("- Example", "  "), ("* Example", "  "),
                                     ("1. Example", "   "), ("2. Example", "   "),
                                     ("> Example", "> ")):
            for newline in ("\n", "\r\n"):
                with self.subTest(opener=opener, newline=newline):
                    description = newline.join((opener + " `日本 open",
                                                 continuation + "example <!-- gate: broken -->",
                                                 continuation + "close` e\u0301 🧪."))
                    self.populated(description, newline)

    def test_inline_code_cannot_cross_blank_paragraph_boundary(self):
        with self.assertRaises(CatalogueError):
            parse_catalogue(b"Prose ` opens\n\n<!-- gate: broken -->\ncloses `\n")

    def test_inline_code_cannot_cross_atx_heading_boundary(self):
        with self.assertRaises(CatalogueError):
            parse_catalogue(b"Prose ` opens\n## Appendix\n<!-- gate: broken -->\ncloses `\n")

    def test_inline_code_cannot_hide_a_canonical_gate_boundary(self):
        source = gate("first", "First", "Prose ` opens").rstrip(b"\n") + b"\n"
        source += gate("second", "Second", "A closing ` belongs to this description.")
        document = parse_catalogue(source)
        self.assertEqual(tuple(item.id for item in document.gates), ("first", "second"))
        self.assertEqual(document.gates[0].description, "Prose ` opens")
        self.assertEqual(document.gates[1].description, "A closing ` belongs to this description.")

    def test_inline_code_cannot_hide_a_canonical_profile_boundary(self):
        source = gate("first", "First", "Prose ` opens").rstrip(b"\n") + b"\n"
        source += profile(description="A closing ` belongs to this description.")
        document = parse_catalogue(source)
        self.assertEqual(tuple(item.id for item in document.gates), ("first",))
        self.assertEqual(tuple(item.id for item in document.profiles), ("commit",))
        self.assertEqual(document.gates[0].description, "Prose ` opens")

    def test_inline_code_cannot_cross_fenced_block_boundary(self):
        for fence in ("~~~", "````"):
            with self.subTest(fence=fence), self.assertRaises(CatalogueError):
                source = f"Prose ` opens\n{fence}\nexample\n{fence}\n<!-- gate: broken -->\ncloses `\n"
                parse_catalogue(source.encode())

    def test_inline_code_cannot_cross_other_block_boundaries(self):
        for boundary in ("- A list item", "1. An ordered item", "> A quote",
                         "    Indented code", "---", "<!-- ordinary block -->"):
            with self.subTest(boundary=boundary), self.assertRaises(CatalogueError):
                source = f"Prose ` opens\n{boundary}\n<!-- gate: broken -->\ncloses `\n"
                parse_catalogue(source.encode())

    def test_multiline_orphan_reserved_comment_prefix_rejects(self):
        for newline in ("\n", "\r\n"):
            for kind in ("gate", "profile"):
                with self.subTest(newline=newline, kind=kind), self.assertRaises(CatalogueError):
                    parse_catalogue(f'<!--{newline}  {kind}: {{"id":"hidden"}} -->{newline}'.encode())

    def test_real_comment_after_literal_still_hides_its_contents(self):
        for literal in ("`<!--`", "\\<!--", "``<!-- gate: broken -->``"):
            with self.subTest(literal=literal):
                source = f"Use {literal} then <!-- ordinary comment\n~~~\n".encode()
                source += gate("hidden", "Hidden", metadata="broken")
                source += b"-->\n" + gate("second", "Visible")
                self.assertEqual(tuple(item.id for item in parse_catalogue(source).gates), ("second",))

    def test_localized_literal_insertion_and_later_edit_preserve_unaddressed_bytes(self):
        source = (gate("first", "First", "Before.", "\r\n")
                  + gate("second", "Second", "Keep e\u0301 🧪.", "\r\n") + profile())
        description = "Use `<!--` and \\<!-- marker literals.\r\n日本 acceptance."
        edit = propose_edit(source, "gate", "first", description=description)
        span = edit.before.gates[0].description_span
        self.assertEqual(edit.after.source, source[:span.start] + description.encode() + source[span.end:])
        second = propose_edit(edit.after.source, "gate", "second", title="Revised 日本")
        span = second.before.gates[1].title_span
        self.assertEqual(second.after.source,
                         edit.after.source[:span.start] + "Revised 日本".encode() + edit.after.source[span.end:])
        self.assertEqual(second.after.gates[0].description, description)

    def test_malformed_later_metadata_after_literal_prevents_any_proposal(self):
        for literal in ("`<!--`", "\\<!--", "``<!-- gate: malformed -->``"):
            with self.subTest(literal=literal), self.assertRaises(CatalogueError):
                source = gate("first", "First", "Use " + literal + " marker.")
                source += gate("second", "Second", metadata='{"id":"second","required":null}')
                propose_edit(source, "gate", "first", title="Change")

    def test_file_edits_preserve_literals_modes_and_every_unaddressed_byte(self):
        with tempfile.TemporaryDirectory(prefix="ledgislate-literals-") as directory:
            path = Path(directory) / "GATES.md"
            for newline, mode in (("\n", 0o640), ("\r\n", 0o750)):
                with self.subTest(newline=newline, mode=mode):
                    source = (gate("first", "First", "Use `<!--` and \\<!-- literals.", newline)
                              + gate("second", "Second", "Keep e\u0301 🧪.", newline) + profile(newline))
                    path.write_bytes(source)
                    path.chmod(mode)
                    snapshot = files.read_catalogue(path)
                    edit = propose_edit(source, "gate", "second", title="Revised 日本")
                    published = files.write_catalogue(snapshot, edit)
                    span = snapshot.document.gates[1].title_span
                    expected = source[:span.start] + "Revised 日本".encode() + source[span.end:]
                    self.assertEqual(path.read_bytes(), expected)
                    self.assertEqual(published.document.source, expected)
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
                    self.assertEqual(set(Path(directory).iterdir()), {path})

    def test_invalid_later_metadata_after_literal_creates_no_file_or_publication(self):
        with tempfile.TemporaryDirectory(prefix="ledgislate-literals-") as directory:
            path = Path(directory) / "GATES.md"
            source = gate("first", "First", "Existing acceptance.") + gate("second", "Second")
            path.write_bytes(source)
            path.chmod(0o640)
            snapshot = files.read_catalogue(path)
            before = path.stat()
            invalid = (gate("first", "First", "Use `<!--` as a literal.")
                       + gate("second", "Second", metadata='{"id":"second","required":null}'))
            proposal = CatalogueEdit(snapshot.document, replace(snapshot.document, source=invalid))
            with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("temporary file created")), \
                    patch.object(files.os, "replace", side_effect=AssertionError("file published")):
                with self.assertRaises(InvalidRequest):
                    files.write_catalogue(snapshot, proposal)
            after = path.stat()
            self.assertEqual(path.read_bytes(), source)
            self.assertEqual((after.st_ino, after.st_mtime_ns, after.st_ctime_ns, after.st_mode),
                             (before.st_ino, before.st_mtime_ns, before.st_ctime_ns, before.st_mode))
            self.assertEqual(set(Path(directory).iterdir()), {path})


if __name__ == "__main__":
    unittest.main()
