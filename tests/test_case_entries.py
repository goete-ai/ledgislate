"""Case history as immutable entries with a compact current record (31.01).

At storage format ENTRIES a case is a schema-2 current record over batches of
history entries, a log and a row map. These tests hold, on real state roots:

- the current record and the bytes one result writes do not grow with the
  case's history, while the schema-1 projection does;
- every case decodes to exactly its schema-1 value (the full-decode oracle);
- a lookup by ID reads one row-map path and one batch;
- a row replaced in place names its exact previous version;
- a publication killed at any point recovers to the uninterrupted outcome;
- damage is refused for the case it reaches; reads write nothing;
- format-1 roots are unchanged, and format 2 is refused until 31.02 admits it.

`tests/case_entries_oracle.py` runs the other suites with every root at
format ENTRIES and checks every write against the same oracle.
"""

from dataclasses import replace
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import LazyCaseBook
from ledgislate.domain.errors import IntegrityFailure
from ledgislate.domain.identity import TypedID, canonical_json, parse_canonical, parse_id
from ledgislate.storage import case_entries, cases as stored, format as formats
from ledgislate.storage.files import admit_root
from ledgislate.storage.publication import _manifest, read_root
from ledgislate.wiring import main
from ledgislate.storage.recovery import recover
from test_execution_runner import ExecutionFixture
from test_storage_performance import PerformanceFixture


def history_bytes(state: Path) -> int:
    folder = state / "history"
    return sum(p.stat().st_size for p in folder.rglob("*.json")) if folder.is_dir() else 0


def projection_bytes(state: Path) -> int:
    return sum(p.stat().st_size for p in (state / "projections").iterdir())


class Fault(Exception):
    pass


