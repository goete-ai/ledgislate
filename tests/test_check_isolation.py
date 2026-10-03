"""Filesystem, exact-input, environment and actual Git fixture regressions."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.checks.errors import InputChanged, ProtocolError, UnavailableEnvironment
from tools.checks import isolation
from tools.checks.isolation import (
    FakeClock, SequenceIDs, TemporaryWorkspace, capture_inputs, materialize_inputs,
    retain_inputs, selected_roots,
)


class InputIsolation(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-input-selftest-")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.source = self.base / "source"
        self.source.mkdir()
        (self.source / "src").mkdir()
        (self.source / "src" / "main.py").write_bytes(b"print('exact input')\n")
        (self.source / "src" / "empty").mkdir()
        (self.source / "TASKS.md").write_bytes(b"Stable task definition\n")
        (self.source / "task-state.json").write_bytes(b'{"completion": false}\n')
        self.artifact_root = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.git_workspaces = []
        self.git_fixture_inputs = []
        self.addCleanup(self.retain_git_receipts)

    def workspace(self, source=None, **kwargs):
        fixture = TemporaryWorkspace(source or self.source, **kwargs)
        self.git_workspaces.append(fixture)
        return fixture

    def retain_git_receipts(self):
        histories = [fixture.git_history for fixture in self.git_workspaces if fixture.git_history]
        if self.artifact_root and histories:
            output = Path(self.artifact_root) / self.id()
            output.mkdir(parents=True, exist_ok=True)
            (output / "git-receipts.json").write_text(
                json.dumps({"test": self.id(), "fixture_commands": histories,
                            "helper_inputs": self.git_fixture_inputs}, indent=2,
                           sort_keys=True) + "\n", encoding="utf-8")

    def capture(self):
        return capture_inputs(self.source, ("src", "TASKS.md", "task-state.json"))

    def test_complete_manifest_contains_directories_modes_and_selected_roots(self):
        manifest = self.capture()
        self.assertEqual(selected_roots(manifest), ("TASKS.md", "src", "task-state.json"))
        self.assertEqual(set(manifest), {"TASKS.md", "task-state.json", "src", "src/empty", "src/main.py"})
        self.assertEqual(manifest["src/empty"]["type"], "directory")
        self.assertEqual(manifest["src/main.py"]["bytes"], 21)
        self.assertEqual(manifest["src/main.py"]["mode"], stat.S_IMODE((self.source / "src/main.py").stat().st_mode))

    def test_full_roundtrip_preserves_exact_bytes_modes_empty_dirs_and_links(self):
        (self.source / "src/main.py").chmod(0o755)
        (self.source / "src" / "current").symlink_to("main.py")
        manifest = self.capture()
        retained, copied = self.base / "retained", self.base / "checkout"
        retain_inputs(self.source, manifest, retained)
        materialize_inputs(retained, manifest, copied)
        self.assertEqual(capture_inputs(copied, selected_roots(manifest)), manifest)
        self.assertEqual(self.capture(), manifest)
        self.assertTrue((copied / "src/current").is_symlink())
        self.assertEqual(os.readlink(copied / "src/current"), "main.py")
        for entry in manifest.values():
            if entry["type"] != "directory":
                self.assertTrue((retained / "objects" / (entry["sha256"] + ".input")).is_file())

    def test_each_content_population_and_mode_change_changes_identity(self):
        original = self.capture()
        file = self.source / "src/main.py"
        raw = file.read_bytes()
        file.write_bytes(raw.replace(b"exact", b"other"))
        self.assertNotEqual(self.capture(), original)
        file.write_bytes(raw)
        extra = self.source / "src/added.py"
        extra.write_bytes(b"new")
        self.assertNotEqual(self.capture(), original)
        extra.unlink()
        file.rename(file.with_name("renamed.py"))
        self.assertNotEqual(self.capture(), original)
        file.with_name("renamed.py").rename(file)
        file.chmod(file.stat().st_mode ^ stat.S_IXUSR)
        self.assertNotEqual(self.capture(), original)
        file.chmod(original["src/main.py"]["mode"])
        self.assertEqual(self.capture(), original)
        file.unlink()
        self.assertNotEqual(self.capture(), original)

    def test_bytecode_is_explicitly_excluded_and_cannot_be_selected(self):
        original = self.capture()
        cache = self.source / "src/__pycache__"
        cache.mkdir()
        (cache / "main.pyc").write_bytes(b"interpreter-generated")
        self.assertEqual(self.capture(), original)
        with self.assertRaises(ProtocolError):
            capture_inputs(self.source, ("src/__pycache__",))

    def test_link_target_type_and_directory_mode_changes_are_visible(self):
        link = self.source / "src/link"
        link.symlink_to("main.py")
        original = self.capture()
        link.unlink()
        link.symlink_to("../TASKS.md")
        changed_target = self.capture()
        self.assertNotEqual(changed_target, original)
        link.unlink()
        link.write_bytes(b"../TASKS.md")
        self.assertNotEqual(self.capture(), changed_target)
        before_mode = self.capture()
        (self.source / "src/empty").chmod(before_mode["src/empty"]["mode"] ^ stat.S_IXOTH)
        self.assertNotEqual(self.capture(), before_mode)

    def test_unsafe_requested_paths_are_rejected(self):
        for name in ("", "..", "../src", "/tmp", "src//main.py", "src/./main.py", "src\\main.py", "src/\0"):
            with self.subTest(path=name), self.assertRaises(ProtocolError):
                capture_inputs(self.source, (name,))

    def test_symbolic_links_outside_root_and_link_parents_are_rejected(self):
        (self.source / "src/outside").symlink_to("../../outside")
        with self.assertRaises(ProtocolError):
            self.capture()
        (self.source / "src/outside").unlink()
        (self.source / "src/absolute").symlink_to(self.source / "TASKS.md")
        with self.assertRaises(ProtocolError):
            self.capture()
        (self.source / "src/absolute").unlink()
        (self.source / "alias").symlink_to("src", target_is_directory=True)
        with self.assertRaises(ProtocolError):
            capture_inputs(self.source, ("alias/main.py",))

    def test_special_file_is_refused_instead_of_omitted(self):
        if not hasattr(os, "mkfifo"):
            raise UnavailableEnvironment("FIFO admission control requires os.mkfifo")
        os.mkfifo(self.source / "src/pipe")
        with self.assertRaises(ProtocolError):
            self.capture()

    def test_stale_pre_capture_fails_before_retention(self):
        manifest = self.capture()
        (self.source / "src/added.py").write_bytes(b"new input")
        with self.assertRaises(InputChanged):
            retain_inputs(self.source, manifest, self.base / "retained")
        self.assertFalse((self.base / "retained").exists())

    def test_mid_copy_content_drift_is_rejected_and_partial_evidence_survives(self):
        manifest = self.capture()
        actual = isolation._file_bytes
        calls = 0
        def drifting(path):
            nonlocal calls
            calls += 1
            # Three selected regular files are first read by _fresh. Mutation
            # begins at the first retention read, never through a timing sleep.
            if calls == 4:
                (self.source / "src/main.py").write_bytes(b"changed during copy")
            return actual(path)
        with patch.object(isolation, "_file_bytes", side_effect=drifting):
            with self.assertRaises(InputChanged):
                retain_inputs(self.source, manifest, self.base / "retained")
        self.assertTrue((self.base / "retained/manifest.json").exists())

    def test_mid_copy_new_child_detected_by_post_capture(self):
        manifest = self.capture()
        actual = isolation._file_bytes
        calls = 0
        def drifting(path):
            nonlocal calls
            calls += 1
            if calls == 4:
                (self.source / "src/new.py").write_bytes(b"new during retention")
            return actual(path)
        with patch.object(isolation, "_file_bytes", side_effect=drifting):
            with self.assertRaises(InputChanged):
                retain_inputs(self.source, manifest, self.base / "retained")

    def test_missing_selected_input_is_not_an_empty_passing_capture(self):
        manifest = self.capture()
        (self.source / "TASKS.md").unlink()
        with self.assertRaises(InputChanged):
            retain_inputs(self.source, manifest, self.base / "retained")
        with self.assertRaises(ProtocolError):
            capture_inputs(self.source, ())

    def test_corrupted_retained_input_or_manifest_cannot_materialize(self):
        manifest = self.capture()
        retain_inputs(self.source, manifest, self.base / "retained")
        digest = manifest["src/main.py"]["sha256"]
        (self.base / "retained/objects" / (digest + ".input")).write_bytes(b"corrupt")
        with self.assertRaises(InputChanged):
            materialize_inputs(self.base / "retained", manifest, self.base / "checkout")
        (self.base / "retained/manifest.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(InputChanged):
            materialize_inputs(self.base / "retained", manifest, self.base / "checkout-two")

    def test_retention_never_overwrites_and_cannot_write_selected_source_tree(self):
        manifest = self.capture()
        with self.assertRaises(ProtocolError):
            retain_inputs(self.source, manifest, self.source / "src/evidence")
        retain_inputs(self.source, manifest, self.base / "retained")
        with self.assertRaises(FileExistsError):
            retain_inputs(self.source, manifest, self.base / "retained")
        self.assertEqual(self.capture(), manifest)

    def test_materialization_accepts_empty_directory_but_refuses_existing_files(self):
        manifest = self.capture()
        retain_inputs(self.source, manifest, self.base / "retained")
        copied = self.base / "checkout"
        copied.mkdir()
        materialize_inputs(self.base / "retained", manifest, copied)
        with self.assertRaises(ProtocolError):
            materialize_inputs(self.base / "retained", manifest, copied)

    def test_source_root_capture_and_original_input_suffix_names_roundtrip(self):
        (self.source / "file").write_bytes(b"original file")
        (self.source / "file.input").mkdir()
        (self.source / "file.input/child").write_bytes(b"distinct child")
        manifest = capture_inputs(self.source, (".",))
        retain_inputs(self.source, manifest, self.base / "retained")
        materialize_inputs(self.base / "retained", manifest, self.base / "checkout")
        self.assertEqual(capture_inputs(self.base / "checkout", (".",)), manifest)

    def test_real_git_fixture_is_outside_source_and_preserves_tracker_inputs(self):
        before = self.capture()
        with self.workspace() as workspace:
            root = workspace.root
            for directory in (workspace.root, workspace.workspace, workspace.state, workspace.home, workspace.tmp):
                self.assertNotIn(self.source, directory.parents)
                self.assertNotEqual(directory, self.source)
            workspace.init_git({"change.txt": b"initial input\n"})
            first = workspace.run_git("rev-parse", "HEAD").stdout.strip()
            (workspace.workspace / "change.txt").write_bytes(b"changed input\n")
            second = workspace.commit("Record actual change")
            self.assertNotEqual(first, second)
            self.assertEqual(workspace.run_git("show", "HEAD:change.txt").stdout, "changed input\n")
            self.assertEqual(workspace.run_git("status", "--porcelain").stdout, "")
            (workspace.state / "runtime.json").write_text("{}", encoding="utf-8")
        self.assertFalse(root.exists())
        self.assertEqual(self.capture(), before)

    def test_environment_poisoning_does_not_reach_python_git_or_user_hooks(self):
        before = self.capture()
        poison = self.base / "poison"
        poison.mkdir()
        sentinel = poison / "hook-ran"
        hook = poison / "pre-commit"
        hook.write_text(f"#!/bin/sh\ntouch '{sentinel}'\nexit 2\n", encoding="utf-8")
        hook.chmod(0o755)
        config = poison / "gitconfig"
        config.write_text(f"[core]\n hooksPath = {poison}\n[commit]\n gpgSign = true\n", encoding="utf-8")
        # Positive control: the actual hook is executable and creates its
        # sentinel. The isolated Git commit below must never invoke it.
        control = subprocess.run([str(hook)], check=False, capture_output=True)
        self.assertEqual(control.returncode, 2)
        self.assertTrue(sentinel.exists())
        sentinel.unlink()
        with patch.dict(os.environ, {
            "HOME": str(poison), "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": str(poison),
            "GIT_DIR": str(poison / "wrong.git"), "PYTHONPATH": str(poison),
            "PYTHONSTARTUP": str(poison / "startup.py"), "LEDGISLATE_ROOT": str(self.source),
        }):
            with self.workspace() as workspace:
                self.assertNotIn("PYTHONPATH", workspace.env)
                self.assertNotIn("PYTHONSTARTUP", workspace.env)
                self.assertNotIn("GIT_DIR", workspace.env)
                self.assertNotIn("GIT_CONFIG_KEY_0", workspace.env)
                self.assertNotIn("LEDGISLATE_ROOT", workspace.env)
                self.assertEqual(workspace.env["HOME"], str(workspace.home))
                workspace.init_git({"file": b"isolated"})
        self.assertFalse(sentinel.exists())
        self.assertEqual(self.capture(), before)

    def test_missing_git_is_an_explicit_unavailable_environment(self):
        with self.workspace(git="ledgislate-certainly-missing-git-00-03") as workspace:
            with self.assertRaises(UnavailableEnvironment):
                workspace.init_git({"file": b"input"})
            self.assertEqual(workspace.git_history[-1]["status"], "unavailable")

    def test_actual_git_failure_retains_command_and_output(self):
        with self.workspace() as workspace:
            workspace.init_git({"file": b"input"})
            with self.assertRaises(subprocess.CalledProcessError):
                workspace.run_git("rev-parse", "--verify", "refs/heads/missing")
            receipt = workspace.git_history[-1]
            self.assertEqual(receipt["status"], "failed")
            self.assertNotEqual(receipt["returncode"], 0)
            self.assertTrue(receipt["stderr"])
            self.assertEqual(receipt["command"][-3:], ["rev-parse", "--verify", "refs/heads/missing"])
            self.assertEqual(receipt["cwd"], str(workspace.workspace))

    def test_git_timeout_kills_helper_descendants_without_pipe_hang(self):
        # Git invokes a real alias helper, which forks while retaining its output
        # descriptors. The IPC frame proves the descendant exists before checking
        # timeout cleanup; EOF proves it no longer holds the connection.
        with self.workspace() as workspace:
            workspace.init_git({"file": b"input"})
            server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.addCleanup(server.close)
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(10)
            script = workspace.root / "git-helper.py"
            source = (
                "import os, socket\n"
                "connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
                f"connection.connect({server.getsockname()!r})\n"
                "if os.fork() == 0:\n"
                "    connection.sendall(b'descendant-ready\\n')\n"
                "    while connection.recv(1):\n"
                "        pass\n"
                "    os._exit(0)\n"
                "connection.close()\n"
                "os.wait()\n"
            )
            script.write_text(source, encoding="utf-8")
            self.git_fixture_inputs.append({"path": str(script), "utf8": source})
            alias = "!" + shlex.join([sys.executable, "-I", "-B", str(script)])
            observed = {}
            def invoke():
                try:
                    workspace.run_git("-c", f"alias.check-descendant={alias}", "check-descendant", timeout=3)
                except BaseException as error:
                    observed["error"] = error
            thread = threading.Thread(target=invoke, daemon=True)
            thread.start()
            connection, _ = server.accept()
            self.addCleanup(connection.close)
            connection.settimeout(10)
            frame = bytearray()
            while not frame.endswith(b"\n"):
                block = connection.recv(128)
                self.assertTrue(block, "helper exited before reaching its checkpoint")
                frame.extend(block)
            self.assertEqual(frame, b"descendant-ready\n")
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive(), "Git timeout hung on descendant output descriptors")
            self.assertIsInstance(observed.get("error"), subprocess.TimeoutExpired)
            self.assertEqual(connection.recv(1), b"")
            receipt = workspace.git_history[-1]
            self.assertEqual(receipt["status"], "timed_out")
            self.assertTrue(receipt["timed_out"])

    def test_fixture_leaf_link_cannot_overwrite_outside_tracker_fixture(self):
        outside = self.base / "TRACKER-sentinel"
        original = b"outside source tracker fixture must remain unchanged\n"
        outside.write_bytes(original)
        with self.workspace() as workspace:
            (workspace.workspace / "victim").symlink_to(outside)
            with self.assertRaises(ProtocolError):
                workspace.init_git({"victim": b"wrong replacement"})
        self.assertEqual(outside.read_bytes(), original)

    def test_source_local_temporary_default_cannot_place_state_in_source(self):
        with patch.object(tempfile, "gettempdir", return_value=str(self.source)):
            with self.workspace() as workspace:
                self.assertNotIn(self.source, workspace.root.parents)
        with self.assertRaises(UnavailableEnvironment):
            with self.workspace(Path(self.source.anchor)):
                self.fail("the filesystem root has no outside temporary directory")

    def test_fixture_paths_cannot_overwrite_git_metadata(self):
        with self.workspace() as workspace:
            with self.assertRaises(ProtocolError):
                workspace.init_git({".git/HEAD": b"invalid"})

    def test_clock_and_ids_have_explicit_deterministic_progress(self):
        clock = FakeClock(10)
        self.assertEqual(clock.now(), 10)
        self.assertEqual(clock.now(), 10)
        self.assertEqual(clock.advance(2), 12)
        ids = SequenceIDs("result", start=4)
        self.assertEqual([ids(), ids(), ids()], ["result-4", "result-5", "result-6"])
        for value in (-1, float("inf"), float("nan"), True):
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                clock.advance(value)


if __name__ == "__main__":
    unittest.main()
