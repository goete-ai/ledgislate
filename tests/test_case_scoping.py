"""One-case operations load only the cases they need (30.08)."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.api.v1 import Ledger
from ledgislate.domain.cases import CaseBook, LazyCaseBook, open_case
from ledgislate.domain.errors import IntegrityFailure
from ledgislate.domain.identity import canonical_json, new_id, parse_id
from ledgislate.storage import cases as stored
from ledgislate.storage.case_index import FOLDER
from ledgislate.storage.publication import _manifest, read_root
from test_storage_performance import Counted, PerformanceFixture


def opens(counts):
    return counts.get("projections", 0)


class Scoping(PerformanceFixture):
    def setUp(self):
        super().setUp()
        ledger, root = self.ledger()
        # The measured case's qualification before any result: a fresh one to copy.
        self.fresh = ledger.load_cases(root).get(parse_id(self.case, "qualification")) \
            .qualification

    def bulk(self, count, context="none:bulk"):
        """Open `count` more cases in one publication, none of them selected."""
        ledger, root = self.ledger()
        fresh = self.fresh

        def change(book):
            for number in range(count):
                case_id = new_id("qualification",
                                 (zlib.crc32(context.encode()) % 1000 * 10000 + number + 7).to_bytes(16, "big"))
                book = open_case(book, replace(fresh, id=str(case_id)), context, select=False,
                                 case_id=case_id)
            return book

        ledger.transact(root, new_id("operation", context.encode().ljust(16, b"\0")[:16]),
                        canonical_json({"bulk": count, "context": context}), change)

    def full(self):
        """The current generation decoded in full, the way every read worked before."""
        ledger, root = self.ledger()
        pointer = read_root(root)
        return stored._book(root, _manifest(root, pointer, stored._OS))

    def coherent(self):
        """The lazy book, its index and its listing agree with a full decode."""
        ledger, root = self.ledger()
        stored._DECODED.clear()
        lazy, full = ledger.load_cases(root), self.full()
        self.assertIsInstance(lazy, LazyCaseBook)
        self.assertEqual(lazy, full)
        self.assertEqual(lazy.selected, full.selected)
        for context in {c.context for c in full.cases}:
            self.assertEqual(lazy.current(context), full.current(context), context)
            for archived in (False, True):
                self.assertEqual(lazy.history(context, archived=archived),
                                 full.history(context, archived=archived))
                self.assertEqual(lazy.summaries(context, archived=archived),
                                 CaseBook.summaries(full, context, archived=archived))
        self.assertEqual(lazy.summaries(), CaseBook.summaries(full))
        # The writer stored this generation's index, matching the projections.
        generation = str(read_root(root).generation)
        self.assertTrue((self.state / FOLDER / f"{generation}.json").exists())

    def measured(self):
        rows = {
            "status": opens(self.work("status", *self.here())),
            "status --qualification": opens(self.work("status", "--qualification", self.case)),
            "check": opens(self.work("check", *self.here(), expect=1)),
            "evidence": opens(self.work("evidence", *self.here())),
            "done": opens(self.work("done", *self.here(), "--gate", "test/unit", "--message",
                                    "m", "--request-id", f"done-{len(self.seen)}")),
        }
        api = Ledger.open(str(self.state))
        with Counted(self.state) as counts:
            snapshot = api.qualification(self.case).snapshot()
        rows["api snapshot"] = opens(counts)
        with Counted(self.state) as counts:
            api.batch(request_id=f"api-{len(self.seen)}",
                      expected={self.case: snapshot.revision}).record(
                qualification=self.case, gate="review/diff", outcome="passed",
                messages=["api"]).apply()
        rows["api batch"] = opens(counts)
        self.seen.append(rows)
        return rows

    def test_one_case_work_does_not_grow_with_the_root(self):
        self.seen = []
        alone = self.measured()
        self.bulk(119)
        among_120 = self.measured()
        self.bulk(880, context="none:more")
        among_1000 = self.measured()
        self.assertEqual(alone, among_120)
        self.assertEqual(alone, among_1000)
        self.assertTrue(all(count <= 3 for count in alone.values()), alone)
        self.coherent()
        # A listing reads the index, not every case.
        self.assertEqual(opens(self.work("cases")), 0)

    def test_workflows_stay_coherent_with_a_full_decode(self):
        ledger, root = self.ledger()
        self.coherent()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "ok",
                 "--request-id", "r1")
        other = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                         "--request-id", "other")["result"]["qualification"]
        self.coherent()
        self.cli("select", *self.here(), "--qualification", other, "--request-id", "sel")
        self.coherent()
        self.cli("select", *self.here(), "--qualification", self.case, "--request-id", "back")
        self.cli("close", "--qualification", other, "--reason", "not needed",
                 "--request-id", "close")
        self.coherent()
        # A successor of a closed case adopts what still holds.
        successor = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                             other, "--request-id", "successor")["result"]["qualification"]
        self.coherent()
        # One batch over two cases, then a reset.
        api = Ledger.open(str(self.state))
        first, second = (api.qualification(q).snapshot() for q in (self.case, successor))
        api.batch(request_id="two", expected={self.case: first.revision,
                                              successor: second.revision}) \
            .record(qualification=self.case, gate="test/unit", outcome="passed",
                    messages=["a"]) \
            .record(qualification=successor, gate="test/unit", outcome="failed",
                    messages=["b"]).apply()
        self.coherent()
        snapshot = api.qualification(self.case).snapshot()
        api.batch(request_id="reset", expected={self.case: snapshot.revision}).reset(
            qualification=self.case, gates=["test/unit"], reason="again").apply()
        self.coherent()

    def test_a_damaged_unrelated_projection_does_not_block_one_case(self):
        self.bulk(3, context="none:others")
        ledger, root = self.ledger()
        pointer = read_root(root)
        projections = _manifest(root, pointer, stored._OS)["projections"]
        unrelated = next(name for name in projections if name != self.case)
        path = self.state / "projections" / (projections[unrelated].split(":", 1)[1] + ".json")
        path.chmod(0o600)
        path.write_bytes(path.read_bytes().replace(b'"open"', b'"OPEN"', 1))
        stored._DECODED.clear()
        # The named case and the repository's current case still work.
        self.cli("status", "--qualification", self.case)
        self.cli("status", *self.here())
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "still",
                 "--request-id", "after-damage")
        # Anything that decodes every case refuses, as before; the listing reads
        # the writer's index, whose facts came from the verified projection.
        with self.assertRaises(IntegrityFailure):
            ledger.load_cases(root).cases
        listed = {row["id"] for row in self.cli("cases")["result"]["cases"]}
        self.assertIn(unrelated, listed)
        # The case's own damage is still refused.
        own = self.state / "projections" / (_manifest(root, read_root(root), stored._OS)
                                             ["projections"][self.case].split(":", 1)[1]
                                             + ".json")
        own.chmod(0o600)
        own.write_bytes(own.read_bytes().replace(b'"open"', b'"OPEN"', 1))
        stored._DECODED.clear()
        self.assertEqual(self.cli("status", "--qualification", self.case, expect=3)
                         ["error"]["code"], "integrity_failure")

    def test_reads_never_write_the_index(self):
        ledger, root = self.ledger()
        for path in (self.state / FOLDER).iterdir():
            path.unlink()
        before = sorted(p.name for p in self.state.rglob("*"))
        self.cli("status", *self.here())
        self.cli("cases")
        self.assertEqual(sorted(p.name for p in self.state.rglob("*")), before)
        # Without a stored index a context lookup still answers correctly.
        stored._DECODED.clear()
        self.assertEqual(ledger.load_cases(root).current(self.full().cases[0].context),
                         self.full().current(self.full().cases[0].context))


if __name__ == "__main__":
    unittest.main()
