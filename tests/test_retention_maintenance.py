"""Task 16.06: revalidated, coordinated and resumable maintenance.

Real cases and captures through the public CLI: `maintenance plan` is
read-only, and `maintenance apply` re-derives every step under the
collection guard. Barrier races put garbage collection against a capture of
the same bytes (either order), a new reference with a later prepared
action, a reference published inside apply's window with a concurrent
preparation, and an explicit pin (either order); a lease taken after planning
drops its step. Disk failures and a killed process leave an intent that an
exact retry resumes, unrelated retained objects stay intact, and the state
root's reachability check is clean afterwards.
"""

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli.maintenance import run_maintenance
from ledgislate.cli.commands import operation_for
from ledgislate.domain.cases import CaseBook
from ledgislate.domain.errors import StorageFailure
from ledgislate.domain.identity import canonical_json, digest_bytes, parse_id
from ledgislate.domain.retention import DAY
from ledgislate.storage.evidence import capture_message, read_capture, read_capture_metadata
from ledgislate.storage.files import collection_guard
from ledgislate.storage.inspection import inspect
from ledgislate.storage.representations import read_object, representation
from ledgislate.storage.snapshots import snapshot
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME
from test_retention_holds import HoldsFixture
from test_storage_files import listing

SECRET = "first case only: reviewed"


class MaintenanceFixture(HoldsFixture):
    def setUp(self):
        super().setUp()
        self.finalized_at = self.finalize_first()
        self.first = self.case
        self.message = next(c for c in self.captures_of(self.first)
                            if self.availability(c) == "owned_original"
                            and self.payload(c) == SECRET.encode())

    def availability(self, capture):
        ledger, root = self.ledger()
        return inspect(root, parse_id(capture, "capture")).availability

    def payload(self, capture):
        ledger, root = self.ledger()
        return read_object(root, read_capture(root, parse_id(capture, "capture")).object)

    def object_of(self, capture):
        ledger, root = self.ledger()
        return read_capture_metadata(root, parse_id(capture, "capture")).object

    def plan(self, days):
        result = self.cli("maintenance", "plan", "--at", str(self.finalized_at + days * DAY))
        path = self.base / f"plan-{days}.json"
        path.write_text(json.dumps(result["result"]))
        return result["result"], path

    def apply(self, path, expect=0):
        return self.cli("maintenance", "apply", "--plan", str(path), expect=expect)

    def reachable(self):
        ledger, root = self.ledger()
        self.assertEqual(snapshot(root).problems, ())

    def intents(self):
        folder = self.state / "maintenance"
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []

    def second_case(self, request="begin-2"):
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        self.case = self.cli("begin", *self.here(), "--profile", "commit",
                             "--request-id", request)["result"]["qualification"]
        return self.case

    def process(self, *argv):
        """A concurrent CLI process (the in-process CLI redirects global stdout)."""
        return subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root", str(self.state),
             "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**self.env, "PYTHONPATH": RUNTIME})

    def paused_apply(self, path, where="recover_packs"):
        """Apply in a thread that stops right after taking the collection guard."""
        reached, release, box = threading.Event(), threading.Event(), {}
        original = getattr(FileLedger, where)

        def pause(ledger, *args, **kwargs):
            reached.set()
            release.wait(30)
            return original(ledger, *args, **kwargs)

        def run():
            try:
                with mock.patch.object(FileLedger, where, pause):
                    box["result"] = run_maintenance(
                        ["apply", "--plan", str(path), "--state-root", str(self.state)],
                        FileLedger())[0]
            except BaseException as error:  # Reported to the test thread.
                box["error"] = error

        thread = threading.Thread(target=run)
        thread.start()
        self.assertTrue(reached.wait(30))
        return thread, release, box


