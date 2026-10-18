"""The `git.merge` action adapter: a merge commit verified against its integration.

The expected external state is the destination checked out at the captured
destination tip. A merge outcome is present only when the destination ref
names a commit whose tree is the qualified result tree (a captured resolution,
once one exists) and whose parents are exactly the destination and source tips.
An unrelated later commit therefore never satisfies a merge action.
"""

from __future__ import annotations

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.observations import Verification

from .discovery import discover
from .verify import inspect_commit, ref_value


def _repository(options: dict) -> str:
    if not options.get("repository"):
        raise InvalidRequest("merges are verified in the repository named by --repository")
    return options["repository"]


class GitMergeAction:
    kind = "git.merge"
    mode = "merge"

    def _state(self, candidate, options):
        if candidate.kind != "git.integration" or dict(candidate.context).get("mode") != self.mode:
            raise InvalidRequest(f"a {self.kind} action needs a captured {self.mode} integration")
        head = discover(_repository(options)).head
        return head, tuple(sorted((("head", head.commit or "none"),
                                   ("ref", head.ref or "detached")) + candidate.context))

    def expected_state(self, candidate, options):
        head, facts = self._state(candidate, options)
        if head.commit != dict(candidate.context)["destination_tip"] or head.ref is None:
            raise Conflict("check out the destination branch at its captured tip before "
                           "preparing the merge")
        return facts

    def current_state(self, intent, candidate, options):
        return self._state(candidate, options)[1]

    def verify(self, intent, prepared, options, claim, *, explicit):
        repository = _repository(options)
        external = dict(intent.expected_external_state)
        # An imported observation may name the ref it was performed on (for
        # example a fetched remote-tracking ref); otherwise the prepared one.
        ref = options.get("ref") or external.get("ref")
        if claim is None:
            claim = ref_value(repository, ref)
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
        if inspected["tree"] != context.get("result_tree"):
            mismatches.append("tree_differs")
        if inspected["parents"] != context.get("result_parents"):
            mismatches.append("parents_differ")
        facts = (("commit", inspected["commit"]), ("parents", inspected["parents"]),
                 ("ref", ref or ""), ("tree", inspected["tree"] or ""))
        return Verification("present", inspected["commit"], facts, tuple(mismatches),
                            notes=notes, metadata=(("message", inspected["message"]),))


class GitSquashAction(GitMergeAction):
    """The single-parent commit that follows `git merge --squash` (13.04).

    Staging the squash is not this action; only the later commit is, verified
    against the squash result tree and the destination tip as its only parent.
    """

    kind = "git.squash"
    mode = "squash"


class GitFastForwardAction(GitMergeAction):
    """A fast-forward moves the destination ref to the source tip; no commit is made."""

    kind = "git.fast_forward"
    mode = "fast-forward"

    def verify(self, intent, prepared, options, claim, *, explicit):
        repository = _repository(options)
        external = dict(intent.expected_external_state)
        ref, old = options.get("ref") or external.get("ref"), external.get("head")
        new = ref_value(repository, ref)
        if new is None:
            return Verification("absent", reason="ref_missing")
        if claim is not None and inspect_commit(repository, claim, ref) is None:
            return Verification("absent", reason="object_missing")
        if new == old:
            return Verification("not_performed", reason="ref_unchanged")
        target = (dict(prepared.context) if prepared is not None else {}).get("source_tip")
        mismatches = () if new == target else ("new_differs",)
        return Verification("present", new, (("new", new), ("old", old), ("ref", ref)),
                            mismatches)
