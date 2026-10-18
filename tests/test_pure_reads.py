"""Task 18.04: ordinary inspection is offline, read-only and loads no providers.

Status, check, impact, history, evidence, cases, rule tests, help and
completion run under positive-controlled sentinels:

- a fresh interpreter with an audit hook (written by the test, loaded through
  `sitecustomize`) records every file opened for writing, every mutating file
  operation, every socket connection or name lookup, every child process and,
  at exit, every loaded `ledgislate` module and every module imported from the
  repository; each detector is first shown to fire on a deliberate control;
- in process, socket and subprocess entry points are patched the same way;
- the state root, the repository's `.git` and its working tree are compared
  entry by entry (type, size, modification time) around each command;
- the repository carries sentinels that record their own execution: Python
  source and a `conftest.py`, and a configured fsmonitor, filter, textconv,
  pager and external diff program, proven live by a plain `git status`.

Applicability is computed from the live repository and the ledger alone: with
the hook spool removed and the hook/lineage readers made to fail, the results
are identical, and a change made with no hook installed is seen at once.
"""

import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import FileLedger, main
from test_cli_recording import RecordingFixture
from test_git_commit_wrapper import RUNTIME
from test_storage_files import listing

# Git commands inspection may run: plumbing that neither writes nor runs filters.
READ_GIT = {"rev-parse", "symbolic-ref", "ls-files", "cat-file"}
# Modules that run, publish, edit or materialize; inspection never loads them.
PROVIDERS = ("ledgislate.execution", "ledgislate.adapters.files.artifact",
             "ledgislate.adapters.files.editor", "ledgislate.adapters.files.execution",
             "ledgislate.adapters.files.materialize", "ledgislate.adapters.files.derivatives",
             "ledgislate.adapters.git.commit_action", "ledgislate.adapters.git.merge_action",
             "ledgislate.adapters.git.hooks", "ledgislate.adapters.git.invocation")

SENTINEL = textwrap.dedent('''
    import atexit, json, os, sys
    _LOG, _REPO = os.environ["LEDGISLATE_SENTINEL_LOG"], os.environ["LEDGISLATE_SENTINEL_REPO"]
    _FD = os.open(_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    _WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    _MUTATING = {"os.mkdir", "os.rename", "os.replace", "os.remove", "os.rmdir", "os.link",
                 "os.symlink", "os.chmod", "os.truncate", "shutil.rmtree", "shutil.copyfile",
                 "shutil.move", "os.utime"}
    _NETWORK = {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                "socket.gethostbyaddr", "urllib.Request", "http.client.connect"}

    def _emit(kind, detail):
        os.write(_FD, (json.dumps({"kind": kind, "detail": detail}) + "\\n").encode())

    def _hook(event, args):
        if event == "open":
            path, mode, flags = args
            if path is None or isinstance(path, int):
                return
            if ((isinstance(mode, str) and any(c in mode for c in "wax+"))
                    or (isinstance(flags, int) and flags & _WRITE)):
                if os.fsdecode(path) != os.devnull:
                    _emit("write", os.fsdecode(path))
        elif event in _MUTATING:
            _emit("mutate", event + " " + str(args[0] if args else ""))
        elif event in _NETWORK:
            _emit("network", event)
        elif event == "subprocess.Popen":
            _emit("process", [os.fsdecode(a) for a in (args[1] or [])])

    sys.addaudithook(_hook)

    @atexit.register
    def _modules():
        repo = os.path.realpath(_REPO) + os.sep
        _emit("modules", sorted(n for n in sys.modules if n.startswith("ledgislate")))
        for name, module in list(sys.modules.items()):
            path = getattr(module, "__file__", None)
            if path and os.path.realpath(path).startswith(repo):
                _emit("repository-import", name)
''')