class Entries(PerformanceFixture):
    """A recording fixture whose root is at storage format ENTRIES."""

    def setUp(self):
        super().setUp()
        admitted = mock.patch.object(formats, "CURRENT", formats.ENTRIES)
        admitted.start()
        self.addCleanup(admitted.stop)
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        self.root = admit_root(self.state)

    def any(self, *argv):
        """Run a command whatever its exit status: (status, JSON output)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"])
        return status, json.loads(out.getvalue() or err.getvalue())

    def record(self, root=None) -> dict:
        root = root or self.root
        manifest = _manifest(root, read_root(root), stored._OS)
        digest = manifest["projections"][self.case].split(":", 1)[1]
        return parse_canonical((root.path / "projections" / f"{digest}.json").read_bytes())

    def case_value(self) -> dict:
        stored._DECODED.clear()
        case = stored.load_cases(self.root).get(parse_id(self.case, "qualification"))
        contexts = [c for c, cid in stored.load_cases(self.root).selected if str(cid) == self.case]
        return parse_canonical(stored._encode_case(case, tuple(contexts)))

    def oracle(self) -> None:
        self.assertEqual(case_entries.rebuild(case_entries.Files(self.root), self.record()),
                         self.case_value())


class Layout(Entries):
    def test_the_current_record_and_one_write_do_not_grow_with_history(self):
        rows = {}
        done = 0
        for target in (10, 40):
            self.history(target - 1 - done, start=done)
            before = history_bytes(self.state) + projection_bytes(self.state)
            self.history(1, start=target - 1)
            done = target
            record = self.record()
            rows[target] = {"record": len(canonical_json(record)),
                            "written": history_bytes(self.state) + projection_bytes(self.state)
                            - before,
                            "schema_1": len(canonical_json(self.case_value()))}
            self.assertEqual(record["schema"], 2)
        self.oracle()
        # Constant record (the counts may gain a digit); a write grows at most with
        # the depth of the log and row map; the schema-1 projection grows per result.
        self.assertLessEqual(abs(rows[40]["record"] - rows[10]["record"]), 8, rows)
        self.assertLess(rows[40]["written"], 2 * rows[10]["written"], rows)
        self.assertGreater(rows[40]["schema_1"], rows[10]["schema_1"] + 30 * 1500, rows)
        self.assertLess(rows[40]["written"], rows[40]["schema_1"] / 4, rows)

    def test_every_case_decodes_as_its_schema_1_value(self):
        self.history(3)
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "unit",
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "review/diff", "--reason", "again",
                 "--request-id", "reset")
        self.history(2, start=3)
        self.oracle()
        files = case_entries.Files(self.root)
        self.assertEqual(case_entries.rebuild(files, self.record())["qualification"]["results"],
                         self.case_value()["qualification"]["results"])

    def test_a_lookup_by_id_reads_one_map_path_and_one_batch(self):
        self.history(40)
        value, record = self.case_value(), self.record()
        for ticket in (value["tickets"][0], value["tickets"][-1]):
            key = case_entries.identity("tickets", ticket)
            files = case_entries.Files(self.root)
            self.assertEqual(case_entries.find(files, record, "tickets", key), ticket)
            depth, digest = 0, record["map"]
            probe = case_entries.Files(self.root)
            while digest is not None:
                node = probe.get(digest, "map")
                depth += 1
                if "children" not in node:
                    break
                digest = node["children"].get(case_entries._hashed(f"tickets:{key}")[depth - 1])
            self.assertEqual(files.reads, depth + 1)  # The map path, then one batch.
        self.assertIsNone(case_entries.find(case_entries.Files(self.root), record, "tickets",
                                            "tkt_" + "0" * 32))

    def test_a_replaced_row_names_its_exact_previous_version(self):
        self.history(5)
        value, record = self.case_value(), self.record()
        files = case_entries.Files(self.root)
        changed = json.loads(json.dumps(value))
        changed["tickets"][2]["gate"] = "test/unit"
        after = parse_canonical(case_entries.encode(files, changed, value, record))
        self.assertEqual(after["collections"]["tickets"], record["collections"]["tickets"])
        batch = files.get(after["log"][0] if after["log"][1] == 1 else
                          case_entries.log_items(files, after["log"])[-1], "batch")
        (entry,) = batch["entries"]
        key = case_entries.identity("tickets", value["tickets"][2])
        self.assertEqual(entry[:3], ["tickets", 0, 2])
        self.assertEqual(entry[4], case_entries.map_get(files, record["map"], f"tickets:{key}"))
        self.assertEqual(case_entries.rebuild(files, after), changed)
        # A removal is not a replacement: the collection is rewritten under a new epoch.
        removed = json.loads(json.dumps(changed))
        del removed["attempts"][1]
        later = parse_canonical(case_entries.encode(files, removed, changed, after))
        self.assertEqual(later["collections"]["attempts"],
                         [after["collections"]["attempts"][0] + 1, len(removed["attempts"])])
        self.assertEqual(case_entries.rebuild(files, later), removed)

    def test_reads_write_nothing_and_damage_is_refused_for_that_case(self):
        self.history(3)
        before = sorted(p.relative_to(self.state).as_posix() for p in self.state.rglob("*"))
        self.any("check", *self.here())
        self.any("history", *self.here())
        self.assertEqual(sorted(p.relative_to(self.state).as_posix()
                                for p in self.state.rglob("*")), before)
        files = case_entries.Files(self.root)
        batch = case_entries.log_items(files, self.record()["log"])[0]
        path = case_entries.path_of(self.root, batch)
        os.chmod(path, 0o600)
        path.write_bytes(path.read_bytes().replace(b"result", b"RESULT", 1))
        stored._DECODED.clear()
        with self.assertRaisesRegex(IntegrityFailure, "corrupt history file"):
            stored.load_cases(self.root).get(parse_id(self.case, "qualification"))

    def test_earlier_schema_1_generations_stay_readable_and_replays_are_lazy(self):
        first = read_root(self.root)  # Published before the root reached format 2.
        earlier = stored._load_cases_at(self.root, first).get(parse_id(self.case, "qualification"))
        self.history(2)
        self.assertEqual(self.record()["schema"], 2)
        stored._DECODED.clear()
        again = stored._load_cases_at(self.root, first)
        self.assertIsInstance(again, LazyCaseBook)
        self.assertEqual(again.source._cases, {})  # Nothing decoded until asked.
        self.assertEqual(again.get(parse_id(self.case, "qualification")), earlier)


class CurrentState(Entries):
    """`check` reads a schema-2 case without its history (31.08)."""

    def full_check(self):
        """`check` with every view replaced by the whole case: the oracle."""
        with mock.patch.object(stored.StoredCases, "view", stored.StoredCases.load):
            stored._DECODED.clear()
            return self.any("check", *self.here())

    def test_check_reads_the_same_files_however_long_the_history(self):
        counts = {}
        done = 0
        for target in (5, 30):
            self.history(target - done, start=done)
            done = target
            counts[target] = self.work("check", *self.here(), expect=1)
        self.assertEqual(counts[5], counts[30])
        self.assertLessEqual(counts[30]["history"], 4, counts)
        with mock.patch.object(stored.StoredCases, "view", stored.StoredCases.load):
            whole = self.work("check", *self.here(), expect=1)
        self.assertGreater(whole["history"], 30, whole)  # Every batch, without 31.08.

    def test_check_output_equals_the_whole_cases(self):
        self.history(3)
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "unit",
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "review/diff", "--reason", "again",
                 "--request-id", "reset")
        for step in range(3):
            stored._DECODED.clear()
            self.assertEqual(self.any("check", *self.here()), self.full_check(), step)
            self.history(1, start=10 + step)

    def test_the_partial_case_holds_only_current_rows(self):
        self.history(12)
        stored._DECODED.clear()
        book = stored.load_cases(self.root)
        case_id = parse_id(self.case, "qualification")
        part, whole = book.view(case_id), book.get(case_id)
        self.assertEqual(len(whole.tickets), 12)
        self.assertEqual((len(part.tickets), len(part.qualification.results), len(part.evidence)),
                         (0, 1, 1))
        self.assertEqual(part.qualification.gates, whole.qualification.gates)


class StatusState(ExecutionFixture):
    """`status` reads current state and kept derivations, not history (31.09).

    Executions are published as literal finished records, as the historical
    format tests do, so no process runs: an untimed run is an excluded one.
    """

    def setUp(self):
        super().setUp()
        admitted = mock.patch.object(formats, "CURRENT", formats.ENTRIES)
        admitted.start()
        self.addCleanup(admitted.stop)
        (self.root.path / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        _, self.candidate = self.snapshot()
        self.case_id, _ = self.open(self.candidate)

    def finished_run(self):
        from ledgislate.domain.executions import ExecutionRun, claim_execution, finish_execution
        from ledgislate.domain.identity import digest_bytes
        from ledgislate.domain.provenance import issue_execution_receipt
        from ledgislate.domain.tickets import issue_ticket
        from ledgislate.adapters.files.execution import CandidateExecutionSource
        from ledgislate.execution import runner
        ticket_id = self.fresh_id("ticket")
        book = self.publish(lambda b: issue_ticket(b, self.case_id, "check", ticket_id=ticket_id,
                                                   request=str(digest_bytes(canonical_json({
                                                       "ticket": str(ticket_id)}))))[0])
        ticket = next(t for t in book.get(self.case_id).tickets if t.id == ticket_id)
        command, destination = self.script("raise AssertionError('never run')"), self.destination()
        inputs = CandidateExecutionSource(self.root).prepare(self.candidate, destination)
        request = canonical_json({"ticket": str(ticket.id), "fixture": "status"})
        started = ExecutionRun(ticket, command, str(digest_bytes(request)), inputs, 1)
        stored.transact(self.root, runner._operation(ticket.id, "claim"), request,
                        lambda b: claim_execution(b, self.case_id, started))
        receipt = issue_execution_receipt(str(ticket.id), ticket.candidate, ticket.epoch,
                                          (("request", started.request), ("runner", "1")))
        finished = replace(started, state="finished", ended_at=2, returncode=0, receipt=receipt)
        stored.transact(self.root, runner._operation(ticket.id, "finish"), request,
                        lambda b: finish_execution(b, self.case_id, finished))

    def status(self, *argv, whole=False):
        out, err = io.StringIO(), io.StringIO()
        patches = [mock.patch.object(stored.StoredCases, "view", stored.StoredCases.load),
                   mock.patch.object(stored.StoredCases, "derived", lambda self, name: None)
                   ] if whole else []
        for patch in patches:
            patch.start()
        try:
            stored._DECODED.clear()
            stored._RECORDS.clear()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                main(["status", "--qualification", str(self.case_id), *argv,
                      "--state-root", str(self.root.path), "--json"])
        finally:
            for patch in reversed(patches):
                patch.stop()
        return json.loads(out.getvalue() or err.getvalue())

    def test_status_reads_the_same_files_however_many_runs_and_equals_the_whole_case(self):
        from test_storage_performance import Counted
        counts = {}
        for runs in (2, 8):
            while len(stored.load_cases(self.root).get(self.case_id).executions) < runs:
                self.finished_run()
            with Counted(self.root.path) as opened:
                fast = self.status()
            counts[runs] = dict(opened)
            self.assertEqual(fast, self.status(whole=True))
            weight = fast["result"]["gates"][0]["weight"]
            self.assertEqual(weight["excluded_count"], runs)
            self.assertNotIn("excluded", weight)
        self.assertEqual(counts[2], counts[8])

    def test_excluded_runs_stay_reachable_in_full(self):
        for _ in range(3):
            self.finished_run()
        listed = self.status("--excluded-runs")["result"]["gates"][0]["weight"]
        self.assertEqual(len(listed["excluded"]), listed["excluded_count"])
        self.assertEqual(listed["excluded_count"], 3)
        self.assertEqual(sum(listed["excluded_reasons"].values()), 3)
        self.assertEqual(listed, self.status("--excluded-runs", whole=True)
                         ["result"]["gates"][0]["weight"])


class Recovery(Entries):
    def change(self, book):
        case = book.get(parse_id(self.case, "qualification"))
        ticket = str(case.tickets[0].id) if case.tickets else "tkt_" + "1" * 32
        return book.replaced(replace(case, attempts=case.attempts + ((ticket, "note", "x"),)))

    def transact(self, root, checkpoint=None):
        operation = TypedID("operation", "00112233445566778899aabbccddeeff")
        return stored.transact(root, operation, b'{"note":1}', self.change, checkpoint=checkpoint)

    def copy(self, name):
        target = self.state.parent / name
        shutil.copytree(self.state, target, symlinks=True)
        return admit_root(target)

    def test_a_publication_killed_at_any_point_recovers_to_the_uninterrupted_outcome(self):
        self.history(3)
        names = []
        clean = self.copy("clean")
        self.transact(clean, checkpoint=names.append)
        self.assertTrue(any(name.startswith("history:") for name in names), names)
        stored._DECODED.clear()
        expected = stored.load_cases(clean).get(parse_id(self.case, "qualification"))
        for index, point in enumerate(names):
            with self.subTest(point=point):
                root = self.copy(f"fault-{index}")
                seen = []

                def fault(name):
                    seen.append(name)
                    if len(seen) - 1 == index:
                        raise Fault(name)

                with self.assertRaises(Fault):
                    self.transact(root, checkpoint=fault)
                recover(root)
                receipt, _ = self.transact(root)
                stored._DECODED.clear()
                self.assertEqual(stored.load_cases(root).get(parse_id(self.case, "qualification")),
                                 expected)
                self.assertEqual(self.record(root), self.record(clean))


class Format(PerformanceFixture):
    any = Entries.any

    def test_format_1_roots_are_unchanged(self):
        self.history(2)
        self.assertFalse((self.state / "history").exists())
        for path in (self.state / "projections").iterdir():
            self.assertEqual(parse_canonical(path.read_bytes())["schema"], 1)

    def test_format_2_is_refused_until_its_migration_admits_it(self):
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES}))
        status, out = self.any("check", *self.here())
        self.assertNotEqual(status, 0)
        self.assertEqual(out["error"]["code"], "unsupported_capability", out)


if __name__ == "__main__":
    unittest.main()
