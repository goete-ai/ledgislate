"""Git discovery and local identities against real repositories and worktrees.

Every repository here is created by the real `git` executable in a temporary
directory with isolated configuration. Rows that need a Git feature fail with
an explicit message when the feature is missing; they are never skipped.
"""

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

from ledgislate.adapters.git.discovery import discover, git_environment
from ledgislate.domain.errors import Conflict, InvalidRequest, UnsupportedCapability
from ledgislate.domain.identity import new_id
from ledgislate.domain.repositories import (ContextKey, Observed, Registrations, register,
                                            relocate, resolve)
from ledgislate.storage.files import create_root
from ledgislate.storage.registrations import load_registrations, save_registrations
from test_storage_files import listing


def ident(kind, number):
    return new_id(kind, number.to_bytes(16, "big"))


class GitFixture(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(shutil.which("git"), "these rows need a real git executable")
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate git ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        home = self.base / "home"
        home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(home), "LC_ALL": "C",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                    "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z",
                    "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
                    # Detached automatic maintenance would repack objects while a
                    # test compares directory listings; fixtures turn it off.
                    "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "maintenance.auto",
                    "GIT_CONFIG_VALUE_0": "false", "GIT_CONFIG_KEY_1": "gc.auto",
                    "GIT_CONFIG_VALUE_1": "0",
                    # Installed hooks run the tested runtime through Git; they must
                    # not leave interpreter caches in that source tree (20.01).
                    "PYTHONDONTWRITEBYTECODE": "1"}
        patcher = mock.patch.dict(os.environ, self.env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.numbers = iter(range(1, 1000))

    def git(self, cwd, *arguments, env=None):
        result = subprocess.run(["git", "-c", "commit.gpgSign=false", *arguments], cwd=cwd,
                                env={**self.env, **(env or {})}, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        return result.stdout.decode().strip()

    def repo(self, name="repo with space", *, commit=True, options=()):
        path = self.base / name
        path.mkdir()
        self.git(path, "init", "--quiet", "--initial-branch=main", *options)
        if commit:
            (path / "file.txt").write_text("content\n")
            self.git(path, "add", "file.txt")
            self.git(path, "commit", "--quiet", "-m", "initial")
        return path

    def registered(self, registrations, context):
        return register(registrations, context.observed,
                        repository_id=ident("repository", next(self.numbers)),
                        worktree_id=ident("worktree", next(self.numbers)))


class Discovery(GitFixture):
    def test_ordinary_repository_with_spaces_in_its_path(self):
        path = self.repo()
        context = discover(path)
        self.assertEqual((context.observed.common_dir, context.observed.git_dir,
                          context.observed.worktree, context.index),
                         (str(path / ".git"), str(path / ".git"), str(path),
                          str(path / ".git" / "index")))
        self.assertEqual((context.bare, context.linked, context.observed.object_format),
                         (False, False, "sha1"))
        commit = self.git(path, "rev-parse", "HEAD")
        self.assertEqual((context.head.state, context.head.ref, context.head.commit),
                         ("branch", "refs/heads/main", f"sha1:{commit}"))
        nested = path / "sub dir"
        nested.mkdir()
        self.assertEqual(discover(nested).observed, context.observed)

    def test_linked_worktree_shares_the_repository_but_not_git_dir_or_index(self):
        path = self.repo()
        linked = self.base / "linked tree"
        self.git(path, "worktree", "add", "--quiet", "-b", "feature", str(linked))
        main, other = discover(path), discover(linked)
        self.assertEqual(other.observed.common_dir, main.observed.common_dir)
        self.assertEqual(other.observed.common_identity, main.observed.common_identity)
        # Git names the administrative directory with spaces made into dashes.
        self.assertEqual(other.observed.git_dir,
                         str(path / ".git" / "worktrees" / "linked-tree"))
        self.assertNotEqual(other.observed.git_dir, main.observed.git_dir)
        self.assertEqual((other.linked, main.linked), (True, False))
        self.assertEqual(other.observed.worktree, str(linked))
        self.assertEqual(other.index, str(path / ".git" / "worktrees" / "linked-tree" / "index"))
        self.assertNotEqual(other.index, main.index)
        self.assertEqual((other.head.ref, main.head.ref), ("refs/heads/feature",
                                                           "refs/heads/main"))
        self.assertTrue((linked / ".git").is_file())

    def test_detached_and_unborn_heads(self):
        path = self.repo()
        commit = self.git(path, "rev-parse", "HEAD")
        self.git(path, "checkout", "--quiet", "--detach")
        head = discover(path).head
        self.assertEqual((head.state, head.ref, head.commit), ("detached", None, f"sha1:{commit}"))
        unborn = discover(self.repo("unborn", commit=False)).head
        self.assertEqual((unborn.state, unborn.ref, unborn.commit),
                         ("unborn", "refs/heads/main", None))

    def test_sha256_repository_reports_its_object_format(self):
        probe = subprocess.run(["git", "init", "--quiet", "--object-format=sha256",
                                str(self.base / "probe")], env=self.env, capture_output=True)
        self.assertEqual(probe.returncode, 0,
                         "this Git cannot create SHA-256 repositories; row is unsupported here: "
                         + probe.stderr.decode())
        path = self.repo("sha256", options=("--object-format=sha256",))
        context = discover(path)
        commit = self.git(path, "rev-parse", "HEAD")
        self.assertEqual(len(commit), 64)
        self.assertEqual((context.observed.object_format, context.head.commit),
                         ("sha256", f"sha256:{commit}"))

    def test_alternate_index_is_used_only_when_passed_explicitly(self):
        path = self.repo()
        alternate = self.base / "alternate index"
        self.git(path, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(alternate)})
        default = discover(path)
        explicit = discover(path, index_file=alternate)
        self.assertEqual((default.index, explicit.index),
                         (str(path / ".git" / "index"), str(alternate)))
        self.assertEqual(explicit.observed, default.observed)
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": str(alternate)}):
            self.assertEqual(discover(path).index, default.index)
        with self.assertRaisesRegex(InvalidRequest, "absolute path"):
            discover(path, index_file="relative-index")

    def test_ambient_git_location_variables_do_not_redirect_discovery(self):
        path, other = self.repo(), self.repo("other")
        expected = discover(path)
        ambient = {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other),
                   "GIT_COMMON_DIR": str(other / ".git"),
                   "GIT_OBJECT_DIRECTORY": str(other / ".git" / "objects")}
        with mock.patch.dict(os.environ, ambient):
            self.assertEqual(discover(path), expected)
            environment = git_environment()
        self.assertFalse(set(ambient) & set(environment))
        self.assertEqual((environment["GIT_OPTIONAL_LOCKS"], environment["GIT_CONFIG_NOSYSTEM"]),
                         ("0", "1"))

    def test_separate_git_directory_and_bare_repository(self):
        path = self.base / "work"
        path.mkdir()
        store = self.base / "store.git"
        self.git(path, "init", "--quiet", "--initial-branch=main",
                 f"--separate-git-dir={store}")
        context = discover(path)
        self.assertEqual((context.observed.git_dir, context.observed.worktree),
                         (str(store), str(path)))
        bare = self.base / "bare.git"
        self.git(self.base, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
        context = discover(bare)
        self.assertEqual((context.bare, context.observed.worktree, context.head.state),
                         (True, None, "unborn"))

    def test_discovery_writes_nothing_into_the_repository(self):
        path = self.repo()
        (path / "file.txt").write_text("modified but unstaged\n")
        before = listing(path)
        index = (path / ".git" / "index").read_bytes()
        discover(path)
        self.assertEqual(listing(path), before)
        self.assertEqual((path / ".git" / "index").read_bytes(), index)

    def test_non_repositories_and_bad_requests_reject(self):
        plain = self.base / "plain"
        plain.mkdir()
        with self.assertRaisesRegex(InvalidRequest, "git rev-parse failed"):
            discover(plain)
        for value in ("relative", self.base / "missing", None, plain / "file"):
            with self.subTest(value=value):
                with self.assertRaises(InvalidRequest):
                    discover(value)
        with self.assertRaisesRegex(UnsupportedCapability, "Git executable is unavailable"):
            discover(plain, git="git-that-does-not-exist")


class Identities(GitFixture):
    def test_worktrees_share_repository_identity_but_not_context(self):
        path = self.repo()
        linked = self.base / "linked"
        self.git(path, "worktree", "add", "--quiet", "-b", "feature", str(linked))
        main, other = discover(path), discover(linked)
        registrations, repository, first = self.registered(Registrations(), main)
        registrations, same, second = self.registered(registrations, other)
        self.assertEqual(same, repository)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual((len(registrations.repositories), len(registrations.worktrees)), (1, 2))
        keys = {main.key(repository, first), other.key(repository, second)}
        self.assertEqual(len(keys), 2)
        self.assertEqual({key.repository for key in keys}, {repository.id})
        # Registering again reuses exact identities and ignores the offered IDs.
        again, repeated, worktree = self.registered(registrations, main)
        self.assertEqual((again, repeated, worktree), (registrations, repository, first))
        self.assertEqual(resolve(registrations, other.observed), (repository, second))

    def test_alternate_index_is_a_different_context_in_the_same_worktree(self):
        path = self.repo()
        alternate = self.base / "alternate"
        self.git(path, "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(alternate)})
        default, explicit = discover(path), discover(path, index_file=alternate)
        registrations, repository, worktree = self.registered(Registrations(), default)
        self.assertEqual(self.registered(registrations, explicit)[0], registrations)
        self.assertNotEqual(default.key(repository, worktree), explicit.key(repository, worktree))
        self.assertIsInstance(default.key(repository, worktree), ContextKey)

    def test_copies_and_clones_with_identical_remotes_are_different_repositories(self):
        origin = self.repo("origin")
        first, second = self.base / "clone one", self.base / "clone two"
        for target in (first, second):
            self.git(self.base, "clone", "--quiet", str(origin), str(target))
        self.assertEqual(self.git(first, "remote", "get-url", "origin"),
                         self.git(second, "remote", "get-url", "origin"))
        self.assertEqual(self.git(first, "rev-parse", "HEAD"),
                         self.git(second, "rev-parse", "HEAD"))
        copied = self.base / "copied"
        shutil.copytree(first, copied, symlinks=True)
        registrations = Registrations()
        identities = []
        for path in (first, second, copied):
            registrations, repository, _ = self.registered(registrations, discover(path))
            identities.append(repository.id)
        self.assertEqual(len(set(identities)), 3)
        self.assertEqual(len(registrations.repositories), 3)

    def test_relocated_repository_is_not_matched_silently(self):
        path = self.repo("before")
        registrations, repository, worktree = self.registered(Registrations(), discover(path))
        moved = self.base / "after"
        path.rename(moved)
        context = discover(moved)
        with self.assertRaisesRegex(Conflict, f"repository {repository.id} moved from"):
            resolve(registrations, context.observed)
        with self.assertRaisesRegex(Conflict, "relocate it explicitly"):
            self.registered(registrations, context)
        relocated = relocate(registrations, repository.id, context.observed)
        self.assertEqual((relocated.repositories[0].id, relocated.repositories[0].common_dir),
                         (repository.id, str(moved / ".git")))
        self.assertEqual(relocated.worktrees, ())
        relocated, same, fresh = self.registered(relocated, context)
        self.assertEqual(same.id, repository.id)
        self.assertNotEqual(fresh.id, worktree.id)

    def test_directory_replaced_at_the_same_path_is_not_the_registered_repository(self):
        path = self.repo("replaced")
        registrations, repository, _ = self.registered(Registrations(), discover(path))
        keep = self.base / "kept-old"  # Keep the old inode alive so it cannot be reused.
        path.rename(keep)
        self.repo("replaced")
        context = discover(path)
        with self.assertRaisesRegex(Conflict, "was replaced since it was registered"):
            resolve(registrations, context.observed)
        unrelated = discover(self.repo("unrelated"))
        with self.assertRaisesRegex(Conflict, "shares neither path nor identity"):
            relocate(registrations, repository.id, unrelated.observed)
        with self.assertRaises(InvalidRequest):
            relocate(registrations, ident("repository", 999), context.observed)

    def test_moved_linked_worktree_conflicts(self):
        path = self.repo()
        linked = self.base / "linked"
        self.git(path, "worktree", "add", "--quiet", "-b", "feature", str(linked))
        registrations, _, _ = self.registered(Registrations(), discover(path))
        registrations, _, worktree = self.registered(registrations, discover(linked))
        self.git(path, "worktree", "move", str(linked), str(self.base / "linked moved"))
        with self.assertRaisesRegex(Conflict, f"worktree {worktree.id} moved"):
            resolve(registrations, discover(self.base / "linked moved").observed)

    def test_malformed_values_reject(self):
        good = Observed("/r/.git", (1, 2), "/r/.git", (1, 2), "/r", "sha1")
        for arguments in (("r/.git", (1, 2), "/r/.git", (1, 2), "/r", "sha1"),
                          ("/r/.git", (1,), "/r/.git", (1, 2), "/r", "sha1"),
                          ("/r/.git", (1, 2), "/r/.git", (1, -2), "/r", "sha1"),
                          ("/r/.git", (1, 2), "/r/.git", (1, 2), "r", "sha1"),
                          ("/r/.git", (1, 2), "/r/.git", (1, 2), "/r", "md5")):
            with self.assertRaises(InvalidRequest):
                Observed(*arguments)
        registrations, repository, worktree = register(
            Registrations(), good, repository_id=ident("repository", 1),
            worktree_id=ident("worktree", 1))
        with self.assertRaisesRegex(Conflict, "changed object format"):
            resolve(registrations, Observed("/r/.git", (1, 2), "/r/.git", (1, 2), "/r", "sha256"))
        for value in ((registrations.repositories * 2, ()), ((), registrations.worktrees),
                      ([repository], ()), ((worktree,), ())):
            with self.assertRaises(InvalidRequest):
                Registrations(*value)
        with self.assertRaises(InvalidRequest):
            register(Registrations(), good, repository_id=ident("worktree", 1),
                     worktree_id=ident("worktree", 1))


class Persistence(GitFixture):
    def test_registrations_live_in_the_state_root_and_never_in_git(self):
        path = self.repo()
        linked = self.base / "linked"
        self.git(path, "worktree", "add", "--quiet", "-b", "feature", str(linked))
        before = listing(path), listing(linked)
        root = create_root(self.base / "state")
        registrations, digest = load_registrations(root)
        self.assertEqual((registrations, os.listdir(root.path)), (Registrations(), ["lock"]))
        for location in (path, linked):
            registrations, _, _ = self.registered(registrations, discover(location))
        digest = save_registrations(root, registrations, digest)
        self.assertEqual(load_registrations(root), (registrations, digest))
        self.assertEqual((listing(path), listing(linked)), before)
        self.assertEqual(sorted(os.listdir(root.path)), ["lock", "registrations.json"])

    def test_stale_save_conflicts_and_malformed_files_reject(self):
        root = create_root(self.base / "state")
        registrations, empty = load_registrations(root)
        value, _, _ = self.registered(registrations, discover(self.repo()))
        current = save_registrations(root, value, empty)
        with self.assertRaisesRegex(Conflict, "changed since they were read"):
            save_registrations(root, Registrations(), empty)
        self.assertEqual(load_registrations(root), (value, current))
        with self.assertRaises(InvalidRequest):
            save_registrations(root, "registrations", current)
        (root.path / "registrations.json").write_bytes(b'{"schema":2}')
        with self.assertRaises(InvalidRequest):
            load_registrations(root)
        (root.path / "registrations.json").write_bytes(
            b'{"repositories":[["x"]],"schema":1,"worktrees":[]}')
        with self.assertRaises(InvalidRequest):
            load_registrations(root)


if __name__ == "__main__":
    unittest.main()
