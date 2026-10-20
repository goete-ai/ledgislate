"""Task 10.02: exact output and bounded process observations through FileLedger.

These are real subprocesses: flooding, hanging, self-signalling, cancellation,
background descendants and pipes whose other end has closed. ENOSPC is supplied
by the kernel's /dev/full device at the output-only FileOps seam; finalization
faults are explicit OSErrors at that same seam. Parent readiness uses files and
bounded polling, never an assumed sleep long enough for a child to have started.
"""

from dataclasses import asdict, replace
import errno
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.contracts import evaluate
from ledgislate.domain.errors import Conflict
from ledgislate.domain.executions import CapturePolicy
from ledgislate.domain.identity import parse_digest, parse_id
from ledgislate.execution import process as capture_module
from ledgislate.execution import runner as runner_module
from ledgislate.storage.evidence import read_capture
from ledgislate.storage.files import FileOps
from ledgislate.storage.lifetimes import reclaim
from ledgislate.storage.snapshots import snapshot as storage_snapshot
from test_execution_runner import ExecutionFixture
from test_storage_files import listing
from platform_support import requires_execution_capture


def live_process(pid):
    """Check this namespace's PID, even when /proc exposes ancestor PIDs.

    The kernel's local kill probe establishes existence. Only a matching PID
    namespace inode and NSpid identity may turn that result into a zombie
    observation; an unrelated /proc/<local-pid> must never supply the answer.
    This is a test-side witness independent of the production supervisor.
    """
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    namespace = (Path("/proc/self/ns/pid")).stat().st_ino
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            if (entry / "ns/pid").stat().st_ino != namespace:
                continue
            status = (entry / "status").read_text()
            identity = next((line.split()[1:] for line in status.splitlines()
                             if line.startswith("NSpid:")), ())
            if not identity or int(identity[-1]) != pid:
                continue
            state = (entry / "stat").read_text().rsplit(")", 1)[1].split()[0]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        return state not in ("Z", "X", "x")
    # A disappearing mapping needs another local existence probe. If it still
    # exists but cannot be mapped, remain conservative instead of inventing an
    # observation of termination from a host PID that merely shares its number.
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class OutputFaultOps(FileOps):
    """Fault only execution-spool operations, without breaking ledger publication."""

    def __init__(self, kind, *, witness_fd=None):
        self.kind, self.witness_fd = kind, witness_fd
        self.spools = set()
        self.faults = []
        self.prefix_written = False

    def open(self, path, flags, mode=0o777):
        descriptor = os.open(path, flags, mode)
        if (Path(path).name.startswith(".tmp-execution-")
                and not Path(path).name.endswith("-metadata")):
            self.spools.add(descriptor)
        return descriptor

    def close(self, descriptor):
        self.spools.discard(descriptor)
        return os.close(descriptor)

    def write(self, descriptor, data):
        if descriptor in self.spools and self.kind in ("full", "pipe"):
            if self.kind == "full" and not self.prefix_written:
                self.prefix_written = True
                return os.write(descriptor, data[:17])
            try:
                return os.write(self.witness_fd, data)
            except OSError as error:
                self.faults.append(error.errno)
                raise
        return os.write(descriptor, data)

    def sync_file(self, descriptor):
        if descriptor in self.spools and self.kind == "sync":
            self.faults.append(errno.EIO)
            raise OSError(errno.EIO, "injected execution output sync failure")
        return super().sync_file(descriptor)

    def link(self, source, destination):
        if Path(source).name.startswith(".tmp-execution-") and self.kind == "link":
            self.faults.append(errno.EIO)
            raise OSError(errno.EIO, "injected execution output publication failure")
        return os.link(source, destination)


