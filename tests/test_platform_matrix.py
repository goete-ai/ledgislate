"""20.01: the platform-row tool keeps exact identities and never inflates a row.

`tools/run_platform_row.py` runs in a small real Git checkout made here, with
this interpreter: a skipped or failed case, a narrowed module selection and an
unexecuted installed workflow each keep the row nonpassing, while the actual
host, interpreter, Git, shell and filesystem identities and the unchanged
input manifest are retained. A skip with a reason declared by
`platform_support` counts as an unsupported capability only when the host's
own probe confirms the refusal, and then only beside otherwise passing cases.
The real declarations are checked against this host. A separate check bounds
the rewrite adapter's `git patch-id` call by the shared Git timeout.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.adapters.git import discovery, verify
from ledgislate.domain.errors import StorageFailure
from platform_support import (EXECUTION_CAPTURE, NON_UTF8_NAMES, UNSUPPORTED_EXECUTION_CAPTURE,
                              UNSUPPORTED_NON_UTF8_NAMES, execution_capture_refusal,
                              host_refusals, non_utf8_names_refusal)

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True,
                          capture_output=True, text=True).stdout


class PlatformRow(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.source = self.base / "source"
        (self.source / "tools").mkdir(parents=True)
        shutil.copy2(ROOT / "tools/run_platform_row.py", self.source / "tools")
        shutil.copytree(ROOT / "tools/checks", self.source / "tools/checks",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.source / "tests").mkdir()

    def write_tests(self, body):
        (self.source / "tests/test_sample.py").write_text(textwrap.dedent(body))
        git(self.source, "init", "-q")
        self.commit()

    def commit(self):
        git(self.source, "add", "-A")
        git(self.source, "commit", "-q", "-m", "inputs")

    def row(self, *argv, name="row", preexec_fn=None):
        output = self.base / name
        done = subprocess.run([sys.executable, "-B", str(self.source / "tools/run_platform_row.py"),
                               "--output-dir", str(output), *argv], capture_output=True,
                              text=True, timeout=300, env={**os.environ, **GIT_ENV},
                              preexec_fn=preexec_fn)
        report = json.loads((output / "report.json").read_text()) \
            if (output / "report.json").exists() else None
        return done, report

    def test_skips_and_failures_stay_nonpassing_with_exact_identities(self):
        self.write_tests('''
            import unittest
            class Sample(unittest.TestCase):
                def test_passes(self): pass
                def test_fails(self): self.fail("deliberate")
                @unittest.skip("absent prerequisite")
                def test_skipped(self): pass
        ''')
        done, report = self.row()
        self.assertEqual(done.returncode, 1, done.stderr)
        full = report["rows"]["full_discovery"]
        self.assertEqual((report["passed"], report["status"], full["passed"]),
                         (False, "failed", False))
        self.assertEqual(full["nonpassing"], {"test_sample.Sample.test_fails": "failed",
                                              "test_sample.Sample.test_skipped": "skipped"})
        self.assertEqual((full["discovered"], full["counts"]),
                         (3, {"failed": 1, "passed": 1, "skipped": 1}))
        self.assertTrue(report["complete_suite"])
        self.assertTrue(report["inputs_unchanged"])
        identities = report["identities"]
        self.assertEqual(identities["python"]["version_info"], list(sys.version_info[:3]))
        self.assertEqual(identities["python"]["resolved"], os.path.realpath(sys.executable))
        self.assertTrue(identities["git"]["version"].startswith("git version "))
        self.assertEqual(identities["shell"]["/bin/sh"], os.path.realpath("/bin/sh"))
        self.assertEqual(identities["user"]["euid"], os.geteuid())
        self.assertTrue(identities["filesystem"]["type"])
        self.assertEqual((report["head"], report["dirty"]),
                         (git(self.source, "rev-parse", "HEAD").strip(), False))
        self.assertEqual(report["input_count"], len(git(self.source, "ls-files").split()))
        self.assertEqual(report["rows"]["installed_workflows"]["status"], "not_executed")

    def test_unexecuted_installed_workflows_and_narrowed_rows_never_pass(self):
        self.write_tests('''
            import unittest
            class Sample(unittest.TestCase):
                def test_passes(self): pass
        ''')
        (self.source / "tests/test_other.py").write_text(
            "import unittest\nclass Other(unittest.TestCase):\n    def test_ok(self): pass\n")
        self.commit()
        done, report = self.row()
        self.assertEqual(done.returncode, 1)
        self.assertTrue(report["rows"]["full_discovery"]["passed"])
        self.assertEqual(report["rows"]["installed_workflows"],
                         {"passed": False, "status": "not_executed",
                          "reason": "no --build-python with setuptools>=77 was supplied"})
        self.assertFalse(report["passed"])
        # A build interpreter of another version is not this row's interpreter.
        other = self.base / "other-python"
        other.write_text("#!/bin/sh\necho 2.7.18\n")
        other.chmod(other.stat().st_mode | stat.S_IXUSR)
        done, report = self.row("--build-python", str(other), name="mismatch")
        self.assertEqual(report["rows"]["installed_workflows"]["status"], "not_executed")
        self.assertIn("'2.7.18'", report["rows"]["installed_workflows"]["reason"])
        # A narrowed selection is accounted but is not a complete suite.
        done, report = self.row("--module", "test_sample", name="narrow")
        self.assertEqual(report["rows"]["full_discovery"]["discovered"], 1)
        self.assertFalse(report["complete_suite"])
        self.assertFalse(report["passed"])

    def test_an_inherited_ignored_sigint_is_restored_for_every_test_process(self):
        # As in a background job of a non-interactive shell.
        self.write_tests('''
            import signal, subprocess, sys, unittest
            class Sample(unittest.TestCase):
                def test_own_process(self):
                    self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)
                    self.assertEqual(signal.getsignal(signal.SIGQUIT), signal.SIG_DFL)
                def test_child_process(self):
                    probe = "import signal; print(signal.getsignal(signal.SIGINT).__name__)"
                    out = subprocess.run([sys.executable, "-c", probe], capture_output=True,
                                         text=True, check=True).stdout.strip()
                    self.assertEqual(out, "default_int_handler")
        ''')

        def ignored():
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGQUIT, signal.SIG_IGN)

        done, report = self.row(preexec_fn=ignored)
        self.assertTrue(report["rows"]["full_discovery"]["passed"], report["rows"])
        self.assertEqual(report["identities"]["signals"],
                         {"inherited": {"SIGINT": "ignored", "SIGQUIT": "ignored"},
                          "children": "default"})
        done, report = self.row(name="ordinary")
        self.assertEqual(report["identities"]["signals"]["inherited"]["SIGINT"], "default")

    def declared(self, refusal):
        (self.source / "tests/platform_support.py").write_text(
            f"def host_refusals():\n"
            f"    return {{{UNSUPPORTED_EXECUTION_CAPTURE!r}: {refusal!r}}}\n")
        self.write_tests(f'''
            import unittest
            class Sample(unittest.TestCase):
                def test_passes(self): pass
                @unittest.skip({UNSUPPORTED_EXECUTION_CAPTURE!r})
                def test_capture(self): pass
        ''')
        done, report = self.row()
        return report["rows"]["full_discovery"]

    def test_declared_unsupported_skips_need_the_hosts_own_refusal(self):
        full = self.declared("execution capture requires Linux POSIX process groups")
        self.assertEqual(full["declared_unsupported"],
                         {"test_sample.Sample.test_capture": UNSUPPORTED_EXECUTION_CAPTURE})
        self.assertTrue(full["qualified_except_unsupported"])
        self.assertFalse(full["passed"])

    def test_a_declared_skip_on_a_capable_host_is_an_ordinary_failure(self):
        full = self.declared(None)
        self.assertEqual((full["declared_unsupported"], full["qualified_except_unsupported"]),
                         ({}, False))
        self.assertEqual(full["nonpassing"], {"test_sample.Sample.test_capture": "skipped"})

    def test_other_skips_and_failures_beside_a_declared_one_disqualify(self):
        (self.source / "tests/test_more.py").write_text(
            "import unittest\nclass More(unittest.TestCase):\n"
            "    @unittest.skip('some other reason')\n    def test_x(self): pass\n")
        full = self.declared("execution capture requires Linux POSIX process groups")
        self.assertEqual(list(full["declared_unsupported"]), ["test_sample.Sample.test_capture"])
        self.assertFalse(full["qualified_except_unsupported"])

    def test_output_inside_the_source_and_relative_git_are_refused(self):
        self.write_tests("import unittest\n")
        for argv in (("--output-dir", str(self.source / "out")),
                     ("--output-dir", str(self.base / "x"), "--git", "git")):
            done = subprocess.run([sys.executable, "-B",
                                   str(self.source / "tools/run_platform_row.py"), *argv],
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 2, done.stderr)
        self.assertFalse((self.source / "out").exists())
        self.assertFalse((self.base / "x").exists())


class DeclaredCapability(unittest.TestCase):
    def test_the_declaration_is_the_products_own_refusal_on_this_host(self):
        refusal = execution_capture_refusal()
        if sys.platform.startswith("linux"):
            self.assertIsNone(refusal)
            self.assertTrue(EXECUTION_CAPTURE)
        else:
            self.assertTrue(refusal.startswith("execution capture requires Linux"), refusal)
            self.assertFalse(EXECUTION_CAPTURE)
        self.assertEqual(host_refusals()[UNSUPPORTED_EXECUTION_CAPTURE], refusal)

    def test_non_utf8_names_follow_the_filesystems_actual_answer(self):
        refusal = non_utf8_names_refusal()
        self.assertEqual(NON_UTF8_NAMES, refusal is None)
        if sys.platform == "darwin":  # APFS refuses them; ext4 accepts them.
            self.assertIn("Illegal byte sequence", refusal)
        elif sys.platform.startswith("linux"):
            self.assertIsNone(refusal)
        self.assertEqual(host_refusals()[UNSUPPORTED_NON_UTF8_NAMES], refusal)


class PatchIdTimeout(unittest.TestCase):
    def test_a_hung_patch_id_is_bounded_and_typed(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        repo = base / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        (repo / "a.txt").write_text("a\n")
        git(repo, "add", "a.txt")
        git(repo, "commit", "-q", "-m", "a")
        commit = git(repo, "rev-parse", "HEAD").strip()
        real = shutil.which("git")
        shim = base / "bin"
        shim.mkdir()
        (shim / "git").write_text(f'#!/bin/sh\n[ "$1" = patch-id ] && exec sleep 120\n'
                                  f'exec "{real}" "$@"\n')
        (shim / "git").chmod(0o755)
        self.assertEqual(len(verify.patch_ids(str(repo), (commit,))[commit] or ""), 40)
        path = f"{shim}{os.pathsep}{os.environ.get('PATH', '')}"
        with mock.patch.dict(os.environ, {"PATH": path}), \
                mock.patch.object(discovery, "_TIMEOUT", 10):
            with self.assertRaises(StorageFailure) as raised:
                verify.patch_ids(str(repo), (commit,))
        self.assertIn("patch-id", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
