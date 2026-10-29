"""Task 18.03: lock ordering, wait policy and concurrent external-action paths.

Real processes race through the public CLI. The test holds the ledger writer
lock as a deterministic barrier while the racers start, proves they are
waiting, then releases it. Each scenario keeps a trace (start order, exit
status, outcome and published sequence) and asserts that the serialized
outcome is consistent:

- independent cases all make progress;
- conflicting same-epoch operations serialize safely, or exactly one of
  them is refused with a typed conflict;
- a preparation racing a reset never yields a valid preparation of a stale
  epoch;
- recovery racing writers finishes, and writers either wait for it or are
  refused as pending;
- captures wait for exclusive collection (GC) and then succeed;
- a wrapped commit whose installed hook re-enters the ledger finishes while
  an independent writer races it;
- the writer wait policy is explicit: immediate, bounded, or released.
"""

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import canonical_json, parse_id
from ledgislate.storage.files import collection_guard
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME
from test_hooks_post_commit import PostCommitFixture
from test_cli_recording import RecordingFixture


# Read before fixtures sanitize the environment: where to retain race traces.
TRACE_DIR = os.environ.get("LEDGISLATE_TRACE_DIR")


class Racers:
    """Start CLI processes behind a held writer lock; collect a trace."""

    def __init__(self, test):
        self.test, self.started, self.trace = test, [], []

    def __enter__(self):
        # The writer lock is the root directory itself since 32.03.
        self.descriptor = os.open(self.test.state, os.O_RDONLY | os.O_DIRECTORY)
        fcntl.flock(self.descriptor, fcntl.LOCK_EX)
        return self

    def start(self, label, *argv, env=None):
        process = subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root",
             str(self.test.state), "--json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={**self.test.env, "PYTHONPATH": RUNTIME, **(env or {})})
        self.started.append((label, process, time.monotonic()))
        return process

    def release(self):
        time.sleep(0.5)
        for label, process, _ in self.started:
            self.test.assertIsNone(process.poll(), f"{label} did not wait for the lock")
        fcntl.flock(self.descriptor, fcntl.LOCK_UN)
        os.close(self.descriptor)
        self.descriptor = None
        for label, process, began in self.started:
            out, err = process.communicate(timeout=120)
            lines = [l for l in (out or err).splitlines() if l.startswith("{")]
            envelope = json.loads(lines[-1]) if lines else {}
            publication = envelope.get("publication") or {}
            self.trace.append({"label": label, "exit": process.returncode,
                               "seconds": round(time.monotonic() - began, 2),
                               "error": (envelope.get("error") or {}).get("code"),
                               "message": (envelope.get("error") or {}).get("message"),
                               "sequence": publication.get("sequence"),
                               "state": publication.get("state")})
        self.retain()
        return {row["label"]: row for row in self.trace}

    def retain(self):
        """Keep the trace as a file: LEDGISLATE_TRACE_DIR when set, else the test's base."""
        folder = Path(TRACE_DIR or self.test.base / "traces")
        folder.mkdir(parents=True, exist_ok=True)
        rounds = getattr(self.test, "race_rounds", 0) + 1
        self.test.race_rounds = rounds
        self.path = folder / f"{self.test.id().rsplit('.', 1)[-1]}-round-{rounds}.json"
        self.path.write_text(json.dumps({"test": self.test.id(), "racers": self.trace},
                                        indent=1))

    def __exit__(self, *exc):
        if self.descriptor is not None:
            os.close(self.descriptor)
        for _, process, _ in self.started:
            if process.poll() is None:
                process.kill()


class LockFixture(RecordingFixture):
    def ledger(self):
        ledger = FileLedger()
        return ledger, ledger.admit_root(str(self.state))

    def stored_case(self, case_id=None):
        ledger, root = self.ledger()
        return ledger.load_cases(root).get(parse_id(case_id or self.case, "qualification"))