class Planning(MaintenanceFixture):
    def test_plan_is_read_only_and_apply_packs_then_deletes(self):
        before = listing(self.state)
        early, early_path = self.plan(10)
        self.cli("cases")
        self.cli("retention", "holds", "--at", "0")
        self.assertEqual(listing(self.state), before)  # Plan, status and holds change nothing.
        self.assertEqual(early["delete"], [])
        self.assertIn(str(self.object_of(self.message)), early["pack"])
        packed = self.apply(early_path)["result"]
        self.assertEqual(sorted(packed["packed"]), sorted(early["pack"]))
        self.assertEqual((packed["dropped"], self.intents()), ([], []))
        ledger, root = self.ledger()
        self.assertEqual(representation(root, self.object_of(self.message)), "packed")
        self.assertEqual(self.availability(self.message), "owned_original")
        self.reachable()
        late, late_path = self.plan(200)
        self.assertIn(self.message, late["delete"])
        self.assertEqual(late["pack"], [])
        applied = self.apply(late_path)["result"]
        self.assertEqual(sorted(applied["deleted"]), sorted(late["delete"]))
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.assertIsNone(read_object(root, self.object_of(self.message)))
        self.reachable()  # Deleted objects are recorded deletions, not missing ones.
        # The exact request replays; a new plan has nothing left to delete.
        self.assertEqual(self.apply(late_path)["publication"]["state"], "replayed")
        self.assertEqual(self.plan(200)[0]["delete"], [])

    def test_altered_plans_and_changed_policies_are_refused(self):
        plan, path = self.plan(200)
        path.write_text(json.dumps({**plan, "delete": plan["delete"] + [self.message]}))
        self.assertIn("altered", self.apply(path, expect=2)["error"]["message"])
        plan, path = self.plan(200)
        config = self.state / "ledgislate.toml"
        config.write_text(config.read_text().replace("after_days = 180", "after_days = 190"))
        self.assertIn("policy changed", self.apply(path, expect=2)["error"]["message"])
        self.assertEqual(self.availability(self.message), "owned_original")


