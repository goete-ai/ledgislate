"""Task 19.02: end-to-end workflows through the public boundary only.

Every workflow is a real `ledgislate` process (from the tested source, or
the installed wheel when `tools/run_workflow_checks.py` runs this module
installed) or a script that imports only `ledgislate.api.v1`. Covered:

- the executed blocks of `doc/workflows.md`, run unchanged with `sh -eu`
  after only their documented placeholders are supplied: minimal patch
  qualification ending in the wrapped commit, an integration-only edit, an
  explicit reset with a late result, branch evidence linked into an
  integration case until the target moves, and a conflicted merge resolved,
  requalified and finalized;
- message, file and directory evidence across two worktrees of one
  repository, whose cases stay independent;
- a whole batch whose last operation is invalid publishes nothing, and the
  script and CLI agree on the preview fingerprint, the receipt and readiness;
- reset/result races between processes, consistent with the history order;
- history and evidence after maintenance compacts and deletes payloads.

No workflow edits ledger state or imports private modules, and this module
checks that statically for itself and for the executed blocks.
"""

import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_git_commit_wrapper import RUNTIME  # The runtime under test (source or installed).

GATES = ("test/unit", "test/integration", "review/diff")
DAY = 86400
BLOCK = re.compile(r"<!-- executed: ([a-z-]+) -->\n```sh\n(.*?)```", re.S)


def executed_blocks():
    text = (ROOT / "doc" / "workflows.md").read_text(encoding="utf-8")
    return dict(BLOCK.findall(text))


