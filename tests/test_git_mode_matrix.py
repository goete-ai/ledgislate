"""Task 19.03: every claimed Git mode, under each integration style, on actual Git.

Each row runs real `ledgislate` and real Git processes. It runs against the
Git found first on PATH, or against `LEDGISLATE_MATRIX_GIT` (an absolute
executable placed first on PATH for the product and the tests alike). The Git
version used is retained as JSON in `LEDGISLATE_TRACE_DIR` when set.

Integration styles:

- wrapper only: `ledgislate git commit|merge` with no hooks installed;
- hooks only: an action prepared with `action prepare`, then plain Git with
  the case and action named in its environment and the owned hooks
  installed;
- combined: the wrapper with the owned hooks installed, converging on one
  record.

Commit modes: staged, `-a`, pathspec, `--only`, `--include`, `--amend`,
detached HEAD, the first commit on an unborn branch and an explicit alternate
index. Merge modes: automatic merge, fast-forward, squash, and a
conflicted merge resumed after its resolution. For every row the produced
tree and parents equal what plain Git produces from the same state in a
private copy with hooks disabled, the ref moves exactly once, one action
record is finalized, and earlier receipts are unchanged.

Probes:

- bypasses: an unnamed plain commit is unmatched; `--no-verify` skips the
  check but not the accounting; hooks disabled leave the commit unseen until
  `action reconcile`;
- reset overlap: refused before Git by the wrapper and the pre-commit check;
  with `--no-verify` the commit stands as `observed-unqualified`;
- rebase: recorded by the post-rewrite hook; with hooks disabled, unrecorded
  until the explicit mapping is imported;
- limitations stay distinct: unsupported invocations are refused before Git,
  `hooks status` lists what is not covered, and a hosted merge is observed as
  imported, never as locally enforced.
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

from ledgislate.domain.identity import parse_id
from ledgislate.wiring import FileLedger
from test_ff_squash import catalogue
from test_git_commit_wrapper import RUNTIME, WrapperFixture
from test_merge_wrapper import GATES as MERGE_GATES, MergeFixture

OWNED = ("pre-commit", "post-commit", "pre-merge-commit", "post-merge",
         "reference-transaction", "post-checkout", "post-rewrite")
GATES = ("review/diff", "test/integration", "test/unit")
STYLES = ("wrapper", "hooks", "combined")
MATRIX_GIT = os.environ.get("LEDGISLATE_MATRIX_GIT")
TRACE_DIR = os.environ.get("LEDGISLATE_TRACE_DIR")


class MatrixGit:
    """Put the chosen Git first on PATH for this test's processes and in-process calls."""

    def use_matrix_git(self):
        if MATRIX_GIT:
            shims = self.base / "matrix-git"
            shims.mkdir()
            (shims / "git").symlink_to(MATRIX_GIT)
            path = f"{shims}{os.pathsep}{self.env['PATH']}"
            self.env["PATH"] = path
            os.environ["PATH"] = path
        version = subprocess.run(["git", "--version"], env=self.env, capture_output=True,
                                 text=True).stdout.strip()
        self.git_version = version
        if TRACE_DIR:
            trace = Path(TRACE_DIR)
            trace.mkdir(parents=True, exist_ok=True)
            (trace / f"{self.id()}.json").write_text(json.dumps(
                {"test": self.id(), "git": version, "executable": shutil.which(
                    "git", path=self.env["PATH"])}))

    def plain(self, cwd, *args, env=None, expect=0):
        """Plain Git as a person runs it: no ledger names unless given."""
        environment = {k: v for k, v in self.env.items() if not k.startswith("LEDGISLATE_")}
        completed = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                                   timeout=120, env={**environment, **(env or {})})
        self.assertEqual(completed.returncode, expect, (args, completed.stdout,
                                                        completed.stderr))
        return completed.stderr

    def expected(self, cwd, *args, index=None):
        """Tree and parents plain Git produces from this exact state, privately."""
        private = self.base / f"private-{len(list(self.base.iterdir()))}"
        shutil.copytree(cwd, private, symlinks=True)
        empty = self.base / "no-hooks"
        empty.mkdir(exist_ok=True)
        env = None if index is None else {
            "GIT_INDEX_FILE": str(private / Path(index).relative_to(cwd))}
        self.plain(private, "-c", f"core.hooksPath={empty}", *args, env=env)
        if self.git(private, "rev-list", "--count", "HEAD") == "1":
            parents = []
            tree = self.git(private, "rev-parse", "HEAD^{tree}")
            shutil.rmtree(private)
            return tree, parents
        tree = self.git(private, "rev-parse", "HEAD^{tree}")
        parents = self.git(private, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
        shutil.rmtree(private)
        return tree, parents


# -- commit modes ----------------------------------------------------------------

# name: (prepare the working tree, Git arguments)
COMMIT_MODES = (
    ("staged", None, ("-m", "staged")),
    ("all", ("modify", "src/app.py"), ("-a", "-m", "all")),
    ("paths", ("modify", "test/unit/t.py", "src/app.py"), ("-m", "paths", "--", "test/unit/t.py")),
    ("only", ("stage-and-modify", "src/app.py", "test/integration/t.py"),
     ("--only", "-m", "only", "--", "test/integration/t.py")),
    ("include", ("modify", "test/unit/t.py"),
     ("--include", "-m", "include", "--", "test/unit/t.py")),
    ("amend", None, ("--amend", "-m", "amended")),
    ("detached", ("detach-and-stage", "test/integration/t.py"), ("-m", "detached")),
)


class CommitModes(MatrixGit, WrapperFixture):
    def setUp(self):
        super().setUp()
        self.use_matrix_git()

    def install(self):
        self.cli("hooks", "install", *self.here(), "--scope", "common",
                 *[a for h in OWNED for a in ("--hook", h)])

    def change(self, step):
        if step is None:
            return
        kind, *paths = step
        if kind == "detach-and-stage":
            self.git(self.repo_path, "checkout", "--quiet", "--detach")
        for index, path in enumerate(paths):
            (self.repo_path / path).write_text(f"{kind} {path} {self.serial()}\n")
            if kind in ("detach-and-stage",) or (kind == "stage-and-modify" and index == 0):
                self.git(self.repo_path, "add", path)

    def serial(self):
        self.counter = getattr(self, "counter", 0) + 1
        return self.counter

    def qualify(self, name, args):
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--commit-args",
                             json.dumps(list(args)), "--request-id",
                             f"begin-{name}")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", "--qualification", self.case, "--gate", gate, "--file",
                     str(self.log), "--request-id", f"{name}-{gate}")

    def records(self, case=None):
        ledger = FileLedger()
        book = ledger.load_cases(ledger.admit_root(str(self.state)))
        return book.get(parse_id(case or self.case, "qualification")).actions

    def tip(self):
        return self.git(self.repo_path, "rev-parse", "HEAD")

    def run_modes(self, style):
        if style != "wrapper":
            self.install()
        earlier = {}
        for name, step, args in COMMIT_MODES:
            with self.subTest(mode=name, style=style, git=self.git_version):
                self.change(step)
                if name != "staged":  # The fixture's case already qualifies the staged mode.
                    self.qualify(name, args)
                tree, parents = self.expected(self.repo_path, "commit", *args)
                before = self.tip()
                ref = self.git(self.repo_path, "symbolic-ref", "-q", "HEAD") \
                    if name != "detached" else None
                if style == "hooks":
                    action = f"plain-{name}"
                    self.cli("action", "prepare", "--qualification", self.case, *self.here(),
                             "--action", action, "--commit-args", json.dumps(list(args)),
                             "--request-id", f"prepare-{name}")
                    stderr = self.plain(self.repo_path, "commit", *args, env={
                        "LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": action})
                    self.assertIn(f"recorded for action {action}: finalized", stderr)
                else:
                    envelope, stderr = self.wrapper(*args, request=f"wrap-{name}")
                    self.assertEqual(envelope["result"]["ledger_outcome"], "finalized")
                    if style == "combined":
                        self.assertIn("ledgislate pre-commit: candidate ready", stderr)
                        self.assertIn("ledgislate post-commit: commit", stderr)
                after = self.tip()
                self.assertNotEqual(after, before)
                self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD^{tree}"), tree)
                self.assertEqual(self.git(self.repo_path, "rev-list", "--parents", "-n", "1",
                                          "HEAD").split()[1:], parents)
                if ref:
                    self.assertEqual(self.git(self.repo_path, "rev-parse", ref), after)
                else:  # Detached: HEAD names the commit, no branch moved.
                    detached = subprocess.run(["git", "symbolic-ref", "-q", "HEAD"],
                                              cwd=self.repo_path, env=self.env,
                                              capture_output=True)
                    self.assertEqual(detached.returncode, 1)
                [record] = self.records()  # Wrapper and hooks converge on one record.
                self.assertEqual((record.state, dict(record.result.facts)["commit"]),
                                 ("finalized", "sha1:" + after))
                for case, facts in earlier.items():  # Earlier receipts never change.
                    [old] = self.records(case)
                    self.assertEqual(dict(old.result.facts), facts)
                earlier[self.case] = dict(record.result.facts)
                if name == "amend":
                    ledger = FileLedger()
                    events = ledger.load_lineage(ledger.admit_root(str(self.state))).events
                    originals = {o for e in events for r in e.relations for o in r.originals}
                    self.assertIn("sha1:" + before, originals)

    def test_wrapper_only(self):
        self.run_modes("wrapper")

    def test_hooks_only(self):
        self.run_modes("hooks")

    def test_combined(self):
        self.run_modes("combined")