class Revalidation(MaintenanceFixture):
    def test_a_pin_or_lease_taken_after_planning_drops_its_step(self):
        plan, path = self.plan(200)
        self.cli("retention", "pin", "--capture", self.message, "--reason", "audit")
        result = self.apply(path)["result"]
        dropped = {d["subject"]: d["reason"] for d in result["dropped"]}
        self.assertIn("pin:audit", dropped[self.message])
        self.assertEqual(self.availability(self.message), "owned_original")
        self.cli("retention", "unpin", "--capture", self.message)
        ledger, root = self.ledger()
        token = ledger.pin(root, "late-lease", (self.message,), (self.finalized_at + 300 * DAY)
                           * 1000)
        plan, path = self.plan(200)
        self.assertEqual(plan["delete"], [])  # The lease is live at the plan's instant.
        ledger.unpin(root, token)
        self.reachable()

    def test_gc_against_a_pin_in_both_orders(self):
        plan, path = self.plan(200)
        # The pin lands while apply waits before revalidating: it is honoured.
        thread, release, box = self.paused_apply(path, "delete_payloads")
        self.cli("retention", "pin", "--capture", self.message, "--reason", "raced")
        release.set()
        thread.join(30)
        self.assertNotIn("error", box)
        self.assertIn(self.message, {d["subject"] for d in box["result"]["dropped"]})
        self.assertEqual(self.availability(self.message), "owned_original")
        self.cli("retention", "unpin", "--capture", self.message)
        # After the deletion a pin fails visibly instead of pinning nothing.
        plan, path = self.plan(200)
        self.apply(path)
        refused = self.cli("retention", "pin", "--capture", self.message, "--reason", "late",
                           expect=2)["error"]
        self.assertIn("deleted by a retention policy", refused["message"])

    def test_gc_against_a_capture_of_the_same_bytes_in_both_orders(self):
        plan, path = self.plan(200)
        ledger, root = self.ledger()
        # A capture already holding the guard: apply waits, then sees the new
        # (unreferenced) attachment and keeps the shared object.
        racing = ledger.new_id("capture")
        with collection_guard(root):
            thread, release, box = self.paused_apply(path, "collection_guard")
            release.set()
            time.sleep(0.3)
            self.assertTrue(thread.is_alive())  # Waiting for the in-flight capture.
            self.assertEqual(self.intents(), [])
            capture_message.__wrapped__(root, racing, SECRET)
        thread.join(30)
        self.assertNotIn("error", box)
        self.assertIn(self.message, {d["subject"] for d in box["result"]["dropped"]})
        self.assertEqual(self.availability(str(racing)), "owned_original")
        self.assertEqual(self.payload(self.message), SECRET.encode())
        # Apply holding the guard: the capture waits, and lands with its own bytes.
        os.unlink(self.state / "staging" / f"{racing}.json")
        plan, path = self.plan(200)
        thread, release, box = self.paused_apply(path)
        later, done = ledger.new_id("capture"), threading.Event()
        capturer = threading.Thread(target=lambda: (capture_message(root, later, SECRET),
                                                    done.set()))
        capturer.start()
        self.assertFalse(done.wait(0.3))  # Blocked behind maintenance.
        release.set()
        thread.join(30)
        capturer.join(30)
        self.assertNotIn("error", box)
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.assertEqual(self.availability(str(later)), "owned_original")
        self.assertEqual(self.payload(str(later)), SECRET.encode())
        self.reachable()

    def test_gc_against_a_reference_and_prepare_landing_inside_apply(self):
        """A reference and a preparation published after apply began, before its
        tombstones: the writer-lock revalidation sees them and keeps the bytes."""
        log_capture = next(c for c in self.captures_of(self.first) if c != self.message)
        self.second_case()
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok " + gate,
                     "--request-id", "second-" + gate)
        plan, path = self.plan(200)
        self.assertIn(log_capture, plan["delete"])
        thread, release, box = self.paused_apply(path, "delete_payloads")
        # The open case adopts the closed case's evidence row through the ledger's
        # transaction protocol; publishing a reference captures nothing, so it
        # does not wait for the collection guard.
        first, second = parse_id(self.first, "qualification"), parse_id(self.case, "qualification")

        def adopt(book):
            row = next(r for r in book.get(first).evidence
                       if any(e.capture == log_capture for e in r.evidence))
            target = book.get(second)
            # Bound to the adopting case's own recorded test/unit result, as a
            # link would bind its copy; the row then holds the closed case's capture.
            own = {g.id: g.selected for g in target.qualification.gates}["test/unit"]
            updated = replace(target, evidence=target.evidence + (replace(row, result_id=own),))
            return CaseBook(tuple(updated if c.id == second else c for c in book.cases),
                            book.selected)

        ledger, root = self.ledger()
        ledger.transact(root, operation_for("adopt-raced"),
                        canonical_json({"adopt": log_capture}), adopt)
        # A preparation leases its evidence, so it waits for maintenance to finish.
        preparing = self.process("action", "prepare", *self.here(), "--action", "raced",
                                 "--commit-args", json.dumps(["-m", "second"]),
                                 "--request-id", "prepare-raced")
        time.sleep(0.5)
        self.assertIsNone(preparing.poll())
        release.set()
        thread.join(30)
        out, err = preparing.communicate(timeout=120)
        self.assertEqual(preparing.returncode, 0, (out, err))
        self.assertNotIn("error", box)
        dropped = {d["subject"]: d["reason"] for d in box["result"]["dropped"]}
        self.assertIn(log_capture, dropped)
        self.assertIn(f"open_case:{self.case}", dropped[log_capture])
        self.assertIn(self.message, box["result"]["deleted"])  # Unrelated steps still apply.
        self.assertEqual(self.availability(log_capture), "owned_original")
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        self.reachable()

    def test_gc_against_a_new_reference_and_prepared_action(self):
        log_capture = next(c for c in self.captures_of(self.first) if c != self.message)
        plan, path = self.plan(200)
        self.assertIn(log_capture, plan["delete"])
        self.second_case()
        thread, release, box = self.paused_apply(path)
        # A new case records the same log bytes while maintenance holds the guard.
        recording = self.process("done", *self.here(), "--gate", "test/unit", "--file",
                                 str(self.log), "--request-id", "second-unit")
        time.sleep(0.5)
        self.assertIsNone(recording.poll())  # Waiting for the collection guard.
        release.set()
        thread.join(30)
        out, err = recording.communicate(timeout=120)
        self.assertEqual(recording.returncode, 0, (out, err))
        self.assertNotIn("error", box)
        for gate in ("review/diff", "test/integration"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok " + gate,
                     "--request-id", "second-" + gate)
        self.cli("action", "prepare", *self.here(), "--action", "after-gc", "--commit-args",
                 json.dumps(["-m", "second"]), "--request-id", "prepare-second")
        self.assertTrue(self.cli("check", *self.here())["result"]["ready"])
        rows = self.cli("evidence", *self.here())["result"]
        self.assertNotIn("deleted_by_policy", json.dumps(rows))
        # The new attachment kept (or rewrote) the bytes the deleted one shared.
        logged = digest_bytes(self.log.read_bytes())
        units = [c for c in self.captures_of(self.case) if self.object_of(c) == logged]
        self.assertEqual(len(units), 1)
        self.assertEqual(self.availability(units[0]), "owned_original")
        ledger, root = self.ledger()
        self.assertEqual(read_object(root, logged), self.log.read_bytes())
        self.reachable()