class WorkflowFixture(unittest.TestCase):
    """A repository, examples, a state root and public-boundary helpers; no tests."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate workflows ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        home = self.base / "home"
        home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                    "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "maintenance.auto",
                    "GIT_CONFIG_VALUE_0": "false", "GIT_CONFIG_KEY_1": "gc.auto",
                    "GIT_CONFIG_VALUE_1": "0", "PYTHONPATH": RUNTIME,
                    # Hooks run the tested runtime through Git; they must not leave
                    # interpreter caches in that source tree (20.01).
                    "PYTHONDONTWRITEBYTECODE": "1"}
        # `ledgislate` on PATH is the runtime under test, exactly as a user runs it.
        shims = self.base / "bin"
        shims.mkdir()
        shim = shims / "ledgislate"
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B -m ledgislate "$@"\n')
        shim.chmod(0o755)
        self.env["PATH"] = f"{shims}{os.pathsep}{self.env['PATH']}"
        self.examples = self.base / "examples"
        shutil.copytree(ROOT / "examples", self.examples)
        self.repo = self.make_repo(self.base / "repo with space")
        self.state = self.base / "state"
        self.work = self.base / "work"
        self.work.mkdir()

    def git(self, cwd, *arguments):
        result = subprocess.run(["git", "-c", "commit.gpgSign=false", *arguments], cwd=cwd,
                                env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def make_repo(self, path):
        path.mkdir()
        self.git(path, "init", "--quiet", "--initial-branch=main")
        for name in ("src/app.py", "test/unit/test_app.py", "test/integration/test_sync.py",
                     "test/support/fixtures.py", "doc/guide.md"):
            (path / name).parent.mkdir(parents=True, exist_ok=True)
            (path / name).write_text(f"{name}\n")
        self.git(path, "add", ".")
        return path

    def cli(self, *argv, expect=0, state=None):
        argv = list(argv)  # Options go before a `--` that hands arguments to Git.
        at = argv.index("--") if "--" in argv else len(argv)
        argv[at:at] = ["--state-root", str(state or self.state), "--json"]
        completed = subprocess.run([sys.executable, "-B", "-m", "ledgislate", *argv],
                                   cwd=self.base, env=self.env, capture_output=True,
                                   text=True, timeout=180)
        self.assertNotIn("Traceback", completed.stderr)
        self.assertIn(completed.returncode, expect if isinstance(expect, tuple) else (expect,),
                      (argv, completed.stdout, completed.stderr))
        return json.loads(completed.stdout or completed.stderr.strip().splitlines()[-1])

    def script(self, source, *args):
        """A temporary script that may import only the public API."""
        tree = ast.parse(source)
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                    for alias in node.names}
        imported |= {node.module for node in ast.walk(tree)
                     if isinstance(node, ast.ImportFrom) and node.module}
        self.assertLessEqual({m for m in imported if m.startswith("ledgislate")},
                             {"ledgislate.api", "ledgislate.api.v1"})
        path = self.work / f"script-{len(list(self.work.iterdir()))}.py"
        path.write_text(source)
        completed = subprocess.run([sys.executable, "-B", str(path), *args], cwd=self.work,
                                   env=self.env, capture_output=True, text=True, timeout=180)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return json.loads(completed.stdout)

    def run_block(self, name):
        block = executed_blocks()[name]
        completed = subprocess.run(
            ["sh", "-eu", "-c", block], cwd=self.work, capture_output=True, text=True,
            timeout=600, env={**self.env, "STATE": str(self.state), "REPO": str(self.repo),
                              "EXAMPLES": str(self.examples), "WORK": str(self.work)})
        self.assertEqual(completed.returncode, 0, (name, completed.stdout, completed.stderr))
        self.assertNotIn("Traceback", completed.stderr)

    def output(self, name):
        return json.loads((self.work / name).read_text())["result"]

    def gates(self, result):
        return {g["gate"]: (g["satisfied_by"], g["applicability"]) for g in result["gates"]}

    def init(self, state=None):
        self.cli("init", "--state-root", str(state or self.state))
        for name in ("GATES.md", "ledgislate.toml"):
            shutil.copyfile(self.examples / name, (state or self.state) / name)



class Workflows(WorkflowFixture):
    # -- the documented workflows ---------------------------------------------

    def test_the_documented_blocks_are_all_executed(self):
        self.assertEqual(set(executed_blocks()),
                         {"minimal-patch", "integration-only-edit", "explicit-reset",
                          "branch-to-integration", "conflicted-merge"})
        for name, block in executed_blocks().items():
            # Blocks act only through `ledgislate`, Git and the user's own files.
            self.assertNotRegex(block, r"(transactions|generations|projections|objects)/", name)
            self.assertNotIn("import ledgislate", block, name)

    def test_minimal_patch_qualification_ends_in_one_verified_commit(self):
        self.run_block("minimal-patch")
        check = self.output("check.json")
        self.assertTrue(check["ready"])
        self.assertEqual(set(self.gates(check).values()), {("passed", "current")})
        self.assertEqual(self.git(self.repo, "log", "--format=%s"), "Implement the change")
        cases = self.cli("cases")["result"]["cases"]
        self.assertEqual([c["state"] for c in cases], ["closed_finalized"])
        events = self.output("history.json")["events"]
        uses = [e for e in events if e["kind"] == "action_use"]
        self.assertEqual(len(uses), 1)
        self.assertEqual(len(dict(uses[0]["facts"])["results"].split(",")), 3)
        self.assertEqual([e["subject"] for e in events if e["kind"] == "closure"],
                         ["closed_finalized"])
        evidence = self.cli("evidence", "--qualification", cases[0]["id"])["result"]
        self.assertEqual(sorted(e["kind"] for e in evidence["evidence"]),
                         ["directory", "file", "message"])

    def test_integration_only_edit_retains_unit_and_a_fixture_edit_does_not(self):
        self.run_block("integration-only-edit")
        impact = {g["gate"]: g["decision"] for g in self.output("impact.json")["gates"]}
        self.assertEqual(impact, {"test/unit": "retained", "test/integration": "stale",
                                  "review/diff": "stale"})
        after = self.gates(self.output("after-integration.json"))
        self.assertEqual((after["test/unit"], after["test/integration"][1]),
                         (("passed", "current"), "stale"))
        fixture = self.gates(self.output("after-fixture.json"))
        self.assertEqual((fixture["test/unit"][1], fixture["test/integration"][1]),
                         ("stale", "stale"))

    def test_explicit_reset_keeps_a_late_result_historical(self):
        self.run_block("explicit-reset")
        after = self.gates(self.output("after-reset.json"))
        self.assertEqual(after["test/integration"], ("unsatisfied", "missing"))
        self.assertEqual(after["test/unit"], ("passed", "current"))
        self.assertEqual(set(self.gates(self.output("after-reset-all.json")).values()),
                         {("unsatisfied", "missing")})
        case = self.cli("cases")["result"]["cases"][0]["id"]
        results = [dict(e["facts"]) | {"clearance": e.get("clearance")}
                   for e in self.cli("history", "--qualification", case)["result"]["events"]
                   if e["kind"] == "result"]
        late = [r for r in results if r["gate"] == "test/integration"]
        # The first pass and the late one, both at epoch 0, neither clearing epoch 1+.
        self.assertEqual([(r["epoch"], r["outcome"]) for r in late], [("0", "passed")] * 2)
        self.assertNotIn("current", {r["clearance"] for r in late})

    def test_branch_evidence_links_into_the_integration_case_until_the_target_moves(self):
        self.run_block("branch-to-integration")
        linked = self.output("integration.json")
        self.assertTrue(linked["ready"])
        self.assertEqual(set(self.gates(linked).values()), {("passed", "current")})
        moved = self.gates(self.output("after-move.json"))
        self.assertEqual(moved["test/unit"], ("passed", "current"))
        self.assertEqual((moved["test/integration"][1], moved["review/diff"][1]),
                         ("stale", "stale"))

    def test_a_conflicted_merge_is_requalified_and_finalized_once(self):
        self.run_block("conflicted-merge")
        self.assertNotIn(("passed", "current"),
                         set(self.gates(self.output("resolution.json")).values()))
        merged = self.output("merged.json")
        self.assertEqual((merged["case_state"], merged["external_outcome"]),
                         ("closed_finalized", "succeeded"))
        parents = self.git(self.repo, "log", "-1", "--format=%P").split()
        self.assertEqual(len(parents), 2)
        self.assertEqual((self.repo / "src/app.py").read_text(), "resolved line\n")

    # -- worktrees, batches, races and compaction --------------------------------

    def test_two_worktrees_keep_independent_cases_and_evidence(self):
        self.init()
        other = self.base / "second worktree"
        self.git(self.repo, "commit", "--quiet", "-m", "base")
        self.git(self.repo, "worktree", "add", "--quiet", str(other), "-b", "feature")
        (other / "src/app.py").write_text("feature\n")
        self.git(other, "add", "src/app.py")
        for path, request in ((self.repo, "main"), (other, "feature")):
            self.cli("begin", "--repository", str(path), "--profile", "commit",
                     "--request-id", f"begin-{request}")
        here = ("--repository", str(self.repo))
        self.cli("done", *here, "--gate", "test/unit", "--file",
                 str(self.examples / "example-evidence/unit.json"), "--request-id", "u")
        self.cli("done", *here, "--gate", "test/integration", "--directory",
                 str(self.examples / "example-evidence/integration"), "--request-id", "i")
        self.cli("done", *here, "--gate", "review/diff", "--message", "reviewed",
                 "--request-id", "r")
        main = self.cli("check", *here)["result"]
        feature = self.cli("check", "--repository", str(other), expect=1)["result"]
        self.assertTrue(main["ready"])
        self.assertEqual(set(self.gates(feature).values()), {("unsatisfied", "missing")})
        self.assertNotEqual(main["qualification"], feature["qualification"])
        for path in (self.repo, other):
            listed = self.cli("cases", "--repository", str(path))["result"]["cases"]
            self.assertEqual(len(listed), 1)
        self.assertEqual(self.cli("evidence", "--repository", str(other))["result"]["total"], 0)

    def batch_script(self, *, broken):
        return textwrap.dedent(f'''
            import json, sys
            from ledgislate.api import v1
            ledger = v1.Ledger.open(sys.argv[1])
            case = ledger.cases()[0].id
            revision = ledger.qualification(case).snapshot().revision
            batch = ledger.batch(request_id=sys.argv[2], expected={{case: revision}})
            for gate in {list(GATES)!r}:
                batch.record(qualification=case, gate=gate, outcome="passed",
                             messages=[f"script passed {{gate}}"])
            if {broken!r}:
                batch.record(qualification=case, gate="no/such-gate", outcome="passed",
                             messages=["last"])
            print(json.dumps(batch.request()))
        ''')

    def test_whole_batches_and_script_cli_agreement(self):
        self.init()
        self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
                 "--request-id", "begin")
        broken = self.work / "broken.json"
        broken.write_text(json.dumps(self.script(self.batch_script(broken=True),
                                                 str(self.state), "broken")))
        before = sorted(p.relative_to(self.state).as_posix() for p in self.state.rglob("*"))
        refused = self.cli("apply", "--request", str(broken), expect=2)
        self.assertIsNone(refused["publication"])
        after = sorted(p.relative_to(self.state).as_posix() for p in self.state.rglob("*"))
        # Nothing is captured or published; only the lock files may appear.
        self.assertEqual([p for p in after if not p.endswith("lock")],
                         [p for p in before if not p.endswith("lock")])
        request = self.work / "request.json"
        request.write_text(json.dumps(self.script(self.batch_script(broken=False),
                                                  str(self.state), "batch-1")))
        cli_preview = self.cli("apply", "--request", str(request), "--preview")["result"]
        api = self.script(textwrap.dedent('''
            import json, sys
            from ledgislate.api import v1
            ledger = v1.Ledger.open(sys.argv[1])
            request = json.loads(open(sys.argv[2]).read())
            case = request["operations"][0]["qualification"]
            batch = ledger.batch(request_id=request["request_id"], expected=request["expected"])
            for op in request["operations"]:
                batch.record(qualification=op["qualification"], gate=op["gate"],
                             outcome=op["outcome"],
                             messages=[e["message"] for e in op["evidence"]])
            preview = batch.preview()
            receipt = batch.apply(expected_preview=preview.fingerprint)
            snapshot = ledger.qualification(case).snapshot()
            print(json.dumps({"fingerprint": preview.fingerprint, "state": receipt.state,
                              "effects": len(receipt.effects), "ready": snapshot.ready,
                              "gates": {g.id: [g.satisfied_by, g.applicability]
                                        for g in snapshot.gates}}))
        '''), str(self.state), str(request))
        self.assertEqual(api["fingerprint"], cli_preview["fingerprint"])
        self.assertEqual(api["state"], "published")
        replay = self.cli("apply", "--request", str(request), "--expected-preview",
                          cli_preview["fingerprint"])["result"]
        self.assertEqual((replay["state"], len(replay["effects"])), ("replayed", api["effects"]))
        check = self.cli("check", "--repository", str(self.repo))["result"]
        self.assertEqual((check["ready"], {k: list(v) for k, v in self.gates(check).items()}),
                         (api["ready"], api["gates"]))

    def test_reset_and_result_races_follow_the_history_order(self):
        self.init()
        self.cli("begin", "--repository", str(self.repo), "--profile", "commit",
                 "--request-id", "begin")
        case = self.cli("cases")["result"]["cases"][0]["id"]
        env = {**self.env, "LEDGISLATE_WRITER_WAIT": "60"}
        for round_ in range(4):
            commands = [
                ["done", "--qualification", case, "--gate", "test/unit", "--message",
                 f"round {round_}", "--request-id", f"pass-{round_}"],
                ["reset", "--qualification", case, "--gate", "test/unit", "--reason",
                 f"race {round_}", "--request-id", f"reset-{round_}"]]
            processes = [subprocess.Popen(
                [sys.executable, "-B", "-m", "ledgislate", *argv, "--state-root",
                 str(self.state), "--json"], env=env, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True) for argv in commands]
            outcomes = [p.communicate(timeout=180) + (p.returncode,) for p in processes]
            for out, err, status in outcomes:
                self.assertNotIn("Traceback", err)
                self.assertIn(status, (0, 1), (out, err))
            # Whichever publication came second decides: a result recorded at the
            # gate's current epoch clears it; one the reset superseded does not.
            events = self.cli("history", "--qualification", case)["result"]["events"]
            latest = max(int(dict(e["facts"])["epoch"]) for e in events
                         if e["kind"] == "result" and dict(e["facts"])["gate"] == "test/unit")
            epoch = next(g["epoch"] for g in self.cli("status", "--qualification",
                                                      case)["result"]["gates"]
                         if g["gate"] == "test/unit")
            unit = self.gates(self.cli("check", "--qualification", case,
                                       expect=1)["result"])["test/unit"]
            expected = ("passed", "current") if latest == epoch \
                else ("unsatisfied", "missing")
            self.assertEqual(unit, expected, (round_, latest, epoch))
            self.assertEqual(epoch, round_ + 1)
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])

    def test_history_survives_compaction_and_deletion(self):
        self.run_block("minimal-patch")
        case = self.cli("cases")["result"]["cases"][0]["id"]
        before = self.cli("history", "--qualification", case)["result"]["events"]
        later = str(int(time.time()) + 200 * DAY)
        plan = self.cli("maintenance", "plan", "--at", later)["result"]
        self.assertTrue(plan["delete"], plan)
        path = self.work / "plan.json"
        path.write_text(json.dumps(plan))
        applied = self.cli("maintenance", "apply", "--plan", str(path))["result"]
        self.assertTrue(applied["deleted"])
        after = self.cli("history", "--qualification", case)["result"]["events"]
        # Recorded facts survive; only derived clearance follows the deleted evidence.
        strip = lambda rows: [{k: v for k, v in e.items() if k != "clearance"}  # noqa: E731
                              for e in rows]
        self.assertEqual(strip(after), strip(before))
        self.assertEqual({e.get("clearance") for e in after if e["kind"] == "result"},
                         {"historical"})
        evidence = self.cli("evidence", "--qualification", case)["result"]["evidence"]
        self.assertEqual({e["availability"] for e in evidence}, {"deleted_by_policy"})
        self.assertEqual(sorted(e["kind"] for e in evidence), ["directory", "file", "message"])
        self.assertTrue(self.cli("verify", "--payloads")["result"]["ok"])

    def test_this_module_imports_no_private_modules(self):
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
        imported = {node.module for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module}
        imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                     for alias in node.names}
        self.assertEqual({m for m in imported if m.startswith("ledgislate")}, set())


if __name__ == "__main__":
    unittest.main()
