"""CLI init, begin, select and cases against real repositories and state roots.

Commands run in-process through the composition root's real ledger, and once
as a separate process from outside any checkout. Output is parsed from the
JSON envelope; nothing here imports storage to drive the CLI.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import main
from test_candidate_discovery import GitFixture
from test_storage_files import listing

POLICY = (ROOT / "examples" / "ledgislate.toml").read_text()
GATES = (ROOT / "examples" / "GATES.md").read_text()


class CommandLine(GitFixture):
    def run_cli(self, *argv, expect=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--json"] if argv and argv[0] not in ("--json",) else list(argv))
        self.assertEqual(status, expect, (argv, out.getvalue(), err.getvalue()))
        text = out.getvalue() if status == 0 else err.getvalue()
        return json.loads(text)

    def setUp(self):
        super().setUp()
        self.state = self.base / "state"
        self.repo_path = self.repo()
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo_path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo_path / name).write_text(name)
        self.git(self.repo_path, "add", ".")
        self.catalogue = self.base / "GATES.md"
        self.catalogue.write_text(GATES)

    def initialized(self):
        self.run_cli("init", "--state-root", str(self.state), "--source-root", str(self.repo_path))
        (self.state / "ledgislate.toml").write_text(POLICY)
        return str(self.state)

    def begin(self, *extra, request="b1", expect=0):
        return self.run_cli("begin", "--state-root", str(self.state), "--repository",
                            str(self.repo_path), "--catalogue", str(self.catalogue), "--profile",
                            "commit", "--request-id", request, *extra, expect=expect)

    def test_init_refuses_source_tree_roots_and_writes_nothing_into_git(self):
        before = listing(self.repo_path)
        refused = self.run_cli("init", "--state-root", str(self.repo_path / ".ledger"),
                               "--source-root", str(self.repo_path), expect=2)
        self.assertEqual(refused["error"]["code"], "invalid_request")
        self.initialized()
        self.begin()
        self.assertEqual(listing(self.repo_path), before)
        self.assertEqual(self.git(self.repo_path, "rev-list", "--count", "HEAD"), "1")

    def test_begin_opens_and_selects_a_case_and_retries_exactly(self):
        self.initialized()
        first = self.begin()["result"]
        self.assertEqual(first["gates"], ["review/diff", "test/integration", "test/unit"])
        self.assertEqual(self.begin()["result"]["qualification"], first["qualification"])
        cases = self.run_cli("cases", "--state-root", str(self.state), "--repository",
                             str(self.repo_path))["result"]["cases"]
        self.assertEqual([(c["id"], c["current"], c["state"]) for c in cases],
                         [(first["qualification"], True, "open")])
        (self.repo_path / "src" / "app.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        conflict = self.begin(expect=2)
        self.assertEqual(conflict["error"]["code"], "conflict")

    def test_multiple_worktrees_and_cases_are_selected_independently(self):
        self.initialized()
        self.git(self.repo_path, "commit", "--quiet", "-m", "base")
        linked = self.base / "linked"
        self.git(self.repo_path, "worktree", "add", "--quiet", "-b", "other", str(linked))
        main_case = self.begin(request="m1")["result"]
        other = self.run_cli("begin", "--state-root", str(self.state), "--repository",
                             str(linked), "--catalogue", str(self.catalogue), "--profile",
                             "commit", "--request-id", "l1")["result"]
        second = self.begin("--no-select", request="m2")["result"]
        self.assertNotEqual(main_case["context"], other["context"])
        self.assertEqual(main_case["context"].split("/")[0], other["context"].split("/")[0])
        listed = lambda path: {c["id"]: c["current"] for c in self.run_cli(
            "cases", "--state-root", str(self.state), "--repository", str(path))["result"]["cases"]}
        self.assertEqual(listed(self.repo_path), {main_case["qualification"]: True,
                                                  second["qualification"]: False})
        self.run_cli("select", "--state-root", str(self.state), "--repository",
                     str(self.repo_path), "--qualification", second["qualification"],
                     "--request-id", "s1")
        self.assertEqual(listed(self.repo_path)[second["qualification"]], True)
        self.assertEqual(listed(linked), {other["qualification"]: True})
        wrong = self.run_cli("select", "--state-root", str(self.state), "--repository",
                             str(linked), "--qualification", main_case["qualification"],
                             expect=2)
        self.assertEqual(wrong["error"]["code"], "conflict")

    def test_ordinary_directories_use_explicit_non_git_contexts(self):
        self.initialized()
        work = self.base / "artifacts"
        (work / "out").mkdir(parents=True)
        (work / "out" / "a.bin").write_bytes(b"a")
        self.catalogue.write_text(GATES.replace('"inputs":{"mode":"declared","sets":["source","shared","unit"]}', '"inputs":{"mode":"candidate"}').replace('"inputs":{"mode":"declared","sets":["source","shared","integration"]}', '"inputs":{"mode":"candidate"}'))
        result = self.run_cli("begin", "--state-root", str(self.state), "--context",
                              "none:artifacts", "--path", str(work), "--include", "out",
                              "--catalogue", str(self.catalogue), "--profile", "commit",
                              "--request-id", "n1")["result"]
        self.assertEqual(result["context"], "none:artifacts")
        for argv in (("--context", "artifacts"), ("--context", "none:artifacts",
                                                  "--repository", str(self.repo_path)), ()):
            bad = self.run_cli("begin", "--state-root", str(self.state), *argv, "--catalogue",
                               str(self.catalogue), "--profile", "commit", expect=2)
            self.assertEqual(bad["error"]["code"], "invalid_request")

    def test_state_root_precedence_and_environment_override(self):
        self.initialized()
        missing = self.run_cli("cases", expect=2)
        self.assertIn("LEDGISLATE_STATE_ROOT", missing["error"]["message"])
        with mock.patch.dict(os.environ, {"LEDGISLATE_STATE_ROOT": str(self.state)}):
            self.assertEqual(self.run_cli("cases")["result"]["cases"], [])
            other = self.base / "other-state"
            self.run_cli("init", "--state-root", str(other))
            self.begin()
            self.assertEqual(self.run_cli("cases", "--state-root", str(other))["result"]["cases"],
                             [])
            self.assertEqual(len(self.run_cli("cases")["result"]["cases"]), 1)
        relative = self.run_cli("cases", "--state-root", "state", expect=2)
        self.assertIn("absolute", relative["error"]["message"])

    def test_relocated_state_root_keeps_working_and_relocated_repository_is_refused(self):
        self.initialized()
        case = self.begin()["result"]["qualification"]
        moved = self.base / "moved-state"
        self.state.rename(moved)
        self.state = moved
        self.assertEqual([c["id"] for c in self.run_cli(
            "cases", "--state-root", str(moved))["result"]["cases"]], [case])
        new_repo = self.base / "moved-repo"
        self.repo_path.rename(new_repo)
        self.repo_path = new_repo
        refused = self.begin(request="b2", expect=2)
        self.assertEqual(refused["error"]["code"], "conflict")
        self.assertIn("relocate it explicitly", refused["error"]["message"])

    def test_read_only_state_root_and_uninitialized_paths(self):
        self.initialized()
        for folder, _, _ in os.walk(self.state, topdown=False):
            os.chmod(folder, 0o500)
        self.addCleanup(lambda: [os.chmod(f, 0o700) for f, _, _ in os.walk(self.state)])
        self.assertEqual(self.run_cli("cases", "--state-root", str(self.state))["result"]["cases"],
                         [])
        failed = self.begin(expect=3)
        self.assertEqual(failed["error"]["code"], "storage_failure")
        absent = self.run_cli("cases", "--state-root", str(self.base / "nowhere"), expect=3)
        self.assertEqual(absent["error"]["code"], "storage_failure")
        parent = self.base / "locked"
        parent.mkdir(mode=0o500)
        self.addCleanup(os.chmod, parent, 0o700)
        self.assertEqual(self.run_cli("init", "--state-root", str(parent / "s"), expect=3)
                         ["error"]["code"], "storage_failure")

    def test_a_script_outside_the_checkout_uses_explicit_ids(self):
        self.initialized()
        case = self.begin()["result"]["qualification"]
        outside = self.base / "elsewhere"
        outside.mkdir()
        env = {**self.env, "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run([sys.executable, "-m", "ledgislate", "cases", "--state-root",
                                 str(self.state), "--repository", str(self.repo_path), "--json"],
                                cwd=outside, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"]["cases"][0]["id"], case)
        self.assertEqual(list(outside.iterdir()), [])
        help_text = subprocess.run([sys.executable, "-m", "ledgislate", "--help"], cwd=outside,
                                   env=env, capture_output=True, text=True, timeout=60)
        self.assertIn("ledger commands", help_text.stdout)


if __name__ == "__main__":
    unittest.main()
