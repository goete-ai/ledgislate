"""Task 17.01: full structural and payload integrity checking.

A real state root built through the public CLI (messages, files, a
directory, a reset, a lossless pack and a policy deletion) verifies clean.
Then one field, blob or reference at a time is damaged, each in a fresh copy,
and every damage is detected: transactions, historical manifests and
projections, policy revisions, capture records, loose and packed payloads,
directory members and missing captures. Hash-consistent but semantically
wrong generations (published through the ordinary publisher) are detected
too: decreasing epochs, a selection of a missing or stale result, a future
result epoch, a policy mismatch, an evidence row without its result, a
dangling record reference, a qualification record naming another
projection, and an unknown projection schema. Deep histories and reference
chains verify, deleted-by-policy bytes are not missing, and a check without
payloads states that it is partial and is never test evidence.
"""

import json
import os
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import TypedID, canonical_json, digest_bytes, new_id, parse_id
from ledgislate.domain.records import Envelope, Record, RecordRef
from ledgislate.storage.evidence import read_capture_metadata
from ledgislate.storage.integrity import verify
from ledgislate.storage.publication import Batch, publish, read_root
from ledgislate.storage.snapshots import snapshot
from ledgislate.wiring import FileLedger
from test_cli_recording import RecordingFixture
from test_storage_files import listing

COUNTER = iter(range(1, 10**6))


def fresh(kind):
    return new_id(kind, next(COUNTER).to_bytes(16, "big"))


class IntegrityFixture(RecordingFixture):
    def setUp(self):
        super().setUp()
        reports = self.base / "report dir"
        (reports / "nested").mkdir(parents=True)
        (reports / "a.xml").write_text("<testsuite tests='1'/>")
        (reports / "nested" / "b.txt").write_text("nested\n")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit")
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "flaky runner",
                 "--request-id", "reset-unit")
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(self.log),
                 "--request-id", "unit-again")
        self.cli("done", *self.here(), "--gate", "test/integration", "--directory",
                 str(reports), "--request-id", "integration")
        self.review, self.unit, self.integration = (
            self.capture_of(g) for g in ("review/diff", "test/unit", "test/integration"))

    def ledger(self, state=None):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(state or self.state))

    def capture_of(self, gate):
        ledger, root = self.ledger()
        case = ledger.load_cases(root).get(parse_id(self.case, "qualification"))
        selected = {g.id: g.selected for g in case.qualification.gates}[gate]
        return next(r for r in case.evidence if r.result_id == selected).evidence[0].capture

    def record(self, capture, state=None):
        ledger, root = self.ledger(state)
        return read_capture_metadata(root, parse_id(capture, "capture"))

    def copy(self, label):
        target = self.base / f"copy-{label}"
        shutil.copytree(self.state, target)
        return target

    def check(self, state=None, *, payloads=True):
        ledger, root = self.ledger(state)
        return verify(root, payloads=payloads)

    def assert_detected(self, state, kind, subject, *, payloads=True):
        result = self.check(state, payloads=payloads)
        self.assertFalse(result["ok"], result)
        found = [(p["kind"], p["subject"]) for p in result["problems"]]
        self.assertIn((kind, subject), found, result["problems"])
        return result

    # Publishing a hash-consistent generation through the ordinary publisher.

    def publish(self, projections=(), records=None, state=None):
        ledger, root = self.ledger(state)
        head = read_root(root)
        operation = fresh("operation")
        generation = TypedID("generation", operation.value)
        if records is None:
            records = tuple(Record("qualification", f"{name}/{generation}",
                                   {"case": name, "projection": str(digest_bytes(data))}, ())
                            for name, data in projections)
        envelope = Envelope(head.sequence + 1, operation, digest_bytes(b"test"), generation,
                            head.generation, head.transaction, tuple(records))
        publish(root, Batch(envelope, tuple(projections)))

    def altered_json(self, change, state=None):
        """Publish the case's projection after `change(value)` edits its JSON in place.

        Hash-consistent: the ordinary publisher writes a new generation, as a
        buggy or hostile writer could, so only semantic checks can find it.
        """
        ledger, root = self.ledger(state)
        current = snapshot(root, history=False, verify_objects=False)
        value = next(p for p in current.projections if p.qualification == self.case).value()
        change(value)
        self.publish(((self.case, canonical_json(value)),), state=state)


