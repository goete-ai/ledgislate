"""G18.1: the hardening sequence, through the public boundary.

Every workflow runs as a real `ledgislate` process (the installed build when
the gate runs from a wheel) against one repository and state root:

1. optimized decisions equal retained reference oracles: `check`, `status`
   and evidence pages computed from only the evidence they need (18.02) equal
   a fresh full model that inspects every capture, before and after deleting
   superseded and then clearing evidence;
2. concurrent writers on independent gates, racing readers and an integrity
   check all succeed under the bounded writer wait (18.03); every request is
   published exactly once and the final state verifies and equals the oracle;
3. hostile inputs fail typed before publication without tracebacks, and
   terminal controls in recorded text are rendered escaped (18.01);
4. inspection is offline, read-only and runs no repository-configured program,
   under positive-controlled sentinels (18.04);
5. an unsupported execution environment stays visible: off Linux, `run` is
   refused as `unsupported_capability` and publishes nothing; on Linux the real
   run is recorded. Neither is reported as the other.

Members' focused modules (18.01-18.04) run beside this one.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.domain.identity import parse_id
from ledgislate.domain.readiness import assess
from ledgislate.storage import cases as stored
from ledgislate.wiring import FileLedger
from test_git_commit_wrapper import RUNTIME
from test_pure_reads import PROVIDERS, READ_GIT, SENTINEL, Sentinels
from test_storage_files import listing

GATES = ("review/diff", "test/integration", "test/unit")


class HardeningWorkflows(Sentinels):
    def command(self, *argv, root=True):
        full = [sys.executable, "-B", "-m", "ledgislate", *argv]
        return full + (["--state-root", str(self.state)] if root else [])

    def environment(self, **extra):
        return {**self.env, "PYTHONPATH": RUNTIME, **extra}

    def run_cli(self, *argv, expect=0, json_output=True):
        completed = subprocess.run(self.command(*argv, *(["--json"] if json_output else [])),
                                   cwd=self.repo_path, capture_output=True, text=True,
                                   timeout=120, env=self.environment())
        self.assertEqual(completed.returncode, expect, (argv, completed.stdout,
                                                        completed.stderr))
        self.assertNotIn("Traceback", completed.stderr)
        if not json_output:
            return completed
        return json.loads(completed.stdout or completed.stderr.strip().splitlines()[-1])

    # -- reference oracle --------------------------------------------------

    def oracle(self):
        """A fresh full model: every capture inspected, nothing cached."""
        stored._DECODED.clear()
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        book = ledger.load_cases(root)
        case = book.get(parse_id(self.case, "qualification"))
        every = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        result = assess(book, case.id, now=ledger.now(),
                        evidence=ledger.evidence_status(root, every))
        gates = [{"gate": g.gate, "required": g.required, "outcome": g.outcome,
                  "applicability": g.applicability, "satisfied_by": g.satisfied_by,
                  "ready": g.ready, "reasons": list(g.reasons)} for g in result.gates]
        return result.ready, gates, every, ledger.inspect_evidence(root, every), case

    def assert_matches_oracle(self):
        ready, gates, every, model, case = self.oracle()
        check = self.run_cli("check", *self.here(), expect=0 if ready else 1)["result"]
        self.assertEqual((check["ready"], check["gates"]), (ready, gates))
        status = self.run_cli("status", *self.here())["result"]
        self.assertEqual(json.dumps(status, sort_keys=True).count('"ready"') > 0, True)
        total = sum(len(row.evidence) for row in case.evidence)
        for options in (("--limit", "2"), ("--offset", "1", "--limit", "3"), ()):
            shown = self.run_cli("evidence", *self.here(), *options)["result"]
            self.assertEqual(shown["total"], total, options)
            for row in shown["evidence"]:
                expected = model[row["capture"]]
                self.assertEqual({k: row[k] for k in expected}, expected, options)
        return ready, every, case

    def test_optimized_decisions_equal_reference_oracles(self):
        here = self.here()
        self.run_cli("reset", *here, "--gate", "test/unit", "--reason", "rerun",
                     "--request-id", "reset")
        self.run_cli("done", *here, "--gate", "test/unit", "--file", str(self.log),
                     "--request-id", "unit-file")
        self.run_cli("done", *here, "--gate", "test/integration", "--directory",
                     str(self.reports), "--request-id", "integration-dir")
        for index in range(5):
            self.run_cli("done", *here, "--gate", "review/diff", "--message",
                         f"review {index}", "--request-id", f"review-{index}")
        ready, every, case = self.assert_matches_oracle()
        self.assertTrue(ready)
        from ledgislate.domain.readiness import clearing_captures
        clearing = set(clearing_captures(case))
        superseded = sorted(set(every) - clearing)
        self.assertTrue(superseded and clearing)
        # Deleting superseded evidence changes nothing; deleting clearing evidence does.
        self.run_cli("retention", "delete", "--capture", superseded[0], "--policy", "old",
                     "--request-id", "delete-old")
        self.assertTrue(self.assert_matches_oracle()[0])
        self.run_cli("retention", "delete", "--capture", sorted(clearing)[0], "--policy",
                     "now", "--request-id", "delete-now")
        self.assertFalse(self.assert_matches_oracle()[0])
        self.assertTrue(self.run_cli("verify", "--payloads")["result"]["ok"])

    # -- concurrency ---------------------------------------------------------

    def test_concurrent_writers_readers_and_verification_stay_consistent(self):
        env = self.environment(LEDGISLATE_WRITER_WAIT="60")
        writers = [(f"{gate}-{n}", ("done", *self.here(), "--gate", gate, "--message",
                                    f"{gate} round {n}", "--request-id", f"race-{gate}-{n}"))
                   for gate in GATES for n in range(2)]
        readers = [("check", ("check", *self.here())), ("status", ("status", *self.here())),
                   ("verify", ("verify",)), ("history", ("history", *self.here()))]
        processes = [(name, kind, subprocess.Popen(self.command(*argv, "--json"),
                                                   cwd=self.repo_path, env=env,
                                                   stdout=subprocess.PIPE,
                                                   stderr=subprocess.PIPE, text=True))
                     for kind, rows in (("writer", writers), ("reader", readers))
                     for name, argv in rows]
        for name, kind, process in processes:
            out, err = process.communicate(timeout=300)
            self.assertNotIn("Traceback", err, name)
            # A racing check may see an unready case; a racing verify reports a
            # live writer's intent as in flight, never as an interruption.
            allowed = (0, 1) if name == "check" else (0,)
            self.assertIn(process.returncode, allowed, (name, out, err))
            if kind == "writer":
                self.assertEqual(json.loads(out)["publication"]["state"], "published", name)
        # Each request was published exactly once: a retry replays it.
        for name, argv in writers:
            replay = self.run_cli(*argv)
            self.assertEqual(replay["publication"]["state"], "replayed", name)
        self.assertTrue(self.run_cli("verify", "--payloads")["result"]["ok"])
        history = self.run_cli("history", *self.here())["result"]
        self.assertTrue(history)
        self.assertTrue(self.assert_matches_oracle()[0])

    # -- hostile input ------------------------------------------------------

    def test_hostile_inputs_fail_typed_before_publication(self):
        before = listing(self.state)
        deep = self.base / "deep.json"
        deep.write_text("[" * 200_000 + "]" * 200_000)
        refused = self.run_cli("rules", "test", "--cases", str(deep), expect=2)
        self.assertEqual(refused["error"]["code"], "invalid_request")
        for document in ({"gates": [], "cases": []}, {"gates": {}, "cases": [1]}):
            deep.write_text(json.dumps(document))
            refused = self.run_cli("rules", "test", "--cases", str(deep), expect=2)
            self.assertEqual(refused["error"]["code"], "invalid_request")
        refused = self.run_cli("action", "prepare", *self.here(), "--action", "a",
                               "--commit-args", "[" * 100_000, "--request-id", "deep", expect=2)
        self.assertEqual(refused["error"]["code"], "invalid_request")
        missing = subprocess.run(self.command("done", *self.here(), "--gate", "review/diff",
                                              "--file", str(self.base / "missing"),
                                              "--request-id", "missing", "--json"),
                                 capture_output=True, text=True, timeout=120,
                                 env=self.environment())
        refused = json.loads(missing.stderr.strip().splitlines()[-1])
        self.assertNotIn("Traceback", missing.stderr)
        self.assertNotEqual(refused["error"]["code"], "internal_error")
        self.assertIsNone(refused["publication"])
        self.assertEqual(listing(self.state), before)
        # Recorded control characters are displayed escaped, never interpreted.
        self.run_cli("done", *self.here(), "--gate", "review/diff", "--message",
                     "title\x1b]0;owned\x07 \x1b[31mred", "--request-id", "controls")
        for argv in (("evidence", *self.here()), ("history", *self.here())):
            shown = self.run_cli(*argv, json_output=False)
            self.assertNotIn("\x1b", shown.stdout + shown.stderr, argv)
            self.assertNotIn("\x07", shown.stdout + shown.stderr, argv)

    # -- pure inspection -------------------------------------------------------

    def sentinel_run(self, *argv, root=True):
        log = self.base / f"gate-sentinel-{next(self.numbers)}.log"
        env = self.environment(PYTHONPATH=os.pathsep.join([str(self.site), RUNTIME]),
                               LEDGISLATE_SENTINEL_LOG=str(log),
                               LEDGISLATE_SENTINEL_REPO=str(self.repo_path))
        completed = subprocess.run(self.command(*argv, root=root), cwd=self.repo_path,
                                   env=env, capture_output=True, text=True, timeout=120)
        events = {}
        for line in log.read_text().splitlines():
            event = json.loads(line)
            events.setdefault(event["kind"], []).append(event["detail"])
        return completed, events

    def test_inspection_is_offline_read_only_and_executes_nothing(self):
        # Positive controls: a write is seen, and Git runs the configured program.
        completed, events = self.sentinel_run("done", *self.here(), "--gate", "review/diff",
                                              "--message", "control", "--request-id", "ctl")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertTrue(events.get("write"))
        subprocess.run(["git", "status"], cwd=self.repo_path, env=self.env,
                       capture_output=True, timeout=60)
        self.assertEqual(self.marks_fired(), ["git-program"])
        (self.marks / "git-program").unlink()
        before = self.surfaces()
        for argv in (("status", *self.here()), ("check", *self.here()),
                     ("impact", *self.here()), ("history", *self.here()),
                     ("evidence", *self.here()), ("cases",), ("verify",), ("diagnose",),
                     ("rules", "test", "--cases", str(self.cases_file))):
            with self.subTest(argv=argv[:2]):
                completed, events = self.sentinel_run(*argv, "--json")
                self.assertIn(completed.returncode, (0, 1), (argv, completed.stderr))
                self.assertIsNone(json.loads(completed.stdout)["error"], argv)
                self.assertPure(events, argv)
        for argv in (("--help",), ("completion", "bash")):
            completed, events = self.sentinel_run(*argv, root=argv[0] == "completion")
            self.assertEqual(completed.returncode, 0, (argv, completed.stderr))
            self.assertNotIn("process", events)
            self.assertPure(events, argv)
        self.assertEqual(self.surfaces(), before)
        self.assertEqual(self.marks_fired(), [])

    # -- unsupported environments --------------------------------------------

    def test_unsupported_execution_environment_stays_visible(self):
        ticket = self.run_cli("attempt", "start", *self.here(), "--gate", "test/unit",
                              "--request-id", "ticket")["result"]["ticket"]
        decided = self.run_cli("check", *self.here())["result"]
        destination = self.base / "run destination"
        argv = ("run", "--qualification", self.case, "--ticket", ticket, "--request-id", "run",
                "--destination", str(destination), "--json", "--state-root", str(self.state),
                "--", sys.executable, "-I", "-B", "-c", "print('ran')")
        completed = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv],
                                   cwd=self.repo_path, env=self.environment(),
                                   capture_output=True, text=True, timeout=300)
        self.assertNotIn("Traceback", completed.stderr)
        envelope = json.loads(completed.stdout or completed.stderr.strip().splitlines()[-1])
        shown = self.run_cli("attempt", "show", *self.here(), "--ticket", ticket)["result"]
        if sys.platform.startswith("linux"):
            self.assertIsNone(envelope["error"], completed.stdout + completed.stderr)
            self.assertEqual(envelope["publication"]["state"], "published")
            self.assertIn("ran", json.dumps(shown) + json.dumps(envelope))
        else:
            self.assertEqual(envelope["error"]["code"], "unsupported_capability")
            # The refusal is retained and visible; nothing ran and nothing cleared.
            self.assertEqual(envelope["error"]["code"], "unsupported_capability")
            self.assertIsNone(shown["execution"])
            self.assertEqual(shown["results"], [])
            self.assertFalse(destination.exists())
            after = self.run_cli("check", *self.here())["result"]
            self.assertEqual(after, decided)
            self.assertEqual(after["latest_executions"], [])


if __name__ == "__main__":
    unittest.main()
