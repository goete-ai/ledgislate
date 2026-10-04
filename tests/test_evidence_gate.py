"""G04.1 integration: capture, publish, inspect, withdraw and reclaim evidence.

One scenario uses every evidence service on a real store, including a real
concurrent capture and an interrupted stream, and checks exact identities.
"""

import errno
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ledgislate.domain.catalogue import EvidencePolicy
from ledgislate.domain.errors import InvalidRequest, StorageFailure
from ledgislate.domain.identity import digest_bytes, new_id
from ledgislate.domain.provenance import (admissible, import_report, issue_execution_receipt,
                                          Origin, origin_from_request)
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.evidence import (capture_directory, capture_file, capture_message,
                                         capture_stream)
from ledgislate.storage.files import create_root
from ledgislate.storage.inspection import inspect, record_derivation, withdraw
from ledgislate.storage.lifetimes import bind, handle, hold, reclaim, verify_binding
from ledgislate.storage.publication import Batch, publish
from ledgislate.storage.references import add_reference, require
from ledgislate.storage.snapshots import snapshot

NOW = 2_000_000_000.0


def cid(number):
    return new_id("capture", number.to_bytes(16, "big"))


class EvidenceSequence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-g04-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = create_root(self.base / "state")

    def test_evidence_lifecycle(self):
        # Capture a message, a stream, a file and a directory with exact identities.
        message = capture_message(self.root, cid(1), "Reviewed the diff: no issues.")
        parts = [b"stdout line 1\n"]
        stream = capture_stream(self.root, cid(2), lambda size: parts.pop() if parts else b"")
        report = self.base / "junit.xml"
        report.write_bytes(b"<testsuite tests='2' failures='0'/>")
        captured = capture_file(self.root, cid(3), report)
        logs = self.base / "logs"
        (logs / "unit").mkdir(parents=True)
        (logs / "unit" / "a.log").write_bytes(b"a ok\n")
        (logs / "empty").mkdir()
        directory = capture_directory(self.root, cid(4), logs)
        self.assertEqual(captured.object, digest_bytes(b"<testsuite tests='2' failures='0'/>"))
        self.assertEqual(message.object, digest_bytes("Reviewed the diff: no issues.".encode()))
        self.assertEqual(stream.size, 14)

        # A concurrent capture of identical bytes shares the blob, not the attachment.
        threads = [threading.Thread(target=capture_message, args=(self.root, cid(n), "shared"))
                   for n in (5, 6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(handle(self.root, cid(5)).blob, handle(self.root, cid(6)).blob)

        # An interrupted stream captures nothing.
        def broken(size, parts=[b"partial"]):
            if parts:
                return parts.pop()
            raise OSError(errno.EIO, "Input/output error")

        with self.assertRaises(StorageFailure):
            capture_stream(self.root, cid(7), broken)
        self.assertEqual(inspect(self.root, cid(3)).availability, "owned_original")

        # Preview binding, hold, and publication reference exact content.
        binding = bind(tuple(handle(self.root, cid(n)) for n in (1, 3, 4)))
        report.write_bytes(b"<testsuite tests='2' failures='2'/>")
        verify_binding(self.root, binding)
        hold(self.root, cid(100), binding, expires=NOW + 60)
        record = Record("result", "result-1", {"gate": "test/unit", "outcome": "passed"},
                        tuple(RecordRef("object", str(o), o) for o in binding.objects))
        publish(self.root, Batch(Envelope(1, new_id("operation", bytes(16)), digest_bytes(b"r"),
                                          new_id("generation", bytes(16)), None, None,
                                          (record,))))
        self.assertTrue(snapshot(self.root).coherent)

        # Provenance: an import of today keeps its own run; execution needs a receipt.
        imported = import_report((("run", "ci-41"), ("candidate", "cand-1"), ("epoch", "0")),
                                 origin_from_request({"kind": "imported_report",
                                                      "attached_at": "2026-10-03"}))
        self.assertTrue(admissible(EvidencePolicy(("file",)), "file", imported,
                                   candidate_id="cand-1", epoch=0)[0])
        self.assertFalse(admissible(EvidencePolicy(("execution",)), "file", imported,
                                    candidate_id="cand-1", epoch=0)[0])
        with self.assertRaises(InvalidRequest):
            origin_from_request({"kind": "captured_execution"})
        executed = Origin("captured_execution", claimed_run="r", claimed_candidate="cand-1",
                          claimed_epoch=0, execution=issue_execution_receipt("r", "cand-1", 0))
        self.assertTrue(admissible(EvidencePolicy(("execution",)), "file", executed,
                                   candidate_id="cand-1", epoch=0)[0])

        # References are external and cannot meet a retained-evidence requirement.
        add_reference(self.root, cid(8), str(report))
        with self.assertRaisesRegex(InvalidRequest, "requires retained evidence"):
            require(self.root, cid(8), retained=True)
        self.assertEqual(require(self.root, cid(3), retained=True).ownership, "owned")

        # Withdrawal and derivation are reported distinctly and never substituted.
        capture_message(self.root, cid(9), "summary: 2 passed")
        record_derivation(self.root, cid(9), cid(3), transformation="summarize", lossy=True)
        withdraw(self.root, cid(1), "review was of a different diff")
        self.assertEqual(inspect(self.root, cid(1)).availability, "withdrawn")
        self.assertEqual(inspect(self.root, cid(3)).derivatives, (str(cid(9)),))
        self.assertEqual(inspect(self.root, cid(9)).derived_from, str(cid(3)))

        # Reclamation keeps everything published or held and removes abandoned bytes.
        for folder in ("staging", "objects/sha256"):
            for name in os.listdir(self.root.path / folder):
                os.utime(self.root.path / folder / name, (NOW - 7200, NOW - 7200))
        result = reclaim(self.root, now=NOW + 120)
        published = set(binding.objects)
        remaining = {name for name in os.listdir(self.root.path / "objects" / "sha256")}
        self.assertTrue({o.hex for o in published} <= remaining)
        self.assertIn(digest_bytes(b"shared"), result.deleted_objects)
        self.assertEqual(inspect(self.root, cid(3)).availability, "owned_original")
        self.assertEqual(hashlib.sha256((self.root.path / "objects" / "sha256" /
                                         captured.object.hex).read_bytes()).hexdigest(),
                         captured.object.hex)


if __name__ == "__main__":
    unittest.main()
