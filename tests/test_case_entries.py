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
- format-1 roots are unchanged, and a newer format is refused;
- `migrate-cases` moves a format-1 root to entries (31.02).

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
        # Position keys for paged history (31.03) add to the map writes.
        self.assertLess(rows[40]["written"], rows[40]["schema_1"] / 3, rows)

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

    def test_a_projection_from_before_a_collection_existed_rebuilds_byte_exactly(self):
        # Projections written before 13.01-era collections existed leave them out;
        # the record notes that, and a later write with every key extends it (31.02).
        self.history(2)
        full = self.case_value()
        old = {k: v for k, v in full.items()
               if k not in ("executions", "reports", "evaluations", "result_choices")}
        files = case_entries.Files(self.root)
        record = parse_canonical(case_entries.encode(files, old, None, None))
        self.assertEqual(record["omitted"], ["executions", "reports", "evaluations",
                                             "result_choices"])
        self.assertEqual(case_entries.rebuild(files, record), old)
        self.assertEqual(case_entries.check(files, record)[1], [])
        later = parse_canonical(case_entries.encode(files, full, old, record))
        self.assertNotIn("omitted", later)
        self.assertEqual(case_entries.rebuild(files, later), full)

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


class SchemaTwoOperations(Entries):
    """verify, diagnose, rebuild, export, import, backups and whole-root readers (31.07)."""

    def at(self, state, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(state), "--json"])
        return status, json.loads(out.getvalue() or err.getvalue())

    def damage(self, path):
        os.chmod(path, 0o600)
        path.write_bytes(path.read_bytes()[:-2] + b"!}")
        stored._DECODED.clear()
        stored._RECORDS.clear()

    def history_files(self):
        """One file of each new kind the current record reaches, by kind."""
        files, record = case_entries.Files(self.root), self.record()
        batches = case_entries.log_items(files, record["log"])
        return {"current record": self.state / "projections" / (
                    _manifest(self.root, read_root(self.root), stored._OS)["projections"][
                        self.case].split(":", 1)[1] + ".json"),
                "batch": case_entries.path_of(self.root, batches[0]),
                "log node": case_entries.path_of(self.root, record["log"][0]),
                "map node": case_entries.path_of(self.root, record["map"]),
                "shared value": case_entries.path_of(self.root, record["policy"])}

    def test_a_clean_schema_2_root_verifies_and_diagnoses_clean(self):
        self.history(4)
        status, report = self.at(self.state, "verify", "--payloads")
        self.assertEqual(status, 0, report)
        self.assertGreater(report["result"]["scope"]["history_files"], 4)
        self.assertEqual(self.at(self.state, "diagnose")[0], 0)

    def test_damage_to_every_new_file_kind_is_found_and_never_rebuilt_silently(self):
        self.history(4)
        clean = self.state.parent / "clean"
        shutil.copytree(self.state, clean, symlinks=True)
        for kind in ("current record", "batch", "log node", "map node", "shared value"):
            with self.subTest(kind=kind):
                shutil.rmtree(self.state)
                shutil.copytree(clean, self.state, symlinks=True)
                self.damage(self.history_files()[kind])
                status, report = self.at(self.state, "verify")
                self.assertEqual(status, 1, report)
                self.assertTrue(any(p["subject"] == "projection" and p["name"] == self.case
                                    for p in report["result"]["problems"]), report)
                self.assertEqual(self.at(self.state, "diagnose")[0], 1)
                status, refused = self.at(self.state, "rebuild", "--request-id", f"r-{kind[:3]}")
                self.assertNotEqual(status, 0, refused)  # Never without a decision.

    def test_restore_earlier_steps_back_to_the_newest_intact_record(self):
        self.history(4)
        before = self.record()
        self.history(1, start=10)
        self.damage(self.history_files()["current record"])
        status, rebuilt = self.at(self.state, "rebuild", "--restore-earlier", self.case,
                                  "--accept-loss", "--request-id", "restore")
        self.assertEqual(status, 0, rebuilt)
        self.assertEqual(self.record(), before)
        status, report = self.at(self.state, "verify")
        self.assertEqual(status, 0, report)
        self.assertEqual(len(report["result"]["acknowledged_losses"]), 1)

    def test_export_is_independent_of_the_storage_format_and_imports_into_both(self):
        self.history(3)
        archive = self.base / "entries.tar"
        status, exported = self.at(self.state, "export", "--all", "--output", str(archive))
        self.assertEqual(status, 0, exported)
        # The member is the case's schema-1 value, which is what format 1 publishes.
        import tarfile
        with tarfile.open(archive) as tar:
            member = tar.extractfile(f"cases/{self.case}.json").read()
        self.assertEqual(parse_canonical(member), self.case_value())
        for name, entries in (("one", False), ("two", True)):
            with self.subTest(target=name):
                dest = self.base / f"dest-{name}"
                self.at(dest, "init", "--state-root", str(dest))
                if entries:
                    (dest / "format.json").write_bytes(
                        canonical_json({"schema": 1, "storage": formats.ENTRIES}))
                status, imported = self.at(dest, "import", "--archive", str(archive))
                self.assertEqual(status, 0, imported)
                root = admit_root(dest)
                stored._DECODED.clear()
                case = stored.load_cases(root).get(parse_id(self.case, "qualification"))
                original = stored.load_cases(self.root).get(parse_id(self.case, "qualification"))
                self.assertEqual((case.qualification, case.tickets, case.evidence),
                                 (original.qualification, original.tickets, original.evidence))
                digest = _manifest(root, read_root(root), stored._OS)["projections"][self.case]
                value = parse_canonical((dest / "projections" / (
                    digest.split(":", 1)[1] + ".json")).read_bytes())
                self.assertEqual(value["schema"], 2 if entries else 1)
                self.assertEqual(self.at(dest, "verify", "--payloads")[0], 0)

    def test_both_backups_copy_and_restore_every_reachable_history_file(self):
        self.history(3)
        status, made = self.at(self.state, "backup", "--output", str(self.base / "backup"))
        self.assertEqual(status, 0, made)
        target = self.base / "restored"
        status, restored = self.at(target, "restore", "--backup", str(self.base / "backup"))
        self.assertEqual(status, 0, restored)
        self.assertEqual(self.at(target, "verify", "--payloads")[0], 0)
        stored._DECODED.clear()
        self.assertEqual(stored.load_cases(admit_root(target)).get(
            parse_id(self.case, "qualification")), stored.load_cases(self.root).get(
            parse_id(self.case, "qualification")))
        from ledgislate.storage.versions import backup
        copy = backup(self.root, self.base / "generation-copy")
        self.assertEqual(stored.load_cases(copy).get(parse_id(self.case, "qualification")),
                         stored.load_cases(self.root).get(parse_id(self.case, "qualification")))

    def test_whole_root_readers_read_the_capture_index_not_history(self):
        from ledgislate.domain.holds import case_references, references_from
        from ledgislate.storage.capture_index import current_facts
        from test_storage_performance import Counted
        counts = {}
        done = 0
        for target in (5, 20):
            self.history(target - done, start=done)
            done = target
            with Counted(self.state) as opened:
                facts = current_facts(self.root)
            counts[target] = dict(opened)
            stored._DECODED.clear()
            self.assertEqual(references_from(facts), case_references(
                stored.load_every_case(self.root)))
        self.assertEqual(counts[5], counts[20])
        self.assertNotIn("history", counts[20])

    def test_schema_2_records_are_unknown_below_format_2_and_upgrades_cover_history(self):
        from ledgislate.storage.versions import _authority
        self.history(2)
        before = _authority(self.root, stored._OS)
        path = self.history_files()["batch"]
        self.damage(path)
        self.assertNotEqual(_authority(self.root, stored._OS), before)
        (self.state / "format.json").write_bytes(canonical_json({"schema": 1, "storage": 1}))
        from ledgislate.storage.integrity import verify
        problems = verify(self.root)["problems"]
        self.assertTrue(any(p["kind"] == "unknown_schema" and p["subject"] == "projection"
                            for p in problems), problems)