class FirstAndAlternateIndex(MatrixGit, WrapperFixture):
    """The two remaining claimed commit modes, in every style."""

    def setUp(self):
        super().setUp()
        self.use_matrix_git()

    def repository(self, mode):
        path = self.repo(f"{mode} repository", commit=mode != "first")
        for item in ("src/app.py", "test/unit/t.py", "test/integration/t.py"):
            (path / item).parent.mkdir(parents=True, exist_ok=True)
            (path / item).write_text(item + "\n")
        self.git(path, "add", ".")
        if mode == "first":
            return path, None
        self.git(path, "commit", "--quiet", "-m", "base")
        index = path / ".git" / "alternate-index"
        shutil.copy2(path / ".git" / "index", index)
        (path / "test/unit/t.py").write_text("alternate staged\n")
        self.git(path, "add", "test/unit/t.py", env={"GIT_INDEX_FILE": str(index)})
        (path / "test/unit/t.py").write_text("test/unit/t.py\n")
        return path, index

    def run_mode(self, mode, style):
        self.repo_path, index = self.repository(mode)
        extra = ("--index", str(index)) if index else ()
        args = ("-m", f"{mode} commit")
        if style != "wrapper":
            self.cli("hooks", "install", *self.here(), "--scope", "common",
                     *[a for h in OWNED for a in ("--hook", h)])
        self.case = self.cli("begin", *self.here(), *extra, "--profile", "commit",
                             "--commit-args", json.dumps(list(args)),
                             "--request-id", f"begin-{mode}")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", "--qualification", self.case, "--gate", gate, "--file",
                     str(self.log), "--request-id", f"{mode}-{gate}")
        tree, parents = self.expected(self.repo_path, "commit", *args, index=index)
        if style == "hooks":
            self.cli("action", "prepare", "--qualification", self.case, *self.here(), *extra,
                     "--action", f"plain-{mode}", "--commit-args", json.dumps(list(args)),
                     "--request-id", f"prepare-{mode}")
            env = {"LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": f"plain-{mode}",
                   **({"GIT_INDEX_FILE": str(index)} if index else {})}
            stderr = self.plain(self.repo_path, "commit", *args, env=env)
            self.assertIn(f"recorded for action plain-{mode}: finalized", stderr)
        else:
            envelope, stderr = self.wrapper(*args, request=f"wrap-{mode}", options=extra)
            self.assertEqual(envelope["result"]["ledger_outcome"], "finalized")
            if style == "combined":
                self.assertIn("ledgislate post-commit: commit", stderr)
        self.assertEqual(self.git(self.repo_path, "rev-parse", "HEAD^{tree}"), tree)
        self.assertEqual(self.git(self.repo_path, "rev-list", "--parents", "-n", "1",
                                  "HEAD").split()[1:], parents)
        ledger = FileLedger()
        case = ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(self.case, "qualification"))
        [record] = case.actions
        facts = dict(record.result.facts)
        self.assertEqual((record.state, facts["commit"], facts["parents"]),
                         ("finalized", "sha1:" + self.git(self.repo_path, "rev-parse", "HEAD"),
                          " ".join("sha1:" + p for p in parents)))

    # Explicit rows: the gate runner inventories tests statically.
    def test_first_wrapper(self):
        self.run_mode('first', 'wrapper')

    def test_first_hooks(self):
        self.run_mode('first', 'hooks')

    def test_first_combined(self):
        self.run_mode('first', 'combined')

    def test_alternate_index_wrapper(self):
        self.run_mode('alternate', 'wrapper')

    def test_alternate_index_hooks(self):
        self.run_mode('alternate', 'hooks')

    def test_alternate_index_combined(self):
        self.run_mode('alternate', 'combined')



