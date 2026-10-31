"""State roots inside automatically cleaned temporary directories are reported (32.08)."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.cli.locations import OPT_OUT, temporary_root
from ledgislate.wiring import main
from test_cli_recording import RecordingFixture

MACOS = sys.platform == "darwin"
HOME = "/home/somebody"
# The real per-user directory before any test changes TMPDIR.
PER_USER = os.path.realpath(tempfile.gettempdir())
SYSTEM = [os.path.realpath(p) for p in ("/tmp", "/var/tmp") if os.path.isdir(p)]
# A real directory outside every system temporary directory (macOS: /var/folders/.../T).
OUTSIDE = None if any(PER_USER == d or PER_USER.startswith(d + "/") for d in SYSTEM) else PER_USER


def real_root(parent: str) -> tuple[str, str]:
    """A real initialized root under `parent`; returns (scratch, root)."""
    scratch = tempfile.mkdtemp(prefix="ledgislate 32.08 ", dir=parent)
    root = os.path.join(scratch, "state")
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        status = main(["init", "--state-root", root, "--json"])
    assert status == 0, root
    return scratch, root


class Detection(unittest.TestCase):
    def make(self, parent):
        scratch, root = real_root(parent)
        self.addCleanup(shutil.rmtree, scratch)
        return scratch, root

    def located(self, path, *, environ=None, gettempdir=lambda: PER_USER, system=None):
        environ = {"HOME": HOME, "TMPDIR": PER_USER} if environ is None else environ
        return temporary_root(path, environ=environ, gettempdir=gettempdir, system=system)

    @unittest.skipUnless(MACOS, "macOS temporary directories")
    def test_macos_tmp_private_tmp_and_per_user_roots(self):
        for parent, directory, kind, cleaner in (
                ("/tmp", "/private/tmp", "system", "macOS tmp_cleaner"),
                ("/private/tmp", "/private/tmp", "system", "macOS tmp_cleaner"),
                ("/var/tmp", "/private/var/tmp", "system", "may clean"),
                (PER_USER, PER_USER, "per_user", "macOS dirhelper")):
            with self.subTest(parent=parent):
                scratch, root = self.make(parent)
                found = self.located(root, system="darwin")
                resolved = os.path.realpath(root)
                self.assertEqual({k: found[k] for k in ("path", "directory", "kind", "allowed",
                                                         "opt_out", "suggested")},
                                 {"path": resolved, "directory": directory, "kind": kind,
                                  "allowed": False, "opt_out": None,
                                  "suggested": HOME + "/.local/state/ledgislate/state"})
                self.assertIn(cleaner, found["cleaning"])
                self.assertIn(resolved, found["warning"])
                self.assertIn(HOME + "/.local/state/ledgislate/state", found["warning"])
                self.assertIn(OPT_OUT + "=1", found["warning"])

    def test_linux_tmp_and_var_tmp_roots(self):
        for parent in ("/tmp", "/var/tmp"):
            with self.subTest(parent=parent):
                scratch, root = self.make(parent)
                found = self.located(root, system="linux")
                self.assertEqual((found["path"], found["directory"], found["kind"]),
                                 (os.path.realpath(root), os.path.realpath(parent), "system"))
                self.assertIn("systemd-tmpfiles", found["cleaning"])
                self.assertIn("distribution's defaults", found["warning"])

    def test_platform_temporary_directory_is_reported(self):
        # gettempdir() alone names this directory: neither TMPDIR nor a system path does.
        scratch, root = self.make(PER_USER)
        found = self.located(root, environ={"HOME": HOME}, gettempdir=lambda: scratch)
        self.assertEqual((found["directory"], found["kind"]),
                         (os.path.realpath(scratch), "platform"))

    def test_a_symbolic_link_alias_is_resolved_first(self):
        target_scratch, root = self.make("/var/tmp")
        link_scratch = tempfile.mkdtemp(prefix="ledgislate alias ", dir=PER_USER)
        self.addCleanup(shutil.rmtree, link_scratch)
        alias = os.path.join(link_scratch, "alias")
        os.symlink(target_scratch, alias)
        # Only /var/tmp is temporary here: the alias lives in a directory that is not.
        elsewhere = {"HOME": HOME}
        not_temporary = lambda: "/nonexistent-temporary"  # noqa: E731
        found = self.located(os.path.join(alias, "state"), environ=elsewhere,
                             gettempdir=not_temporary)
        self.assertEqual((found["path"], found["directory"]),
                         (os.path.realpath(root), os.path.realpath("/var/tmp")))
        if OUTSIDE is None:
            return
        # The reverse: a temporary-looking link to a root elsewhere is not reported.
        outside_scratch, outside = self.make(OUTSIDE)
        link = tempfile.mkdtemp(prefix="ledgislate link ", dir="/var/tmp")
        self.addCleanup(shutil.rmtree, link)
        os.symlink(outside_scratch, os.path.join(link, "alias"))
        self.assertIsNone(self.located(os.path.join(link, "alias", "state"),
                                       environ=elsewhere, gettempdir=not_temporary))

    @unittest.skipIf(OUTSIDE is None, "the per-user directory is under a system one")
    def test_a_root_elsewhere_is_not_reported(self):
        # A real root in a directory that, under this configuration, nothing cleans.
        scratch, root = self.make(OUTSIDE)
        self.assertIsNone(self.located(root, environ={"HOME": HOME},
                                       gettempdir=lambda: "/nonexistent-temporary"))
        # A prefix is not containment, and TMPDIR=/ does not make everything temporary.
        sibling = tempfile.mkdtemp(prefix="tmpish ", dir=PER_USER)
        self.addCleanup(shutil.rmtree, sibling)
        self.assertIsNone(self.located(sibling + "-state", environ={"HOME": HOME, "TMPDIR": "/"},
                                       gettempdir=lambda: sibling + "/inner"))

    def test_opt_out_is_recorded_and_silences_only_the_warning(self):
        scratch, root = self.make("/tmp")
        found = self.located(root, environ={"HOME": HOME, OPT_OUT: "1"})
        self.assertEqual((found["allowed"], found["opt_out"], found["warning"]),
                         (True, OPT_OUT + "=1", None))
        self.assertEqual(found["path"], os.path.realpath(root))
        for value in ("0", "", "yes"):  # Only the documented value opts out.
            self.assertFalse(self.located(root, environ={"HOME": HOME, OPT_OUT: value})["allowed"])


@unittest.skipUnless(MACOS, "the /tmp alias and per-user directory are macOS paths")
class Commands(unittest.TestCase):
    """init, verify and diagnose through the real console entry point."""

    def setUp(self):
        self.scratch = tempfile.mkdtemp(prefix="ledgislate 32.08 cli ", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.scratch)
        self.home = os.path.join(self.scratch, "home")
        os.mkdir(self.home)
        # Through the /tmp alias; reported as /private/tmp.
        self.root = os.path.join(self.scratch, "consumer-state")
        self.resolved = os.path.realpath(self.root)
        self.suggested = os.path.join(self.home, ".local/state/ledgislate/consumer-state")

    def ledgislate(self, *argv, opt_out=False, json_output=True):
        env = {"PATH": os.environ["PATH"], "HOME": self.home, "TMPDIR": PER_USER + "/",
               "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        if opt_out:
            env[OPT_OUT] = "1"
        command = [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root", self.root]
        done = subprocess.run(command + (["--json"] if json_output else []), env=env,
                              capture_output=True, text=True, timeout=300, cwd=self.home)
        return done.returncode, done.stdout, done.stderr

    def listing(self):
        return sorted((str(p.relative_to(self.resolved)), p.stat().st_mtime_ns)
                      for p in Path(self.resolved).rglob("*"))

    def test_init_verify_and_diagnose_report_without_changing_outcomes(self):
        status, out, err = self.ledgislate("init", json_output=False)
        self.assertEqual(status, 0, err)
        warnings = [line for line in err.splitlines() if "temporary_root" in line]
        self.assertEqual(len(warnings), 1, err)  # Once from init.
        for text in (self.resolved, "/private/tmp", "tmp_cleaner", self.suggested, OPT_OUT):
            self.assertIn(text, warnings[0])
        self.assertTrue(warnings[0].startswith("ledgislate: warning: temporary_root: "))
        before = self.listing()
        for command in ("verify", "diagnose"):
            with self.subTest(command=command):
                warned = self.ledgislate(command)
                allowed = self.ledgislate(command, opt_out=True)
                self.assertEqual((warned[0], warned[2], allowed[0], allowed[2]), (0, "", 0, ""))
                warned, allowed = json.loads(warned[1]), json.loads(allowed[1])
                self.assertEqual(set(warned), {"schema", "command", "ok", "outcome", "result",
                                               "error", "publication"})
                found = warned["result"].pop("temporary_root")
                recorded = allowed["result"].pop("temporary_root")
                self.assertEqual((found["path"], found["directory"], found["suggested"],
                                  found["allowed"], found["opt_out"]),
                                 (self.resolved, "/private/tmp", self.suggested, False, None))
                self.assertIn(self.suggested, found["warning"])
                self.assertEqual((recorded["allowed"], recorded["opt_out"], recorded["warning"]),
                                 (True, OPT_OUT + "=1", None))
                for envelope in (warned, allowed):
                    self.assertEqual((envelope["ok"], envelope["outcome"]), (True, "succeeded"))
                if command == "verify":
                    self.assertEqual((warned["result"]["ok"], warned["result"]["problems"]),
                                     (allowed["result"]["ok"], allowed["result"]["problems"]))
                else:
                    self.assertEqual(warned["result"]["attention"], allowed["result"]["attention"])
                human = self.ledgislate(command, json_output=False)
                quiet = self.ledgislate(command, json_output=False, opt_out=True)
                self.assertEqual((human[0], quiet[0], quiet[2]), (0, 0, ""))
                self.assertEqual(human[2].count("ledgislate: warning: temporary_root: "), 1)
                self.assertIn(self.suggested, human[2])
        self.assertEqual(self.listing(), before)  # Nothing moved or deleted.

    def test_a_root_outside_temporary_directories_is_not_reported(self):
        # With TMPDIR moved under /tmp, the real per-user directory is elsewhere.
        outside = tempfile.mkdtemp(prefix="ledgislate 32.08 outside ", dir=PER_USER)
        self.addCleanup(shutil.rmtree, outside)
        self.root = os.path.join(outside, "state")
        env = {"PATH": os.environ["PATH"], "HOME": self.home, "TMPDIR": self.scratch,
               "PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
        for argv in (("init",), ("verify",), ("diagnose",)):
            done = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv,
                                   "--state-root", self.root, "--json"], env=env,
                                  capture_output=True, text=True, timeout=300)
            self.assertEqual((done.returncode, done.stderr), (0, ""), argv)
            self.assertIsNone(json.loads(done.stdout)["result"]["temporary_root"], argv)


class Status(RecordingFixture):
    """`status` on an open case whose root is in the per-user temporary directory."""

    def status(self, environ, json_output=True, command=("status", "--qualification")):
        out, err = io.StringIO(), io.StringIO()
        argv = [*command, *([self.case] if command[-1] == "--qualification" else [])]
        with mock.patch.dict(os.environ, environ), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state),
                           *(["--json"] if json_output else [])])
        return status, out.getvalue(), err.getvalue()

    def test_status_reports_the_field_and_honours_the_opt_out(self):
        expected = temporary_root(str(self.state))
        if expected is None:
            self.skipTest("this fixture's state root is not in a temporary directory")
        environ = {"HOME": HOME}
        with mock.patch.dict(os.environ):
            os.environ.pop(OPT_OUT, None)
            warned = self.status(environ)
            human = self.status(environ, json_output=False)
        allowed = self.status({**environ, OPT_OUT: "1"})
        self.assertEqual((warned[0], warned[2], allowed[0], allowed[2]), (0, "", 0, ""))
        warned, allowed = json.loads(warned[1]), json.loads(allowed[1])
        found = warned["result"].pop("temporary_root")
        recorded = allowed["result"].pop("temporary_root")
        self.assertEqual((found["path"], found["allowed"], found["suggested"]),
                         (os.path.realpath(self.state), False,
                          HOME + "/.local/state/ledgislate/state"))
        self.assertEqual((recorded["allowed"], recorded["opt_out"], recorded["warning"]),
                         (True, OPT_OUT + "=1", None))
        self.assertEqual(warned, allowed)  # Readiness and every other field are unchanged.
        self.assertEqual(human[0], 0)
        self.assertEqual(human[2].count("ledgislate: warning: temporary_root: "), 1)
        self.assertIn(HOME + "/.local/state/ledgislate/state", human[2])

    def test_a_failing_verify_keeps_its_exit_status_and_still_reports(self):
        if temporary_root(str(self.state)) is None:
            self.skipTest("this fixture's state root is not in a temporary directory")
        os.unlink(sorted((self.state / "transactions").iterdir())[0])
        with mock.patch.dict(os.environ):
            os.environ.pop(OPT_OUT, None)
            warned = self.status({"HOME": HOME}, command=("verify",))
            human = self.status({"HOME": HOME}, json_output=False, command=("verify",))
        allowed = self.status({"HOME": HOME, OPT_OUT: "1"}, command=("verify",))
        self.assertEqual((warned[0], allowed[0], human[0]), (1, 1, 1))
        warned, allowed = json.loads(warned[1]), json.loads(allowed[1])
        self.assertIsNotNone(warned["result"].pop("temporary_root")["warning"])
        self.assertTrue(allowed["result"].pop("temporary_root")["allowed"])
        self.assertEqual(warned, allowed)
        self.assertFalse(warned["result"]["ok"])
        self.assertEqual(human[2].count("ledgislate: warning: temporary_root: "), 1)


if __name__ == "__main__":
    unittest.main()