class NamespaceIdentity(unittest.TestCase):
    """Coordinate-system negatives for an ancestor-mounted Linux /proc.

    Real subprocess rows below exercise the mounted procfs. These small
    deterministic fixtures add aliases that a single host may not naturally
    supply: sibling namespaces can contain the same local PID simultaneously.
    """

    def test_profiles_keep_local_and_procfs_ids_distinct_and_reject_contradictions(self):
        for pids, groups in (((7,), (3,)), ((42007, 7), (42003, 3)),
                             ((42007, 107, 7), (42003, 103, 3))):
            with self.subTest(pids=pids, groups=groups):
                status = {"NSpid": pids, "NSpgid": groups}
                with mock.patch.object(capture_module, "_read_status", return_value=status), \
                        mock.patch.object(capture_module, "_read_identity", return_value=("R", groups[0])), \
                        mock.patch.object(capture_module, "_namespace_key", return_value=(11, 101)), \
                        mock.patch.object(capture_module.os, "getpid", return_value=7), \
                        mock.patch.object(capture_module.os, "getpgrp", return_value=3):
                    observed = capture_module._namespace_profile()
                self.assertEqual(observed,
                                 capture_module._ProcNamespace((11, 101), len(pids), pids[0], groups[0]))
        bad = ({"NSpid": (42007, 8), "NSpgid": (42003, 3)},
               {"NSpid": (42007, 7), "NSpgid": (42003, 4)},
               {"NSpid": (42007, 7), "NSpgid": (42004, 3)},
               {"NSpid": (42007, 7), "NSpgid": (3,)}, {})
        for status in bad:
            with self.subTest(status=status):
                with mock.patch.object(capture_module, "_read_status", return_value=status), \
                        mock.patch.object(capture_module, "_read_identity", return_value=("R", 42003)), \
                        mock.patch.object(capture_module.os, "getpid", return_value=7), \
                        mock.patch.object(capture_module.os, "getpgrp", return_value=3):
                    with self.assertRaises(OSError):
                        capture_module._namespace_profile()

    def test_child_mapping_requires_namespace_identity_despite_same_local_pid_decoys(self):
        local_pid = 17
        profile = capture_module._ProcNamespace((11, 101), 2, 42007, 42003)
        statuses = {
            17: {"NSpid": (17,), "NSpgid": (17,), "PPid": (1,)},
            31017: {"NSpid": (31017, 17), "NSpgid": (31017, 17), "PPid": (42007,)},
            42017: {"NSpid": (42017, 17), "NSpgid": (42017, 17), "PPid": (42007,)},
        }
        namespaces = {17: (11, 1), 31017: (11, 202), 42017: (11, 101)}
        with mock.patch.object(capture_module, "_proc_pids", return_value=iter(statuses)), \
                mock.patch.object(capture_module, "_read_status", side_effect=statuses.__getitem__), \
                mock.patch.object(capture_module, "_namespace_key", side_effect=namespaces.__getitem__), \
                mock.patch.object(capture_module, "_read_identity", return_value=("S", 42017)) as identity, \
                mock.patch.object(capture_module.os, "killpg") as signals:
            self.assertEqual(capture_module._locate_group(local_pid, profile), (42017, 42017))
        identity.assert_called_once_with(42017)
        signals.assert_not_called()
        ordinary = capture_module._ProcNamespace((11, 101), 1, 7, 3)
        with mock.patch.object(capture_module, "_proc_pids", return_value=iter((17,))), \
                mock.patch.object(capture_module, "_read_status", return_value={
                    "NSpid": (17,), "NSpgid": (17,), "PPid": (7,)}), \
                mock.patch.object(capture_module, "_namespace_key", return_value=(11, 101)), \
                mock.patch.object(capture_module, "_read_identity", return_value=("S", 17)):
            self.assertEqual(capture_module._locate_group(17, ordinary), (17, 17))

    def test_mapping_refuses_wrong_parent_group_depth_and_namespace_without_signalling(self):
        profile = capture_module._ProcNamespace((11, 101), 2, 42007, 42003)
        valid = {"NSpid": (42017, 17), "NSpgid": (42017, 17), "PPid": (42007,)}
        variants = (
            ({**valid, "PPid": (42008,)}, (11, 101), 42017),
            ({**valid, "NSpgid": (42017, 18)}, (11, 101), 42017),
            ({**valid, "NSpgid": (42018, 17)}, (11, 101), 42017),
            ({**valid, "NSpid": (17,)}, (11, 101), 42017),
            ({**valid, "NSpid": (42018, 17)}, (11, 101), 42017),
            (valid, (11, 202), 42017),
        )
        for status, namespace, group in variants:
            with self.subTest(status=status, namespace=namespace):
                with mock.patch.object(capture_module, "_proc_pids", return_value=iter((42017,))), \
                        mock.patch.object(capture_module, "_read_status", return_value=status), \
                        mock.patch.object(capture_module, "_namespace_key", return_value=namespace), \
                        mock.patch.object(capture_module, "_read_identity", return_value=("S", group)), \
                        mock.patch.object(capture_module.os, "killpg") as signals:
                    with self.assertRaises(OSError):
                        capture_module._locate_group(17, profile)
                signals.assert_not_called()