class Progress(LockFixture):
    def test_independent_cases_all_make_progress(self):
        cases = [self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                          "--request-id", f"begin-{index}")["result"]["qualification"]
                 for index in range(8)]
        with Racers(self) as racers:
            for index, case in enumerate(cases):
                racers.start(f"case-{index}", "done", "--qualification", case, "--gate",
                             "review/diff", "--message", f"independent {index}",
                             "--request-id", f"done-{index}")
            trace = racers.release()
        self.assertEqual([row["exit"] for row in trace.values()], [0] * 8, trace)
        sequences = sorted(row["sequence"] for row in trace.values())
        self.assertEqual(sequences, list(range(sequences[0], sequences[0] + 8)))  # Serialized.
        for case in cases:
            self.assertEqual(len(self.stored_case(case).qualification.results), 1)

    def test_conflicting_same_epoch_operations_serialize_safely(self):
        self.cli("done", *self.here(), "--gate", "test/unit", "--message", "first",
                 "--request-id", "first")
        revision = self.stored_case().qualification.revision
        with Racers(self) as racers:
            racers.start("reset", "reset", *self.here(), "--gate", "test/unit", "--reason",
                         "rerun", "--request-id", "reset")
            racers.start("result", "done", *self.here(), "--gate", "test/unit", "--message",
                         "second", "--request-id", "second")
            trace = racers.release()
        self.assertEqual((trace["reset"]["exit"], trace["result"]["exit"]), (0, 0), trace)
        case = self.stored_case()
        gate = next(g for g in case.qualification.gates if g.id == "test/unit")
        second = next(r for r in case.qualification.results
                      if r.id == gate.selected) if gate.selected else None
        if trace["reset"]["sequence"] < trace["result"]["sequence"]:
            # Reset first: the new result is recorded at the new epoch and selected.
            self.assertEqual((gate.epoch, second.epoch if second else None), (1, 1))
        else:
            # Result first: the reset makes it historical; nothing is selected now.
            self.assertEqual((gate.epoch, gate.selected), (1, None))
        # Guarded by the same expected revision, exactly one competitor wins.
        current = self.stored_case().qualification
        with Racers(self) as racers:
            for label in ("a", "b"):
                racers.start(label, "reset", *self.here(), "--gate", "review/diff", "--reason",
                             "guarded", "--expect-revision", str(current.revision),
                             "--expect-policy", current.policy_id,
                             "--request-id", "guarded-" + label)
            trace = racers.release()
        exits = sorted(row["exit"] for row in trace.values())
        self.assertEqual(exits, [0, 2], trace)
        refused = next(row for row in trace.values() if row["exit"] == 2)
        self.assertEqual(refused["error"], "conflict")
        self.assertGreater(self.stored_case().qualification.revision, revision)

    def test_a_preparation_racing_a_reset_is_never_valid_for_a_stale_epoch(self):
        for gate in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", gate, "--message", "ok " + gate,
                     "--request-id", "pass-" + gate)
        with Racers(self) as racers:
            racers.start("prepare", "action", "prepare", *self.here(), "--action", "raced",
                         "--commit-args", json.dumps(["-m", "x"]), "--request-id", "prepare")
            racers.start("reset", "reset", *self.here(), "--gate", "test/unit", "--reason",
                         "rerun", "--request-id", "reset")
            trace = racers.release()
        self.assertEqual(trace["reset"]["exit"], 0, trace)
        if trace["prepare"]["exit"] == 0:
            # Prepared before the reset: the reset invalidates it.
            self.assertLess(trace["prepare"]["sequence"], trace["reset"]["sequence"])
            verify = self.cli("action", "verify", *self.here(), "--action", "raced",
                              expect=1)["result"]
            self.assertIn("reset", verify["problems"])
        else:
            # Reset first: the case is no longer ready, so nothing is prepared.
            self.assertEqual(trace["prepare"]["error"], "not_ready", trace)
            self.assertEqual(self.stored_case().preparations, ())

    def test_recovery_racing_writers_finishes_cleanly(self):
        from ledgislate.cli.commands import operation_for
        from ledgislate.storage.cases import transact
        ledger, root = self.ledger()

        class Crash(Exception):
            pass

        def checkpoint(name):
            if name == "root:before:file-sync":
                raise Crash(name)

        with self.assertRaises(Crash):
            transact(root, operation_for("interrupted"), canonical_json({"x": 1}),
                     lambda book: book.__class__(book.cases, ()), checkpoint=checkpoint)
        with Racers(self) as racers:
            racers.start("recover", "recover")
            racers.start("writer", "done", "--qualification", self.case, "--gate",
                         "review/diff", "--message", "racing", "--request-id", "racing")
            trace = racers.release()
        self.assertEqual(trace["recover"]["exit"], 0, trace)
        writer = trace["writer"]
        self.assertTrue(writer["exit"] == 0 or writer["error"] == "pending_recovery", trace)
        self.assertTrue(self.cli("verify")["result"]["ok"])