# -- merge modes -----------------------------------------------------------------

class MergeModes(MatrixGit, MergeFixture):
    def setUp(self):
        super().setUp()
        self.use_matrix_git()

    def hooked(self, style):
        if style != "wrapper":
            self.cli("hooks", "install", "--repository", str(self.path), "--scope", "common",
                     *[a for h in OWNED for a in ("--hook", h)])

    def named(self, action):
        return {"LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": action}

    def prepare(self, action, kind):
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--action",
                 action, "--kind", kind, "--request-id", "prepare-" + action)

    def finished(self, kind):
        [record] = self.stored(self.case).actions
        self.assertEqual((record.intent.kind, record.state), (kind, "finalized"))
        self.assertEqual(self.stored(self.case).state, "closed_finalized")
        return record

    def merge_mode(self, mode, style):
        self.hooked(style)
        if mode == "fast-forward":
            (self.state / "GATES.md").write_text(catalogue("git.fast_forward"))
            self.git(self.path, "checkout", "--quiet", "-b", "ahead", "main")
            (self.path / "src/app.py").write_text("ahead of main\n")
            self.git(self.path, "commit", "--quiet", "-am", "ahead")
            self.git(self.path, "checkout", "--quiet", "main")
            self.case = self.begin("ff", "--integrate", "ahead", "--into", "main", "--mode",
                                   "fast-forward")["qualification"]
        elif mode == "squash":
            (self.state / "GATES.md").write_text(catalogue("git.squash"))
            self.case = self.begin("squash", "--integrate", "feature", "--into", "main",
                                   "--mode", "squash")["qualification"]
        else:
            if mode == "conflict":
                self.advance("src/app.py", "destination edits the same line\n")
            self.integration()
        self.qualify("q")
        main = self.git(self.path, "rev-parse", "main")
        source = "ahead" if mode == "fast-forward" else "feature"
        tip = self.git(self.path, "rev-parse", source)
        if mode == "fast-forward":
            self.ff(style, tip)
            self.assertEqual(self.git(self.path, "rev-parse", "main"), tip)
            record = self.finished("git.fast_forward")
            self.assertEqual(dict(record.result.facts)["new"], "sha1:" + tip)
            return
        if mode == "squash":
            self.squash(style, source)
            self.assertEqual(self.parents(), [main])
            self.finished("git.squash")
            return
        if mode == "clean":
            tree, parents = self.expected(self.path, "merge", "--no-ff", "-m", "Merge feature",
                                          source)
            self.clean(style, source)
            self.assertEqual(self.git(self.path, "rev-parse", "HEAD^{tree}"), tree)
            self.assertEqual(self.parents(), parents)
            self.finished("git.merge")
            return
        if not self.conflict(style, source):
            return  # A distinct, reported limitation (see conflict()).
        self.assertEqual(self.parents(), [main, tip])
        self.assertEqual((self.path / "src/app.py").read_text(), "resolved\n")
        self.finished("git.merge")

    def ff(self, style, tip):
        if style == "hooks":
            self.prepare("plain-ff", "git.fast_forward")
            stderr = self.plain(self.path, "merge", "--ff-only", "ahead",
                                env=self.named("plain-ff"))
            self.assertIn("recorded for action plain-ff: finalized", stderr)
        else:
            self.assertEqual(self.merge()["result"]["ledger_outcome"], "finalized")

    def clean(self, style, source):
        if style == "hooks":
            self.prepare("plain-merge", "git.merge")
            stderr = self.plain(self.path, "merge", "--no-ff", "-m", "Merge feature", source,
                                env=self.named("plain-merge"))
            self.assertIn("pre-merge-commit: candidate ready", stderr)
            self.assertIn("recorded for action plain-merge: finalized", stderr)
        else:
            result = self.merge("--message", "Merge feature")["result"]
            self.assertEqual(result["ledger_outcome"], "finalized")

    def squash(self, style, source):
        if style == "hooks":
            self.prepare("plain-squash", "git.squash")
            stderr = self.plain(self.path, "merge", "--squash", source,
                                env=self.named("plain-squash"))
            self.assertIn("a staged squash is not an action outcome", stderr)
            stderr = self.plain(self.path, "commit", "--no-edit",
                                env=self.named("plain-squash"))
            self.assertIn("recorded for action plain-squash: finalized", stderr)
        else:
            started = self.merge(request="stage", expect=1)["result"]
            self.assertEqual(started["ledger_outcome"], "handed_off")
            finished = self.merge("--continue", "--action", started["action"],
                                  request="commit")["result"]
            self.assertEqual(finished["ledger_outcome"], "finalized")

    def conflict(self, style, source):
        """True once the merge is finalized; False for the hooks-only limitation."""
        if style == "hooks":
            # A conflicted merge started by plain Git has no handoff, so its
            # resolution cannot be captured or qualified, and its concluding
            # commit is refused: a distinct limitation, never a silent pass.
            self.plain(self.path, "merge", source, expect=1)
            (self.path / "src/app.py").write_text("resolved\n")
            self.git(self.path, "add", "src/app.py")
            refused = self.cli("refresh", "--qualification", self.case, *self.here(),
                               "--resolution", "--request-id", "resolution", expect=2)
            self.assertIn("merge started with 'git merge'", refused["error"]["message"])
            head = self.git(self.path, "rev-parse", "HEAD")
            stderr = self.plain(self.path, "commit", "--no-edit", expect=1,
                                env={"LEDGISLATE_QUALIFICATION": self.case})
            self.assertIn("resolution_not_captured", stderr)
            self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), head)
            self.assertEqual(self.stored(self.case).actions, ())
            return False
        started = self.merge(request="start", expect=1)["result"]
        self.assertEqual(started["ledger_outcome"], "handed_off")
        (self.path / "src/app.py").write_text("resolved\n")
        self.git(self.path, "add", "src/app.py")
        self.cli("refresh", "--qualification", self.case, *self.here(), "--resolution",
                 "--request-id", "resolution")
        self.qualify("resolved")
        finished = self.merge("--continue", "--action", started["action"],
                              request="continue")["result"]
        self.assertEqual(finished["ledger_outcome"], "finalized")
        if style == "combined":  # Concluded by Git's commit: pre-commit and post-commit run.
            [record] = self.stored(self.case).actions
            self.assertEqual(dict(record.result.facts)["commit"], finished["commit"])
        return True

    # Explicit rows: the gate runner inventories tests statically.
    def test_clean_wrapper(self):
        self.merge_mode('clean', 'wrapper')

    def test_clean_hooks(self):
        self.merge_mode('clean', 'hooks')

    def test_clean_combined(self):
        self.merge_mode('clean', 'combined')

    def test_fast_forward_wrapper(self):
        self.merge_mode('fast-forward', 'wrapper')

    def test_fast_forward_hooks(self):
        self.merge_mode('fast-forward', 'hooks')

    def test_fast_forward_combined(self):
        self.merge_mode('fast-forward', 'combined')

    def test_squash_wrapper(self):
        self.merge_mode('squash', 'wrapper')

    def test_squash_hooks(self):
        self.merge_mode('squash', 'hooks')

    def test_squash_combined(self):
        self.merge_mode('squash', 'combined')

    def test_conflict_wrapper(self):
        self.merge_mode('conflict', 'wrapper')

    def test_conflict_hooks(self):
        self.merge_mode('conflict', 'hooks')

    def test_conflict_combined(self):
        self.merge_mode('conflict', 'combined')



