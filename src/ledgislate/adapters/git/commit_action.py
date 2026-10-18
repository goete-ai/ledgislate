"""The `git.commit` action adapter: expected HEAD and ref, and verified commits.

A commit is present only when the prepared ref points at it (or, when a
person names it explicitly during reconciliation, when it is reachable from
the ref). Its tree and parents must equal the prepared candidate's; its actual
message identity is reported as metadata for policies that bind `message`.
"""

from __future__ import annotations

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.observations import Verification

from .discovery import discover
from .verify import inspect_commit, ref_value


def _repository(options: dict) -> str:
    if not options.get("repository"):
        raise InvalidRequest("commits are verified in the repository named by --repository")
    return options["repository"]


class GitCommitAction:
    kind = "git.commit"

    def expected_state(self, candidate, options):
        head = discover(_repository(options), index_file=options.get("index")).head
        facts = (("head", head.commit or "none"), ("ref", head.ref or "detached"))
        if candidate.provenance.adapter == "git.invocation":
            facts += candidate.context
        return tuple(sorted(facts))

    def current_state(self, intent, candidate, options):
        return self.expected_state(candidate, options)

    def verify(self, intent, prepared, options, claim, *, explicit):
        repository = _repository(options)
        external = dict(intent.expected_external_state)
        # A detached commit moves HEAD itself; it has no branch to inspect.
        ref = "HEAD" if external.get("ref") == "detached" else external.get("ref")
        if claim is None:  # The destination as it is now: only the ref's own commit.
            claim = ref_value(repository, ref) if ref else None
            if claim is None:
                return Verification("absent", reason="ref_missing")
        inspected = inspect_commit(repository, claim, ref)
        if inspected is None:
            return Verification("absent", reason="object_missing")
        if inspected["commit"] == external.get("head"):
            return Verification("not_performed", reason="commit_is_prepared_head")
        notes = ()
        if inspected["ref_value"] != inspected["commit"]:
            if not (explicit and inspected["reachable"]):
                return Verification("elsewhere", outcome=inspected["commit"],
                                    reason="ref_not_at_commit")
            notes = ("reachable_from_ref",)
        context = dict(prepared.context) if prepared is not None else {}
        mismatches = []
        if inspected["tree"] != context.get("tree"):
            mismatches.append("tree_differs")
        if inspected["parents"] != context.get("parents"):
            mismatches.append("parents_differ")
        facts = (("commit", inspected["commit"]), ("parents", inspected["parents"]),
                 ("ref", ref or ""), ("tree", inspected["tree"] or ""))
        # The message identity is reported for the shared metadata check; only a
        # policy that binds `message` makes a difference a mismatch.
        return Verification("present", inspected["commit"], facts, tuple(mismatches),
                            notes=notes, metadata=(("message", inspected["message"]),))
