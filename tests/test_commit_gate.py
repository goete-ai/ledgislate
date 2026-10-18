"""G12.1: the integrated commit sequence through its public boundary.

Each claimed commit mode is qualified and committed by a real wrapper process.
An exact copy of the repository is committed by native Git with the same
arguments as an independent oracle for the produced tree and parents. A
sequence scenario then chains qualification, refusal, a commit, a reset race,
an amend and the original/current receipts. Members' focused tests (12.01-12.05)
run beside this module and supply the remaining rows.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from test_git_commit_metadata import MESSAGE_GATE
from test_git_commit_wrapper import GATES, RUNTIME, WrapperFixture

MODES = (
    ("staged", []),
    ("all", ["-a"]),
    ("paths", ["--", "src/app.py"]),
    ("only", ["--only", "--", "src/app.py"]),
    ("include", ["--include", "--", "src/app.py"]),
    ("alternate index", []),
    ("first commit", []),
    ("detached", []),
    ("amend", ["--amend"]),
)


class ModeMatrix(WrapperFixture):
    def prepared_repository(self, name, mode):
        path = self.repo(name, commit=mode != "first commit")
        for item in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (path / item).parent.mkdir(parents=True, exist_ok=True)
            (path / item).write_text(item + "\n")
        self.git(path, "add", ".")
        if mode == "first commit":
            return path, None
        self.git(path, "commit", "--quiet", "-m", "base")
        index = None
        if mode == "alternate index":
            index = path / ".git" / "alternate-index"
            shutil.copy2(path / ".git" / "index", index)
            (path / "test/unit/t.py").write_text("alternate staged\n")
            self.git(path, "add", "test/unit/t.py", env={"GIT_INDEX_FILE": str(index)})
            (path / "test/unit/t.py").write_text("test/unit/t.py\n")
        # Partial staging: the index and the work tree differ for src/app.py.
        (path / "src/app.py").write_text("staged bytes\n")
        self.git(path, "add", "src/app.py")
        (path / "src/app.py").write_text("work tree bytes\n")
        if mode == "detached":
            self.git(path, "checkout", "--quiet", "--detach")
        return path, index

    def native(self, path, argv, index):
        env = {**self.env, **({"GIT_INDEX_FILE": str(index)} if index else {}),
               "GIT_COMMITTER_DATE": "2026-01-03T00:00:00Z"}
        subprocess.run(["git", "-c", "commit.gpgSign=false", "commit", "--quiet", *argv],
                       cwd=path, env=env, check=True, capture_output=True)
        tree = self.git(path, "rev-parse", "HEAD^{tree}")
        parents = self.git(path, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
        return "sha1:" + tree, " ".join("sha1:" + p for p in parents)

    def test_every_claimed_mode_produces_a_verified_receipt_equal_to_native_git(self):
        rows = {}
        for number, (mode, selection) in enumerate(MODES):
            with self.subTest(mode=mode):
                self.repo_path, index = self.prepared_repository(f"mode {number}", mode)
                argv = [*selection[:-2], "-m", f"mode {mode}", *selection[-2:]] \
                    if "--" in selection else [*selection, "-m", f"mode {mode}"]
                oracle = self.base / f"oracle {number}"
                shutil.copytree(self.repo_path, oracle, symlinks=True)
                oracle_index = oracle / ".git" / "alternate-index" if index else None
                expected_tree, expected_parents = self.native(oracle, argv, oracle_index)
                extra = ("--index", str(index)) if index else ()
                self.case = self.cli("begin", *self.here(), *extra, "--profile", "commit",
                                     "--commit-args", json.dumps(argv),
                                     "--request-id", f"begin-{number}")["result"]["qualification"]
                for gate in GATES:
                    self.cli("done", *self.here(), *extra, "--gate", gate, "--file",
                             str(self.log), "--request-id", f"pass-{number}-{gate}")
                selected = sorted(g.selected for g in self.stored().qualification.gates)
                result = self.wrapper(*argv, request=f"mode-{number}", options=extra,
                                      env={"GIT_COMMITTER_DATE": "2026-01-03T00:00:00Z"})[0]["result"]
                case = self.stored()
                [record] = case.actions
                facts = dict(record.result.facts)
                self.assertEqual((result["ledger_outcome"], case.state),
                                 ("finalized", "closed_finalized"))
                self.assertEqual((facts["tree"], facts["parents"]),
                                 (expected_tree, expected_parents))
                self.assertEqual(sorted(case.action_uses[0][1]), selected)
                if mode == "amend":
                    self.assertEqual(result["rewrite"]["operation"], "amend")
                rows[mode] = facts["tree"]
        self.assertEqual(set(rows), {mode for mode, _ in MODES})


class Sequence(WrapperFixture):
    def test_qualify_refuse_commit_race_amend_and_keep_original_receipts(self):
        (self.state / "GATES.md").write_text(MESSAGE_GATE)
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             '["-m","Add parser"]', "--request-id", "seq-begin"
                             )["result"]["qualification"]
        # 1. Not ready: refused before Git, nothing prepared.
        self.assertEqual(self.wrapper("-m", "Add parser", request="early",
                                      expect=2)[0]["error"]["code"], "not_ready")
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "seq-" + gate)
        # 2. Stale clearance cannot be consumed: changed content refuses before Git.
        (self.repo_path / "src/app.py").write_text("unqualified edit\n")
        self.git(self.repo_path, "add", "src/app.py")
        refused = self.wrapper("-m", "Add parser", request="stale", expect=2)[0]["error"]
        self.assertEqual(refused["code"], "not_ready")
        self.assertEqual(self.commits(), 1)
        self.git(self.repo_path, "reset", "--quiet", "--", "src/app.py")
        (self.repo_path / "src/app.py").write_text("src/app.py")
        self.git(self.repo_path, "add", "src/app.py")
        # 3. A crash after Git, then a reset: the commit is retained, never finalized.
        self.hook("post-commit", 'kill -9 "$LEDGISLATE_WRAPPER_PID"\n')
        crashed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "git", "commit", "--state-root",
             str(self.state), "--repository", str(self.repo_path), "--request-id", "seq-crash",
             "--json", "--", "-m", "Add parser"], capture_output=True, timeout=120,
            env={**self.env, "PYTHONPATH": RUNTIME})
        self.assertEqual(crashed.returncode, -9)
        (self.repo_path / ".git/hooks/post-commit").unlink()
        self.cli("reset", *self.here(), "--gate", "test/unit", "--reason", "runner doubt",
                 "--request-id", "seq-reset")
        unqualified = self.wrapper("-m", "Add parser", request="seq-crash", expect=1)[0]["result"]
        self.assertEqual(unqualified["ledger_outcome"], "observed-unqualified")
        self.assertEqual((self.stored().state, self.stored().action_uses), ("open", ()))
        crashed_commit = unqualified["commit"]
        # 4. A successor qualifies a message-only amend of that commit and finalizes it.
        first = self.case
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--successor-of",
                             first, "--commit-args", '["--amend","-m","Add the parser"]',
                             "--request-id", "seq-amend-begin")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", *self.here(), "--gate", gate, "--file", str(self.log),
                     "--request-id", "seq-amend-" + gate)
        amended = self.wrapper("--amend", "-m", "Add the parser", request="seq-amend",
                               env={"GIT_COMMITTER_DATE": "2026-01-04T00:00:00Z"})[0]["result"]
        self.assertEqual((amended["ledger_outcome"], amended["rewrite"]["old"]),
                         ("finalized", crashed_commit))
        # 5. The first case's receipt and state are unchanged by the rewrite.
        self.case = first
        replay = self.wrapper("-m", "Add parser", request="seq-crash", expect=1)[0]
        self.assertEqual((replay["publication"]["state"], replay["result"]["commit"],
                          replay["result"]["ledger_outcome"]),
                         ("replayed", crashed_commit, "observed-unqualified"))
        self.assertEqual(self.stored().state, "open")
        self.assertEqual(self.commits(), 2)


if __name__ == "__main__":
    unittest.main()
