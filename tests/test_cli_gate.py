"""G08.1 integration: ordinary CLI workflows and machine contracts through real executables.

Each scenario runs once per entry point: the source tree (always) and, when
LEDGISLATE_INSTALLED_PYTHON names the interpreter of an environment where the
built distribution is installed, `python -m ledgislate` and the console script
from that environment, with no source path. Nothing here imports the runtime
in-process except to prepare a pending publication and to read results back.
"""

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.cases import select_case
from ledgislate.domain.identity import TypedID, canonical_json, parse_id
from ledgislate.storage.cases import load_cases, transact
from ledgislate.storage.files import admit_root
from test_candidate_discovery import GitFixture
from test_cli_recording import WAIVABLE
from test_cli_workspace import POLICY

INSTALLED = os.environ.get("LEDGISLATE_INSTALLED_PYTHON")
GATES3 = ("review/diff", "test/integration", "test/unit")


def entries():
    yield "source", [sys.executable, "-I", "-B", "-c",
                     "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                     "runpy.run_module('ledgislate',run_name='__main__')", str(ROOT / "src")]
    if INSTALLED:
        yield "module", [INSTALLED, "-I", "-B", "-m", "ledgislate"]
        yield "console", [str(Path(INSTALLED).with_name("ledgislate"))]


class Gate(GitFixture):
    entry: list = []

    def call(self, *argv, data=None, json_mode=True, expect=None, state=True, stdin=None):
        command = [*self.entry, *argv]
        if state:
            command += ["--state-root", str(self.state)]
        if json_mode:
            command.append("--json")
        environment = {k: v for k, v in os.environ.items()
                       if k not in ("PYTHONPATH", "LEDGISLATE_STATE_ROOT", "VISUAL", "EDITOR")}
        result = subprocess.run(command, input=data, stdin=stdin, capture_output=True,
                                timeout=120, cwd=self.outside, env=environment)
        if expect is not None:
            self.assertEqual(result.returncode, expect, (argv, result.stdout, result.stderr))
        self.assertNotIn(b"Traceback", result.stderr)
        if not json_mode:
            return result
        stream = result.stdout if result.returncode in (0, 1) else result.stderr
        self.assertEqual(stream.count(b"\n"), 1, stream)
        self.assertEqual((result.stderr if stream is result.stdout else result.stdout), b"")
        return json.loads(stream)

    def code(self, envelope):
        return (envelope["error"] or {}).get("code")

    def setUp(self):
        super().setUp()
        self.outside = self.base / "elsewhere"
        self.outside.mkdir()
        self.state = self.base / "state"
        self.repo_path = self.repo()
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (self.repo_path / name).parent.mkdir(parents=True, exist_ok=True)
            (self.repo_path / name).write_text(name)
        self.git(self.repo_path, "add", ".")
        self.here = ("--repository", str(self.repo_path))

    def repository_facts(self):
        return (self.git(self.repo_path, "rev-parse", "HEAD"),
                self.git(self.repo_path, "status", "--porcelain=v1", "--untracked-files=all"),
                sorted(str(p.relative_to(self.repo_path)) for p in self.repo_path.rglob("*")
                       if ".git" not in p.parts))

    def scenario(self):
        before = self.repository_facts()
        self.assertEqual(self.code(self.call("init", expect=0)), None)
        (self.state / "GATES.md").write_text(WAIVABLE)
        (self.state / "ledgislate.toml").write_text(POLICY)
        begun = self.call("begin", *self.here, "--profile", "commit", "--request-id", "b",
                          expect=0)
        case = begun["result"]["qualification"]
        self.assertEqual(begun["publication"]["state"], "published")
        check = self.call("check", *self.here, expect=1)
        self.assertEqual((check["outcome"], check["result"]["ready"]), ("not_ready", False))

        # Record through every input path: stdin, a failure then a ticketed pass, a file.
        log = self.base / "unit log.txt"
        log.write_text("12 passed\n")
        self.call("done", *self.here, "--gate", "test/unit", "--file", str(log),
                  "--request-id", "u", expect=0)
        self.call("record", *self.here, "--gate", "test/integration", "--outcome", "failed",
                  "--message", "-", "--request-id", "i1", data=b"2 failed\n", expect=0)
        start = self.call("attempt", "start", *self.here, "--gate", "test/integration",
                          "--request-id", "s", expect=0)
        reports = self.base / "reports"
        reports.mkdir()
        (reports / "junit.xml").write_text("<testsuite/>")
        self.call("attempt", "finish", *self.here, "--ticket", start["result"]["ticket"],
                  "--outcome", "passed", "--directory", str(reports), "--request-id", "f",
                  expect=0)
        self.call("done", "--qualification", case, "--gate", "review/diff", "--message",
                  "Reviewed the staged diff.", "--request-id", "r", expect=0)
        ready = self.call("check", *self.here, expect=0)["result"]
        self.assertTrue(ready["ready"])

        # Human and JSON views carry the same facts.
        for command in ("check", "status", "history", "evidence"):
            machine = self.call(command, *self.here, expect=0)["result"]
            human = self.call(command, *self.here, json_mode=False, expect=0)
            rows = dict(line.split(": ", 1) for line in human.stdout.decode().splitlines())
            self.assertEqual({k: json.loads(v) for k, v in rows.items()}, machine)

        # An integration-only edit keeps unit, stales integration and the diff review.
        (self.repo_path / "test" / "integration" / "t.py").write_text("changed")
        self.git(self.repo_path, "add", ".")
        impact = {r["gate"]: r["decision"]
                  for r in self.call("impact", *self.here, expect=0)["result"]["gates"]}
        self.assertEqual(impact["test/unit"], "retained")
        self.assertEqual((impact["test/integration"], impact["review/diff"]), ("stale", "stale"))
        self.call("refresh", *self.here, "--request-id", "rf", expect=0)
        status = {g["gate"]: g for g in self.call("status", *self.here, expect=0)["result"]["gates"]}
        self.assertEqual((status["test/unit"]["applicability"],
                          status["test/integration"]["applicability"]), ("current", "stale"))
        self.assertIn("its declared inputs changed since the selected result",
                      status["test/integration"]["why"])
        self.call("record", *self.here, "--gate", "test/integration", "--outcome", "passed",
                  "--message", "rerun", "--request-id", "i2", expect=0)
        self.call("done", *self.here, "--gate", "review/diff", "--message", "Re-reviewed.",
                  "--request-id", "r2", expect=0)
        self.assertTrue(self.call("check", *self.here, expect=0)["result"]["ready"])

        # Reset all with a reviewed preview; old passes stay visible as history.
        preview = self.call("reset", *self.here, "--all", "--reason", "new runner", "--dry-run",
                            expect=0)["result"]
        self.assertEqual(len(preview["targets"]), 3)
        applied = self.call("reset", *self.here, "--all", "--reason", "new runner",
                            "--expect-revision", str(preview["expected_revision"]),
                            "--expect-policy", preview["expected_policy"], "--request-id", "x",
                            expect=0)
        self.assertEqual(applied["publication"]["state"], "published")
        retry = self.call("reset", *self.here, "--all", "--reason", "new runner",
                          "--expect-revision", str(preview["expected_revision"]),
                          "--expect-policy", preview["expected_policy"], "--request-id", "x",
                          expect=0)
        self.assertEqual(retry["publication"]["state"], "replayed")
        history = self.call("history", *self.here, "--kind", "result", expect=0)["result"]
        self.assertEqual({e["clearance"] for e in history["events"]}, {"historical"})
        self.assertEqual(history["matched"], 6)
        self.assertEqual({g["satisfied_by"] for g in self.call("check", *self.here, expect=1)
                          ["result"]["gates"]}, {"unsatisfied"})
        uses = self.call("action", "uses", "--action", "none", expect=0)["result"]
        self.assertEqual(uses["matched"], 0)
        script = self.call("completion", "bash", json_mode=False, state=False, expect=0)
        self.assertIn(b"complete -o default -F _ledgislate ledgislate", script.stdout)

        # No hidden execution: the candidate repository is exactly as the user left it
        # apart from the user's own staged edit.
        head, porcelain, files = self.repository_facts()
        self.assertEqual((head, files), before[::2])
        self.assertEqual(porcelain.split("\n"), [line for line in before[1].split("\n")])
        return case

    def failure_families(self, case):
        rows = {}
        rows["invalid_request"] = self.call("status", "--qualification", case, "--limit", "0",
                                            expect=2)
        rows["conflict"] = self.call("done", *self.here, "--gate", "test/unit", "--message",
                                     "different", "--request-id", "u", expect=2)
        rows["unsupported_capability"] = self.call("defragment", state=False, expect=2)
        rows["not_ready"] = self.call("check", *self.here, expect=1)

        # Output that cannot be written after a published mutation.
        reader, writer = os.pipe()
        os.close(reader)
        try:
            result = subprocess.run(
                [*self.entry, "done", *self.here, "--gate", "test/unit", "--message", "ok",
                 "--request-id", "closed", "--state-root", str(self.state), "--json"],
                stdout=writer, stderr=subprocess.PIPE, timeout=120, cwd=self.outside)
        finally:
            os.close(writer)
        self.assertEqual(result.returncode, 4, result.stderr)
        rows["output_failed"] = json.loads(result.stderr)
        self.assertEqual(rows["output_failed"]["publication"]["state"], "published")
        replay = self.call("done", *self.here, "--gate", "test/unit", "--message", "ok",
                           "--request-id", "closed", expect=0)
        self.assertEqual(replay["publication"]["state"], "replayed")

        # Signals while blocked reading standard input.
        for name, status in (("SIGINT", 130), ("SIGTERM", 143)):
            process = subprocess.Popen(
                [*self.entry, "done", *self.here, "--gate", "review/diff", "--message", "-",
                 "--state-root", str(self.state), "--json"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=self.outside)
            time.sleep(1.5)
            process.send_signal(getattr(signal, name))
            out, err = process.communicate(timeout=60)
            process.stdin.close()
            self.assertEqual((process.returncode, out), (status, b""), err)
            rows[f"interrupted:{name}"] = json.loads(err)

        # A publication left pending by another operation.
        root = admit_root(str(self.state))
        case_id = parse_id(case, "qualification")
        context = load_cases(root).get(case_id).context

        class Stop(Exception):
            pass

        def stop(point):
            if point.startswith("transaction:"):
                raise Stop(point)
        damaged = self.base / "pending-state"
        shutil.copytree(self.state, damaged)
        with self.assertRaises(Stop):
            transact(admit_root(str(damaged)), TypedID("operation", "e" * 32),
                     canonical_json({"crash": 1}), lambda b: select_case(b, context, case_id),
                     checkpoint=stop)
        state, self.state = self.state, damaged
        rows["pending_recovery"] = self.call("done", *self.here, "--gate", "test/unit",
                                             "--message", "ok", "--request-id", "p", expect=3)

        # Damaged case records, and a state root that cannot be admitted.
        broken = self.base / "integrity-state"
        shutil.copytree(state, broken)
        for path in (broken / "projections").rglob("*"):
            if path.is_file():
                path.chmod(0o600)
                path.write_bytes(b"\xff damaged")
        self.state = broken
        rows["integrity_failure"] = self.call("status", "--qualification", case, expect=3)
        self.state = self.base / "missing-state"
        rows["storage_failure"] = self.call("status", "--qualification", case, expect=3)
        # An initialized root whose writer lock was removed (32.01).
        lockless = self.base / "lockless-state"
        shutil.copytree(state, lockless)
        (lockless / "lock").unlink()
        self.state = lockless
        rows["needs_recovery"] = self.call("done", *self.here, "--gate", "test/unit",
                                           "--message", "ok", "--request-id", "n", expect=3)
        self.assertEqual(rows["needs_recovery"]["error"]["state"], "missing_lock")
        self.state = state
        self.assertFalse((self.base / "missing-state").exists())
        return rows

    def test_workflows_and_failure_families_on_every_entry_point(self):
        executed = []
        for kind, entry in entries():
            with self.subTest(entry=kind):
                if self.state.exists():
                    shutil.rmtree(self.state)
                for extra in ("pending-state", "integrity-state", "lockless-state",
                              "reports"):
                    if (self.base / extra).exists():
                        shutil.rmtree(self.base / extra)
                self.git(self.repo_path, "checkout", "--", ".")
                (self.repo_path / "test" / "integration" / "t.py").write_text(
                    "test/integration/t.py")
                self.git(self.repo_path, "add", ".")
                self.entry = entry
                case = self.scenario()
                rows = self.failure_families(case)
                codes = {name: (row["outcome"], self.code(row)) for name, row in rows.items()}
                self.assertEqual(codes, {
                    "invalid_request": ("failed", "invalid_request"),
                    "conflict": ("failed", "conflict"),
                    "unsupported_capability": ("failed", "unsupported_capability"),
                    "not_ready": ("not_ready", None),
                    "output_failed": ("failed", "output_failed"),
                    "interrupted:SIGINT": ("failed", "interrupted"),
                    "interrupted:SIGTERM": ("failed", "interrupted"),
                    "pending_recovery": ("failed", "pending_recovery"),
                    "integrity_failure": ("failed", "integrity_failure"),
                    "storage_failure": ("failed", "storage_failure"),
                    "needs_recovery": ("failed", "needs_recovery"),
                })
                executed.append(kind)
        self.assertEqual(executed, [kind for kind, _ in entries()])


if __name__ == "__main__":
    unittest.main()