class Migration(PerformanceFixture):
    """`migrate-cases` moves an existing format-1 root to history entries (31.02)."""

    at = SchemaTwoOperations.at

    def setUp(self):
        super().setUp()
        self.history(3)
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "unit",
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "review/diff", "--reason", "again",
                 "--request-id", "reset")
        self.history(2, start=3)
        self.root = admit_root(self.state)

    def decoded(self, root=None):
        stored._DECODED.clear()
        stored._RECORDS.clear()
        return {str(c.id): c for c in stored.load_every_case(root or self.root).cases}

    def schemas(self, root=None):
        root = root or self.root
        manifest = _manifest(root, read_root(root), stored._OS)
        return {name: parse_canonical((root.path / "projections" / (
                    text.split(":", 1)[1] + ".json")).read_bytes())["schema"]
                for name, text in manifest["projections"].items()}

    def migrate(self, request="migrate", state=None):
        return self.at(state or self.state, "migrate-cases", "--request-id", request)

    def test_migration_publishes_once_keeps_every_case_and_replays(self):
        before, first = self.decoded(), read_root(self.root)
        self.assertEqual(set(self.schemas().values()), {1})
        status, result = self.migrate()
        self.assertEqual(status, 0, result)
        migrated = result["result"]
        self.assertEqual((migrated["format"], migrated["replayed"]), (2, False))
        self.assertEqual(sorted(migrated["migrated"]), sorted(before))
        self.assertTrue(all(row["equal"] for row in migrated["migrated"].values()))
        self.assertEqual(set(self.schemas().values()), {2})
        self.assertEqual(self.decoded(), before)
        self.assertEqual(self.at(self.state, "verify", "--payloads")[0], 0)
        # Earlier generations keep their schema-1 projections.
        self.assertEqual(stored._load_cases_at(self.root, first).get(
            parse_id(self.case, "qualification")), before[self.case])
        after = sorted(p.relative_to(self.state).as_posix() for p in self.state.rglob("*"))
        status, again = self.migrate()
        self.assertEqual((status, again["result"]["replayed"]), (0, True))
        self.assertEqual(again["result"]["migrated"], migrated["migrated"])
        self.assertEqual(sorted(p.relative_to(self.state).as_posix()
                                for p in self.state.rglob("*")), after)
        status, nothing = self.migrate("another")
        self.assertEqual((status, nothing["result"]["migrated"]), (0, {}))
        # Ordinary work continues in the new format.
        self.history(1, start=20)
        self.assertEqual(set(self.schemas().values()), {2})

    def test_a_backup_taken_before_migration_restores_as_schema_1(self):
        self.assertEqual(self.at(self.state, "backup", "--output",
                                 str(self.base / "before"))[0], 0)
        self.assertEqual(self.migrate()[0], 0)
        target = self.base / "restored"
        status, restored = self.at(target, "restore", "--backup", str(self.base / "before"))
        self.assertEqual(status, 0, restored)
        root = admit_root(target)
        self.assertEqual(formats.storage_version(root), 1)
        self.assertEqual(set(self.schemas(root).values()), {1})
        self.assertEqual(self.decoded(root), self.decoded())

    def test_a_migration_killed_at_any_point_recovers_to_the_uninterrupted_outcome(self):
        from ledgislate.storage.migration import migrate_cases
        from ledgislate.storage.versions import upgrade
        operation = TypedID("operation", "00112233445566778899aabbccddeeff")
        upgrade(self.root, TypedID("operation", "ffeeddccbbaa99887766554433221100"))
        clean = self.state.parent / "clean"
        shutil.copytree(self.state, clean, symlinks=True)
        names = []
        from ledgislate.storage import recovery
        real = recovery.submit

        def recorded(*args, **kwargs):
            return real(*args, **{**kwargs, "checkpoint": names.append})

        with mock.patch("ledgislate.storage.migration.submit", recorded):
            expected = migrate_cases(admit_root(clean), operation)
        expected_cases = self.decoded(admit_root(clean))
        self.assertTrue(any(name.startswith("history:") for name in names), names)
        for index, point in enumerate(names):
            with self.subTest(point=point):
                state = self.state.parent / f"migration-fault-{index}"
                shutil.copytree(self.state, state, symlinks=True)
                root = admit_root(state)
                seen = []

                def fault(name):
                    seen.append(name)
                    if len(seen) - 1 == index:
                        raise Fault(name)

                def faulty(*args, **kwargs):
                    return real(*args, **{**kwargs, "checkpoint": fault})

                with mock.patch("ledgislate.storage.migration.submit", faulty), \
                        self.assertRaises(Fault):
                    migrate_cases(root, operation)
                recover(root)
                result = migrate_cases(root, operation)
                self.assertEqual(result["migrated"], expected["migrated"])
                self.assertEqual(self.decoded(root), expected_cases)
                self.assertEqual(set(self.schemas(root).values()), {2})

    def test_a_difference_refuses_the_migration_and_publishes_nothing(self):
        from ledgislate.storage.migration import migrate_cases
        from ledgislate.storage.versions import upgrade
        upgrade(self.root, TypedID("operation", "ffeeddccbbaa99887766554433221100"))
        head = read_root(self.root)
        real = case_entries.rebuild

        def wrong(files, record):
            value = real(files, record)
            value["tickets"] = value["tickets"][:-1]
            return value

        with mock.patch.object(case_entries, "rebuild", wrong), \
                self.assertRaisesRegex(IntegrityFailure, "does not rebuild"):
            migrate_cases(self.root, TypedID("operation", "00112233445566778899aabbccddeeff"))
        self.assertEqual(read_root(self.root), head)
        self.assertEqual(set(self.schemas().values()), {1})

    def test_an_older_reader_refuses_the_migrated_root(self):
        self.assertEqual(self.migrate()[0], 0)
        with mock.patch.object(formats, "CURRENT", 1):
            status, refused = self.at(self.state, "check", *self.here())
        self.assertNotEqual(status, 0)
        self.assertEqual(refused["error"]["code"], "unsupported_capability", refused)