class Sweeping(LockFixture):
    def test_a_publication_never_sweeps_another_process_s_live_temporaries(self):
        """Regression found by 18.03: a writer's sweep deleted live capture temporaries."""
        live = {}
        for folder in ("staging", "holds", "spool"):
            (self.state / folder).mkdir(exist_ok=True)
            path = self.state / folder / ".tmp-livecapture-cap_x.json"
            path.write_bytes(b"in progress")
            live[folder] = path
        (self.state / "writer-staging").mkdir(exist_ok=True)
        dead = {"writer-staging": self.state / "writer-staging" / ".tmp-deadwriter-s.json",
                "root": self.state / ".tmp-deadwriter-root.json"}
        # Beside the history, where writers before 30.09 made their temporaries.
        legacy = {folder: self.state / folder / f".tmp-deadwriter-{name}"
                  for folder, name in (("transactions", "t.json"), ("projections", "p.json"))}
        for path in (*dead.values(), *legacy.values()):
            path.write_bytes(b"left by a writer that died")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "publish",
                 "--request-id", "sweep")
        for folder, path in live.items():
            self.assertTrue(path.exists(), folder)  # Never touched.
        for folder, path in dead.items():
            self.assertFalse(path.exists(), folder)  # Swept under the writer lock.
        for folder, path in legacy.items():
            self.assertTrue(path.exists(), folder)  # Publication lists no history (30.09).
        ledger, root = self.ledger()
        from ledgislate.storage.recovery import recover
        recover(root)  # Explicit recovery sweeps them, still never a live temporary.
        for folder, path in legacy.items():
            self.assertFalse(path.exists(), folder)
        for folder, path in live.items():
            self.assertTrue(path.exists(), folder)


class Collection(LockFixture):
    def test_captures_wait_for_exclusive_collection_then_succeed(self):
        ledger, root = self.ledger()
        with collection_guard(root, exclusive=True):  # As maintenance holds it.
            process = subprocess.Popen(
                [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
                 "review/diff", "--message", "waits", "--request-id", "waits",
                 "--state-root", str(self.state), "--json"], stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, env={**self.env, "PYTHONPATH": RUNTIME})
            time.sleep(0.5)
            self.assertIsNone(process.poll())  # The capture waits for collection.
        out, err = process.communicate(timeout=120)
        self.assertEqual(process.returncode, 0, err)


class WaitPolicy(LockFixture):
    def test_the_writer_wait_is_explicit(self):
        def attempt(wait, request):
            return subprocess.run(
                [sys.executable, "-B", "-m", "ledgislate", "done", *self.here(), "--gate",
                 "review/diff", "--message", "m", "--request-id", request, "--state-root",
                 str(self.state), "--json"], capture_output=True, text=True, timeout=120,
                env={**self.env, "PYTHONPATH": RUNTIME, "LEDGISLATE_WRITER_WAIT": wait})

        descriptor = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY)  # 32.03
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            start = time.monotonic()
            now = attempt("0", "now")
            self.assertLess(time.monotonic() - start, 10)
            self.assertEqual(now.returncode, 2)
            self.assertIn("another writer holds the lock", now.stdout + now.stderr)
            start = time.monotonic()
            bounded = attempt("1", "bounded")
            self.assertGreaterEqual(time.monotonic() - start, 1)
            self.assertIn("waited 1s", bounded.stdout + bounded.stderr)
            invalid = attempt("soon", "invalid")
            self.assertIn("LEDGISLATE_WRITER_WAIT", invalid.stdout + invalid.stderr)
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)
        # Nothing was published by the refused attempts; the same request succeeds now.
        self.assertEqual(attempt("30", "now").returncode, 0)