class CaptureFixture(ExecutionFixture):
    def setUp(self):
        super().setUp()
        self.assertEqual(sys.platform, "linux", "the supported capture profile uses Linux /proc")
        self.children = []
        self.markers = []
        self.addCleanup(self.stop_children)

    def stop_children(self):
        for marker in self.markers:
            if marker.exists() and marker.read_text().strip():
                self.children.append(int(marker.read_text()))
        for pid in set(self.children):
            if live_process(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def marker(self, name):
        path = self.result_path(name)
        self.markers.append(path)
        return path

    def wait_for(self, predicate, detail, *, timeout=5, worker=None):
        deadline = time.monotonic() + timeout
        while not predicate():
            if worker is not None and worker.poll() is not None:
                out, err = worker.communicate()
                self.fail(f"worker exited before {detail}: {worker.returncode}; "
                          f"stdout={out!r}; stderr={err!r}")
            if time.monotonic() >= deadline:
                self.fail(f"timed out waiting for {detail}")
            threading.Event().wait(0.01)

    def wait_ready(self, marker, *, worker=None):
        self.wait_for(lambda: marker.exists() and bool(marker.read_text()),
                      str(marker), worker=worker)
        pid = int(marker.read_text())
        self.children.append(pid)
        return pid

    def assert_stopped(self, pid):
        self.wait_for(lambda: not live_process(pid), f"process {pid} to terminate", timeout=3)

    def policy(self, **changes):
        return replace(CapturePolicy(timeout_ms=3000, terminate_grace_ms=50,
                                     drain_timeout_ms=100), **changes)

    def capture(self, case_id, ticket, command, *, policy=None, destination=None, cancel=None):
        return self.ledger.run_candidate(
            self.root, case_id, ticket.id, command,
            destination=destination or self.destination(),
            capture_policy=policy or self.policy(), cancel=cancel)

    def prepared(self, *, name="work"):
        _, candidate = self.snapshot(name=name)
        case_id, ticket = self.open(candidate)
        return candidate, case_id, ticket

    def assert_observation(self, run, case_id, *, launched=True):
        case = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(case.executions[-1], run)
        self.assertEqual(case.qualification.results, ())
        self.assertIsNone(case.qualification.gates[0].selected)
        self.assertFalse(evaluate(case.qualification).ready)
        self.assertEqual(run.process_completeness, "parent_only")
        if not launched:
            for name in ("pid", "pgid", "process_started_at", "process_ended_at",
                         "returncode", "signal", "receipt"):
                self.assertIsNone(getattr(run, name), name)
            self.assertEqual(run.cleanup, "not_started")
            return
        self.assertIsInstance(run.process_started_at, int)
        self.assertIsInstance(run.process_ended_at, int)
        self.assertLessEqual(run.started_at, run.process_started_at)
        self.assertLessEqual(run.process_started_at, run.process_ended_at)
        self.assertLessEqual(run.process_ended_at, run.ended_at)
        self.assertGreater(run.pid, 0)
        self.assertEqual(run.pid, run.pgid)
        self.assert_stopped(run.pid)
        if run.receipt is not None:
            self.assertEqual(dict(run.receipt.facts)["process_completeness"], "parent_only")
            self.assertEqual(dict(run.receipt.facts)["output_capture"], run.output_capture)

    def output_bytes(self, output):
        record = read_capture(self.root, parse_id(output.capture_id, "capture"))
        self.assertEqual((str(record.object), record.size), (output.object_id, output.size))
        facts = dict(record.facts)
        self.assertEqual((record.kind, facts["stream"], facts["encoding"]),
                         ("file", output.stream, "binary"))
        self.assertEqual(facts["observed_bytes"], str(output.observed_bytes))
        for name in ("eof", "complete", "truncated", "interrupted"):
            self.assertEqual(facts[name], str(getattr(output, name)).lower())
        self.assertEqual(facts.get("error"), output.error)
        return (self.root.path / "objects" / "sha256" /
                parse_digest(output.object_id).hex).read_bytes()

    def assert_complete_stream(self, output, stream, expected):
        self.assertEqual(output.stream, stream)
        self.assertEqual(self.output_bytes(output), expected)
        self.assertEqual((output.size, output.observed_bytes), (len(expected), len(expected)))
        self.assertEqual((output.eof, output.complete, output.truncated,
                          output.interrupted, output.error), (True, True, False, False, None))

    def output_fault(self, ops):
        original = runner_module.ExecutionOutput

        def factory(*args, **kwargs):
            stream = kwargs.get("stream", args[2] if len(args) > 2 else None)
            if stream == "stdout":
                kwargs["ops"] = ops
            return original(*args, **kwargs)

        return mock.patch.object(runner_module, "ExecutionOutput", side_effect=factory)

    def start_worker(self, case_id, ticket, command, *, policy=None):
        request, result = self.result_path("worker-request.json"), self.result_path("worker-result.json")
        request.write_text(json.dumps({
            "root": str(self.root.path), "case": str(case_id), "ticket": str(ticket.id),
            "argv": list(command.argv), "destination": str(self.destination()),
            "policy": asdict(policy or self.policy(timeout_ms=8000)), "result": str(result),
        }))
        worker = subprocess.Popen(
            (sys.executable, "-I", "-B", str(ROOT / "tests" / "execution_capture_worker.py"),
             str(request)), cwd=ROOT, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)

        def cleanup():
            if worker.poll() is None:
                worker.kill()
            worker.communicate(timeout=5)

        self.addCleanup(cleanup)
        return worker, result

    def finish_worker(self, worker, result, case_id):
        out, err = worker.communicate(timeout=6)
        self.assertEqual(worker.returncode, 0, (out, err))
        self.assertEqual(out, b"")
        value = json.loads(result.read_text())
        self.assertTrue(value["handlers_restored"])
        run = self.ledger.load_cases(self.root).get(case_id).executions[-1]
        self.assertEqual(value["state"], run.state)
        self.assert_observation(run, case_id)
        return run


@requires_execution_capture
class CapturedOutput(CaptureFixture):
    def test_binary_streams_are_separate_owned_exact_objects(self):
        _, case_id, ticket = self.prepared()
        stdout, stderr = b"out\x00\xff\xfe\n", b"err\x80\x00\r\n"
        run = self.capture(case_id, ticket, self.script(
            "import os; os.write(1, bytes.fromhex('6f757400fffe0a')); "
            "os.write(2, bytes.fromhex('65727280000d0a'))"))
        self.assertEqual((run.state, run.returncode, run.error), ("finished", 0, None))
        self.assertEqual((run.output_capture, run.signal, run.cancel_signal), ("complete", None, None))
        self.assert_complete_stream(run.stdout, "stdout", stdout)
        self.assert_complete_stream(run.stderr, "stderr", stderr)
        self.assertNotEqual(run.stdout.capture_id, run.stderr.capture_id)
        self.assertNotEqual(run.stdout.object_id, run.stderr.object_id)
        for output in (run.stdout, run.stderr):
            facts = dict(read_capture(self.root, parse_id(output.capture_id, "capture")).facts)
            self.assertEqual((facts["request"], facts["ticket"], facts["candidate"], facts["epoch"]),
                             (run.request, str(ticket.id), ticket.candidate, str(ticket.epoch)))
        self.assert_observation(run, case_id)

    def test_empty_streams_share_bytes_but_keep_distinct_capture_identities(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script("pass"))
        self.assertEqual((run.state, run.returncode, run.output_capture), ("finished", 0, "complete"))
        self.assert_complete_stream(run.stdout, "stdout", b"")
        self.assert_complete_stream(run.stderr, "stderr", b"")
        self.assertNotEqual(run.stdout.capture_id, run.stderr.capture_id)
        self.assertEqual(run.stdout.object_id, run.stderr.object_id)
        self.assert_observation(run, case_id)

    def test_nonzero_parent_exit_retains_complete_output_without_selecting_a_gate(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script(
            "import os; os.write(1,b'before failure\\n'); os.write(2,b'reason\\n'); "
            "raise SystemExit(7)"))
        self.assertEqual((run.state, run.returncode, run.error), ("finished", 7, None))
        self.assert_complete_stream(run.stdout, "stdout", b"before failure\n")
        self.assert_complete_stream(run.stderr, "stderr", b"reason\n")
        self.assert_observation(run, case_id)

    def test_both_streams_flood_concurrently_without_deadlock_or_decoding(self):
        _, case_id, ticket = self.prepared()
        command = self.script(
            "import os, threading\n"
            "def flood(fd, block):\n"
            " for _ in range(256):\n"
            "  view=memoryview(block)\n"
            "  while view: view=view[os.write(fd,view):]\n"
            "threads=[threading.Thread(target=flood,args=(1,bytes(range(256))*16)),\n"
            " threading.Thread(target=flood,args=(2,bytes(reversed(range(256)))*16))]\n"
            "for thread in threads: thread.start()\n"
            "for thread in threads: thread.join()\n")
        run = self.capture(case_id, ticket, command,
                           policy=self.policy(max_output_bytes=2 * 1024 * 1024, timeout_ms=5000))
        self.assertEqual((run.state, run.returncode), ("finished", 0))
        self.assert_complete_stream(run.stdout, "stdout", bytes(range(256)) * 4096)
        self.assert_complete_stream(run.stderr, "stderr", bytes(reversed(range(256))) * 4096)
        self.assert_observation(run, case_id)

    def test_each_stream_quota_keeps_its_exact_prefix_and_cannot_report_success(self):
        _, candidate = self.snapshot()
        limit = 16384 + 13
        for stream, descriptor in (("stdout", 1), ("stderr", 2)):
            with self.subTest(stream=stream):
                case_id, ticket = self.open(candidate)
                run = self.capture(case_id, ticket, self.script(
                    "import os, signal, sys\n"
                    "block=bytes(range(256))*1024\n"
                    "while block: block=block[os.write(int(sys.argv[1]),block):]\n"
                    "signal.pause()\n", descriptor), policy=self.policy(max_output_bytes=limit))
                output = getattr(run, stream)
                self.assertEqual((run.state, run.termination_reason, run.output_capture),
                                 ("incomplete", "output_limit", "incomplete"))
                self.assertTrue(run.error)
                self.assertEqual(output.size, limit)
                self.assertGreater(output.observed_bytes, limit)
                self.assertEqual(self.output_bytes(output), (bytes(range(256)) * 1024)[:limit])
                self.assertTrue(output.truncated)
                self.assertFalse(output.complete)
                self.assert_observation(run, case_id)

    def test_output_is_retained_by_publication_and_detected_by_snapshot_verification(self):
        _, case_id, ticket = self.prepared()
        run = self.capture(case_id, ticket, self.script(
            "import os; os.write(1,b'owned stdout'); os.write(2,b'owned stderr')"))
        self.assertEqual(run.state, "finished")
        for folder in ("staging", "objects/sha256"):
            for path in (self.root.path / folder).iterdir():
                os.utime(path, (1, 1))
        report = reclaim(self.root, grace=0)
        for output in (run.stdout, run.stderr):
            self.assertNotIn(parse_digest(output.object_id), report.deleted_objects)
            self.assertNotIn(output.capture_id, report.abandoned_captures)
            read_capture(self.root, parse_id(output.capture_id, "capture"))
        self.assertTrue(storage_snapshot(self.root, verify_objects=True).coherent)
        path = self.root.path / "objects" / "sha256" / parse_digest(run.stdout.object_id).hex
        path.unlink()
        snapshot = storage_snapshot(self.root, verify_objects=True)
        self.assertFalse(snapshot.coherent)
        self.assertTrue(any(problem.subject == "object" and problem.name == run.stdout.object_id
                            for problem in snapshot.problems), snapshot.problems)

    def test_exact_retry_preserves_output_and_policy_is_part_of_request_identity(self):
        _, case_id, ticket = self.prepared()
        counter, destination = self.result_path("counter"), self.destination()
        command = self.script(
            "from pathlib import Path; import os,sys; p=Path(sys.argv[1]); "
            "p.write_text(str(int(p.read_text())+1 if p.exists() else 1)); os.write(1,b'once')",
            counter)
        policy = self.policy()
        first = self.capture(case_id, ticket, command, policy=policy, destination=destination)
        before = listing(self.root.path)
        retry = self.capture(case_id, ticket, command, policy=policy, destination=destination)
        self.assertEqual(first, retry)
        self.assertEqual(listing(self.root.path), before)
        self.assertEqual(counter.read_text(), "1")
        with self.assertRaises(Conflict):
            self.capture(case_id, ticket, command, policy=replace(policy, max_output_bytes=1),
                         destination=destination)
        self.assertEqual(counter.read_text(), "1")


@requires_execution_capture
class ProcessLifetime(CaptureFixture):
    def test_already_exited_child_is_mapped_without_reaping_or_false_incompleteness(self):
        _, case_id, ticket = self.prepared()
        real_popen = capture_module.subprocess.Popen
        statuses = []

        def exit_before_supervision(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            self.children.append(child.pid)

            def cleanup():
                if child.returncode is None:
                    try:
                        child.kill()
                    except ProcessLookupError:
                        pass
                    child.wait(timeout=5)

            self.addCleanup(cleanup)
            deadline = time.monotonic() + 3
            while True:
                observed = os.waitid(os.P_PID, child.pid,
                                     os.WEXITED | os.WNOHANG | os.WNOWAIT)
                if observed is not None and observed.si_pid == child.pid:
                    statuses.append((observed.si_pid, observed.si_code, observed.si_status))
                    break
                if time.monotonic() >= deadline:
                    self.fail("positive child did not exit before the bounded mapping barrier")
                threading.Event().wait(0.01)
            # Return the real Popen with its wait status deliberately untouched.
            # The supervisor must map a zombie leader, then consume that status
            # itself after process-group and output accounting are complete.
            self.assertIsNone(child.returncode)
            return child

        with mock.patch.object(capture_module.subprocess, "Popen", side_effect=exit_before_supervision):
            run = self.capture(case_id, ticket, self.script("pass"))
        self.assertEqual(statuses, [(run.pid, os.CLD_EXITED, 0)])
        self.assertEqual((run.state, run.returncode, run.error, run.termination_reason),
                         ("finished", 0, None, None))
        self.assert_complete_stream(run.stdout, "stdout", b"")
        self.assert_complete_stream(run.stderr, "stderr", b"")
        self.assert_observation(run, case_id)
        with self.assertRaises(ChildProcessError):
            os.waitid(os.P_PID, run.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)

    def test_preset_cancellation_records_nonexecution_and_retry_cannot_launch(self):
        _, case_id, ticket = self.prepared()
        cancel = threading.Event()
        cancel.set()
        sentinel, destination = self.result_path("must-not-start"), self.destination()
        command = self.script("from pathlib import Path; import sys; Path(sys.argv[1]).touch()",
                              sentinel)
        policy = self.policy()
        run = self.capture(case_id, ticket, command, cancel=cancel,
                           policy=policy, destination=destination)
        self.assertEqual((run.state, run.termination_reason, run.cancel_signal),
                         ("interrupted", "cancelled", None))
        self.assertEqual(run.output_capture, "incomplete")
        self.assertFalse(sentinel.exists())
        for output in (run.stdout, run.stderr):
            self.assertEqual(self.output_bytes(output), b"")
            self.assertFalse(output.eof)
            self.assertFalse(output.complete)
            self.assertTrue(output.interrupted)
        self.assert_observation(run, case_id, launched=False)
        before = listing(self.root.path)
        cancel.clear()
        replay = self.capture(case_id, ticket, command, cancel=cancel,
                              policy=policy, destination=destination)
        self.assertEqual(replay, run)
        self.assertEqual(listing(self.root.path), before)
        self.assertFalse(sentinel.exists())

    def test_timeout_terminates_a_hanging_child_and_records_actual_signal(self):
        _, case_id, ticket = self.prepared()
        ready = self.marker("timeout-pid")
        began = time.monotonic()
        run = self.capture(case_id, ticket, self.script(
            "import os, pathlib, signal, sys; "
            "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); "
            "os.write(1,b'ready\\n'); signal.pause()", ready),
            policy=self.policy(timeout_ms=1000))
        self.assertLess(time.monotonic() - began, 4)
        self.assertEqual((run.state, run.termination_reason), ("interrupted", "timeout"))
        self.assertEqual((run.returncode, run.signal, run.cancel_signal), (-signal.SIGTERM, signal.SIGTERM, None))
        self.assertEqual(run.cleanup, "term_sent")
        self.assertEqual(self.output_bytes(run.stdout), b"ready\n")
        self.assertEqual(run.output_capture, "incomplete")
        self.assertTrue(run.stdout.interrupted)
        self.assertFalse(run.stdout.complete)
        self.assert_observation(run, case_id)
        self.assert_stopped(int(ready.read_text()))

    def test_hang_ignoring_term_is_killed_after_the_recorded_grace_period(self):
        _, case_id, ticket = self.prepared()
        ready = self.marker("ignore-term-pid")
        run = self.capture(case_id, ticket, self.script(
            "import os,pathlib,signal,sys\n"
            "signal.signal(signal.SIGTERM,signal.SIG_IGN)\n"
            "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
            "while True: signal.pause()\n", ready), policy=self.policy(timeout_ms=1000))
        self.assertEqual((run.state, run.termination_reason, run.cleanup),
                         ("interrupted", "timeout", "kill_sent"))
        self.assertEqual((run.returncode, run.signal), (-signal.SIGKILL, signal.SIGKILL))
        self.assert_observation(run, case_id)
        self.assert_stopped(int(ready.read_text()))

    def test_parent_self_signal_is_distinct_from_runner_cancellation(self):
        _, candidate = self.snapshot()
        for number in (signal.SIGTERM, signal.SIGKILL):
            with self.subTest(signal=number):
                case_id, ticket = self.open(candidate)
                run = self.capture(case_id, ticket, self.script(
                    "import os,sys; os.write(1,b'before signal'); os.kill(os.getpid(),int(sys.argv[1]))",
                    number))
                self.assertEqual((run.state, run.termination_reason), ("interrupted", "signal"))
                self.assertEqual((run.returncode, run.signal, run.cancel_signal), (-number, number, None))
                self.assertEqual(self.output_bytes(run.stdout), b"before signal")
                self.assert_observation(run, case_id)

    def test_explicit_event_cancels_only_after_child_readiness(self):
        _, case_id, ticket = self.prepared()
        ready, cancel = self.marker("cancel-pid"), threading.Event()
        errors = []

        def cancel_ready_child():
            try:
                self.wait_ready(ready)
                cancel.set()
            except BaseException as error:
                errors.append(error)

        watcher = threading.Thread(target=cancel_ready_child)
        watcher.start()
        try:
            run = self.capture(case_id, ticket, self.script(
                "import os,pathlib,signal,sys; pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); "
                "signal.pause()", ready), cancel=cancel)
        finally:
            watcher.join(timeout=6)
        self.assertFalse(watcher.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual((run.state, run.termination_reason, run.cancel_signal),
                         ("interrupted", "cancelled", None))
        self.assertEqual(run.output_capture, "incomplete")
        self.assertTrue(run.stdout.interrupted)
        self.assert_observation(run, case_id)

    def test_runner_sigint_and_sigterm_publish_interruption_and_restore_handlers(self):
        _, candidate = self.snapshot()
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=number):
                case_id, ticket = self.open(candidate)
                ready = self.marker(f"runner-signal-{number}")
                worker, result = self.start_worker(case_id, ticket, self.script(
                    "import os,pathlib,signal,sys; "
                    "os.write(1,b'cancellable'); "
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); signal.pause()", ready))
                child = self.wait_ready(ready, worker=worker)
                worker.send_signal(number)
                run = self.finish_worker(worker, result, case_id)
                self.assertEqual((run.state, run.termination_reason, run.cancel_signal),
                                 ("interrupted", "signal", number))
                self.assertEqual(run.output_capture, "incomplete")
                self.assertTrue(run.stdout.interrupted)
                self.assertEqual(self.output_bytes(run.stdout), b"cancellable")
                self.assert_stopped(child)

    def test_worker_thread_event_cancellation_preserves_main_thread_signal_handlers(self):
        _, case_id, ticket = self.prepared()
        ready, cancel = self.marker("thread-cancel-pid"), threading.Event()
        handlers = {number: signal.getsignal(number) for number in (signal.SIGINT, signal.SIGTERM)}
        runs, errors = [], []

        def invoke():
            try:
                runs.append(self.capture(case_id, ticket, self.script(
                    "import os,pathlib,signal,sys; "
                    "os.write(1,b'thread cancel'); "
                    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); signal.pause()", ready),
                    cancel=cancel))
            except BaseException as error:
                errors.append(error)

        thread = threading.Thread(target=invoke)
        thread.start()
        try:
            self.wait_for(lambda: ready.exists() or not thread.is_alive(),
                          "worker-thread child readiness")
            self.assertEqual(errors, [])
            child = self.wait_ready(ready)
            self.assertEqual({number: signal.getsignal(number) for number in handlers}, handlers)
            self.assertTrue(thread.is_alive())
            cancel.set()
        finally:
            cancel.set()
            thread.join(timeout=6)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(runs), 1)
        self.assertEqual({number: signal.getsignal(number) for number in handlers}, handlers)
        run = runs[0]
        self.assertEqual((run.state, run.termination_reason, run.cancel_signal),
                         ("interrupted", "cancelled", None))
        self.assertEqual(run.output_capture, "incomplete")
        self.assertTrue(run.stdout.interrupted)
        self.assertEqual(self.output_bytes(run.stdout), b"thread cancel")
        self.assert_observation(run, case_id)
        self.assert_stopped(child)

    def test_same_group_descendants_are_cleaned_after_parent_exit_with_or_without_pipes(self):
        _, candidate = self.snapshot()
        for close_pipes in (False, True):
            with self.subTest(close_pipes=close_pipes):
                case_id, ticket = self.open(candidate)
                ready = self.marker(f"descendant-{close_pipes}")
                run = self.capture(case_id, ticket, self.script(
                    "import os,pathlib,signal,sys,time\n"
                    "ready=pathlib.Path(sys.argv[1]); pid=os.fork()\n"
                    "if pid == 0:\n"
                    " if sys.argv[2]=='closed': os.close(1); os.close(2)\n"
                    " else: os.write(1,b'background child\\n')\n"
                    " ready.write_text(str(os.getpid()))\n"
                    " while True: signal.pause()\n"
                    "deadline=time.monotonic()+3\n"
                    "while not ready.exists():\n"
                    " if time.monotonic()>deadline: raise RuntimeError('descendant readiness')\n"
                    " time.sleep(.01)\n"
                    "os._exit(0)\n", ready, "closed" if close_pipes else "open"))
                self.assertEqual((run.state, run.returncode, run.termination_reason),
                                 ("incomplete", 0, "background_descendants"))
                self.assertIn(run.cleanup, ("term_sent", "kill_sent"))
                self.assertEqual(self.output_bytes(run.stdout), b"" if close_pipes else b"background child\n")
                self.assert_observation(run, case_id)
                self.assert_stopped(int(ready.read_text()))

    def test_escaped_setsid_writer_has_bounded_drain_and_no_descendant_completion_claim(self):
        _, case_id, ticket = self.prepared()
        ready = self.marker("escaped-writer")
        began = time.monotonic()
        run = self.capture(case_id, ticket, self.script(
            "import os,pathlib,sys,time\n"
            "ready=pathlib.Path(sys.argv[1]); pid=os.fork()\n"
            "if pid == 0:\n"
            " os.setsid(); os.write(1,b'escaped\\n'); ready.write_text(str(os.getpid()))\n"
            " while True:\n"
            "  os.write(1,b'x'*1024); time.sleep(.01)\n"
            "deadline=time.monotonic()+3\n"
            "while not ready.exists():\n"
            " if time.monotonic()>deadline: raise RuntimeError('escape readiness')\n"
            " time.sleep(.01)\n"
            "os._exit(0)\n", ready))
        self.assertLess(time.monotonic() - began, 4)
        escaped = int(ready.read_text())
        self.children.append(escaped)
        self.assertEqual((run.state, run.returncode, run.termination_reason),
                         ("incomplete", 0, "pipe_timeout"))
        self.assertEqual(run.output_capture, "incomplete")
        self.assertFalse(run.stdout.eof)
        self.assertFalse(run.stdout.complete)
        self.assertTrue(run.stdout.interrupted)
        self.assertTrue(self.output_bytes(run.stdout).startswith(b"escaped\n"))
        self.assert_observation(run, case_id)
        # setsid deliberately leaves the supported process group. The test owns
        # teardown of this process; the run must not claim it observed its end.
        if live_process(escaped):
            os.kill(escaped, signal.SIGKILL)
        self.assert_stopped(escaped)

    def test_closed_output_eof_does_not_end_a_live_parent_and_writer_lock_is_free(self):
        candidate, case_id, ticket = self.prepared()
        ready, release = self.marker("closed-eof-pid"), self.result_path("release-child")
        worker, result = self.start_worker(case_id, ticket, self.script(
            "import os,pathlib,sys,time\n"
            "os.close(1); os.close(2)\n"
            "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
            "deadline=time.monotonic()+5\n"
            "while not pathlib.Path(sys.argv[2]).exists():\n"
            " if time.monotonic()>deadline: raise RuntimeError('release never published')\n"
            " time.sleep(.01)\n", ready, release))
        child = self.wait_ready(ready, worker=worker)
        self.assertIsNone(worker.poll())
        current = self.ledger.load_cases(self.root).get(case_id)
        self.assertEqual(current.executions[-1].state, "running")
        other_case, _ = self.open(candidate)
        self.assertNotEqual(other_case, case_id)
        self.assertTrue(live_process(child))
        release.touch()
        run = self.finish_worker(worker, result, case_id)
        self.assertEqual((run.state, run.returncode, run.output_capture), ("finished", 0, "complete"))
        self.assert_complete_stream(run.stdout, "stdout", b"")
        self.assert_complete_stream(run.stderr, "stderr", b"")


@requires_execution_capture
class FinalizationCancellation(CaptureFixture):
    """Cancellation after supervision cannot corrupt a completed observation.

    The process has exited and both pipes reached EOF before output objects are
    finalized. Late requests are handled inside the runner's signal scope while
    publication finishes, without changing the already observed command outcome
    or rewriting immutable output metadata after the fact.
    """

    def capture_with_late_request(self, candidate, *, number=None, phase="output"):
        case_id, ticket = self.open(candidate)
        destination, policy = self.destination(), self.policy()
        counter = self.result_path(f"late-finalization-{ticket.id}")
        command = self.script(
            "from pathlib import Path; import os,sys; p=Path(sys.argv[1]); "
            "p.write_text(str(int(p.read_text())+1 if p.exists() else 1)); "
            "os.write(1,b'completed stdout'); os.write(2,b'completed stderr')", counter)
        cancel, finalized, requests, publications = threading.Event(), [], [], []
        previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
        original_finish = runner_module.ExecutionOutput.finish
        original_transact = runner_module.transact

        def request_late_cancellation():
            requests.append(number)
            self.assertEqual(len(requests), 1)
            if number is None:
                cancel.set()
            else:
                # Never send this real signal unless the runner has already
                # installed its cooperative handler for the current scope.
                active = signal.getsignal(number)
                self.assertTrue(callable(active))
                self.assertIsNot(active, previous[number])
                os.kill(os.getpid(), number)

        def request_after_first_finalization(output, *, eof, interrupted):
            captured = original_finish(output, eof=eof, interrupted=interrupted)
            if output.stream == "stdout" and not finalized:
                self.assertTrue(captured.eof)
                self.assertTrue(captured.complete)
                finalized.append(captured)
                if phase == "output":
                    request_late_cancellation()
            return captured

        def request_before_terminal_publication(*args, **kwargs):
            publications.append(args[1])
            if phase == "publication" and len(publications) == 2:
                request_late_cancellation()
            return original_transact(*args, **kwargs)

        with mock.patch.object(runner_module.ExecutionOutput, "finish",
                               new=request_after_first_finalization), \
                mock.patch.object(runner_module, "transact", new=request_before_terminal_publication):
            run = self.capture(case_id, ticket, command, policy=policy,
                               destination=destination, cancel=cancel)
        self.assertEqual({sig: signal.getsignal(sig) for sig in previous}, previous)
        self.assertEqual(requests, [number])
        self.assertEqual(len(publications), 2)
        self.assertEqual(len(finalized), 1)
        self.assertEqual(run.stdout, finalized[0])
        self.assertEqual((run.state, run.returncode, run.error, run.signal,
                          run.cancel_signal, run.termination_reason, run.cleanup),
                         ("finished", 0, None, None, None, None, "not_needed"))
        self.assertEqual(run.output_capture, "complete")
        self.assert_complete_stream(run.stdout, "stdout", b"completed stdout")
        self.assert_complete_stream(run.stderr, "stderr", b"completed stderr")
        self.assert_observation(run, case_id)
        if number is None:
            self.assertTrue(cancel.is_set())
        before = listing(self.root.path)
        cancel.clear()
        replay = self.capture(case_id, ticket, command, policy=policy,
                              destination=destination, cancel=cancel)
        self.assertEqual(replay, run)
        self.assertEqual(listing(self.root.path), before)
        self.assertEqual(counter.read_text(), "1")

    def test_sigint_and_sigterm_during_output_finalization_keep_a_coherent_terminal_record(self):
        _, candidate = self.snapshot()
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=number):
                self.capture_with_late_request(candidate, number=number)

    def test_event_during_output_finalization_cannot_retroactively_cancel_completed_output(self):
        _, candidate = self.snapshot()
        self.capture_with_late_request(candidate)

    def test_signals_first_received_during_terminal_publication_preserve_completed_run(self):
        _, candidate = self.snapshot()
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=number):
                self.capture_with_late_request(candidate, number=number, phase="publication")


