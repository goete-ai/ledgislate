"""Real temporary-file checks for task 01.01's explicit catalogue writer."""

from dataclasses import replace
import errno
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from ledgislate.adapters.files import catalogue as files
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.services.catalogue import CatalogueEdit, propose_edit


SOURCE = (
    "# Authored catalogue\r\n\r\n"
    "Unrelated café text and bytes.\r\n\r\n"
    "- [ ] **test/unit — Unit checks**\r\n"
    '<!-- gate: {"id":"test/unit","required":true} -->\r\n\r\n'
    "Run the complete unit suite.\r\n\r\n"
    "- [x] **review/diff — Review the patch**\r\n"
    '<!-- gate: {"id":"review/diff"} -->\r\n\r\n'
    "Read every changed line.\r\n\r\n"
    "## Unrelated prose\r\n\r\n"
    "```markdown\r\n<!-- gate: deliberately malformed example -->\r\n```\r\n"
).encode("utf-8")


class CatalogueFiles(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="ledgislate-catalogue-")
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.path = self.directory / "GATES.md"
        self.path.write_bytes(SOURCE)
        self.path.chmod(0o640)

    def edit(self, source=SOURCE):
        return propose_edit(source, "gate", "test/unit", title="Check units ✓")

    def assert_original(self, mode=0o640):
        self.assertEqual(self.path.read_bytes(), SOURCE)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), mode)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_capture_retains_exact_bytes_mode_identity_and_parsed_definitions(self):
        captured = files.read_catalogue(self.path)
        self.assertEqual(captured.path, self.path.absolute())
        self.assertEqual(captured.document.source, SOURCE)
        self.assertEqual(captured.mode, 0o640)
        self.assertEqual(captured.identity.inode, self.path.stat().st_ino)
        self.assertEqual(tuple(gate.id for gate in captured.document.gates),
                         ("test/unit", "review/diff"))

    def test_atomic_edit_preserves_unrelated_bytes_and_mode(self):
        for mode in (0o640, 0o750):
            with self.subTest(mode=oct(mode)):
                self.path.write_bytes(SOURCE)
                self.path.chmod(mode)
                captured = files.read_catalogue(self.path)
                result = files.write_catalogue(captured, self.edit())
                expected = SOURCE.replace(b"Unit checks", "Check units ✓".encode("utf-8"), 1)
                self.assertEqual(self.path.read_bytes(), expected)
                self.assertEqual(result.document.source, expected)
                self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), mode)
                self.assertEqual(result.mode, mode)
                self.assertNotEqual(result.identity.inode, captured.identity.inode)
                self.assertEqual(result, files.read_catalogue(self.path))
                self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_published_capture_can_be_edited_again(self):
        first = files.write_catalogue(files.read_catalogue(self.path), self.edit())
        edit = propose_edit(first.document.source, "gate", "review/diff", title="Review everything")
        second = files.write_catalogue(first, edit)
        self.assertEqual(second, files.read_catalogue(self.path))
        self.assertEqual(second.document.gates[1].title, "Review everything")

    def test_noop_creates_nothing_and_preserves_inode_times_and_mode(self):
        captured = files.read_catalogue(self.path)
        before = self.path.stat()
        edit = propose_edit(SOURCE, "gate", "test/unit")
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            result = files.write_catalogue(captured, edit)
        after = self.path.stat()
        self.assertEqual(result, captured)
        self.assertEqual((after.st_ino, after.st_mtime_ns, after.st_ctime_ns, after.st_mode),
                         (before.st_ino, before.st_mtime_ns, before.st_ctime_ns, before.st_mode))
        self.assert_original()

    def test_invalid_complete_replacement_is_rejected_before_any_temporary_file(self):
        captured = files.read_catalogue(self.path)
        invalid = replace(captured.document, source=SOURCE + b'\n<!-- gate: {"id": -->\n')
        edit = CatalogueEdit(captured.document, invalid)
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(InvalidRequest):
                files.write_catalogue(captured, edit)
        self.assert_original()

    def test_invalid_complete_original_is_rejected_before_any_temporary_file(self):
        captured = files.read_catalogue(self.path)
        invalid = replace(captured.document, source=b'<!-- gate: broken -->\n')
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(InvalidRequest):
                files.write_catalogue(captured, CatalogueEdit(invalid, captured.document))
        self.assert_original()

    def test_edit_based_on_different_document_is_rejected_without_writes(self):
        captured = files.read_catalogue(self.path)
        different = SOURCE.replace(b"Unrelated", b"Different")
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(Conflict):
                files.write_catalogue(captured, self.edit(different))
        self.assert_original()

    def test_stale_bytes_are_preserved_and_conflict_creates_no_temporary_file(self):
        captured = files.read_catalogue(self.path)
        changed = SOURCE + b"Another author's prose.\r\n"
        self.path.write_bytes(changed)
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(Conflict):
                files.write_catalogue(captured, self.edit())
        self.assertEqual(self.path.read_bytes(), changed)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_stale_permissions_are_preserved_and_conflict_creates_no_temporary_file(self):
        captured = files.read_catalogue(self.path)
        self.path.chmod(0o600)
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(Conflict):
                files.write_catalogue(captured, self.edit())
        self.assert_original(mode=0o600)

    def test_replaced_inode_with_identical_bytes_and_mode_is_a_conflict(self):
        captured = files.read_catalogue(self.path)
        replacement = self.directory / "replacement.md"
        replacement.write_bytes(SOURCE)
        replacement.chmod(0o640)
        os.replace(replacement, self.path)
        with patch.object(files.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary file")):
            with self.assertRaises(Conflict):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_noop_still_checks_for_stale_capture(self):
        captured = files.read_catalogue(self.path)
        self.path.chmod(0o600)
        with self.assertRaises(Conflict):
            files.write_catalogue(captured, CatalogueEdit(captured.document, captured.document))
        self.assert_original(mode=0o600)

    def test_symlink_read_is_rejected_without_modifying_target(self):
        linked = self.directory / "linked.md"
        linked.symlink_to(self.path)
        with self.assertRaises(InvalidRequest):
            files.read_catalogue(linked)
        self.assertEqual(self.path.read_bytes(), SOURCE)
        self.assertTrue(linked.is_symlink())

    def test_symlink_replacement_after_capture_conflicts_without_following_it(self):
        captured = files.read_catalogue(self.path)
        target = self.directory / "target.md"
        self.path.rename(target)
        self.path.symlink_to(target)
        with self.assertRaises(Conflict):
            files.write_catalogue(captured, self.edit())
        self.assertEqual(target.read_bytes(), SOURCE)
        self.assertTrue(self.path.is_symlink())

    def test_hardlink_read_is_rejected_without_changing_either_name(self):
        linked = self.directory / "hardlinked.md"
        os.link(self.path, linked)
        with self.assertRaises(InvalidRequest):
            files.read_catalogue(self.path)
        self.assertEqual(linked.read_bytes(), SOURCE)
        self.assertEqual(self.path.read_bytes(), SOURCE)

    def test_directory_and_missing_file_are_rejected(self):
        for path in (self.directory, self.directory / "missing.md"):
            with self.subTest(path=path.name), self.assertRaises(InvalidRequest):
                files.read_catalogue(path)
        self.assert_original()

    def test_special_permission_bits_are_rejected_without_clearing_them(self):
        self.path.chmod(0o1640)
        with self.assertRaises(InvalidRequest):
            files.read_catalogue(self.path)
        self.assert_original(mode=0o1640)

    def test_detected_extended_attributes_are_rejected(self):
        with patch.object(files.os, "listxattr", return_value=["user.catalogue"], create=True):
            with self.assertRaises(InvalidRequest):
                files.read_catalogue(self.path)
        self.assert_original()

    def test_filesystem_without_extended_attributes_can_be_read(self):
        with patch.object(files.os, "listxattr", side_effect=OSError(errno.ENOTSUP, "unsupported"), create=True):
            self.assertEqual(files.read_catalogue(self.path).document.source, SOURCE)

    def test_attribute_inspection_errors_are_not_treated_as_absence(self):
        with patch.object(files.os, "listxattr", side_effect=PermissionError("attribute inspection denied"), create=True):
            with self.assertRaises(InvalidRequest):
                files.read_catalogue(self.path)
        self.assert_original()

    def test_attributes_on_only_prepared_file_prevent_replacement(self):
        captured = files.read_catalogue(self.path)

        def attributes_for_prepared_file(descriptor):
            if os.fstat(descriptor).st_ino != captured.identity.inode:
                return ["user.inherited-policy"]
            return []

        with patch.object(files.os, "listxattr", side_effect=attributes_for_prepared_file, create=True):
            with self.assertRaisesRegex(InvalidRequest, "extended attributes are unsupported"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_flush_failure_cleans_temporary_file_and_keeps_original(self):
        captured = files.read_catalogue(self.path)
        with patch.object(files.os, "fsync", side_effect=OSError("injected flush failure")):
            with self.assertRaisesRegex(InvalidRequest, "injected flush failure"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_replace_failure_cleans_temporary_file_and_keeps_original(self):
        captured = files.read_catalogue(self.path)
        with patch.object(files.os, "replace", side_effect=OSError("injected replace failure")):
            with self.assertRaisesRegex(InvalidRequest, "injected replace failure"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_write_failure_cleans_temporary_file_and_keeps_original(self):
        captured = files.read_catalogue(self.path)
        original_fdopen = files.os.fdopen

        class FailedWriter:
            def __init__(self, descriptor):
                self.stream = original_fdopen(descriptor, "wb")

            def __enter__(self):
                return self

            def __exit__(self, *unused):
                self.stream.close()

            def write(self, source):
                self.stream.write(source[:8])
                raise OSError("injected partial write failure")

        def fail_writes(descriptor, mode):
            return FailedWriter(descriptor) if mode == "wb" else original_fdopen(descriptor, mode)

        with patch.object(files.os, "fdopen", side_effect=fail_writes):
            with self.assertRaisesRegex(InvalidRequest, "injected partial write failure"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_unsupported_mode_preservation_never_replaces_original(self):
        captured = files.read_catalogue(self.path)
        with patch.object(files.os, "fchmod", return_value=None, create=True):
            with self.assertRaisesRegex(InvalidRequest, "could not be preserved"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_temporary_open_failure_cleans_temporary_file_and_descriptor(self):
        captured = files.read_catalogue(self.path)
        original_fdopen = files.os.fdopen

        def fail_write_open(descriptor, mode):
            if mode == "wb":
                raise OSError("injected write-open failure")
            return original_fdopen(descriptor, mode)

        with patch.object(files.os, "fdopen", side_effect=fail_write_open):
            with self.assertRaisesRegex(InvalidRequest, "injected write-open failure"):
                files.write_catalogue(captured, self.edit())
        self.assert_original()

    def test_change_during_preparation_is_preserved_and_temporary_file_removed(self):
        captured = files.read_catalogue(self.path)
        check = files._assert_current
        calls = []
        changed = SOURCE + b"Concurrent prose.\r\n"

        def change_before_second_check(snapshot):
            calls.append(snapshot)
            if len(calls) == 2:
                self.path.write_bytes(changed)
            return check(snapshot)

        with patch.object(files, "_assert_current", side_effect=change_before_second_check):
            with self.assertRaises(Conflict):
                files.write_catalogue(captured, self.edit())
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.path.read_bytes(), changed)
        self.assertEqual(set(self.directory.iterdir()), {self.path})

    def test_malformed_request_objects_are_rejected_without_writes(self):
        captured = files.read_catalogue(self.path)
        edit = self.edit()
        for snapshot, request in ((None, edit), (captured, None),
                                  (replace(captured, path=Path("relative.md")), edit),
                                  (captured, CatalogueEdit(None, captured.document))):
            with self.subTest(snapshot=snapshot, request=request), self.assertRaises(InvalidRequest):
                files.write_catalogue(snapshot, request)
        self.assert_original()


if __name__ == "__main__":
    unittest.main()
