"""Task 16.03: reversible lossless packs on a real state root.

Text, binary and directory evidence round-trip exactly with unchanged
identity and provenance; duplicate content is packed once; a corrupt pack is
never reported as available original evidence; and failures before and after
locator publication are finished or rolled back by recovery without ever
losing an original.
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import IntegrityFailure
from ledgislate.domain.identity import new_id, parse_digest, parse_id
from ledgislate.storage.evidence import (capture_directory, capture_file, capture_message,
                                         directory_manifest, read_capture,
                                         read_capture_metadata)
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import inspect
from ledgislate.storage.publication import _object_path
from ledgislate.storage.representations import (pack_objects, read_object, recover_packs,
                                                representation)
from ledgislate.storage.snapshots import snapshot


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class Crash(Exception):
    pass


class Packing(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate packs ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")
        self.text = capture_message(self.root, cid(1), "a log line\n" * 2000)
        binary = self.base / "blob.bin"
        binary.write_bytes(bytes(range(256)) * 300 + os.urandom(4096))
        self.binary = capture_file(self.root, cid(2), binary)
        folder = self.base / "reports dir"
        (folder / "nested").mkdir(parents=True)
        (folder / "a.xml").write_bytes(b"<testsuite tests='3'/>" * 50)
        (folder / "nested" / "b.txt").write_text("nested report\n")
        self.directory = capture_directory(self.root, cid(3), folder)

    def objects(self, *captures):
        found = []
        for record in captures:
            found.append(record.object)
            if record.kind == "directory":
                manifest = directory_manifest(self.root, record)
                found += [parse_digest(i) for _, kind, _, i, _ in manifest["entries"]
                          if kind == "file"]
        return found

    def originals(self, digests):
        return {d: _object_path(self.root, d).read_bytes() for d in digests}

    def test_text_binary_and_directory_round_trip_with_identity_unchanged(self):
        digests = self.objects(self.text, self.binary, self.directory)
        before = self.originals(digests)
        metadata = [read_capture_metadata(self.root, c) for c in (cid(1), cid(2), cid(3))]
        result = pack_objects(self.root, digests, pack="pack1")
        self.assertEqual(len(result["members"]), len(digests))
        text = next(m for m in result["members"] if m["object"] == str(self.text.object))
        self.assertLess(text["stored"], text["size"])  # Really compressed.
        for digest in digests:
            self.assertEqual(representation(self.root, digest), "packed")
            self.assertFalse(_object_path(self.root, digest).exists())
            self.assertEqual(read_object(self.root, digest), before[digest])  # Exact bytes.
        # Identity and provenance: the capture records are unchanged and verify.
        self.assertEqual([read_capture_metadata(self.root, c) for c in (cid(1), cid(2), cid(3))],
                         metadata)
        for capture in (cid(1), cid(2), cid(3)):
            read_capture(self.root, capture)
            found = inspect(self.root, capture)
            self.assertEqual(found.availability, "owned_original")
        self.assertEqual(snapshot(self.root).problems, ())

    def test_duplicate_content_is_packed_once_and_repacking_is_skipped(self):
        again = capture_message(self.root, cid(4), "a log line\n" * 2000)  # Same bytes.
        self.assertEqual(again.object, self.text.object)
        result = pack_objects(self.root, [self.text.object, again.object], pack="dup")
        self.assertEqual([m["object"] for m in result["members"]], [str(self.text.object)])
        repeat = pack_objects(self.root, [self.text.object], pack="dup2")
        self.assertEqual((repeat["members"], repeat["skipped"]), ([], [str(self.text.object)]))
        for capture in (cid(1), cid(4)):
            read_capture(self.root, capture)

    def test_a_corrupt_pack_is_never_available_original_evidence(self):
        pack_objects(self.root, [self.text.object, self.binary.object], pack="bad")
        locator = json.loads((self.root.path / "objects" / "packed" /
                              f"{self.text.object.hex}.json").read_text())
        pack = self.root.path / "packs" / "bad.pack"
        data = bytearray(pack.read_bytes())
        data[locator["offset"] + locator["length"] // 2] ^= 0xFF  # Inside the text member.
        pack.write_bytes(bytes(data))
        with self.assertRaises(IntegrityFailure):
            read_object(self.root, self.text.object)
        with self.assertRaises(IntegrityFailure):
            read_capture(self.root, cid(1))
        self.assertEqual(inspect(self.root, cid(1)).availability, "corrupt")
        # The other member of the same pack is untouched and still verifies.
        self.assertEqual(inspect(self.root, cid(2)).availability, "owned_original")
        # A truncated pack is corrupt for every member, never "missing" or available.
        pack.write_bytes(b"")
        for capture in (cid(1), cid(2)):
            self.assertEqual(inspect(self.root, capture).availability, "corrupt")

    def crash_at(self, point, digests, pack):
        def checkpoint(name):
            if name == point:
                raise Crash(name)
        with self.assertRaises(Crash):
            pack_objects(self.root, digests, pack=pack, checkpoint=checkpoint)

    def test_failure_before_locator_publication_rolls_back(self):
        digests = self.objects(self.binary)
        before = self.originals(digests)
        self.crash_at("after:pack", digests, "early")
        self.assertTrue((self.root.path / "packs" / "early.pack").exists())
        self.assertEqual({d: representation(self.root, d) for d in digests},
                         dict.fromkeys(digests, "loose"))
        self.assertEqual(recover_packs(self.root), {"finished": [], "rolled_back": ["early"]})
        self.assertFalse((self.root.path / "packs" / "early.pack").exists())
        self.assertEqual(self.originals(digests), before)
        read_capture(self.root, cid(2))

    def test_failures_after_locator_publication_are_finished(self):
        for point, pack, record in (("after:locators", "mid", self.text),
                                    ("after:unlink", "late", self.binary)):
            with self.subTest(point):
                original = _object_path(self.root, record.object).read_bytes()
                self.crash_at(point, [record.object], pack)
                self.assertEqual(read_object(self.root, record.object), original)
                result = recover_packs(self.root)
                self.assertEqual(result, {"finished": [pack], "rolled_back": []})
                self.assertEqual(representation(self.root, record.object), "packed")
                self.assertEqual(read_object(self.root, record.object), original)
                self.assertFalse((self.root.path / "packs" / f"{pack}.intent.json").exists())

    def test_a_dead_writers_temporary_intent_never_drives_recovery(self):
        # 19.04: SIGKILL while advancing the intent leaves a complete temporary
        # holding the next phase. Recovery read it as an intent too, finished the
        # pack (removing the loose originals) and then rolled back the real intent
        # (removing the pack): every copy was lost. In-process exceptions never
        # showed this, because they remove their temporary.
        digests = self.objects(self.binary)
        before = self.originals(digests)
        self.crash_at("after:locators", digests, "dead")
        folder = self.root.path / "packs"
        # Killed while advancing the intent: the real one still says "written"
        # and the complete next phase sits in the dead writer's temporary.
        intent = json.loads((folder / "dead.intent.json").read_text())
        from ledgislate.domain.identity import canonical_json
        (folder / "dead.intent.json").write_bytes(canonical_json({**intent, "phase": "written"}))
        (folder / ".tmp-packintent1234abcd-dead.intent.json").write_bytes(
            canonical_json({**intent, "phase": "located"}))
        (self.root.path / "objects" / "packed" / ".tmp-locator1234abcd-x.json").write_text("{")
        recover_packs(self.root)
        self.assertEqual(self.originals(digests), before)
        for digest in digests:
            read_object(self.root, digest)
        read_capture(self.root, cid(2))
        from ledgislate.storage.integrity import verify
        self.assertTrue(verify(self.root, payloads=True)["ok"])  # Temporaries are ignored.

    def test_a_rollback_never_drops_the_only_copy(self):
        digests = [self.text.object]
        self.crash_at("after:pack", digests, "only")
        _object_path(self.root, self.text.object).unlink()  # As if a loose copy were gone.
        with self.assertRaises(IntegrityFailure):
            recover_packs(self.root)
        self.assertTrue((self.root.path / "packs" / "only.pack").exists())

    def test_a_corrupted_pack_found_during_recovery_keeps_the_originals(self):
        digests = [self.text.object]
        original = _object_path(self.root, self.text.object).read_bytes()
        self.crash_at("after:locators", digests, "sour")
        (self.root.path / "packs" / "sour.pack").write_bytes(b"not zlib at all")
        self.assertEqual(recover_packs(self.root)["rolled_back"], ["sour"])
        self.assertEqual(representation(self.root, self.text.object), "loose")
        self.assertEqual(read_object(self.root, self.text.object), original)
        self.assertEqual(inspect(self.root, cid(1)).availability, "owned_original")


from test_cli_recording import RecordingFixture  # noqa: E402


class PublicBoundary(RecordingFixture):
    def test_packing_recorded_evidence_keeps_the_case_ready_and_the_evidence_original(self):
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "pass-" + gate)
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        from ledgislate.wiring import FileLedger
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        captures = sorted({i.capture for row in case.evidence for i in row.evidence})
        objects = sorted({str(read_capture_metadata(root, parse_id(c, "capture")).object)
                          for c in captures})
        packed = self.cli("retention", "pack", *[a for o in objects for a in ("--object", o)],
                          "--request-id", "pack-evidence")["result"]
        self.assertEqual(sorted(m["object"] for m in packed["members"]), objects)
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        rows = self.cli("evidence", *self.here())["result"]
        self.assertIn("owned_original", json.dumps(rows))
        self.assertEqual(self.cli("retention", "recover-packs")["result"],
                         {"finished": [], "rolled_back": []})


if __name__ == "__main__":
    unittest.main()