class Sentinels(RecordingFixture):
    """A recorded case whose repository records anything that executes it."""

    def setUp(self):
        super().setUp()
        self.marks = self.base / "marks"
        self.marks.mkdir()
        for name in ("review/diff", "test/integration", "test/unit"):
            self.cli("done", *self.here(), "--gate", name, "--message", "ok " + name,
                     "--request-id", "pass-" + name)
        # Source that would announce its own execution or import.
        (self.repo_path / "src/app.py").write_text(
            f"open({str(self.marks / 'source')!r}, 'w').write('ran')\n")
        (self.repo_path / "conftest.py").write_text(
            f"open({str(self.marks / 'conftest')!r}, 'w').write('ran')\n")
        tool = self.base / "tool.sh"
        tool.write_text(f'#!/bin/sh\necho "$0 $*" >> "{self.marks}/git-program"\nexit 1\n')
        tool.chmod(0o755)
        for key in ("core.fsmonitor", "core.pager", "diff.external", "filter.x.clean",
                    "filter.x.smudge", "diff.x.textconv", "core.sshCommand", "core.askPass"):
            # Git runs these through the shell; the fixture path has a space.
            self.git(self.repo_path, "config", key, shlex.quote(str(tool)))
        (self.repo_path / ".gitattributes").write_text("* filter=x diff=x\n")
        self.site = self.base / "site"
        self.site.mkdir()
        (self.site / "sitecustomize.py").write_text(SENTINEL)
        self.cases_file = self.base / "rule cases.json"
        self.cases_file.write_text(json.dumps({"gates": {}, "cases": []}))

    def surfaces(self):
        """Everything inspection must leave exactly as it found it."""
        return {"state": listing(self.state), "git": listing(self.repo_path / ".git"),
                "tree": [row for row in listing(self.repo_path)
                         if not row[0].startswith(".git" + os.sep)]}

    def marks_fired(self):
        return sorted(p.name for p in self.marks.iterdir())

    def process(self, *argv, root=True):
        """Run one command in a fresh, sentinel-instrumented interpreter."""
        log = self.base / f"sentinel-{next(self.numbers)}.log"
        env = {**self.env, "PYTHONPATH": os.pathsep.join([str(self.site), RUNTIME]),
               "LEDGISLATE_SENTINEL_LOG": str(log),
               "LEDGISLATE_SENTINEL_REPO": str(self.repo_path)}
        full = [sys.executable, "-B", "-m", "ledgislate", *argv]
        if root:
            full += ["--state-root", str(self.state)]
        result = subprocess.run(full, cwd=self.repo_path, env=env, capture_output=True,
                                text=True, timeout=120)
        events = {}
        for line in log.read_text().splitlines():
            event = json.loads(line)
            events.setdefault(event["kind"], []).append(event["detail"])
        return result, events

    def assertPure(self, events, argv, *, providers=PROVIDERS):
        self.assertEqual({k: v for k, v in events.items()
                          if k in ("write", "mutate", "network", "repository-import")}, {}, argv)
        commands = {tuple(p[:2]) for p in events.get("process", [])}
        self.assertLessEqual({c[0] for c in commands}, {"git"}, argv)
        self.assertLessEqual({c[1] for c in commands}, READ_GIT, argv)
        loaded = events["modules"][0]
        # A run that never reached the CLI would be vacuously quiet.
        self.assertIn("ledgislate.cli", loaded, argv)
        self.assertEqual([m for m in loaded if m.startswith(providers)], [], argv)


class ProcessSentinels(Sentinels):
    INSPECTION = (
        ("status", "--repository"), ("check", "--repository"),
        ("impact", "--repository"), ("history", "--repository"),
        ("evidence", "--repository"), ("cases",), ("cases", "--repository"),
        ("rules", "test", "--cases"), ("verify",), ("diagnose",))

    def argv(self, row):
        if row[-1] == "--repository":
            return (*row, str(self.repo_path))
        if row[-1] == "--cases":
            return (*row, str(self.cases_file))
        return row

    def test_each_sentinel_fires_on_its_positive_control(self):
        # Writes, child processes and loaded modules: an ordinary write command.
        before = self.surfaces()
        result, events = self.process("done", *self.here(), "--gate", "review/diff",
                                      "--message", "again", "--request-id", "control")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any(p.endswith("lock") for p in events["write"]), events)
        self.assertIn("git", {p[0] for p in events["process"]})
        self.assertNotEqual(self.surfaces()["state"], before["state"])
        # Network and repository imports: a deliberate lookup and import.
        log = self.base / "control.log"
        env = {**self.env, "PYTHONPATH": str(self.site), "LEDGISLATE_SENTINEL_LOG": str(log),
               "LEDGISLATE_SENTINEL_REPO": str(self.repo_path)}
        probe = ("import socket, sys; sys.path.insert(0, 'src')\n"
                 "try: socket.getaddrinfo('ledgislate.invalid', 80)\nexcept OSError: pass\n"
                 "import app")
        subprocess.run([sys.executable, "-B", "-c", probe], cwd=self.repo_path, env=env,
                       capture_output=True, timeout=60)
        kinds = {json.loads(line)["kind"] for line in log.read_text().splitlines()}
        self.assertLessEqual({"network", "repository-import", "write"}, kinds)
        self.assertEqual(self.marks_fired(), ["source"])
        (self.marks / "source").unlink()
        # Repository-configured programs: plain Git runs them.
        subprocess.run(["git", "status"], cwd=self.repo_path, env=self.env,
                       capture_output=True, timeout=60)
        self.assertEqual(self.marks_fired(), ["git-program"])

    def test_inspection_writes_nothing_and_runs_only_read_only_git(self):
        before = self.surfaces()
        for row in self.INSPECTION:
            argv = self.argv(row)
            with self.subTest(argv=argv[:2]):
                result, events = self.process(*argv, "--json")
                self.assertIn(result.returncode, (0, 1), (argv, result.stdout, result.stderr))
                self.assertIsNone(json.loads(result.stdout)["error"], argv)
                self.assertPure(events, argv)
        self.assertEqual(self.surfaces(), before)
        self.assertEqual(self.marks_fired(), [])

    def test_help_and_completion_touch_no_state_and_run_nothing(self):
        before = self.surfaces()
        for argv in (("--help",), ("help",), ("--version",), ("capabilities", "--json"),
                     ("completion", "bash"), ("completion", "zsh"), ("commit-modes", "--json")):
            with self.subTest(argv=argv):
                result, events = self.process(*argv, root=argv[0] in ("completion",
                                                                      "commit-modes"))
                self.assertEqual(result.returncode, 0, (argv, result.stdout, result.stderr))
                self.assertNotIn("process", events, argv)
                # Commit modes report static invocation capabilities by design.
                self.assertPure(events, argv, providers=tuple(
                    p for p in PROVIDERS if argv[0] != "commit-modes"
                    or p != "ledgislate.adapters.git.invocation"))
        self.assertEqual(self.surfaces(), before)
        self.assertEqual(self.marks_fired(), [])


