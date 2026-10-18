"""Task 14.01: owned hook installation and removal, with real Git.

Paths deliberately contain spaces. Installation needs an explicit scope that
matches where Git really runs hooks, never overwrites or composes an existing
hook, records ownership before writing, and uninstall removes only unchanged
owned files. Git configuration is never changed.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.errors import StorageFailure
from ledgislate.wiring import FileLedger, main
from test_candidate_discovery import GitFixture


class HookFixture(GitFixture):
    def setUp(self):
        super().setUp()
        self.state = self.base / "state with space"
        self.path = self.repo("repo with space")
        self.cli("init", "--state-root", str(self.state))

    def cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        arguments = list(argv) if argv[0] == "init" else [*argv, "--state-root", str(self.state)]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*arguments, "--json"])
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        return json.loads(out.getvalue() if out.getvalue() else err.getvalue())

    def hooks(self, sub, *options, path=None, expect=0):
        return self.cli("hooks", sub, "--repository", str(path or self.path), *options,
                        expect=expect)

    def config(self, path=None):
        return self.git(path or self.path, "config", "--list", "--local")

    def commit(self, path=None, message="hooked"):
        target = path or self.path
        (target / "file.txt").write_text(message + "\n")
        result = subprocess.run(["git", "commit", "--quiet", "-am", message], cwd=target,
                                env=self.env, capture_output=True, text=True)
        return result

    def manifest(self):
        return json.loads((self.state / "hooks.json").read_text()) \
            if (self.state / "hooks.json").exists() else None


class CommonScope(HookFixture):
    def test_install_runs_quoted_forwarders_and_uninstall_removes_only_them(self):
        config = self.config()
        result = self.hooks("install", "--scope", "common", "--hook", "pre-commit",
                            "--hook", "post-commit")["result"]
        hooks_dir = self.path / ".git" / "hooks"
        self.assertEqual((result["hooks_dir"], result["installed"], result["scope"]),
                         (str(hooks_dir), ["pre-commit", "post-commit"], "common"))
        script = (hooks_dir / "pre-commit").read_text()
        self.assertTrue(os.stat(hooks_dir / "pre-commit").st_mode & stat.S_IXUSR)
        # Every path is one shell word, spaces included.
        command = shlex.split(script.splitlines()[-1])
        self.assertEqual(command[-5:], ["--state-root", str(self.state), "--", "$@",
                                        ">/dev/null"])
        self.assertEqual(command[1:5], [sys.executable, "-m", "ledgislate", "hooks"])
        self.assertEqual(command[command.index("forward") + 1], "pre-commit")
        # A real commit runs both forwarders; a broken quote would fail pre-commit.
        committed = self.commit()
        self.assertEqual(committed.returncode, 0, committed.stderr)
        status = self.hooks("status")["result"]
        self.assertEqual([(r["hook"], r["state"]) for r in status["hooks"]],
                         [("post-commit", "owned"), ("pre-commit", "owned")])
        self.assertIn("--no-verify", status["coverage"])
        (hooks_dir / "pre-push").write_text("#!/bin/sh\nexit 0\n")  # Unrelated user hook.
        removed = self.hooks("uninstall")["result"]
        self.assertEqual(sorted(removed["removed"]), ["post-commit", "pre-commit"])
        self.assertFalse((hooks_dir / "pre-commit").exists())
        self.assertTrue((hooks_dir / "pre-push").exists())
        self.assertEqual(self.manifest()["installs"], {})
        self.assertEqual(self.config(), config)  # Git configuration was never changed.

    def test_scope_must_match_where_git_runs_hooks(self):
        error = self.hooks("install", "--scope", "hooks-path", "--hook", "pre-commit",
                           expect=2)["error"]
        self.assertIn("pass --scope common", error["message"])
        self.assertFalse((self.path / ".git" / "hooks" / "pre-commit").exists())
        unknown = self.hooks("install", "--scope", "common", "--hook", "pre-push",
                             expect=2)["error"]
        self.assertIn("Ledgislate forwards only", unknown["message"])

    def test_existing_hooks_refuse_the_whole_request_with_instructions(self):
        user = self.path / ".git" / "hooks" / "pre-commit"
        user.write_text("#!/bin/sh\necho mine\n")
        user.chmod(0o755)
        error = self.hooks("install", "--scope", "common", "--hook", "post-commit",
                           "--hook", "pre-commit", expect=2)["error"]
        self.assertEqual(error["code"], "conflict")
        self.assertIn("add this line to your existing pre-commit hook", error["message"])
        self.assertEqual(user.read_text(), "#!/bin/sh\necho mine\n")
        self.assertFalse((self.path / ".git" / "hooks" / "post-commit").exists())  # Nothing.
        self.assertIsNone(self.manifest())

    def test_edited_owned_hooks_are_left_in_place(self):
        self.hooks("install", "--scope", "common", "--hook", "pre-commit", "--hook", "post-commit")
        edited = self.path / ".git" / "hooks" / "pre-commit"
        edited.write_text(edited.read_text() + "echo my addition\n")
        status = {r["hook"]: r["state"] for r in self.hooks("status")["result"]["hooks"]}
        self.assertEqual(status, {"pre-commit": "edited", "post-commit": "owned"})
        refused = self.hooks("install", "--scope", "common", "--hook", "pre-commit",
                             expect=2)["error"]
        self.assertIn("edited Ledgislate hook", refused["message"])
        removed = self.hooks("uninstall")["result"]
        self.assertEqual((removed["removed"], removed["left_in_place"]),
                         (["post-commit"], ["pre-commit"]))
        self.assertIn("my addition", edited.read_text())
        self.assertEqual(self.manifest()["installs"], {})

    def test_an_interrupted_install_is_recorded_and_removable(self):
        original = FileLedger.write_hook
        calls = []

        def fail_second(ledger, path, data):
            calls.append(path)
            if len(calls) == 2:
                raise StorageFailure("disk full while installing")
            return original(ledger, path, data)

        with mock.patch.object(FileLedger, "write_hook", fail_second):
            error = self.hooks("install", "--scope", "common", "--hook", "pre-commit",
                               "--hook", "post-commit", expect=3)["error"]
        self.assertEqual(error["code"], "storage_failure")
        install = self.manifest()["installs"][str(self.path / ".git" / "hooks")]
        self.assertEqual({n: h["state"] for n, h in install["hooks"].items()},
                         {"pre-commit": "installed", "post-commit": "pending"})
        removed = self.hooks("uninstall")["result"]
        self.assertEqual((removed["removed"], removed["missing"]), (["pre-commit"], ["post-commit"]))
        self.assertFalse((self.path / ".git" / "hooks" / "pre-commit").exists())
        self.assertEqual(self.manifest()["installs"], {})


class ConfiguredScopes(HookFixture):
    def test_core_hooks_path_with_spaces_is_an_explicit_scope(self):
        self.git(self.path, "config", "core.hooksPath", "custom hooks dir")
        status = self.hooks("status")["result"]
        custom = self.path / "custom hooks dir"
        self.assertEqual((status["hooks_dir"], status["scope"], status["config_scope"]),
                         (str(custom), "hooks-path", "local"))
        self.hooks("install", "--scope", "common", "--hook", "pre-commit", expect=2)
        installed = self.hooks("install", "--scope", "hooks-path", "--hook", "pre-commit")["result"]
        self.assertEqual(installed["installed"], ["pre-commit"])
        self.assertTrue((custom / "pre-commit").exists())
        self.assertFalse((self.path / ".git" / "hooks" / "pre-commit").exists())
        self.assertEqual(self.commit().returncode, 0)
        self.hooks("uninstall")
        self.assertFalse(custom.exists())  # The directory Ledgislate created is gone again.
        self.assertEqual(self.git(self.path, "config", "core.hooksPath"), "custom hooks dir")

    def test_worktrees_share_the_common_scope_unless_a_worktree_configures_its_own(self):
        other = self.base / "linked worktree"
        self.git(self.path, "worktree", "add", "--quiet", "-b", "side", str(other))
        from_main = self.hooks("status")["result"]
        from_other = self.hooks("status", path=other)["result"]
        self.assertEqual((from_other["hooks_dir"], from_other["scope"]),
                         (from_main["hooks_dir"], "common"))
        self.assertNotEqual(from_other["worktree"], from_main["worktree"])
        self.hooks("install", "--scope", "common", "--hook", "post-commit", path=other)
        self.assertEqual([r["state"] for r in self.hooks("status")["result"]["hooks"]], ["owned"])
        self.assertEqual(self.commit(path=other).returncode, 0)
        self.git(self.path, "config", "extensions.worktreeConfig", "true")
        self.git(other, "config", "--worktree", "core.hooksPath", "worktree hooks")
        configured = self.hooks("status", path=other)["result"]
        self.assertEqual((configured["scope"], configured["config_scope"]),
                         ("hooks-path", "worktree"))
        self.assertEqual(self.hooks("status")["result"]["scope"], "common")


if __name__ == "__main__":
    unittest.main()
