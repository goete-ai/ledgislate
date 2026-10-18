"""Invocation-aware capture through the ledger port, outside publication locks."""

import json

from ledgislate.domain.errors import Conflict, InvalidRequest


def arguments(document, previous=None):
    """Omitted argv on recapture preserves the exact previously selected mode."""
    if document is None:
        if previous is None or previous.provenance.adapter != "git.invocation":
            return None
        document = dict(previous.provenance.facts).get("argv")
    try:
        value = json.loads(document)
    except (TypeError, ValueError, RecursionError):
        raise InvalidRequest("--commit-args must be a JSON array of argument strings") from None
    if not isinstance(value, list) or any(not isinstance(v, str) or "\0" in v for v in value):
        raise InvalidRequest("--commit-args must be a JSON array of NUL-free argument strings")
    return tuple(value)


def capture(ledger, root, candidate_id, path, *, index=None, document=None,
            previous=None, retain=True):
    argv = arguments(document, previous)
    if argv is None:
        return ledger.capture(root, "git.commit", candidate_id, path, index=index)
    prior = {} if previous is None else dict(previous.provenance.facts)
    if previous is not None and previous.kind != "git.commit":
        raise InvalidRequest("commit argv applies only to a git.commit case")
    # An explicitly captured alternate index remains the effective index on
    # later recapture; omission must not silently return to the default index.
    if index is None and previous is not None and previous.provenance.adapter == "git.invocation":
        index = prior.get("index")
    observed = ledger.capture(root, "git.commit", candidate_id, path, index=index,
                              commit_args=argv, retain=retain)
    facts = dict(observed.provenance.facts)
    if previous is not None:
        if any(prior.get(k) != facts.get(k) for k in ("git_dir", "index")):
            raise Conflict("commit capture belongs to another repository/worktree/index; open a separate case")
        if document is None and prior.get("cwd") != facts.get("cwd"):
            raise Conflict("recapture the original invocation directory, or explicitly supply --commit-args")
    return observed


def request_fields(candidate):
    """The invocation is distinct even when two modes select identical bytes."""
    return ({"commit_context": [list(pair) for pair in candidate.context]}
            if candidate.provenance.adapter == "git.invocation" else {})