@requires_execution_capture
class BrokenOutput(CaptureFixture):
    def test_real_closed_read_descriptor_marks_capture_incomplete_and_stops_writer(self):
        _, case_id, ticket = self.prepared()
        real_read = capture_module._read
        failures = []

        def close_first_read(descriptor, size):
            if not failures:
                os.close(descriptor)
                try:
                    return real_read(descriptor, size)
                except OSError as error:
                    failures.append(error.errno)
                    raise
            return real_read(descriptor, size)

        with mock.patch.object(capture_module, "_read", side_effect=close_first_read):
            run = self.capture(case_id, ticket, self.script(
                "import os\nwhile True: os.write(1,b'closed reader'*4096)\n"))
        self.assertEqual(failures, [errno.EBADF])
        self.assertEqual((run.state, run.termination_reason, run.output_capture),
                         ("incomplete", "output_error", "incomplete"))
        self.assertFalse(run.stdout.complete)
        self.assertTrue(run.stdout.error)
        self.assert_observation(run, case_id)

    def test_kernel_broken_pipe_on_output_sink_is_not_a_pass(self):
        _, case_id, ticket = self.prepared()
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        ops = OutputFaultOps("pipe", witness_fd=writer)
        with self.output_fault(ops):
            run = self.capture(case_id, ticket, self.script(
                "import os,signal; os.write(1,b'kernel EPIPE witness'); signal.pause()"))
        self.assertEqual(ops.faults, [errno.EPIPE])
        self.assertEqual((run.state, run.termination_reason, run.output_capture),
                         ("incomplete", "output_error", "incomplete"))
        self.assertFalse(run.stdout.complete)
        self.assertTrue(run.stdout.error)
        self.assert_observation(run, case_id)

    def test_real_disk_full_preserves_only_written_prefix_and_healthy_control_passes(self):
        _, candidate = self.snapshot()
        case_id, ticket = self.open(candidate)
        full = os.open("/dev/full", os.O_WRONLY | os.O_CLOEXEC)
        self.addCleanup(os.close, full)
        ops = OutputFaultOps("full", witness_fd=full)
        expected = b"disk full witness " * 4096
        with self.output_fault(ops):
            run = self.capture(case_id, ticket, self.script(
                "import os,signal; os.write(1,b'disk full witness '*4096); signal.pause()"))
        self.assertEqual(ops.faults, [errno.ENOSPC])
        self.assertEqual((run.state, run.termination_reason, run.output_capture),
                         ("incomplete", "output_error", "incomplete"))
        self.assertEqual(self.output_bytes(run.stdout), expected[:17])
        self.assertEqual(run.stdout.size, 17)
        self.assertGreater(run.stdout.observed_bytes, 17)
        self.assertFalse(run.stdout.complete)
        self.assertTrue(run.stdout.error)
        self.assert_observation(run, case_id)
        healthy_case, healthy_ticket = self.open(candidate)
        healthy = self.capture(healthy_case, healthy_ticket, self.script(
            "import os; data=b'disk full witness '*4096\n"
            "while data: data=data[os.write(1,data):]\n"))
        self.assertEqual((healthy.state, healthy.returncode), ("finished", 0))
        self.assert_complete_stream(healthy.stdout, "stdout", expected)
        self.assert_observation(healthy, healthy_case)

    def test_sync_and_object_publication_failures_keep_zero_exit_incomplete(self):
        _, candidate = self.snapshot()
        for fault in ("sync", "link"):
            with self.subTest(fault=fault):
                case_id, ticket = self.open(candidate)
                ops = OutputFaultOps(fault)
                with self.output_fault(ops):
                    run = self.capture(case_id, ticket, self.script(
                        "import os; os.write(1,b'zero exit is not a durable capture')"))
                self.assertEqual(ops.faults, [errno.EIO])
                self.assertEqual((run.state, run.returncode, run.output_capture),
                                 ("incomplete", 0, "incomplete"))
                self.assertEqual(run.termination_reason, "output_error")
                self.assertFalse(run.stdout.complete)
                self.assertIsNone(run.stdout.object_id)
                self.assertTrue(run.stdout.error)
                self.assert_observation(run, case_id)


if __name__ == "__main__":
    unittest.main()