class CleanStores(IntegrityFixture):
    def test_a_real_store_verifies_clean_and_reports_its_scope(self):
        before = listing(self.state)
        full = self.cli("verify", "--payloads")["result"]
        self.assertTrue(full["ok"], full["problems"])
        self.assertEqual(listing(self.state), before)  # Read-only.
        scope = full["scope"]
        self.assertTrue(scope["complete"])
        self.assertEqual((scope["history"], scope["generations"]), ("complete",
                                                                    full["sequence"]))
        self.assertGreaterEqual(scope["directory_manifests"], 1)
        self.assertGreater(scope["payloads_read"], 3)
        self.assertIn("not test execution evidence", full["note"])
        self.assertNotIn("partial", full)
        # Without payloads the check says it is partial and reads no bytes.
        quick = self.cli("verify")["result"]
        self.assertTrue(quick["ok"])
        self.assertFalse(quick["scope"]["complete"])
        self.assertEqual(quick["scope"]["payloads"], "presence only")
        self.assertIn("does not establish evidence integrity", quick["partial"])
        self.assertNotIn("payloads_read", quick["scope"])

    def test_a_live_writers_intent_is_in_flight_not_interrupted(self):
        # G18.1: the same pending intent is an interruption only when no writer is live.
        from ledgislate.cli.commands import operation_for
        from ledgislate.storage.cases import transact
        from ledgislate.storage.files import acquire_writer_lock, writer_active

        class Crash(Exception):
            pass

        def checkpoint(name):
            if name == "root:before:file-sync":
                raise Crash(name)

        root = FileLedger().admit_root(str(self.state))
        with self.assertRaises(Crash):
            transact(root, operation_for("in-flight"), canonical_json({"x": 1}),
                     lambda book: book.__class__(book.cases, ()), checkpoint=checkpoint)
        self.assertFalse(writer_active(root))
        interrupted = self.cli("verify", expect=1)["result"]
        self.assertTrue(interrupted["pending"])
        self.assertNotIn("in_flight", interrupted)
        before = listing(self.state)
        with acquire_writer_lock(root):  # Stands in for the writer still publishing.
            pid = os.fork()
            if pid == 0:  # The probe must see another process's lock.
                os._exit(0 if writer_active(root) else 1)
            self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0)
            live = verify(root)
            from ledgislate.storage.repair import diagnose
            diagnosis = diagnose(root, now=0)
        self.assertTrue(live["ok"], live)
        self.assertEqual((live["pending"], live["in_flight"]),
                         ([], interrupted["pending"]))
        self.assertTrue(diagnosis["publication_in_flight"])
        self.assertNotIn("interrupted_publication",
                         [f["kind"] for f in diagnosis["findings"]])
        self.assertEqual(listing(self.state), before)  # The probe wrote nothing.
        self.assertFalse(writer_active(root))

    def test_a_clean_check_is_never_test_execution_evidence(self):
        # A state root with no recorded result verifies clean and stays unready.
        (self.repo_path / "src/app.py").write_text("another change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.cli("begin", *self.here(), "--profile", "commit", "--request-id", "begin-2")
        before = self.cli("check", *self.here(), expect=1)["result"]
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])
        after = self.cli("check", *self.here(), expect=1)["result"]
        self.assertEqual(before["gates"], after["gates"])
        self.assertFalse(after["ready"])

    def test_reclamation_keeps_every_capture_a_case_names(self):
        """Regression found by 17.01: case evidence is named in projections, not as
        envelope object references, and must not be reclaimed as staging."""
        from ledgislate.storage.lifetimes import reclaim
        staged = self.cli("stage", "--message", "abandoned")["result"]["staged"][0]["capture"]
        ledger, root = self.ledger()
        result = reclaim(root, now=10**10, grace=0)
        self.assertEqual(result.abandoned_captures, (staged,))  # Only true staging.
        for capture in (self.review, self.unit, self.integration):
            self.assertTrue((self.state / "staging" / f"{capture}.json").exists())
        self.assertTrue(self.check()["ok"])

    def test_packed_and_deleted_evidence(self):
        unit = self.record(self.unit)
        self.cli("retention", "pack", "--object", str(unit.object), "--request-id", "pack")
        self.assertTrue(self.check()["ok"])
        self.cli("retention", "delete", "--capture", self.review, "--policy", "logs-30-days",
                 "--request-id", "delete")
        result = self.check()
        self.assertTrue(result["ok"], result["problems"])
        self.assertEqual(result["deleted_by_policy"], [self.review])
        # A tombstone whose bytes still await reclamation is not missing either.
        state = self.copy("awaiting")
        (state / "tombstones" / f"{self.unit}.json").write_bytes(
            (state / "tombstones" / f"{self.review}.json").read_bytes())
        awaiting = self.check(state)
        self.assertIn(self.unit, awaiting["awaiting_reclamation"])
        # Missing bytes without a tombstone are a problem, not a deletion.
        state = self.copy("missing")
        os.unlink(state / "objects" / "packed" / f"{unit.object.hex}.json")
        self.assert_detected(state, "missing", "object")