class LockDiscipline:
    """Record child processes spawned, and guards taken, while this thread holds the writer lock."""

    def __enter__(self):
        import threading
        from ledgislate.storage import files
        self.files, self.threading = files, threading
        self.paths, self.held, self.violations, self.spawns = {}, {}, [], []
        self.locked = set()  # (role, "directory" or "file") of every lock taken.
        self.kinds = {}
        self.real = (files.FileOps.open, files.FileOps.close, files.FileOps.flock,
                     subprocess.Popen._execute_child)
        real_open, real_close, real_flock, real_exec = self.real

        def mine(name):
            return (name, threading.get_ident()) in self.held.values()

        def role(path):
            """Which lock a descriptor is: since 32.03 the writer lock is the root
            directory and the guard `objects/`, beside the legacy files."""
            text = str(path).rstrip("/")
            if not os.path.isdir(text):
                return os.path.basename(text)
            if os.path.basename(text) == "objects":
                return "collect.lock"
            if any(os.path.exists(os.path.join(text, name))
                   for name in ("root.json", "ledgislate.toml", "lock")):
                return "lock"
            return None

        def opened(path, flags, mode=0o777, *args, **kwargs):
            descriptor = real_open(path, flags, mode, *args, **kwargs)
            self.paths[descriptor] = role(path)
            self.kinds[descriptor] = "directory" if os.path.isdir(path) else "file"
            return descriptor

        def closed(descriptor):
            self.held.pop(descriptor, None)
            self.paths.pop(descriptor, None)
            return real_close(descriptor)

        def flocked(descriptor, operation):
            name = self.paths.get(descriptor)
            if name == "collect.lock" and not operation & fcntl.LOCK_UN and mine("lock"):
                self.violations.append("collection guard requested under the writer lock")
            result = real_flock(descriptor, operation)
            if name in ("lock", "collect.lock"):
                if operation & fcntl.LOCK_UN:
                    self.held.pop(descriptor, None)
                else:
                    self.held[descriptor] = (name, threading.get_ident())
                    self.locked.add((name, self.kinds.get(descriptor)))
            return result

        def executed(process, args, *rest, **kwargs):
            self.spawns.append(args)
            if mine("lock"):
                self.violations.append(f"spawned {args!r} under the writer lock")
            return real_exec(process, args, *rest, **kwargs)

        files.FileOps.open, files.FileOps.close = staticmethod(opened), staticmethod(closed)
        files.FileOps.flock = staticmethod(flocked)
        subprocess.Popen._execute_child = executed
        return self

    def __exit__(self, *exc):
        real_open, real_close, real_flock, real_exec = self.real
        self.files.FileOps.open, self.files.FileOps.close = (staticmethod(real_open),
                                                             staticmethod(real_close))
        self.files.FileOps.flock = staticmethod(real_flock)
        subprocess.Popen._execute_child = real_exec


class NoExternalWorkUnderLocks(PostCommitFixture):
    def test_git_editors_and_maintenance_never_run_under_the_writer_lock(self):
        with LockDiscipline() as trace:
            import contextlib
            import io
            from ledgislate.wiring import main
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main(["git", "commit", *self.here(),
                               "--request-id", "traced-commit", "--state-root", str(self.state),
                               "--json", "--", "-m", "traced"])
            self.assertEqual(status, 0, (out.getvalue(), err.getvalue()))
            committed = json.loads(out.getvalue())
            self.cli("recover")
            self.cli("backup", "--output", str(self.base / "traced backup"))
            self.cli("diagnose")
        self.assertEqual(committed["result"]["ledger_outcome"], "finalized")
        self.assertTrue(any("git" in str(args[0]) for args in trace.spawns))  # Positive control.
        # And the locks traced are the directories since 32.03 (with the legacy files).
        self.assertLessEqual({("lock", "directory"), ("collect.lock", "directory")},
                             trace.locked)
        self.assertEqual(trace.violations, [])


