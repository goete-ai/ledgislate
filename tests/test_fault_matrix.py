"""Task 19.04: abrupt death at every boundary of real `ledgislate` processes.

A `sitecustomize` audit hook written by this module counts, in a real
`ledgislate` process, each mutating file operation under the state root or the
repository, and each launch of the external Git action (`commit`, `merge`,
`update-ref`). It sends the process SIGKILL just before boundary K. For every
scenario, an uninterrupted baseline run gives N boundaries and the expected
final state. Then, for every K below N:

1. the exact starting state is restored and the command is killed at K;
2. recovery runs on two private copies of the killed state, and their outputs
   and resulting files must agree, since the same recorded generation always
   recovers the same way;
3. `recover` runs on the real state, then `verify --payloads` must pass, so
   no evidence is silently lost;
4. the exact request is retried, and the result must equal the baseline:
   readiness, every gate's satisfaction, the number of results, evidence
   availability, commits and the HEAD tree, and action states. Nothing passes
   falsely, nothing is duplicated, and Git never runs a second time.

Scenarios cover publications (message, file and batch results, and a
reset), the action handoff (a wrapped commit), and retention boundaries
(deletion, a pin and `maintenance apply`). Conflicting external edits are
probed with independent processes: changed evidence bytes or a changed index
before the retry, and two processes recovering and retrying at once. Every
outcome is retained as JSON lines in `LEDGISLATE_TRACE_DIR`, or the test's
temporary directory.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_git_commit_wrapper import RUNTIME

TRACE_DIR = os.environ.get("LEDGISLATE_TRACE_DIR")
GATES = ("review/diff", "test/integration", "test/unit")
DAY = 86400

KILLER = textwrap.dedent('''
    import os, signal, sys
    _AT = int(os.environ["LEDGISLATE_KILL_AT"])
    _LOG = os.environ.get("LEDGISLATE_KILL_LOG")
    _SCOPE = tuple(os.path.realpath(p) + os.sep for p in
                   os.environ.get("LEDGISLATE_KILL_SCOPE", "").split(os.pathsep) if p)
    _WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    _MUTATING = {"os.rename", "os.replace", "os.link", "os.symlink", "os.remove", "os.unlink",
                 "os.mkdir", "os.rmdir", "os.truncate", "shutil.rmtree"}
    _count = [0]
    _fd = os.open(_LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600) if _LOG else None

    def _scoped(path):
        real = os.path.realpath(os.fsdecode(path))
        return any(real.startswith(p) or real + os.sep == p for p in _SCOPE)

    def _hook(event, args):
        if event == "open":
            path, mode, flags = args
            if path is None or isinstance(path, int):
                return
            if not ((isinstance(mode, str) and any(c in mode for c in "wax+"))
                    or (isinstance(flags, int) and flags & _WRITE)):
                return
            text = os.fsdecode(path)
            if not _scoped(path) or text.endswith(("/lock", "/collect.lock")):
                return  # Opening a lock file writes nothing.
            label = "open " + text
        elif event == "subprocess.Popen":
            argv = [os.fsdecode(a) for a in (args[1] or [])]
            if not any(a in ("commit", "merge", "update-ref") for a in argv[1:]):
                return  # Read-only Git queries are not boundaries.
            label = "launch " + " ".join(argv[:6])
        elif event in _MUTATING:
            if args and isinstance(args[0], (str, bytes, os.PathLike)) and not _scoped(args[0]):
                return
            label = event + " " + (os.fsdecode(args[0]) if args else "")
        else:
            return
        index = _count[0]
        _count[0] += 1
        if _fd is not None:
            os.write(_fd, (str(index) + "\\t" + label + "\\n").encode("utf-8", "replace"))
        if index == _AT:
            os.kill(os.getpid(), signal.SIGKILL)

    sys.addaudithook(_hook)
''')


class FaultFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate faults ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.repo, self.state = self.base / "repo", self.base / "state"
        self.site = self.base / "site"
        self.site.mkdir()
        (self.site / "sitecustomize.py").write_text(KILLER)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.base), "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                    "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "maintenance.auto",
                    "GIT_CONFIG_VALUE_0": "false", "GIT_CONFIG_KEY_1": "gc.auto",
                    "GIT_CONFIG_VALUE_1": "0", "PYTHONPATH": RUNTIME,
                    "PYTHONDONTWRITEBYTECODE": "1", "LEDGISLATE_STATE_ROOT": str(self.state)}
        self.repo.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / name).write_text(name + "\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "base")
        (self.repo / "src/app.py").write_text("the change\n")
        self.git("add", "src/app.py")
        self.cli("init", "--state-root", str(self.state))
        for name in ("GATES.md", "ledgislate.toml"):
            shutil.copyfile(ROOT / "examples" / name, self.state / name)
        self.case = self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
                             "--request-id", "begin")["result"]["qualification"]
        self.log = self.base / "unit.log"
        self.log.write_text("12 passed\n")
        retained = Path(TRACE_DIR) if TRACE_DIR else self.base / "retained"
        retained.mkdir(parents=True, exist_ok=True)
        self.outcomes = retained / f"{self.id()}.jsonl"

    # -- processes -------------------------------------------------------------

    def git(self, *arguments, cwd=None):
        result = subprocess.run(["git", "-c", "commit.gpgSign=false", *arguments],
                                cwd=cwd or self.repo, env=self.env, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def command(self, argv):
        argv = list(argv)
        argv.insert(argv.index("--") if "--" in argv else len(argv), "--json")
        return [sys.executable, "-B", "-m", "ledgislate", *argv]

    def run_cli(self, argv, *, kill=None, state=None, log=None):
        env = dict(self.env)
        if state is not None:
            env["LEDGISLATE_STATE_ROOT"] = str(state)
        if kill is not None:
            env.update(PYTHONPATH=os.pathsep.join([str(self.site), RUNTIME]),
                       LEDGISLATE_KILL_AT=str(kill), LEDGISLATE_KILL_SCOPE=os.pathsep.join(
                           [str(state or self.state), str(self.repo)]))
            if log is not None:
                env["LEDGISLATE_KILL_LOG"] = str(log)
        return subprocess.run(self.command(argv), cwd=self.base, env=env, capture_output=True,
                              text=True, timeout=300)

    def cli(self, *argv, expect=0, state=None):
        completed = self.run_cli(argv, state=state)
        self.assertNotIn("Traceback", completed.stderr)
        self.assertIn(completed.returncode, expect if isinstance(expect, tuple) else (expect,),
                      (argv, completed.stdout, completed.stderr))
        return json.loads(completed.stdout or completed.stderr.strip().splitlines()[-1])

    def here(self):
        return ("--repository", str(self.repo))

    def pass_gates(self, prefix, gates=GATES):
        for gate in gates:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", f"{prefix}-{gate}")

    # -- exact state ---------------------------------------------------------------

    def snapshot(self, name):
        target = self.base / f"snapshot-{name}"
        shutil.copytree(self.state, target / "state", symlinks=True)
        shutil.copyfile(self.repo / ".git" / "index", target / "index")
        files = {p: (self.repo / p).read_bytes() for p in self.tracked()}
        (target / "files.json").write_text(json.dumps({p: b.hex() for p, b in files.items()}))
        (target / "head").write_text(self.git("rev-parse", "HEAD"))
        (target / "branch").write_text(self.git("symbolic-ref", "HEAD"))
        for name in ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE", "ORIG_HEAD", "SQUASH_MSG"):  # A merge in progress is part of the state.
            if (self.repo / ".git" / name).exists():
                shutil.copyfile(self.repo / ".git" / name, target / name)
        return target

    def tracked(self):
        return [p for p in self.git("ls-files").splitlines() if p]

    def restore(self, snapshot):
        present = set(self.tracked())  # Before the index goes back: files a run added.
        shutil.rmtree(self.state)
        shutil.copytree(snapshot / "state", self.state, symlinks=True)
        self.git("update-ref", (snapshot / "branch").read_text(), (snapshot / "head").read_text())
        for name in ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "AUTO_MERGE", "ORIG_HEAD", "SQUASH_MSG"):
            if (snapshot / name).exists():
                shutil.copyfile(snapshot / name, self.repo / ".git" / name)
            elif (self.repo / ".git" / name).exists():
                (self.repo / ".git" / name).unlink()
        shutil.copyfile(snapshot / "index", self.repo / ".git" / "index")
        files = json.loads((snapshot / "files.json").read_text())
        for path in present | set(self.tracked()) | set(files):
            target = self.repo / path
            if path in files:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(bytes.fromhex(files[path]))
            elif target.exists():
                target.unlink()

    def listing(self, root):
        return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(root.rglob("*")) if p.is_file() and p.name != "lock"
                and p.name != "collect.lock"}

    OUTCOME = textwrap.dedent('''
        import json, sys
        from ledgislate.api import v1
        q = v1.Ledger.open(sys.argv[1]).qualification(sys.argv[2])
        snapshot = q.snapshot()
        print(json.dumps({
            "ready": snapshot.ready, "state": snapshot.state,
            "gates": sorted([g.id, g.satisfied_by, g.applicability] for g in snapshot.gates),
            "results": sorted([r.gate, r.outcome, r.epoch] for r in snapshot.results),
            "evidence": sorted([e.kind, e.availability] for e in q.evidence()),
            "history": sorted([e.kind, e.subject if e.kind in ("reset", "closure") else ""]
                              for e in q.history() if e.kind != "result")}))
    ''')

    def outcome(self):
        """Everything a retry must reproduce exactly, read through the public API."""
        completed = subprocess.run([sys.executable, "-B", "-c", self.OUTCOME, str(self.state),
                                    self.case], env=self.env, capture_output=True, text=True,
                                   timeout=120)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return {
            **json.loads(completed.stdout),
            "commits": int(self.git("rev-list", "--count", "HEAD")),
            "tree": self.git("rev-parse", "HEAD^{tree}"),
            # Pins have no listing command; their file's exact bytes are compared, read-only.
            "pins": hashlib.sha256((self.state / "retention-pins.json").read_bytes()).hexdigest()
            if (self.state / "retention-pins.json").exists() else None,
        }

    # -- the matrix ------------------------------------------------------------------

    def matrix(self, name, argv, *, accept=(0,), edit=None, settle=None):
        start = self.snapshot(name)
        self.restore(start)
        log = self.base / f"{name}-boundaries.log"
        baseline_run = self.run_cli(argv, kill=-1, log=log)
        self.assertIn(baseline_run.returncode, accept, baseline_run.stdout + baseline_run.stderr)
        expected = self.outcome()
        boundaries = log.read_text().splitlines()
        self.assertTrue(boundaries, f"{name} crossed no boundary")
        rows = []
        for line in boundaries:
            index, label = line.split("\t", 1)
            with self.subTest(scenario=name, boundary=int(index), at=label[-80:]):
                rows.append(self.kill_and_recover(name, argv, int(index), label, start,
                                                  expected, accept, edit, settle))
        with self.outcomes.open("a") as handle:
            for row in rows:
                handle.write(json.dumps(row) + "\n")
        return expected, rows

    def kill_and_recover(self, name, argv, index, label, start, expected, accept, edit,
                         settle=None):
        self.restore(start)
        killed = self.run_cli(argv, kill=index)
        self.assertEqual(killed.returncode, -signal.SIGKILL, (index, label, killed.stdout,
                                                              killed.stderr))
        # The same recorded generation recovers the same way, wherever it is copied.
        copy = self.base / "copy"
        if copy.exists():
            shutil.rmtree(copy)
        shutil.copytree(self.state, copy, symlinks=True)
        copied = self.run_cli(("recover",), state=copy)
        real = self.run_cli(("recover",))
        self.assertEqual(
            (copied.returncode, (copied.stdout or copied.stderr).replace(str(copy), "STATE"),
             self.listing(copy)),
            (real.returncode, (real.stdout or real.stderr).replace(str(self.state), "STATE"),
             self.listing(self.state)), (index, label))
        recovered = json.loads(real.stdout or real.stderr.strip().splitlines()[-1])
        if edit is not None:
            edit()
        retried = self.run_cli(argv)
        self.assertNotIn("Traceback", retried.stderr)
        envelope = json.loads(retried.stdout or retried.stderr.strip().splitlines()[-1])
        settled = None
        if settle is not None and retried.returncode not in accept:
            settled = settle(index, envelope)  # A documented, deterministic second step.
        else:
            self.assertIn(retried.returncode, accept, (index, label, retried.stdout,
                                                       retried.stderr))
        if edit is None:
            self.assertEqual(self.outcome(), expected, (index, label))
        # Nothing was silently lost: every retained payload still verifies.
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"], (index, label))
        return {"scenario": name, "boundary": index, "label": label, "settled": settled,
                "recover": (recovered.get("result") or {}).get("state")
                or (recovered.get("error") or {}).get("code"),
                "retry_exit": retried.returncode,
                "retry_publication": (envelope.get("publication") or {}).get("state")}


class Publications(FaultFixture):
    def test_message_result(self):
        self.matrix("message", ("done", *self.here(), "--gate", "review/diff", "--message",
                                "reviewed", "--request-id", "message"))

    def test_file_result(self):
        self.matrix("file", ("done", *self.here(), "--gate", "test/unit", "--file",
                             str(self.log), "--request-id", "file"))

    def test_reset(self):
        self.pass_gates("passed")
        self.matrix("reset", ("reset", *self.here(), "--gate", "test/unit", "--reason",
                              "runner was wrong", "--request-id", "reset"))

    def test_whole_batch(self):
        revision = self.cli("status", "--qualification", self.case)["result"]["revision"]
        request = self.base / "request.json"
        request.write_text(json.dumps({
            "schema": 1, "request_id": "batch", "expected": {self.case: revision},
            "operations": [{"op": "record", "qualification": self.case, "gate": gate,
                            "outcome": "passed", "actor": "script",
                            "evidence": [{"message": f"batch passed {gate}"}]}
                           for gate in GATES]}))
        self.matrix("batch", ("apply", "--request", str(request)))


class ActionHandoff(FaultFixture):
    def settle_unlaunched(self, index, envelope):
        """Killed after the launch intent but before Git ran: the documented path.

        The retry cannot know whether Git ran, so it never reruns it and stays
        pending. No commit exists, diagnosis says the action did not happen,
        and a new request ID performs it once.
        """
        result = envelope["result"]
        self.assertEqual((result["ledger_outcome"], result["reasons"]),
                         ("pending", ["git_exit_unknown_no_commit"]), index)
        self.assertIn("do not run git commit again", result["advice"])
        self.assertEqual(int(self.git("rev-list", "--count", "HEAD")), 1, index)
        diagnosis = self.cli("action", "diagnose", "--qualification", self.case,
                             *self.here(), "--action", result["action"])["result"]
        self.assertEqual(diagnosis["diagnosis"], "not_performed", index)
        again = self.cli("git", "commit", *self.here(), "--request-id", "commit-again", "--",
                         "-m", "Implement the change")["result"]
        self.assertEqual(again["ledger_outcome"], "finalized", index)
        return "not_performed, then a new request finalized"

    def test_wrapped_commit(self):
        self.pass_gates("passed")
        expected, rows = self.matrix("commit", ("git", "commit", *self.here(), "--request-id",
                                                "commit", "--", "-m", "Implement the change"),
                                     settle=self.settle_unlaunched)
        self.assertEqual(expected["commits"], 2)  # Exactly one new commit, in every row.
        self.assertTrue(any(r["label"].startswith("launch") for r in rows))


class Retention(FaultFixture):
    def superseded(self):
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "first",
                 "--request-id", "first")
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "second",
                 "--request-id", "second")
        evidence = self.cli("evidence", "--qualification", self.case)["result"]["evidence"]
        return [e["capture"] for e in evidence if e["clearance"] != "current"][0]

    def test_payload_deletion(self):
        capture = self.superseded()
        self.matrix("delete", ("retention", "delete", "--capture", capture, "--policy",
                               "old review", "--request-id", "delete"))

    def test_pin(self):
        capture = self.superseded()
        self.matrix("pin", ("retention", "pin", "--capture", capture, "--reason", "audit"))

    def test_maintenance_apply(self):
        self.pass_gates("passed")
        self.cli("git", "commit", *self.here(), "--request-id", "commit", "--", "-m", "done")
        plan = self.cli("maintenance", "plan", "--at", str(int(time.time()) + 200 * DAY))
        self.assertTrue(plan["result"]["delete"])
        path = self.base / "plan.json"
        path.write_text(json.dumps(plan["result"]))
        self.matrix("maintenance", ("maintenance", "apply", "--plan", str(path)))


class MergeHandoff(FaultFixture):
    """The merge action: started, handed off, resumed and concluded."""

    def integration(self, conflicting=False, mode="merge", diverge=True):
        self.git("commit", "--quiet", "-m", "main work")
        self.git("checkout", "--quiet", "-b", "feature")
        (self.repo / "src/app.py").write_text("feature line\n")
        (self.repo / "test/unit/feature.py").write_text("feature test\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "feature work")
        self.git("checkout", "--quiet", "main")
        if conflicting:
            (self.repo / "src/app.py").write_text("main edits the same line\n")
            self.git("commit", "--quiet", "-am", "main conflicts")
        elif diverge and mode != "fast-forward":
            (self.repo / "test/integration/t.py").write_text("main moves on\n")
            self.git("commit", "--quiet", "-am", "main moves on")
        catalogue = ROOT / "examples" / "MERGE-GATES.md"
        if mode != "merge":  # The same gates, under the profile action this mode needs.
            action = {"fast-forward": "git.fast_forward", "squash": "git.squash"}[mode]
            catalogue = self.base / f"{mode}-gates.md"
            catalogue.write_text((ROOT / "examples" / "MERGE-GATES.md").read_text().replace(
                '"action":"git.merge"', f'"action":"{action}"'))
        self.case = self.cli("begin", *self.here(), "--profile", "merge", "--catalogue",
                             str(catalogue), "--integrate", "feature", "--into", "main",
                             "--mode", mode, "--request-id",
                             "integration")["result"]["qualification"]
        self.qualify("proposed")

    def qualify(self, prefix):
        for gate in GATES:
            self.cli("done", "--qualification", self.case, "--gate", gate, "--file",
                     str(self.log), "--request-id", f"{prefix}-{gate}")

    def settle(self, argv, outcome="finalized", exit_status=0):
        def settle(index, envelope):
            """Killed after the launch intent but before Git ran: never rerun, then a new request."""
            result = envelope["result"]
            self.assertEqual(result["ledger_outcome"], "pending", (index, result))
            self.assertIn("do not run git", result["advice"])
            position = argv.index("--request-id") + 1
            again = self.cli(*argv[:position], argv[position] + "-again",
                             *argv[position + 1:], expect=exit_status)["result"]
            self.assertEqual(again["ledger_outcome"], outcome, index)
            return "pending, then a new request finalized"
        return settle

    def test_automatic_merge(self):
        self.integration()
        argv = ("git", "merge", "--qualification", self.case, *self.here(), "--request-id",
                "merge", "--message", "Merge feature")
        expected, _ = self.matrix("merge", argv, settle=self.settle(argv))
        self.assertEqual(len(self.git("rev-list", "--parents", "-n", "1", "HEAD").split()), 3)

    def test_fast_forward(self):
        self.integration(mode="fast-forward")
        tip = self.git("rev-parse", "feature")
        argv = ("git", "merge", "--qualification", self.case, *self.here(), "--request-id",
                "ff")
        expected, _ = self.matrix("fast-forward", argv, settle=self.settle(argv))
        self.assertEqual(self.git("rev-parse", "main"), tip)  # A ref move, no new commit.

    def test_squash_stage_and_commit(self):
        self.integration(mode="squash")
        start = ("git", "merge", "--qualification", self.case, *self.here(), "--request-id",
                 "stage")
        self.matrix("squash-stage", start, accept=(1,),
                    settle=self.settle(start, outcome="handed_off", exit_status=1))
        # The staged squash is the handoff; the concluding commit is its own boundary.
        self.restore(self.base / "snapshot-squash-stage")
        staged = self.cli(*start, expect=1)["result"]
        argv = ("git", "merge", "--continue", "--action", staged["action"], "--qualification",
                self.case, *self.here(), "--request-id", "squash")
        self.matrix("squash-commit", argv, settle=self.settle(argv))
        self.assertEqual(len(self.git("rev-list", "--parents", "-n", "1", "HEAD").split()), 2)

    def test_conflicted_merge_continue(self):
        self.integration(conflicting=True)
        started = self.cli("git", "merge", "--qualification", self.case, *self.here(),
                           "--request-id", "start", expect=1)["result"]
        (self.repo / "src/app.py").write_text("resolved\n")
        self.git("add", "src/app.py")
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        self.qualify("resolved")
        argv = ("git", "merge", "--continue", "--action", started["action"], "--qualification",
                self.case, *self.here(), "--request-id", "continue")
        self.matrix("merge-continue", argv, settle=self.settle(argv))


class Representations(FaultFixture):
    """Lossless packing and lossy derivatives: the remaining retention boundaries."""

    def objects(self, captures):
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.evidence import read_capture_metadata
        from ledgislate.wiring import FileLedger
        root = FileLedger().admit_root(str(self.state))
        return [str(read_capture_metadata(root, parse_id(c, "capture")).object) for c in captures]

    def test_lossless_pack(self):
        self.pass_gates("passed", gates=("test/unit",))
        self.cli("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "review")
        captures = [e["capture"] for e in
                    self.cli("evidence", "--qualification", self.case)["result"]["evidence"]]
        objects = self.objects(captures)
        self.matrix("pack", ("retention", "pack", *[a for o in objects for a in ("--object", o)],
                             "--request-id", "pack"))

    def test_lossy_derivative(self):
        report = self.base / "junit.xml"
        report.write_text('<testsuite tests="2" failures="0"><testcase name="a"/>'
                          '<testcase name="b"/></testsuite>\n')
        self.cli("done", *self.here(), "--gate", "test/unit", "--file", str(report),
                 "--request-id", "junit")
        [capture] = [e["capture"] for e in
                     self.cli("evidence", "--qualification", self.case)["result"]["evidence"]]
        self.matrix("derive", ("retention", "derive", "--capture", capture, "--transformation",
                               "junit-summary.v1", "--request-id", "summary"))


class ConflictingEdits(FaultFixture):
    """Independent processes change things between the death and the retry."""

    def test_changed_evidence_bytes_never_yield_a_mismatched_result(self):
        def edit():
            self.log.write_text("changed after the death\n")

        _, rows = self.matrix("file-edited", ("done", *self.here(), "--gate", "test/unit",
                                              "--file", str(self.log), "--request-id", "file"),
                              accept=(0, 1, 2), edit=edit)
        self.log.write_text("12 passed\n")
        for row in rows:
            self.assertIn(row["retry_exit"], (0, 1, 2), row)

    def test_changed_index_is_never_committed_under_the_old_qualification(self):
        self.pass_gates("passed")
        start_tree = self.git("rev-parse", "HEAD^{tree}")

        def edit():
            (self.repo / "test/unit/t.py").write_text("edited by someone else\n")
            self.git("add", "test/unit/t.py")

        expected, rows = self.matrix(
            "commit-edited", ("git", "commit", *self.here(), "--request-id", "commit", "--",
                              "-m", "Implement the change"), accept=(0, 1, 2), edit=edit)
        for row in rows:
            self.assertIn(row["retry_exit"], (0, 1, 2), row)
        # The edited file is never part of a commit made for this qualification.
        for commit in self.git("rev-list", "--all").split():
            if self.git("rev-parse", f"{commit}^{{tree}}") != start_tree:
                self.assertNotIn("edited by someone else",
                                 self.git("show", f"{commit}:test/unit/t.py"))

    def test_concurrent_recovery_and_retry_converge(self):
        argv = ("done", *self.here(), "--gate", "review/diff", "--message", "reviewed",
                "--request-id", "message")
        start = self.snapshot("concurrent")
        log = self.base / "concurrent.log"
        self.run_cli(argv, kill=-1, log=log)
        expected = self.outcome()
        for line in log.read_text().splitlines():
            index = int(line.split("\t", 1)[0])
            with self.subTest(boundary=index):
                self.restore(start)
                self.assertEqual(self.run_cli(argv, kill=index).returncode, -signal.SIGKILL)
                env = {**self.env, "LEDGISLATE_WRITER_WAIT": "60"}
                processes = [subprocess.Popen(self.command(a), cwd=self.base, env=env,
                                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                              text=True)
                             for a in (("recover",), argv, argv, ("recover",))]
                for process in processes:
                    out, err = process.communicate(timeout=300)
                    self.assertNotIn("Traceback", err)
                    self.assertIn(process.returncode, (0, 1, 2), (out, err))
                self.cli("recover", expect=(0, 1, 2))
                self.assertEqual(self.outcome(), expected, index)
                self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])


if __name__ == "__main__":
    unittest.main()