class OneDamageAtATime(IntegrityFixture):
    def transactions(self, state):
        return sorted((state / "transactions").iterdir())

    def flip(self, path, offset=None):
        data = bytearray(path.read_bytes())
        data[len(data) // 2 if offset is None else offset] ^= 0x01
        path.write_bytes(bytes(data))

    def test_history_and_manifests(self):
        cases = {
            "corrupt transaction": lambda s: self.flip(self.transactions(s)[1]),
            "missing transaction": lambda s: os.unlink(self.transactions(s)[2]),
        }
        for label, damage in cases.items():
            with self.subTest(label):
                state = self.copy(label.replace(" ", "-"))
                damage(state)
                kind = label.split()[0]
                self.assert_detected(state, kind, "transaction")
        # A historical (not head) manifest edited.
        state = self.copy("manifest")
        ledger, root = self.ledger(state)
        head = read_root(root)
        older = [p for p in (state / "generations").iterdir()
                 if p.stem != str(head.generation)]
        target = sorted(older, key=lambda p: json.loads(p.read_text())["sequence"])[-1]
        value = json.loads(target.read_text())
        value["projections"][self.case] = str(digest_bytes(b"another projection"))
        target.write_bytes(canonical_json(value))
        self.assert_detected(state, "corrupt", "record")
        self.assert_detected(state, "missing", "projection")
        state = self.copy("manifest-bytes")
        target = state / "generations" / target.name
        target.write_bytes(target.read_bytes()[:-3])
        self.assert_detected(state, "corrupt", "manifest")

    def test_historical_projection_and_policy(self):
        ledger, root = self.ledger()
        current = {p.digest.hex for p in snapshot(root, history=False,
                                                  verify_objects=False).projections}
        older = [p for p in (self.state / "projections").iterdir() if p.stem not in current]
        self.assertTrue(older)
        state = self.copy("projection")
        self.flip(state / "projections" / older[0].name)
        self.assert_detected(state, "corrupt", "projection")
        state = self.copy("projection-gone")
        os.unlink(state / "projections" / older[0].name)
        self.assert_detected(state, "missing", "projection")
        state = self.copy("policy")
        ledger, root = self.ledger(state)
        head = read_root(root)
        operation = fresh("operation")
        publish(root, Batch(Envelope(head.sequence + 1, operation, digest_bytes(b"policy"),
                                     TypedID("generation", operation.value), head.generation,
                                     head.transaction, ()),
                            policies=(canonical_json({"schema": 1, "policy": "revision"}),)))
        self.assertTrue(self.check(state)["ok"])
        self.flip(next((state / "policy").iterdir()))
        self.assert_detected(state, "corrupt", "policy")

    def test_capture_records_payloads_and_members(self):
        unit, integration = self.record(self.unit), self.record(self.integration)
        state = self.copy("size")
        path = state / "staging" / f"{self.unit}.json"
        value = json.loads(path.read_text())
        value["size"] += 1
        path.write_bytes(canonical_json(value))
        self.assert_detected(state, "corrupt", "capture")
        self.assertTrue(self.check(state, payloads=False)["ok"])  # Partial cannot see it.
        state = self.copy("record-gone")
        os.unlink(state / "staging" / f"{self.review}.json")
        self.assert_detected(state, "missing", "capture")
        state = self.copy("blob")
        self.flip(state / "objects" / "sha256" / unit.object.hex)
        self.assert_detected(state, "corrupt", "object")
        self.assertTrue(self.check(state, payloads=False)["ok"])
        state = self.copy("member")
        manifest = json.loads((state / "objects" / "sha256" / integration.object.hex
                               ).read_text())
        member = next(e[3] for e in manifest["entries"] if e[1] == "file")
        os.unlink(state / "objects" / "sha256" / member.split(":")[1])
        self.assert_detected(state, "missing", "object", payloads=False)
        state = self.copy("manifest-object")
        os.unlink(state / "objects" / "sha256" / integration.object.hex)
        self.assert_detected(state, "missing", "object", payloads=False)
        # A packed member altered inside its pack.
        self.cli("retention", "pack", "--object", str(unit.object), "--request-id", "pack")
        state = self.copy("packed")
        pack = next((state / "packs").glob("*.pack"))
        locator = json.loads((state / "objects" / "packed" / f"{unit.object.hex}.json"
                              ).read_text())
        self.flip(pack, locator["offset"] + locator["length"] // 2)
        self.assert_detected(state, "corrupt", "object")

    def test_semantically_wrong_generations_are_detected(self):
        def gate(value, name):
            return next(g for g in value["qualification"]["gates"] if g["id"] == name)

        def results(value, name):
            return [r for r in value["qualification"]["results"] if r["gate_id"] == name]

        def unknown_selection(value):
            gate(value, "review/diff")["selected"] = "result:not-recorded"

        def future_result(value):
            for row in results(value, "review/diff"):
                row["epoch"] = 7

        def policy_mismatch(value):
            value["qualification"]["policy_id"] = "sha256:" + "0" * 64

        def unbound_row(value):
            row = json.loads(json.dumps(value["evidence"][0]))
            row["result_id"] = "result:never-recorded"
            value["evidence"].append(row)

        def stale_selection(value):  # Selects the unit result from before the reset.
            old = min(results(value, "test/unit"), key=lambda r: r["epoch"])
            gate(value, "test/unit")["selected"] = old["id"]

        cases = {"unknown selection": unknown_selection, "future result": future_result,
                 "policy mismatch": policy_mismatch, "unbound evidence row": unbound_row,
                 "stale selection": stale_selection}
        for label, change in cases.items():
            with self.subTest(label):
                state = self.copy("semantic-" + label.replace(" ", "-"))
                self.altered_json(change, state)
                result = self.check(state)
                self.assertFalse(result["ok"], label)
                # Either the shared domain decoding refuses the case, or a
                # binding check names it; neither is silently accepted.
                self.assertTrue(any(p["subject"] in ("projection", "case", "result")
                                    for p in result["problems"]), result["problems"])
        state = self.copy("semantic-row")
        self.altered_json(unbound_row, state)
        self.assert_detected(state, "missing", "result")
        # Epochs never decrease across generations: up to 2, then back to 1.
        state = self.copy("semantic-epoch")

        def bump(epoch):
            def change(value):
                gate(value, "test/unit").update(epoch=epoch, selected=None)
            return change

        self.altered_json(bump(2), state)
        self.assertTrue(self.check(state)["ok"])
        self.altered_json(bump(1), state)
        result = self.assert_detected(state, "corrupt", "case")
        self.assertTrue(any("epoch decreased from 2 to 1" in p["detail"]
                            for p in result["problems"]))

    def test_records_references_and_unknown_schemas(self):
        # A dangling reference in a new record.
        state = self.copy("dangling")
        operation = fresh("operation")
        self.publish(records=(Record("retention", str(operation), {"note": "x"}, (
            RecordRef("retention", "never-published", digest_bytes(b"x")),)),), state=state)
        self.assert_detected(state, "missing", "reference")
        # A qualification record naming a projection its manifest does not.
        state = self.copy("record-projection")
        ledger, root = self.ledger(state)
        data = canonical_json({"schema": 1, "id": self.case})
        self.publish(projections=(), records=(Record(
            "qualification", f"{self.case}/x", {"case": self.case,
                                                "projection": str(digest_bytes(data))}, ()),),
            state=state)
        self.assert_detected(state, "corrupt", "record")
        # An unknown projection schema is reported, never guessed at. (Schema 2
        # is the case-entries record since 31.01; 99 is unknown at every format.)
        state = self.copy("schema")
        other = str(fresh("qualification"))
        self.publish(((other, canonical_json({"schema": 99, "id": other})),), state=state)
        result = self.assert_detected(state, "unknown_schema", "projection")
        self.assertIn("not interpreted", next(p["detail"] for p in result["problems"]
                                               if p["kind"] == "unknown_schema"))

    def test_public_boundary_exit_and_outcome(self):
        state = self.copy("cli")
        os.unlink(self.transactions(state)[1])
        found = self.cli_at(state, "verify", "--payloads")
        self.assertEqual(found["outcome"], "integrity_problems")  # Exit status 1.
        self.assertFalse(found["result"]["ok"])

    def cli_at(self, state, *argv):
        import contextlib
        import io
        from ledgislate.wiring import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            status = main([*argv, "--state-root", str(state), "--json"])
        self.assertEqual(status, 1)
        return json.loads(out.getvalue())


class AnnotationsAndPolicies(IntegrityFixture):
    def deleted(self):
        self.cli("retention", "delete", "--capture", self.review, "--policy", "logs-30-days",
                 "--request-id", "delete")
        self.assertEqual(self.check()["deleted_by_policy"], [self.review])

    def test_a_malformed_tombstone_deletes_nothing(self):
        self.deleted()
        for label, body in (("blank", canonical_json({"schema": 1, "policy": " "})),
                            ("garbage", b"{not json")):
            with self.subTest(label):
                state = self.copy("tombstone-" + label)
                (state / "tombstones" / f"{self.review}.json").write_bytes(body)
                result = self.assert_detected(state, "corrupt", "tombstone")
                self.assertEqual(result["deleted_by_policy"], [])
                # The bytes it claimed were deleted are now simply missing.
                self.assertIn(("missing", "object"), [(p["kind"], p["subject"])
                                                      for p in result["problems"]])

    def test_unknown_schemas_are_reported_not_interpreted(self):
        self.deleted()
        state = self.copy("tombstone-schema")
        (state / "tombstones" / f"{self.review}.json").write_bytes(
            canonical_json({"schema": 2, "policy": "logs-30-days", "extra": True}))
        result = self.assert_detected(state, "unknown_schema", "tombstone")
        self.assertEqual(result["deleted_by_policy"], [])
        state = self.copy("capture-schema")
        path = state / "staging" / f"{self.unit}.json"
        value = json.loads(path.read_text())
        value["schema"] = 2
        path.write_bytes(canonical_json(value))
        self.assert_detected(state, "unknown_schema", "capture")
        state = self.copy("manifest-schema")
        ledger, root = self.ledger(state)
        head = read_root(root)
        older = sorted((p for p in (state / "generations").iterdir()
                        if p.stem != str(head.generation)),
                       key=lambda p: json.loads(p.read_text())["sequence"])[-1]
        value = json.loads(older.read_text())
        value["schema"] = 2
        older.write_bytes(canonical_json(value))
        self.assert_detected(state, "unknown_schema", "manifest")

    def test_derivation_records_need_both_captures(self):
        state = self.copy("derivation")
        (state / "derivations").mkdir()
        (state / "derivations" / f"{self.unit}.json").write_bytes(canonical_json(
            {"schema": 1, "original": str(fresh("capture")), "transformation": "x",
             "lossy": True}))
        self.assert_detected(state, "missing", "capture")

    def refreshed(self):
        from test_cli_recording import WAIVABLE
        narrowed = self.base / "narrowed.md"
        narrowed.write_text(WAIVABLE.replace(',"review/diff"]', "]"))
        dry = self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                       str(narrowed), "--reason", "drop diff review", "--dry-run")["result"]
        self.cli("policy", "refresh", "--qualification", self.case, "--catalogue",
                 str(narrowed), "--reason", "drop diff review", "--expect-revision",
                 str(dry["expected_revision"]), "--expect-policy", dry["expected_policy"],
                 "--accept-narrowing", "gate_removed:review/diff", "--request-id", "refresh")
        self.assertTrue(self.check()["ok"])

    def test_policy_refresh_receipts_are_continuous_and_append_only(self):
        self.refreshed()

        def events(value):
            return value["qualification"]["policy_events"]

        def broken_successor(value):
            events(value)[0]["change"]["new_id"] = "sha256:" + "2" * 64

        def dropped(value):
            events(value).clear()

        for label, change, detail in (
                ("successor", broken_successor, "does not lead to the next"),
                ("dropped", dropped, "changed or disappeared")):
            with self.subTest(label):
                state = self.copy("refresh-" + label)
                self.altered_json(change, state)
                result = self.check(state)
                self.assertFalse(result["ok"])
                self.assertTrue(any(p["subject"] == "policy" and detail in p["detail"]
                                    for p in result["problems"]), result["problems"])


class DeepGraphs(IntegrityFixture):
    def test_deep_histories_and_reference_chains(self):
        ledger, root = self.ledger()
        previous = None
        for depth in range(80):
            operation = fresh("operation")
            references = () if previous is None else (previous,)
            record = Record("retention", f"chain-{depth}", {"depth": depth}, references)
            self.publish(records=(record,))
            previous = RecordRef("retention", f"chain-{depth}", record.digest)
        result = self.check()
        self.assertTrue(result["ok"], result["problems"][:3])
        self.assertGreaterEqual(result["scope"]["generations"], 85)
        self.assertGreaterEqual(result["scope"]["references"], 79)
        # A reference deep in the chain whose digest disagrees is found.
        state = self.copy("deep")
        self.publish(records=(Record("retention", "late", {}, (
            RecordRef("retention", "chain-3", digest_bytes(b"not it")),)),), state=state)
        self.assert_detected(state, "corrupt", "reference")
        # A gap deep in history makes the history incomplete.
        state = self.copy("gap")
        os.unlink(sorted((state / "transactions").iterdir())[10])
        gap = self.assert_detected(state, "missing", "transaction")
        self.assertEqual(gap["scope"]["history"], "partial")
        self.assertFalse(gap["scope"]["complete"])


if __name__ == "__main__":
    unittest.main()