from test_retention_holds import HoldsFixture  # noqa: E402


class GarbageCollection(HoldsFixture):
    def test_gc_capture_and_pin_processes_serialize_without_losing_bytes(self):
        from ledgislate.domain.retention import DAY
        finalized_at = self.finalize_first()
        first = self.case
        message = next(c for c in self.captures_of(first)
                       if self.availability(c) == "owned_original"
                       and self.object_bytes(c) == b"first case only: reviewed")
        (self.repo_path / "src/app.py").write_text("second change\n")
        self.git(self.repo_path, "add", "src/app.py")
        second = self.cli("begin", *self.here(), "--profile", "commit", "--request-id",
                          "begin-2")["result"]["qualification"]
        plan = self.cli("maintenance", "plan", "--at", str(finalized_at + 200 * DAY))["result"]
        self.assertIn(message, plan["delete"])
        path = self.base / "plan.json"
        path.write_text(json.dumps(plan))
        with Racers(self) as racers:
            racers.start("gc", "maintenance", "apply", "--plan", str(path))
            racers.start("capture", "done", "--qualification", second, "--gate", "test/unit",
                         "--file", str(self.log), "--request-id", "same-bytes")
            racers.start("pin", "retention", "pin", "--capture", message, "--reason", "raced")
            trace = racers.release()
        self.assertTrue(racers.path.exists())  # The trace is retained.
        self.assertEqual((trace["gc"]["exit"], trace["capture"]["exit"]), (0, 0), trace)
        if trace["pin"]["exit"] == 0:
            # The pin landed before the deletion's revalidation: it is honoured.
            self.assertEqual(self.availability(message), "owned_original", trace)
        else:
            # The deletion came first: the pin fails visibly instead of pinning nothing.
            self.assertEqual(trace["pin"]["error"], "conflict", trace)
            self.assertEqual(self.availability(message), "deleted_by_policy", trace)
        unit = next(c for c in self.captures_of(second))
        self.assertEqual(self.availability(unit), "owned_original", trace)
        self.assertEqual(self.object_bytes(unit), self.log.read_bytes())
        report = self.cli("verify", "--payloads")["result"]
        self.assertTrue(report["ok"], (report["problems"], trace))

    def availability(self, capture):
        from ledgislate.storage.inspection import inspect
        ledger, root = self.ledger()
        return inspect(root, parse_id(capture, "capture")).availability

    def object_bytes(self, capture):
        from ledgislate.storage.evidence import read_capture_metadata
        from ledgislate.storage.representations import read_object
        ledger, root = self.ledger()
        return read_object(root, read_capture_metadata(root, parse_id(capture, "capture")).object)


class HookReentry(PostCommitFixture):
    def test_a_wrapped_commit_with_a_reentrant_hook_finishes_under_contention(self):
        other = self.cli("begin", *self.here(), "--profile", "commit", "--no-select",
                         "--request-id", "other")["result"]["qualification"]
        wrapper = subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", "git", "commit", "--state-root",
             str(self.state), "--repository", str(self.repo_path), "--request-id", "wrapped",
             "--json", "--", "-m", "wrapped"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env={**self.env, "PYTHONPATH": RUNTIME})
        writers = [subprocess.Popen(
            [sys.executable, "-B", "-m", "ledgislate", "done", "--qualification", other,
             "--gate", "review/diff", "--message", f"racing {index}", "--request-id",
             f"racing-{index}", "--state-root", str(self.state), "--json"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**self.env, "PYTHONPATH": RUNTIME}) for index in range(3)]
        out, err = wrapper.communicate(timeout=180)  # A deadlock would time out here.
        self.assertEqual(wrapper.returncode, 0, (out, err))
        self.assertEqual(json.loads(out)["result"]["ledger_outcome"], "finalized")
        for writer in writers:
            w_out, w_err = writer.communicate(timeout=180)
            self.assertEqual(writer.returncode, 0, w_err)
        self.assertEqual(self.spool()["entries"], [])
        self.assertEqual([r.state for r in self.stored().actions], ["finalized"])


if __name__ == "__main__":
    unittest.main()