class Interruption(MaintenanceFixture):
    def unrelated(self):
        """Evidence of a younger open case: nothing may happen to it."""
        self.second_case()
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "keep me",
                 "--request-id", "keep")
        capture = next(c for c in self.captures_of(self.case)
                       if self.payload(c) == b"keep me")
        return capture

    def test_disk_failures_leave_a_resumable_intent(self):
        keep = self.unrelated()
        plan, path = self.plan(10)
        self.assertTrue(plan["pack"])
        failing = mock.patch("ledgislate.storage.representations.write_durable",
                             side_effect=StorageFailure("no space left on device"))
        with failing:
            self.assertEqual(self.apply(path, expect=3)["error"]["code"], "storage_failure")
        self.assertEqual(len(self.intents()), 1)
        self.assertEqual(self.availability(self.message), "owned_original")
        self.assertEqual(self.payload(keep), b"keep me")
        self.reachable()
        resumed = self.apply(path)["result"]
        self.assertEqual(sorted(resumed["packed"]), sorted(plan["pack"]))
        self.assertEqual(self.intents(), [])
        # A deletion failing after its tombstones finishes on the exact retry.
        plan, path = self.plan(200)
        with mock.patch("ledgislate.storage.deletion.drop_packed",
                        side_effect=StorageFailure("I/O error")):
            self.apply(path, expect=3)
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.assertEqual(len(self.intents()), 1)
        self.apply(path)
        self.assertEqual(self.intents(), [])
        self.assertIsNone(read_object(self.ledger()[1], self.object_of(self.message)))
        self.assertEqual(self.payload(keep), b"keep me")
        self.reachable()

    def test_a_killed_apply_is_resumed_by_an_exact_retry(self):
        keep = self.unrelated()
        plan, path = self.plan(200)
        script = ("import os, sys\n"
                  "import ledgislate.storage.deletion as deletion\n"
                  "def die(*args, **kwargs):\n"
                  "    os._exit(9)\n"
                  "deletion.sync_directory = die\n"
                  "from ledgislate.wiring import main\n"
                  "sys.exit(main(sys.argv[1:]))\n")
        killed = subprocess.run(
            [sys.executable, "-B", "-c", script, "maintenance", "apply", "--plan", str(path),
             "--state-root", str(self.state), "--json"], capture_output=True, text=True,
            env={**self.env, "PYTHONPATH": RUNTIME}, timeout=120)
        self.assertEqual(killed.returncode, 9, killed.stderr)
        self.assertEqual(len(self.intents()), 1)
        self.assertEqual(self.availability(self.message), "deleted_by_policy")
        self.assertEqual(self.payload(keep), b"keep me")
        applied = self.apply(path)["result"]
        self.assertEqual(applied["publication"]["state"], "published")
        self.assertEqual(sorted(applied["deleted"]), sorted(plan["delete"]))
        self.assertEqual(self.intents(), [])
        self.assertEqual(self.apply(path)["publication"]["state"], "replayed")
        self.assertEqual(self.payload(keep), b"keep me")
        self.reachable()


if __name__ == "__main__":
    unittest.main()
