"""G11.1 integration: recoverable action finalization through real processes."""

from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from gate_processes import GATES3, Processes
from test_cli_recording import WAIVABLE


class ActionsGate(Processes):
    def setUp(self):
        super().setUp()
        self.log = self.base / "unit.log"
        self.log.write_text("12 passed\n")

    def test_local_artifact_publication_with_faults(self):
        (self.state / "GATES.md").write_text(WAIVABLE.replace('"action":"git.commit"',
                                                              '"action":"artifact.publish"'))
        work = self.base / "release tree"
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_text(f"{name}\n")
        destination = self.base / "published" / "app.py"
        destination.parent.mkdir()
        where = ("--context", "none:release")
        tree = ("--path", str(work), "--include", "src", "--include", "test")
        case = self.run_cli("begin", *where, "--profile", "commit", *tree,
                            "--request-id", "b", expect=0)["result"]["qualification"]
        self.pass_all(*where)
        prepared = self.run_cli("action", "prepare", *where, "--action", "rel-1", *tree,
                                "--destination", str(destination), "--artifact", "src/app.py",
                                "--request-id", "p", expect=0)["result"]
        selected = [s["result"] for s in prepared["selected"]]
        act = ("action",)
        ref = ("--action", "rel-1", "--path", str(work))
        self.assertEqual(self.run_cli(*act, "diagnose", *where, *ref, expect=0)
                         ["result"]["diagnosis"], "not_performed")
        destination.write_text("partial cop")  # A failed copy by the caller.
        self.assertEqual(self.run_cli(*act, "diagnose", *where, *ref, expect=0)
                         ["result"]["diagnosis"], "ambiguous")
        shutil.copyfile(work / "src" / "app.py", destination)  # The caller retries the copy.
        # The process recording the observation dies before its transaction.
        self.die("before", *act, "observe", *where, *ref)
        found = self.run_cli(*act, "diagnose", *where, *ref, expect=0)["result"]
        self.assertEqual(found["diagnosis"], "external_succeeded_ledger_pending")
        self.assertIn("do not perform it again", found["advice"])
        done = self.run_cli(*act, "reconcile", *where, *ref, "--request-id", "rec",
                            expect=0)["result"]
        self.assertEqual((done["state"], done["action_uses"]), ("finalized", selected))
        again = self.run_cli(*act, "reconcile", *where, *ref, expect=0)["result"]
        self.assertEqual((again["reconciled"], again["diagnosis"]), (False, "finalized"))
        uses = self.run_cli("action", "uses", "--action", "rel-1", expect=0)["result"]
        self.assertEqual((uses["matched"], uses["uses"][0]["qualification"]), (1, case))
        self.assertEqual(sorted((self.state / "holds").iterdir()), [])

    def test_git_commit_observation_with_faults(self):
        repo = self.repo()
        for name in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(name)
        self.git(repo, "add", ".")
        here = ("--repository", str(repo))
        case = self.run_cli("begin", *here, "--profile", "commit", "--request-id", "b",
                            expect=0)["result"]["qualification"]
        self.pass_all(*here)
        prepared = self.run_cli("action", "prepare", *here, "--action", "c-1",
                                "--request-id", "p", expect=0)["result"]
        selected = [s["result"] for s in prepared["selected"]]
        self.git(repo, "commit", "--quiet", "-m", "the qualified commit")
        commit = self.git(repo, "rev-parse", "HEAD")
        # Recording the observation completes, but the process dies before replying.
        self.die("after", "action", "observe", *here, "--action", "c-1", "--commit", commit)
        found = self.run_cli("action", "diagnose", *here, "--action", "c-1", expect=0)["result"]
        self.assertEqual(found["diagnosis"], "observed")
        # Finalization succeeds but its output is lost: no replay, the receipt survives.
        code, envelope = self.closed_stdout("action", "finalize", *here, "--action", "c-1",
                                            "--request-id", "fin")
        self.assertEqual((code, envelope["error"]["code"], envelope["publication"]["state"]),
                         (4, "output_failed", "published"))
        replay = self.run_cli("action", "finalize", *here, "--action", "c-1", "--request-id",
                              "fin", expect=0)
        self.assertEqual((replay["publication"]["state"], replay["result"]["action_uses"]),
                         ("replayed", selected))
        # A late post-commit hook keeps the original judgment.
        late = self.run_cli("action", "observe", *here, "--action", "c-1", "--commit", commit,
                            expect=0)["result"]
        self.assertEqual((late["state"], late["reasons"]), ("finalized", ["already_observed"]))
        self.assertEqual(self.git(repo, "rev-parse", "HEAD"), commit)
        # A second action in a successor case: an ambiguous move stays unresolved.
        successor = self.run_cli("begin", *here, "--profile", "commit", "--successor-of", case,
                                 "--request-id", "s", expect=0)["result"]["qualification"]
        self.pass_all("--qualification", successor, prefix="succ")
        self.run_cli("action", "prepare", *here, "--action", "c-2", "--request-id", "p2",
                     expect=0)
        (repo / "src" / "app.py").write_text("not what was qualified")
        self.git(repo, "commit", "--quiet", "-am", "someone else's change")
        found = self.run_cli("action", "diagnose", *here, "--action", "c-2", expect=0)["result"]
        self.assertEqual(found["diagnosis"], "ambiguous")
        kept = self.run_cli("action", "reconcile", *here, "--action", "c-2", "--request-id",
                            "r2", expect=0)["result"]
        self.assertEqual(kept["state"], "unresolved")
        self.assertEqual(self.run_cli("action", "finalize", *here, "--action", "c-2",
                                      expect=2)["error"]["code"], "not_ready")
        uses = self.run_cli("action", "uses", "--action", "c-1", expect=0)["result"]
        self.assertEqual(uses["matched"], 1)


if __name__ == "__main__":
    unittest.main()