class Pages(Entries):
    """`history` and `evidence` pages read their own rows (31.03)."""

    def whole(self, *argv):
        """The listing with paging disabled: the whole-case oracle."""
        from ledgislate.wiring import FileLedger
        with mock.patch.object(FileLedger, "history_page", lambda *a, **k: None), \
                mock.patch.object(FileLedger, "evidence_page", lambda *a, **k: None):
            stored._DECODED.clear()
            return self.any(*argv)

    def varied(self):
        from ledgislate.domain.satisfaction import Decision, decide
        from ledgislate.wiring import FileLedger
        self.history(4)
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "unit",
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "review/diff", "--reason", "again",
                 "--request-id", "reset")
        ledger = FileLedger()
        case_id = parse_id(self.case, "qualification")
        policy = ledger.load_cases(self.root).get(case_id).qualification.policy_id
        ledger.transact(self.root, ledger.new_id("operation"), b'{"waive":1}',
                        lambda book: decide(book, case_id, Decision(
                            "w", "waiver", "review/diff", 1, policy, "later", "agent")))
        self.history(3, start=4)
        capture = self.cli("evidence", *self.here())["result"]["evidence"][0]["capture"]
        preview = self.cli("evidence", "withdraw", "--capture", capture, "--reason", "wrong",
                           "--dry-run")["result"]
        self.cli("evidence", "withdraw", "--capture", capture, "--reason", "wrong",
                 "--expect-preview", preview["fingerprint"], "--request-id", "withdraw")

    def test_every_page_and_kind_equals_the_whole_listing(self):
        self.varied()
        total = self.whole("history", *self.here())[1]["result"]["total"]
        kinds = ([], ["result"], ["ticket", "attempt"], ["evidence_withdrawal", "decision"],
                 ["selection", "closure", "case"])
        for kind in kinds:
            options = [o for k in kind for o in ("--kind", k)]
            for offset, limit in ((0, 5), (3, 7), (total - 4, 10), (total + 2, 5)):
                argv = ("history", *self.here(), *options, "--offset", str(offset),
                        "--limit", str(limit))
                with self.subTest(kind=kind, offset=offset):
                    status, paged = self.any(*argv)
                    self.assertEqual(paged["result"].pop("read"), "page")
                    expected = self.whole(*argv)[1]
                    self.assertEqual(expected["result"].pop("read"), "whole case")
                    self.assertEqual(paged, expected)
        for offset, limit in ((0, 3), (2, 4), (9, 50)):
            argv = ("evidence", *self.here(), "--offset", str(offset), "--limit", str(limit))
            with self.subTest(evidence=offset):
                paged, expected = self.any(*argv)[1], self.whole(*argv)[1]
                self.assertEqual(paged["result"].pop("read"), "page")
                expected["result"].pop("read")
                self.assertEqual(paged, expected)
        # A filter that must see every row is exact, and says it read the whole case.
        gated = self.any("history", *self.here(), "--gate", "test/unit")[1]["result"]
        self.assertEqual(gated["read"], "whole case")

    def test_python_api_pages_equal_its_whole_history(self):
        from ledgislate.api import v1 as api
        self.varied()
        public = api.Ledger.open(str(self.state)).qualification(self.case)
        full = public.history()
        for kinds in ((), ("result",), ("evidence_withdrawal", "selection")):
            every = [e for e in full if not kinds or e.kind in kinds]
            for offset in (0, 3, max(0, len(every) - 2)):
                with self.subTest(kinds=kinds, offset=offset):
                    self.assertEqual(public.history_page(offset=offset, limit=4, kinds=kinds),
                                     (tuple(every[offset:offset + 4]), len(every)))

    def test_a_page_reads_the_same_files_however_long_the_history(self):
        # A page reads the position-tree nodes over its rows and their batches.
        # The trees gain a level at 16 and 256 rows; 20 and 60 results share one.
        from test_storage_performance import Counted
        counts = {}
        done = 0
        pages = (("first", ("history", "--limit", "5")),
                 ("results", ("history", "--kind", "result", "--offset", "3", "--limit", "5")),
                 ("evidence", ("evidence", "--offset", "3", "--limit", "5")))
        for target in (20, 60):
            self.history(target - done, start=done)
            done = target
            for name, argv in pages:
                with Counted(self.state) as opened:
                    self.cli(argv[0], *self.here(), *argv[1:])
                counts[(target, name)] = opened["history"]
        for name, _ in pages:
            self.assertEqual(counts[(20, name)], counts[(60, name)], counts)
            self.assertLessEqual(counts[(60, name)], 15, counts)
        with Counted(self.state) as opened:
            self.whole("history", *self.here(), "--limit", "5")
        self.assertGreater(opened["history"], 60)

    def test_a_record_from_before_pages_is_listed_whole_then_paged_after_a_write(self):
        self.history(3)
        record = self.record()
        legacy = {k: v for k, v in record.items() if k not in ("positions", "pages")}
        self.assertEqual(case_entries.rebuild(case_entries.Files(self.root), legacy),
                         case_entries.rebuild(case_entries.Files(self.root), record))
        files = case_entries.Files(self.root)
        value = self.case_value()
        upgraded = parse_canonical(case_entries.encode(files, value, value, legacy))
        self.assertIn("positions", upgraded)
        self.assertEqual(case_entries.check(files, upgraded)[1], [])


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

    def test_a_newer_format_than_entries_is_refused(self):
        (self.state / "format.json").write_bytes(
            canonical_json({"schema": 1, "storage": formats.ENTRIES + 1}))
        status, out = self.any("check", *self.here())
        self.assertNotEqual(status, 0)
        self.assertEqual(out["error"]["code"], "unsupported_capability", out)


if __name__ == "__main__":
    unittest.main()