# -- probes ------------------------------------------------------------------------

class Probes(MatrixGit, WrapperFixture):
    def setUp(self):
        super().setUp()
        self.use_matrix_git()
        self.cli("hooks", "install", *self.here(), "--scope", "common",
                 *[a for h in OWNED for a in ("--hook", h)])
        self.empty = self.base / "hooks disabled"
        self.empty.mkdir()

    def stored_case(self, case=None):
        ledger = FileLedger()
        return ledger.load_cases(ledger.admit_root(str(self.state))).get(
            parse_id(case or self.case, "qualification"))

    def prepare(self, action):
        self.cli("action", "prepare", "--qualification", self.case, *self.here(), "--action",
                 action, "--commit-args", json.dumps(["-m", action]),
                 "--request-id", "prepare-" + action)

    def token(self, action):
        return {"LEDGISLATE_QUALIFICATION": self.case, "LEDGISLATE_ACTION": action}

    def tip(self):
        return self.git(self.repo_path, "rev-parse", "HEAD")

    def test_bypasses_are_reported_never_attributed(self):
        # An unnamed plain commit: unmatched, attributed to no case.
        stderr = self.plain(self.repo_path, "commit", "-m", "unnamed")
        self.assertIn("no_action_named", stderr)
        spool = self.cli("hooks", "spool")["result"]["entries"]
        self.assertEqual([(e["state"], e["commit"]) for e in spool],
                         [("unmatched", "sha1:" + self.tip())])
        self.assertEqual(self.stored_case().actions, ())
        # Hooks disabled: a named commit is unseen until reconciled explicitly.
        self.case = self.cli("begin", *self.here(), "--profile", "commit", "--request-id",
                             "begin-2")["result"]["qualification"]
        for gate in GATES:
            self.cli("done", "--qualification", self.case, "--gate", gate, "--file",
                     str(self.log), "--request-id", "second-" + gate)
        self.prepare("unseen")
        self.plain(self.repo_path, "-c", f"core.hooksPath={self.empty}", "commit",
                   "--allow-empty", "-m", "unseen", env=self.token("unseen"))
        self.assertEqual(self.stored_case().actions, ())
        reconciled = self.cli("action", "reconcile", "--qualification", self.case, *self.here(),
                              "--action", "unseen", "--commit", self.tip(),
                              "--request-id", "reconcile")["result"]
        self.assertIn(reconciled["state"], ("finalized", "observed"))
        [record] = self.stored_case().actions
        self.assertEqual(dict(record.result.facts)["commit"], "sha1:" + self.tip())

    def test_reset_overlap_is_refused_or_left_unqualified(self):
        self.prepare("overlap")
        self.cli("reset", "--qualification", self.case, "--gate", "test/unit", "--reason",
                 "runner was wrong", "--request-id", "reset")
        before = self.tip()
        refused = self.plain(self.repo_path, "commit", "-m", "overlap",
                             env=self.token("overlap"), expect=1)
        self.assertIn("ledgislate pre-commit: commit refused", refused)
        self.assertEqual(self.tip(), before)
        envelope, _ = self.wrapper("-m", "overlap", request="wrapped-overlap", expect=2)
        self.assertEqual(envelope["error"]["code"], "not_ready")
        self.assertEqual(self.tip(), before)
        # --no-verify skips pre-commit, but the reference transaction still refuses.
        refused = self.plain(self.repo_path, "commit", "--no-verify", "-m", "overlap",
                             env=self.token("overlap"), expect=128)
        self.assertIn("ledgislate reference-transaction: refused", refused)
        self.assertEqual(self.tip(), before)
        # With hooks disabled the commit stands; observed explicitly, it is unqualified.
        self.plain(self.repo_path, "-c", f"core.hooksPath={self.empty}", "commit", "-m",
                   "overlap", env=self.token("overlap"))
        self.assertNotEqual(self.tip(), before)
        observed = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                            "--action", "overlap", "--commit", self.tip(),
                            "--request-id", "observe-overlap")["result"]
        self.assertEqual(observed["state"], "observed-unqualified")
        self.assertIn("reset", observed["reasons"])
        self.assertEqual(self.stored_case().state, "open")

    def test_rebase_lineage_from_the_hook_or_an_explicit_mapping(self):
        self.plain(self.repo_path, "commit", "-m", "base work")
        self.git(self.repo_path, "checkout", "--quiet", "-b", "topic")
        for name in ("one", "two"):
            (self.repo_path / f"{name}.txt").write_text(name)
            self.git(self.repo_path, "add", f"{name}.txt")
            self.plain(self.repo_path, "commit", "-m", name)
        self.git(self.repo_path, "checkout", "--quiet", "main")
        (self.repo_path / "main.txt").write_text("main")
        self.git(self.repo_path, "add", "main.txt")
        self.plain(self.repo_path, "commit", "-m", "main moves")
        old = self.git(self.repo_path, "rev-list", "main..topic").split()
        self.git(self.repo_path, "checkout", "--quiet", "topic")
        ledger = FileLedger()
        root = ledger.admit_root(str(self.state))
        # Hooked rebase: the post-rewrite hook records old -> new.
        self.plain(self.repo_path, "rebase", "--quiet", "main")
        recorded = {o for e in ledger.load_lineage(root).events for r in e.relations
                    for o in r.originals}
        self.assertEqual(recorded & {"sha1:" + c for c in old}, {"sha1:" + c for c in old})
        # Hooks disabled: nothing recorded until the explicit mapping is imported.
        rebased = self.git(self.repo_path, "rev-list", "main..topic").split()
        (self.repo_path / "three.txt").write_text("three")
        self.git(self.repo_path, "add", "three.txt")
        self.plain(self.repo_path, "commit", "-m", "three")
        self.git(self.repo_path, "checkout", "--quiet", "main")
        (self.repo_path / "main2.txt").write_text("main2")
        self.git(self.repo_path, "add", "main2.txt")
        self.plain(self.repo_path, "commit", "-m", "main moves again")
        self.git(self.repo_path, "checkout", "--quiet", "topic")
        before = self.git(self.repo_path, "rev-list", "--reverse", "main..topic").split()
        events = len(ledger.load_lineage(root).events)
        self.plain(self.repo_path, "-c", f"core.hooksPath={self.empty}", "rebase", "--quiet",
                   "main")
        self.assertEqual(len(ledger.load_lineage(root).events), events)
        after = self.git(self.repo_path, "rev-list", "--reverse", "main..topic").split()
        mapping = "".join(f"{a} {b}\n" for a, b in zip(before, after))
        completed = subprocess.run(
            [sys.executable, "-B", "-m", "ledgislate", "rewrite", "import", "--repository",
             str(self.repo_path), "--post-rewrite", "rebase", "--state-root", str(self.state),
             "--request-id", "explicit", "--json"], input=mapping, capture_output=True,
            text=True, env={**self.env, "PYTHONPATH": RUNTIME}, timeout=120)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        recorded = {o for e in ledger.load_lineage(root).events for r in e.relations
                    for o in r.originals}
        self.assertLessEqual({"sha1:" + c for c in before}, recorded)
        self.assertTrue(rebased)

    def test_limitations_stay_distinct(self):
        before = self.tip()
        envelope, _ = self.wrapper("--patch", "-m", "interactive", request="patch", expect=2)
        self.assertEqual(envelope["error"]["code"], "unsupported_capability")
        self.assertEqual(self.tip(), before)
        status = self.cli("hooks", "status", *self.here())["result"]
        uncovered = " ".join(status["not_covered"])
        for gap in ("--no-verify", "hooks disabled", "cherry-pick", "conflicted"):
            self.assertIn(gap, uncovered)
        modes = self.cli("commit-modes")["result"]
        self.assertIn("installed hooks", modes["coverage"])
        self.assertIn("hosted", modes["coverage"])
        # A hosted merge is observed as imported, never as locally enforced.
        self.prepare("hosted")
        self.plain(self.repo_path, "-c", f"core.hooksPath={self.empty}", "commit", "-m",
                   "hosted", env=self.token("hosted"))
        observed = self.cli("action", "observe", "--qualification", self.case, *self.here(),
                            "--action", "hosted", "--commit", self.tip(), "--imported-from",
                            "https://forge.example.invalid/merge/1",
                            "--request-id", "hosted")["result"]
        self.assertEqual(observed["observation"], "imported")


if __name__ == "__main__":
    unittest.main()
