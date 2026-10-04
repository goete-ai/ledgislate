"""Composition root: the real Ledger behind the console script and `python -m`.

Importing this module performs no I/O; storage and adapters act only when a
command calls them.
"""

from __future__ import annotations

from collections.abc import Sequence
import sys

from ledgislate.cli import main as cli_main


class FileLedger:
    """Ledger operations backed by a state root on the local filesystem."""

    def new_id(self, kind):
        from ledgislate.storage.ids import random_id
        return random_id(kind)

    def create_root(self, path, *, source_roots, allow_inside_source, excludes):
        from ledgislate.storage.files import create_root
        root = create_root(path, source_roots=tuple(source_roots),
                           allow_inside_source=allow_inside_source,
                           candidate_excludes=tuple(excludes))
        return {"state_root": str(root.path), "warnings": list(root.warnings)}

    def admit_root(self, path):
        from ledgislate.storage.files import admit_root
        from ledgislate.storage.format import admit_version
        root = admit_root(path)
        admit_version(root)
        return root

    def read_file(self, root, name):
        from ledgislate.storage.files import read_regular
        path = root.path / name
        return read_regular(path) if path.exists() else None

    def read_path(self, path):
        from ledgislate.storage.files import read_regular
        return read_regular(path)

    def load_cases(self, root):
        from ledgislate.storage.cases import load_cases
        return load_cases(root)

    def transact(self, root, operation, request, change):
        from ledgislate.storage.cases import transact
        return transact(root, operation, request, change)[1]

    def capture(self, root, kind, candidate, path, *, index=None, include=()):
        if kind == "git.commit":
            from ledgislate.adapters.git.staged import capture_staged
            return capture_staged(candidate, path, index_file=index)
        if kind == "git.workspace":
            from ledgislate.adapters.files.workspace import capture_workspace
            return capture_workspace(candidate, path, untracked=True, store=root)
        from ledgislate.adapters.files.workspace import capture_fileset
        return capture_fileset(candidate, path, tuple(include), store=root)

    def context(self, root, path, *, index=None):
        from ledgislate.adapters.git.discovery import discover
        from ledgislate.domain.cases import context_name
        from ledgislate.domain.repositories import register
        from ledgislate.storage.registrations import load_registrations, save_registrations
        found = discover(path, index_file=index)
        registrations, digest = load_registrations(root)
        updated, repository, worktree = register(
            registrations, found.observed, repository_id=self.new_id("repository"),
            worktree_id=self.new_id("worktree"))
        if updated != registrations:
            save_registrations(root, updated, digest)
        return context_name(found.key(repository, worktree))

    def capture_evidence(self, root, kind, value):
        from ledgislate.domain.identity import TypedID
        from ledgislate.storage import evidence
        from ledgislate.storage.inspection import evidence_ref
        capture = self.new_id("capture")
        if kind == "message":
            evidence.capture_message(root, capture, value)
        elif kind == "file":
            evidence.capture_file(root, capture, value)
        else:
            evidence.capture_directory(root, capture, value)
        return evidence_ref(root, capture)


    def evidence_status(self, root, captures):
        from ledgislate.domain.errors import LedgislateError
        from ledgislate.domain.identity import parse_id
        from ledgislate.storage.inspection import inspect
        statuses = {}
        for capture in captures:
            try:
                statuses[capture] = inspect(root, parse_id(capture, "capture")).availability
            except LedgislateError:
                statuses[capture] = "missing"
        return statuses


def main(argv: Sequence[str] | None = None) -> int:
    return cli_main(sys.argv[1:] if argv is None else list(argv), ledger=FileLedger())


__all__ = ["FileLedger", "main"]
