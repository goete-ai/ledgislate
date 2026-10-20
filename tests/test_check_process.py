"""Process helper witnesses: synchronization uses IPC, never sleep ordering."""

from __future__ import annotations

import os
import json
from pathlib import Path
import signal
import select
import shutil
import socket
import sys
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock


TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))

from checks.errors import ProtocolError, UnavailableEnvironment
from checks.process import (
    CheckpointClient,
    FaultPlan,
    InjectedFault,
    ManagedProcess,
    ProcessBarrier,
    cleanup_registered_processes,
    run_process,
    signal_group,
)


class ProcessChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-process-check-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        artifact_root = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.outputs = Path(artifact_root) / "process" / self.id() if artifact_root else self.root
        if artifact_root:
            self.addCleanup(self.retain_workspace)
        self.counter = 0

    def retain_workspace(self):
        self.outputs.mkdir(parents=True, exist_ok=True)
        saved = self.outputs / "workspace"
        shutil.copytree(self.root, saved)
        (self.outputs / "workspace.json").write_text(json.dumps({
            "original_workspace": str(self.root),
            "retained_workspace": str(saved),
            "phase": "after test, before temporary cleanup",
        }, indent=2) + "\n", encoding="utf-8")

    def command(self, body):
        return [sys.executable, "-I", "-B", "-c", (
            "import sys\n"
            f"sys.path.insert(0, {str(TOOLS)!r})\n"
            "from checks.process import CheckpointClient, FaultPlan\n" + body
        )]

    def arguments(self):
        self.counter += 1
        return {"cwd": self.root, "output_dir": self.outputs / f"process-{self.counter}"}

    def assert_reaped(self, process):
        self.assertIsNotNone(process.process.returncode)
        with self.assertRaises(ChildProcessError):
            os.waitpid(process.process.pid, os.WNOHANG)

    def test_capture_success_command_directory_and_binary_output(self):
        command = self.command("import os\nos.write(1, b'hello\\x00\\xff')\nos.write(2, b'diagnostic\\n')\n")
        result = run_process(command, **self.arguments())
        self.assertEqual(result.command, tuple(command))
        self.assertEqual(result.cwd, str(self.root.resolve()))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.outcome, "passed")
        self.assertFalse(result.timed_out)
        self.assertIsNone(result.signal)
        self.assertEqual(Path(result.stdout).read_bytes(), b"hello\x00\xff")
        self.assertEqual(Path(result.stderr).read_bytes(), b"diagnostic\n")
        metadata = json.loads((Path(result.stdout).parent / "result.json").read_text())
        self.assertEqual(metadata["outcome"], "passed")
        self.assertEqual(metadata["command"], command)
        self.assertEqual(metadata["returncode"], 0)

    def test_nonzero_failure_is_retained_without_retry(self):
        marker = self.root / "executions"
        result = run_process(self.command(
            f"with open({str(marker)!r}, 'ab') as stream: stream.write(b'x')\n"
            "print('failed input', file=sys.stderr)\nsys.exit(19)\n"
        ), **self.arguments())
        self.assertEqual(result.returncode, 19)
        self.assertEqual(result.outcome, "failed")
        self.assertEqual(marker.read_bytes(), b"x")
        self.assertEqual(Path(result.stderr).read_text(), "failed input\n")

    def test_missing_executable_is_unavailable(self):
        arguments = self.arguments()
        with self.assertRaisesRegex(UnavailableEnvironment, "cannot start prerequisite"):
            run_process([str(self.root / "absent-executable")], **arguments)
        metadata = json.loads((arguments["output_dir"] / "result.json").read_text())
        self.assertEqual(metadata["outcome"], "unavailable")
        self.assertIsNone(metadata["returncode"])

    def test_missing_working_directory_is_unavailable(self):
        arguments = self.arguments()
        arguments["cwd"] = self.root / "absent"
        with self.assertRaisesRegex(UnavailableEnvironment, "working directory"):
            run_process([sys.executable, "-V"], **arguments)

    def test_non_executable_prerequisite_is_unavailable(self):
        target = self.root / "not-executable"
        target.write_text("content", encoding="utf-8")
        target.chmod(0o600)
        with self.assertRaises(UnavailableEnvironment):
            run_process([str(target)], **self.arguments())

    def test_output_directory_cannot_overwrite_an_earlier_attempt(self):
        arguments = self.arguments()
        result = run_process(self.command("print('original')\n"), **arguments)
        with self.assertRaises(FileExistsError):
            run_process(self.command("print('replacement')\n"), **arguments)
        self.assertEqual(Path(result.stdout).read_text(), "original\n")

    def test_parent_release_orders_real_child_writes(self):
        before, after = self.root / "before", self.root / "after"
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "from pathlib import Path\n"
                "with CheckpointClient.from_environment() as checkpoints:\n"
                f"    Path({str(before)!r}).write_text('before')\n"
                "    checkpoints.checkpoint('root-switch')\n"
                f"    Path({str(after)!r}).write_text('after')\n"
                "    checkpoints.checkpoint('complete')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("root-switch")
                self.assertEqual(before.read_text(), "before")
                self.assertFalse(after.exists())
                barrier.release("root-switch")
                barrier.wait_until("complete")
                self.assertEqual(after.read_text(), "after")
                barrier.release("complete")
                result = process.wait()
                self.assertEqual(result.outcome, "passed")
                self.assertIs(result, process.wait())
            self.assert_reaped(process)

    def test_terminate_at_checkpoint_is_an_interrupted_outcome(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "with CheckpointClient.from_environment() as checkpoints:\n"
                "    checkpoints.checkpoint('ready')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("ready")
                process.terminate()
                result = process.wait()
                self.assertEqual(result.signal, signal.SIGTERM)
                self.assertEqual(result.returncode, -signal.SIGTERM)
                self.assertEqual(result.outcome, "interrupted")
                self.assertFalse(result.timed_out)
            self.assert_reaped(process)

    def test_kill_at_checkpoint_reaps_child_and_prevents_later_write(self):
        marker = self.root / "forbidden-write"
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "from pathlib import Path\n"
                "with CheckpointClient.from_environment() as checkpoints:\n"
                "    checkpoints.checkpoint('before-write')\n"
                f"    Path({str(marker)!r}).write_text('unexpected')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("before-write")
                process.kill()
                result = process.wait()
                self.assertEqual(result.signal, signal.SIGKILL)
                self.assertEqual(result.outcome, "interrupted")
            self.assertFalse(marker.exists())
            self.assert_reaped(process)

    def test_timeout_kills_and_reaps_without_repeating_external_action(self):
        marker = self.root / "actions"
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                f"with open({str(marker)!r}, 'ab') as stream: stream.write(b'x')\n"
                "with CheckpointClient.from_environment() as checkpoints:\n"
                "    checkpoints.checkpoint('blocked')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("blocked")
                result = process.wait(timeout=0.05)
                self.assertTrue(result.timed_out)
                self.assertEqual(result.outcome, "timed_out")
                self.assertEqual(result.signal, signal.SIGKILL)
            self.assertEqual(marker.read_bytes(), b"x")
            self.assert_reaped(process)

    def test_parent_exception_cleans_up_child(self):
        with ProcessBarrier() as barrier:
            with self.assertRaisesRegex(RuntimeError, "controller failed"):
                with barrier.spawn(self.command(
                    "with CheckpointClient.from_environment() as checkpoints:\n"
                    "    checkpoints.checkpoint('ready')\n"
                ), **self.arguments()) as process:
                    barrier.wait_until("ready")
                    raise RuntimeError("controller failed")
            self.assert_reaped(process)
            self.assertEqual(process.process.returncode, -signal.SIGKILL)

    def test_kill_cleans_up_descendant_in_owned_process_group(self):
        # Fork inherits the IPC descriptor. EOF after group kill proves neither
        # parent nor descendant remains alive with its endpoint open; no polling
        # delay is used as evidence of process ordering.
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "import os\n"
                "if os.fork() == 0:\n"
                "    with CheckpointClient.from_environment() as checkpoints:\n"
                "        checkpoints.checkpoint('descendant-ready')\n"
                "else:\n"
                "    os.wait()\n"
            ), **self.arguments()) as process:
                barrier.wait_until("descendant-ready")
                process.kill()
                self.assertEqual(process.wait().signal, signal.SIGKILL)
                barrier.wait_closed()
            self.assert_reaped(process)

    def test_registry_cleans_nested_process_after_owning_worker_is_killed(self):
        registry = os.environ.get("LEDGISLATE_PROCESS_REGISTRY")
        if registry is None:
            registry = str(self.outputs / "registered-processes")
            Path(registry).mkdir(parents=True)
        witness_read, witness_write = os.pipe()
        self.addCleanup(os.close, witness_read)
        # The inner command acknowledges pipe setup, closes its acknowledgement
        # descriptor, and blocks on a separate pipe. It cannot exit merely because
        # its owning worker's checkpoint socket closes.
        inner_body = (
            "import os,sys\n"
            "read_fd,write_fd=os.pipe()\n"
            "os.write(int(sys.argv[1]),b'inner-blocking\\n')\n"
            "os.close(int(sys.argv[1]))\n"
            "os.write(int(sys.argv[2]),b'x')\n"
            "os.read(read_fd,1)\n"
        )
        inner_output = self.outputs / "inner-command"
        pid_path = self.root / "inner-pid"
        command = self.command(
            "import os\nfrom pathlib import Path\n"
            "from checks.process import ManagedProcess\n"
            "ready_read,ready_write=os.pipe()\n"
            f"command=[sys.executable,'-I','-B','-c',{inner_body!r},str(ready_write),{str(witness_write)!r}]\n"
            f"with ManagedProcess(command,cwd={str(self.root)!r},output_dir={str(inner_output)!r},"
            f"env={{}},pass_fds=(ready_write,{witness_write})) as inner:\n"
            "    os.close(ready_write)\n"
            f"    os.close({witness_write})\n"
            "    assert os.read(ready_read,100)==b'inner-blocking\\n'\n"
            "    os.close(ready_read)\n"
            f"    Path({str(pid_path)!r}).write_text(str(inner.process.pid))\n"
            "    with CheckpointClient.from_environment() as checkpoints:\n"
            "        checkpoints.checkpoint('nested-command-blocked')\n"
            "    inner.wait(timeout=60)\n"
        )
        with ProcessBarrier() as barrier:
            try:
                outer = barrier.spawn(command, env={"LEDGISLATE_PROCESS_REGISTRY": registry},
                                      pass_fds=(witness_write,), **self.arguments())
            finally:
                os.close(witness_write)
            self.addCleanup(cleanup_registered_processes, registry, owner_pid=outer.process.pid)
            with outer:
                barrier.wait_until("nested-command-blocked")
                self.assertEqual(select.select([witness_read], [], [], 10)[0], [witness_read])
                self.assertEqual(os.read(witness_read, 1), b"x")
                inner_pid = int(pid_path.read_text())
                outer.kill()
                self.assertEqual(outer.wait().signal, signal.SIGKILL)
                self.assert_reaped(outer)
                # The nested helper has its own group and survived the outer
                # group's kill. Registered ownership allows exact cleanup.
                os.killpg(inner_pid, 0)
                receipts = cleanup_registered_processes(registry, owner_pid=outer.process.pid)
                self.assertEqual(len(receipts), 1)
                self.assertEqual(receipts[0]["pgid"], inner_pid)
                self.assertEqual(receipts[0]["action"], "kill_sent")
                self.assertEqual(select.select([witness_read], [], [], 10)[0], [witness_read])
                self.assertEqual(os.read(witness_read, 1), b"", "nested child survived registered cleanup")
                self.outputs.mkdir(parents=True, exist_ok=True)
                (self.outputs / "registry-cleanup.json").write_text(
                    json.dumps(receipts, indent=2) + "\n", encoding="utf-8")
                record = json.loads((Path(registry) / (receipts[0]["record_id"] + ".json")).read_text())
                self.assertFalse(record["active"])
                self.assertEqual(cleanup_registered_processes(registry, owner_pid=outer.process.pid), [])

    def test_registry_refuses_invalid_or_controller_process_identity(self):
        registry = self.root / "invalid-registry"
        registry.mkdir()
        identifier = "0" * 32
        path = registry / (identifier + ".json")
        base = {"schema": 1, "record_id": identifier, "pid": os.getpid(),
                "pgid": os.getpid(), "owner_pid": os.getpid(), "active": True}
        for fields in ({}, {"pgid": os.getpid() + 1}, {"schema": True}, {"pid": -1}):
            with self.subTest(fields=fields):
                path.write_text(json.dumps({**base, **fields}), encoding="utf-8")
                with self.assertRaises(ProtocolError):
                    cleanup_registered_processes(registry)

    def test_wrong_checkpoint_is_not_accepted(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "with CheckpointClient.from_environment() as checkpoints:\n"
                "    checkpoints.checkpoint('actual')\n"
            ), **self.arguments()):
                with self.assertRaisesRegex(ProtocolError, "expected checkpoint reached:expected"):
                    barrier.wait_until("expected")
                with self.assertRaisesRegex(ProtocolError, "unusable"):
                    barrier.wait_until("actual")

    def test_release_must_match_the_reached_checkpoint(self):
        with ProcessBarrier() as barrier:
            with self.assertRaises(ProtocolError):
                barrier.release("not-reached")
            with barrier.spawn(self.command(
                "with CheckpointClient.from_environment() as checkpoints:\n"
                "    checkpoints.checkpoint('actual')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("actual")
                with self.assertRaises(ProtocolError):
                    barrier.wait_until("second")
                with self.assertRaises(ProtocolError):
                    barrier.release("wrong")
                barrier.release("actual")
                self.assertEqual(process.wait().outcome, "passed")

    def test_child_exit_is_detected_as_eof(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command("sys.exit(3)\n"), **self.arguments()) as process:
                with self.assertRaisesRegex(ProtocolError, "peer closed"):
                    barrier.wait_until("never-reached")
                self.assertEqual(process.wait().returncode, 3)

    def test_child_release_timeout_is_a_protocol_failure(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "with CheckpointClient.from_environment(timeout=0.05) as checkpoints:\n"
                "    checkpoints.checkpoint('first')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("first")
                result = process.wait()
                self.assertEqual(result.outcome, "failed")
                self.assertIn("checkpoint receive failed before release:first", Path(result.stderr).read_text())

    def test_child_missing_checkpoint_descriptor_is_unavailable(self):
        for environment in (
            {},
            {"LEDGISLATE_CHECKPOINT_FD": "bad"},
            {"LEDGISLATE_CHECKPOINT_FD": "-1"},
            {"LEDGISLATE_CHECKPOINT_FD": str(2**90)},
        ):
            with self.subTest(environment=environment):
                with self.assertRaises(UnavailableEnvironment):
                    CheckpointClient.from_environment(env=environment)

    def test_barrier_cannot_spawn_a_second_child(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command("pass\n"), **self.arguments()) as process:
                self.assertEqual(process.wait().outcome, "passed")
            with self.assertRaises(ProtocolError):
                barrier.spawn(self.command("pass\n"), **self.arguments())

    def test_fault_plan_is_immutable_and_hits_only_requested_named_points(self):
        mutable = {"before:replace", "after:sync"}
        plan = FaultPlan(mutable)
        mutable.clear()
        plan.hit("after:replace")
        with self.assertRaises(InjectedFault) as caught:
            plan.hit("before:replace")
        self.assertEqual(caught.exception.point, "before:replace")
        with self.assertRaises(ValueError):
            FaultPlan({" "})

    def test_before_checkpoint_fault_prevents_reach(self):
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "with CheckpointClient.from_environment(faults=FaultPlan({'before:replace'})) as checkpoints:\n"
                "    checkpoints.checkpoint('replace')\n"
            ), **self.arguments()) as process:
                with self.assertRaisesRegex(ProtocolError, "peer closed"):
                    barrier.wait_until("replace")
                result = process.wait()
                self.assertEqual(result.outcome, "failed")
                self.assertIn("InjectedFault: injected fault at before:replace", Path(result.stderr).read_text())

    def test_after_checkpoint_fault_happens_after_parent_release(self):
        marker = self.root / "after"
        with ProcessBarrier() as barrier:
            with barrier.spawn(self.command(
                "from pathlib import Path\n"
                "with CheckpointClient.from_environment(faults=FaultPlan({'after:replace'})) as checkpoints:\n"
                "    checkpoints.checkpoint('replace')\n"
                f"    Path({str(marker)!r}).write_text('unexpected')\n"
            ), **self.arguments()) as process:
                barrier.wait_until("replace")
                self.assertIsNone(process.process.poll())
                barrier.release("replace")
                result = process.wait()
                self.assertEqual(result.outcome, "failed")
                self.assertIn("InjectedFault: injected fault at after:replace", Path(result.stderr).read_text())
            self.assertFalse(marker.exists())

    def test_checkpoint_arguments_reject_unbounded_timeout(self):
        for timeout in (0, -1, float("inf"), float("nan"), True):
            with self.subTest(timeout=timeout):
                with self.assertRaises(ValueError):
                    run_process([sys.executable, "-V"], timeout=timeout, **self.arguments())
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        with CheckpointClient(left) as checkpoints:
            with self.assertRaises(ValueError):
                checkpoints.checkpoint("")


class GroupSignals(unittest.TestCase):
    """20.01: macOS reports a group of only unreaped zombies as EPERM, not ESRCH."""

    def test_a_group_of_only_an_unreaped_zombie_is_not_a_permission_failure(self):
        child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True,
                                 stdout=subprocess.PIPE)
        self.assertEqual(child.stdout.read(), b"")  # EOF: it has exited.
        child.stdout.close()
        # Exited but not reaped: the group holds only a zombie. (os.waitid with
        # WNOWAIT is unavailable on macOS before Python 3.13.)
        deadline = time.monotonic() + 10
        while not subprocess.run(["ps", "-o", "stat=", "-p", str(child.pid)], capture_output=True,
                                 text=True).stdout.strip().startswith("Z"):
            self.assertLess(time.monotonic(), deadline, "the child never became a zombie")
            time.sleep(0.01)
        reaper = threading.Timer(0.3, child.wait)
        reaper.start()
        self.addCleanup(reaper.join)
        started = time.monotonic()
        signal_group(child.pid, signal.SIGKILL)  # Never PermissionError on either host.
        reaper.join()
        self.assertFalse(signal_group(child.pid, signal.SIGKILL))
        self.assertLess(time.monotonic() - started, 5)

    def test_a_lasting_permission_failure_is_raised(self):
        with mock.patch("checks.process.os.killpg", side_effect=PermissionError(1, "denied")), \
                mock.patch("checks.process.time.sleep"):
            with self.assertRaises(PermissionError):
                signal_group(12345, signal.SIGTERM)

    def test_a_missing_group_is_reported_gone(self):
        with mock.patch("checks.process.os.killpg", side_effect=ProcessLookupError):
            self.assertFalse(signal_group(12345, signal.SIGTERM))


if __name__ == "__main__":
    unittest.main()