class InProcessSentinels(Sentinels):
    @contextlib.contextmanager
    def sealed(self):
        """Record sockets and child processes; refuse any connection outright."""
        seen = {"network": [], "process": []}

        def refuse(kind):
            def recorded(*args, **kwargs):
                seen["network"].append(kind)
                raise OSError("network access is refused during inspection")
            return recorded

        real = subprocess.Popen.__init__

        def spawned(self_, args, *rest, **kwargs):
            seen["process"].append(list(args) if not isinstance(args, (str, bytes)) else [args])
            return real(self_, args, *rest, **kwargs)

        with mock.patch.object(socket.socket, "connect", refuse("connect")), \
                mock.patch.object(socket, "getaddrinfo", refuse("getaddrinfo")), \
                mock.patch.object(socket, "create_connection", refuse("create_connection")), \
                mock.patch.object(subprocess.Popen, "__init__", spawned):
            yield seen

    def test_in_process_sentinels_fire_on_controls_then_stay_silent(self):
        with self.sealed() as seen:
            with self.assertRaises(OSError):
                socket.create_connection(("ledgislate.invalid", 80))
            subprocess.run(["git", "--version"], capture_output=True)
        self.assertEqual(seen, {"network": ["create_connection"],
                                "process": [["git", "--version"]]})
        before = self.surfaces()
        with self.sealed() as seen:
            for argv in (("status", *self.here()), ("check", *self.here()),
                         ("impact", *self.here()), ("history", *self.here()),
                         ("cases",), ("rules", "test", "--cases", str(self.cases_file))):
                self.cli(*argv)
            for argv in (["--help"], ["completion", "bash", "--json"]):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(argv), 0)
        self.assertEqual(seen["network"], [])
        self.assertLessEqual({(p[0], p[1]) for p in seen["process"]},
                             {("git", c) for c in READ_GIT})
        self.assertEqual(self.surfaces(), before)
        self.assertEqual(self.marks_fired(), [])

    def test_fsmonitor_override_keeps_ambient_configuration(self):
        from ledgislate.adapters.git.discovery import git_environment, run_git
        environment = git_environment()
        self.assertEqual(environment["GIT_CONFIG_COUNT"], "3")
        self.assertEqual((environment["GIT_CONFIG_KEY_0"], environment["GIT_CONFIG_KEY_2"],
                          environment["GIT_CONFIG_VALUE_2"]),
                         ("maintenance.auto", "core.fsmonitor", "false"))
        self.assertEqual(git_environment(exact_config=True)["GIT_CONFIG_COUNT"], "2")
        # Exact reads see the repository's own monitor; others see it disabled.
        configured = run_git(("config", "--get", "core.fsmonitor"), self.repo_path,
                             exact_config=True).stdout.decode().strip()
        self.assertEqual(shlex.split(configured), [str(self.base / "tool.sh")])
        self.assertEqual(run_git(("config", "--get", "core.fsmonitor"), self.repo_path)
                         .stdout.decode().strip(), "false")
        self.assertEqual(self.marks_fired(), [])

    def test_inspecting_an_unregistered_repository_registers_nothing(self):
        other = self.repo("unregistered")
        before = listing(self.state)
        for command in ("status", "check", "impact", "history", "evidence"):
            refused = self.cli(command, "--repository", str(other), expect=2)
            self.assertIn("no current case", refused["error"]["message"])
        self.cli("cases", "--repository", str(other))
        self.assertEqual(listing(self.state), before)
        # Control: a command that opens a case there does register it.
        self.cli("begin", "--repository", str(other), "--profile", "commit",
                 "--request-id", "other")
        self.assertNotEqual(listing(self.state), before)

    def test_file_set_impact_retains_nothing(self):
        work = self.base / "artifacts"
        (work / "out").mkdir(parents=True)
        (work / "out" / "a.bin").write_bytes(b"a")
        case = self.cli("begin", "--context", "none:artifacts", "--path", str(work),
                        "--include", "out", "--profile", "commit",
                        "--request-id", "files")["result"]["qualification"]
        (work / "out" / "a.bin").write_bytes(b"changed")
        before = listing(self.state)
        rows = self.cli("impact", "--qualification", case, "--path", str(work),
                        "--include", "out")["result"]
        self.assertFalse(rows["recorded"])
        self.assertEqual(listing(self.state), before)

    def test_malformed_rule_cases_are_typed_request_errors(self):
        inventory = {"src/a.py": {"identity": "x"}}
        for document in (
                {"gates": [], "cases": []}, {"gates": {}, "cases": {}},
                {"gates": {"g": 1}, "cases": []}, {"gates": {"g": {"sets": "x"}}, "cases": []},
                {"gates": {}, "cases": [1]}, {"gates": {}, "cases": [{"name": "a"}]},
                {"gates": {}, "cases": [{"name": "a", "before": [], "after": {},
                                         "expected": {}}]},
                {"gates": {}, "cases": [{"name": "a", "before": {"p": {"mode": 5}},
                                         "after": {}, "expected": {}}]},
                {"gates": {}, "cases": [{"name": "a", "before": inventory, "after": {},
                                         "expected": {"review/diff": 7}}]}):
            with self.subTest(document=document):
                self.cases_file.write_text(json.dumps(document))
                refused = self.cli("rules", "test", "--cases", str(self.cases_file), expect=2)
                self.assertEqual(refused["error"]["code"], "invalid_request")


