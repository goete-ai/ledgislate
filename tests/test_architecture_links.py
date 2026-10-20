"""Real maintained-link checks and retained mutations of isolated documentation."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.architecture.links import check_links


ROOT = Path(__file__).resolve().parents[1]


class ArchitectureLinkChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-link-check-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        self.root.mkdir()
        self.write("README.md", "# Fixture\n")
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.artifacts = Path(artifacts) / self.id() if artifacts else Path(self.temporary.name) / "artifacts"
        self.artifacts.mkdir(parents=True)

    def write(self, path, text):
        destination = self.root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")

    def check(self, name="row"):
        destination = self.artifacts / name
        destination.mkdir()
        objects = destination / "objects"
        objects.mkdir()
        manifest = {}
        for path in sorted(self.root.rglob("*")):
            relative = path.relative_to(self.root).as_posix()
            if path.is_symlink():
                manifest[relative] = {"type": "symlink", "target": os.readlink(path)}
            elif path.is_file():
                content = path.read_bytes()
                digest = hashlib.sha256(content).hexdigest()
                manifest[relative] = {"type": "file", "sha256": digest, "bytes": len(content)}
                (objects / (digest + ".input")).write_bytes(content)
            elif path.is_dir():
                manifest[relative] = {"type": "directory"}
        (destination / "inputs.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        try:
            report = check_links(self.root)
        except ValueError as exc:
            (destination / "result.json").write_text(json.dumps({"ok": False, "error": str(exc)}, indent=2) + "\n", encoding="utf-8")
            raise
        (destination / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report

    def test_maintained_repository_documents(self):
        report = check_links(ROOT)
        self.assertTrue(report["ok"])
        self.assertIn("doc/architecture.md", report["documents"])
        self.assertIn("examples/README.md", report["documents"])
        self.assertGreater(report["checked_local_links"], 100)
        self.assertGreater(report["checked_fragments"], 0)
        self.assertFalse(any(path.startswith("verification/") for path in report["documents"]))
        (self.artifacts / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    def test_actual_document_copy_rejects_broken_target(self):
        for name in ("README.md", "TASKS.md", "TODO.md", "DONE.md"):
            destination = self.root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, destination)
        # The shipped examples link to their maintained executable tests, and
        # the README to its icon under assets/.
        # Keep those real targets before checking a deliberately broken link.
        for folder in ("assets", "doc", "spec", "examples", "tools", "tests"):
            shutil.copytree(ROOT / folder, self.root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        self.assertTrue(self.check("baseline")["ok"])
        path = self.root / "doc/architecture.md"
        original = path.read_text(encoding="utf-8")
        self.assertIn("[decisions](decisions.md)", original)
        path.write_text(original.replace("[decisions](decisions.md)", "[decisions](missing-decisions-0004.md)", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"Broken local link: doc/architecture.md:.*missing-decisions-0004.md"):
            self.check("broken-target")

    def test_atx_setext_duplicate_unicode_and_code_headings(self):
        self.write("doc/page.md", "# A `code` heading!\n## Repeated\n## Repeated\nTitle élan\n===========\n")
        self.write("README.md", "[code](doc/page.md#a-code-heading)\n[twice](doc/page.md#repeated-1)\n[unicode](doc/page.md#title-%C3%A9lan)\n")
        self.assertEqual(self.check()["checked_fragments"], 3)

    def test_missing_fragment_is_rejected(self):
        self.write("doc/page.md", "# Existing\n")
        self.write("README.md", "[missing](doc/page.md#absent)\n")
        with self.assertRaisesRegex(ValueError, "Broken local fragment"):
            self.check()

    def test_reference_image_collapsed_and_shortcut_links(self):
        self.write("doc/a b.md", "# Target\n")
        self.write("examples/image.svg", "<svg/>\n")
        self.write("README.md", '[Full][ PAGE ]\n[page][]\n[page]\n![plot][image]\n\n[page]: <doc/a b.md#target> "title"\n[image]: examples/image.svg\n')
        report = self.check()
        self.assertEqual(report["checked_local_links"], 6)
        self.assertEqual(report["checked_fragments"], 4)

    def test_undefined_explicit_reference_is_rejected(self):
        self.write("README.md", "[Text][missing-ref]\n")
        with self.assertRaisesRegex(ValueError, "Undefined link reference"):
            self.check()

    def test_broken_reference_definition_is_rejected_even_if_unused(self):
        self.write("README.md", "# Reference\n[unused]: missing.md\n")
        with self.assertRaisesRegex(ValueError, "Broken local link"):
            self.check()

    def test_conflicting_reference_definition_is_rejected(self):
        self.write("README.md", "[ref]: README.md\n[REF]: other.md\n")
        with self.assertRaisesRegex(ValueError, "Conflicting link definition"):
            self.check()

    def test_html_ids_names_links_images_and_local_angles(self):
        self.write("doc/page.html", '<section id="part&amp;one"><a name="old"></a></section>')
        self.write("examples/image.svg", "<svg/>\n")
        self.write("README.md", '<a href="doc/page.html#part&amp;one">HTML</a>\n[legacy](doc/page.html#old)\n<img src="examples/image.svg"/>\n<./examples/image.svg>\n<a id="own"></a>\n<#own>\n')
        report = self.check()
        self.assertEqual(report["checked_local_links"], 5)
        self.assertEqual(report["checked_fragments"], 3)

    def test_nested_image_target_is_checked(self):
        self.write("README.md", "[![image](missing.png)](README.md)\n")
        with self.assertRaisesRegex(ValueError, "Broken local link.*missing.png"):
            self.check()

    def test_code_and_comments_do_not_create_links_or_fragments(self):
        self.write("README.md", "# Real\n\n```markdown\n[bad](missing.md)\n# Fake\n```\n\n~~~\n[bad](missing-again.md)\n~~~\n\n    [bad](indented.md)\n\n`[bad](inline.md)` and ``[bad](inline-two.md)``\n<!-- [bad](comment.md) -->\n[good](#real)\n")
        self.assertEqual(self.check("code-is-ignored")["checked_local_links"], 1)
        with (self.root / "README.md").open("a", encoding="utf-8") as stream:
            stream.write("[bad](#fake)\n")
        with self.assertRaisesRegex(ValueError, "Broken local fragment"):
            self.check("code-is-not-an-anchor")

    def test_inline_comment_literals_preserve_following_headings_and_links(self):
        self.write("doc/page.md", "# Before\n\n"
                   "The literal `<!--` and ``<!-- ` nested code`` are code.\n"
                   "A multiline span ``<!--\nignored delimiter -->`` stays code.\n\n"
                   "## Focused verification\n\n[actual](../README.md)\n")
        self.write("README.md", "[section](doc/page.md#focused-verification)\n")
        report = self.check("inline-literals")
        self.assertEqual(report["checked_fragments"], 1)
        self.assertEqual(report["checked_local_links"], 2)
        with (self.root / "doc/page.md").open("a", encoding="utf-8") as stream:
            stream.write("[broken](missing-after-code.md)\n")
        with self.assertRaisesRegex(ValueError, "Broken local link.*missing-after-code.md"):
            self.check("following-link-still-checked")

    def test_real_comment_backticks_do_not_hide_the_closer_or_later_content(self):
        self.write("doc/page.md", "# Before\n\n<!-- an unmatched ` inside a comment\n"
                   "[ignored](missing-in-comment.md)\n## Hidden\n-->\n\n"
                   "## Visible\n\nThe `later span` cannot capture the comment closer.\n")
        self.write("README.md", "[visible](doc/page.md#visible)\n")
        self.assertEqual(self.check("real-comment")["checked_fragments"], 1)
        with (self.root / "README.md").open("a", encoding="utf-8") as stream:
            stream.write("[hidden](doc/page.md#hidden)\n")
        with self.assertRaisesRegex(ValueError, "Broken local fragment.*hidden"):
            self.check("comment-heading-is-not-an-anchor")

    def test_balanced_parentheses_escaped_space_and_optional_title(self):
        self.write("doc/a(b).md", "# Target\n")
        self.write("doc/a b.md", "# Other\n")
        self.write("README.md", '[nested](doc/a(b).md#target "Title")\n[escaped](doc/a\\ b.md#other)\n')
        self.assertEqual(self.check()["checked_fragments"], 2)

    def test_external_targets_are_classified_without_network(self):
        self.write("README.md", '[remote](https://example.invalid/absent#missing)\n[email](mailto:nobody@example.invalid)\n[remote](//example.invalid/absent)\n')
        report = self.check()
        self.assertEqual(report["remote_links_not_fetched"], 3)
        self.assertEqual(report["checked_local_links"], 0)

    def test_escape_absolute_file_url_and_encoded_escape_are_rejected(self):
        for index, target in enumerate(("../outside.md", "%2e%2e/outside.md", "/tmp/outside.md", "file:///tmp/outside.md", "a%5Cb.md", "a%00b.md")):
            with self.subTest(target=target):
                self.write("README.md", f"[unsafe]({target})\n")
                with self.assertRaisesRegex(ValueError, "escapes root|Unsafe local link|Absolute local link"):
                    self.check(str(index))

    def test_symlink_target_outside_root_is_rejected(self):
        outside = Path(self.temporary.name) / "outside.md"
        outside.write_text("# Outside\n", encoding="utf-8")
        (self.root / "alias.md").symlink_to(outside)
        self.write("README.md", "[unsafe](alias.md)\n")
        with self.assertRaisesRegex(ValueError, "Local link escapes root"):
            self.check()

    def test_document_source_symlink_outside_root_is_rejected(self):
        outside = Path(self.temporary.name) / "outside.md"
        outside.write_text("# Outside\n", encoding="utf-8")
        (self.root / "doc").mkdir()
        (self.root / "doc/alias.md").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "Documentation source escapes root"):
            self.check()

    def test_historical_verification_markdown_is_not_rescanned(self):
        self.write("verification/old.md", "[historical](formerly-present.md)\n")
        self.assertEqual(self.check()["documents"], ["README.md"])

    def test_unverifiable_binary_fragment_is_rejected(self):
        self.write("examples/image.svg", "<svg/>\n")
        self.write("README.md", "[part](examples/image.svg#missing)\n")
        with self.assertRaisesRegex(ValueError, "Cannot verify local fragment"):
            self.check()

    def test_missing_root_readme_cannot_pass_empty_scope(self):
        (self.root / "README.md").unlink()
        with self.assertRaisesRegex(ValueError, "requires a source root with README"):
            self.check()