class LiveApplicability(Sentinels):
    """Applicability needs no watcher state and cannot miss a callback."""

    def gates(self, expect):
        return self.check(expect)

    def test_results_are_identical_without_hook_and_lineage_observations(self):
        from ledgislate.storage.hooks import save_spool_entry
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        save_spool_entry(root, {"schema": 1, "id": "observed1", "state": "unmatched",
                                "hook": "post-commit", "commit": "0" * 40, "ref": None,
                                "repository": str(self.repo_path), "qualification": None,
                                "action": None, "request": None, "reason": "no action",
                                "recorded_at": 1})
        with_spool = (self.gates(0), self.cli("status", *self.here())["result"],
                      self.cli("impact", *self.here())["result"]["gates"])
        shutil.rmtree(self.state / "spool")

        def unavailable(*args, **kwargs):
            raise AssertionError("inspection read watcher state")

        with mock.patch.multiple(FileLedger, load_spool=unavailable,
                                 load_checkout_hints=unavailable, load_lineage=unavailable):
            without = (self.gates(0), self.cli("status", *self.here())["result"],
                       self.cli("impact", *self.here())["result"]["gates"])
        self.assertEqual(without, with_spool)

    def test_a_change_with_no_hook_installed_is_seen_immediately(self):
        # `check` answers for the recorded candidate; `impact` observes the live
        # repository; neither waits for a hook to report the change.
        self.assertEqual(self.gates(0), {g: ("passed", "current") for g in
                                         ("review/diff", "test/integration", "test/unit")})
        self.assertFalse(os.path.exists(self.repo_path / ".git" / "hooks" / "post-commit"))
        (self.repo_path / "test/unit/t.py").write_text("edited without any hook")
        self.git(self.repo_path, "add", "test/unit/t.py")
        live = {row["gate"]: row["decision"]
                for row in self.cli("impact", *self.here())["result"]["gates"]}
        self.assertNotEqual(live["test/unit"], "retained")
        self.assertEqual(live["test/integration"], "retained")
        self.cli("refresh", *self.here(), "--request-id", "refresh")
        after = self.gates(1)
        self.assertNotEqual(after["test/unit"], ("passed", "current"))
        self.assertEqual(after["test/integration"], ("passed", "current"))

if __name__ == "__main__":
    unittest.main()
