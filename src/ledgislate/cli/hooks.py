"""`ledgislate hooks install|uninstall|status|forward`: owned, removable hooks (14.01).

Installation is explicit and cooperative. It writes small forwarding scripts
into the effective hooks directory only for hook names that are free, after
the caller has named that directory's scope. An existing hook that is not an
unchanged Ledgislate file refuses the whole request with instructions for
composing it by hand; nothing is overwritten, chained or reordered. Ownership
(path and exact digest) is recorded in the state root before each file is
written, so an interrupted install can still be removed. Uninstall deletes only
files whose bytes are unchanged. Git configuration is never modified.

`forward` is what installed scripts run. `pre-commit` performs a short
readiness check of the effective commit candidate when, and only when, the
environment names a context (14.02): the wrapper's hand-off (or an explicit
`LEDGISLATE_ACTION`) checks that prepared action, and `LEDGISLATE_QUALIFICATION`
alone checks that case's recorded evidence. The candidate is the index Git
hands the hook (`GIT_INDEX_FILE`), captured privately as staged content, so
`-a`, pathspec and alternate-index commits are seen as Git will commit them.
No test runs, nothing is recorded, and a pass is not finalization. Without a
context the hook says so and lets Git continue. Other hooks still account for
nothing and always succeed.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys

from ledgislate.domain.errors import (Conflict, InvalidRequest, LedgislateError,
                                     UnsupportedCapability)
from ledgislate.domain.identity import parse_id
from ledgislate.domain.observations import metadata_obligations
from ledgislate.domain.preparations import find, problems
from ledgislate.domain.readiness import assess

from .commands import _parser, _request, state_root

SCOPES = ("common", "hooks-path")
# What each installed, owned hook actually accounts for (14.02-14.04).
COVERAGE = {
    "pre-commit": "pre-commit: checks a named commit candidate, or the staged result that "
                  "concludes a resolved merge or staged squash, before the commit",
    "post-commit": "post-commit: observes commits, including those concluding a resolved "
                   "merge or staged squash, for a named prepared action",
    "pre-merge-commit": "pre-merge-commit: checks an automatic merge result before Git "
                        "creates the merge commit",
    "post-merge": "post-merge: observes automatic merge commits and fast-forwards; a staged "
                  "squash is reported and never consumed",
    "post-rewrite": "post-rewrite: records Git's amend/rebase mapping as lineage only "
                    "(spooled first, replayable); no check is cleared",
    "post-checkout": "post-checkout: records branch-checkout label and tip hints only",
    "reference-transaction": "reference-transaction: refuses, at the prepared phase, an "
                             "update of a token's prepared ref from its prepared HEAD to "
                             "anything but the prepared outcome; other refs and updates "
                             "without a token are not checked",
}
NOT_COVERED = (
    "a conflicted or --no-commit merge runs no merge hook; only the commit that concludes it "
    "is seen, through pre-commit/post-commit",
    "no hook runs before a fast-forward or a squash; they are seen only afterwards",
    "--no-verify skips pre-commit and pre-merge-commit; hooks never see commands run with "
    "hooks disabled, other tools or other clones",
    "rewritten commits are related by lineage only; results are never reused or cleared "
    "by a hook, and cherry-pick and am (which Git does not report) are not seen",
    "reference transactions without an action token are allowed unchecked",
)
SUBCOMMANDS = ("install", "uninstall", "status", "forward", "spool", "replay", "discard")


def run_hooks(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'hooks install|uninstall|status|forward|spool|replay|discard'")
    sub, argv = argv[0], argv[1:]
    if sub == "forward":
        return _forward(argv, ledger)
    if sub in ("spool", "replay", "discard"):
        return _spool_command(sub, argv, ledger)
    parser = _parser(f"hooks {sub}")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--hook", action="append", default=[])
    if sub == "install":
        parser.add_argument("--scope", choices=SCOPES, required=True)
        parser.add_argument("--request-id")
    args = parser.parse_args(argv)
    if not os.path.isabs(args.repository):
        raise InvalidRequest("--repository is an absolute path")
    state = state_root(args.state_root)
    root = ledger.admit_root(state)
    context = ledger.hook_context(args.repository)
    if sub == "status":
        return _status(ledger, root, context, args), 0
    if sub == "install":
        return _install(ledger, root, state, context, args), 0
    return _uninstall(ledger, root, context, args), 0


def _forward(argv, ledger) -> tuple[dict, int]:
    split = argv.index("--") if "--" in argv else len(argv)
    parser = _parser("hooks forward")
    parser.add_argument("name")
    args = parser.parse_args(argv[:split])
    if os.environ.get(ACTIVE):
        # A hook fired by something a forwarder itself started: never account
        # twice, never recurse. Forwarders only read Git, so this is a guard.
        return {"hook": args.name, "nested": True}, 0
    os.environ[ACTIVE] = args.name  # Inherited by anything this process starts.
    try:
        return _dispatch(args, argv, split, ledger)
    finally:
        os.environ.pop(ACTIVE, None)  # In-process callers get their environment back.


def _dispatch(args, argv, split, ledger) -> tuple[dict, int]:
    if args.name == "post-rewrite":
        result = _post_rewrite(ledger, args.state_root, argv[split + 1:][:1])
        sys.stderr.write("".join(f"ledgislate post-rewrite: {line}\n"
                                 for line in result["messages"]))
        return result, 0 if result["durable"] else 1
    if args.name == "post-checkout":
        result = _post_checkout(ledger, args.state_root, argv[split + 1:])
        sys.stderr.write("".join(f"ledgislate post-checkout: {line}\n"
                                 for line in result["messages"]))
        return result, 0
    if args.name in ("post-commit", "post-merge"):
        hook_args = argv[split + 1:]
        squash = args.name == "post-merge" and hook_args[:1] == ["1"]
        result = _post_commit(ledger, args.state_root, hook=args.name, squash=squash)
        sys.stderr.write("".join(f"ledgislate {args.name}: {line}\n"
                                 for line in result["messages"]))
        # Git ignores this status; it only tells a caller whether accounting is durable.
        return result, 0 if result["durable"] else 1
    if args.name == "reference-transaction":
        result = _reference_transaction(ledger, args.state_root, argv[split + 1:][:1],
                                        sys.stdin.read())
        sys.stderr.write("".join(f"ledgislate reference-transaction: {line}\n"
                                 for line in result["messages"]))
        return result, 1 if result["refused"] else 0
    if args.name not in ("pre-commit", "pre-merge-commit"):
        # Accounting for the other hooks is a later member's; never block Git meanwhile.
        return {}, 0
    result = _pre_commit(ledger, args.state_root, hook=args.name)
    sys.stderr.write(_summary(result))
    return result, 0 if result["passed"] else 1


ACTIVE = "LEDGISLATE_HOOK_ACTIVE"


def _post_rewrite(ledger, state_root_option, command) -> dict:
    """Spool Git's exact mapping input, then import it through the lineage service.

    Nothing is inferred: the relations are exactly Git's input, imported with
    the same request identity `rewrite import --post-rewrite` derives, so the
    hook, a replay and a manual import of the same bytes converge. No case,
    selection or check is touched.
    """
    from .rewrite import default_request
    command = command[0] if command else ""
    raw = sys.stdin.buffer.read(1 << 20) if sys.stdin is not None else b""
    state = os.path.abspath(state_root(state_root_option))
    result = {"hook": "post-rewrite", "command": command, "imported": None, "spooled": None,
              "durable": True, "messages": []}
    say = result["messages"].append
    try:
        root = ledger.admit_root(state)
        repository, _ = ledger.rewrite_repository(root, os.getcwd())
    except LedgislateError as error:
        result["durable"] = False
        say(f"the {command} mapping was NOT recorded or spooled ({error.code}: "
            f"{error.message}); import it later with 'ledgislate rewrite import "
            f"--post-rewrite {command}' from the same input")
        return result
    digest = "sha256:" + hashlib.sha256(raw).hexdigest()
    request = default_request(repository, "post-rewrite", f"post-rewrite:{command}", digest)
    entry = {"schema": 1, "id": request.split("-", 1)[1], "state": "pending",
             "hook": "post-rewrite", "repository": os.getcwd(), "command": command or "?",
             "input": raw.decode("utf-8", "backslashreplace") or "-", "request": request,
             "reason": "importing", "recorded_at": ledger.now()}
    try:
        ledger.save_spool_entry(root, entry)  # First: an interrupted import stays replayable.
        result["spooled"] = entry["id"]
    except LedgislateError as error:
        say(f"the mapping could not be spooled ({error.code}: {error.message})")
    outcome = _import_entry(ledger, root, entry, raw)
    if outcome is None:
        result["imported"] = request
        if result["spooled"]:
            ledger.remove_spool_entry(root, entry["id"])
            result["spooled"] = None
        say(f"recorded the {command} mapping as lineage ({request}); no check was cleared")
        return result
    code, message = outcome
    if code in ("invalid_request", "conflict"):
        say(f"Git's {command} mapping was refused ({code}: {message}); it is kept as a "
            "refused spool entry and changes no lineage")
        if result["spooled"]:
            ledger.save_spool_entry(root, {**entry, "state": "refused", "reason": message})
    else:
        say(f"the {command} mapping is not recorded yet ({code}: {message}); "
            + (f"spooled as {entry['id']}: run 'ledgislate hooks replay'" if result["spooled"]
               else "import it later with 'ledgislate rewrite import'"))
        result["durable"] = bool(result["spooled"])
    return result


def _import_entry(ledger, root, entry, raw=None):
    """Import one spooled rewrite input; None on success, else (code, message)."""
    from .rewrite import import_mapping
    data = raw if raw is not None else entry["input"].encode("utf-8")
    try:
        import_mapping(ledger, root, entry["repository"], data, native=entry["command"],
                       request_id=entry["request"])
    except LedgislateError as error:
        return error.code, error.message
    return None


def _post_checkout(ledger, state_root_option, hook_args) -> dict:
    """Record a branch checkout's label and tips as a hint; nothing else.

    Git passes the previous HEAD, the new HEAD and a flag (1 for a branch
    checkout, 0 for a file checkout). A file checkout moves no tip and is
    ignored. The observation is published as its own receipt and is never
    used to select, refresh, reset or clear anything.
    """
    result = {"hook": "post-checkout", "recorded": None, "messages": []}
    if len(hook_args) != 3 or hook_args[2] != "1":
        return result
    old, new = hook_args[0], hook_args[1]
    try:
        root = ledger.admit_root(os.path.abspath(state_root(state_root_option)))
        repository, object_format = ledger.rewrite_repository(root, os.getcwd())
        head = ledger.hook_head(os.getcwd())
        result["recorded"] = _publish_checkout(ledger, root, repository, object_format, old, new,
                                               head["ref"])
    except LedgislateError as error:
        result["messages"].append(f"the label/tip hint was not recorded ({error.code}: "
                                  f"{error.message}); hints are optional and nothing depends "
                                  "on them")
    return result


def _publish_checkout(ledger, root, repository, object_format, old, new, ref) -> str:
    import hashlib
    from ledgislate.domain.identity import canonical_json
    from ledgislate.domain.lineage import object_format as format_of
    from ledgislate.services.execution import _body, _publish
    tag = lambda value: None if set(value) <= {"0"} else f"{object_format}:{value}"
    old, new = tag(old), tag(new)
    for value in (old, new):
        if value is not None:
            format_of(value)
    facts = {"repository": repository, "old": old, "new": new, "label": ref or "detached"}
    request = "checkout-" + hashlib.sha256(canonical_json(
        ["ledgislate.checkout-hint.v1", facts])).hexdigest()[:32]
    _publish(ledger, root, _body("checkout.observe", request, **facts), "observe",
             lambda book: book, lambda book: {**facts, "hint": True})
    return request


# Hand-off names a hook may honour; the wrapper (12.02) exports all of them.
CONTEXT = ("LEDGISLATE_STATE_ROOT", "LEDGISLATE_QUALIFICATION", "LEDGISLATE_ACTION")


def _pre_commit(ledger, state_root_option, hook="pre-commit") -> dict:
    """Check the effective candidate against a named action or case; record nothing."""
    handoff = {name: os.environ.get(name) or None for name in CONTEXT}
    state = os.path.abspath(state_root(state_root_option))
    base = {"hook": hook, "state_root": state, "qualification": None,
            "action": None, "index": None, "checked": False, "passed": True,
            "reasons": [], "notes": []}
    if handoff["LEDGISLATE_STATE_ROOT"] and \
            os.path.abspath(handoff["LEDGISLATE_STATE_ROOT"]) != state:
        return {**base, "notes": ["the hand-off names another state root; not checked here"]}
    if handoff["LEDGISLATE_QUALIFICATION"] is None:
        if handoff["LEDGISLATE_ACTION"] is not None:
            return {**base, "checked": True, "passed": False, "action": handoff["LEDGISLATE_ACTION"],
                    "reasons": ["action_without_qualification"]}
        return {**base, "notes": ["no qualification or action is named; this commit is "
                                  "neither checked nor accounted for"]}
    # Git runs hooks at the worktree top and names the index it will commit; it
    # also exports the invocation's GIT_PREFIX, which a staged capture from the
    # top never uses. Both become explicit inputs instead of ambient overrides.
    index = os.environ.get("GIT_INDEX_FILE")
    index = os.path.abspath(index) if index else None
    os.environ.pop("GIT_PREFIX", None)
    base.update(qualification=handoff["LEDGISLATE_QUALIFICATION"],
                action=handoff["LEDGISLATE_ACTION"], index=index, checked=True)
    root = ledger.admit_root(state)
    book = ledger.load_cases(root)
    try:
        case = book.get(parse_id(base["qualification"], "qualification"))
    except LedgislateError as error:
        return {**base, "passed": False, "reasons": [f"{error.code}: {error.message}"]}
    integration = bool(case.candidates) and case.candidates[-1].kind == "git.integration"
    if hook == "pre-merge-commit" and not integration:
        return {**base, "passed": False, "reasons": ["not_a_merge_integration"]}
    if integration:
        # A merge or squash result commit (pre-merge-commit, or the commit that
        # concludes a resolved merge or staged squash) is checked against the
        # integration's qualified result, never as an ordinary staged commit.
        return _integration_check(ledger, root, book, case, base, hook)
    try:
        observed = ledger.capture(root, "git.commit", ledger.new_id("candidate"), os.getcwd(),
                                  index=index, commit_args=(), retain=False)
    except LedgislateError as error:
        return {**base, "passed": False, "reasons": [f"{error.code}: {error.message}"]}
    current = dict(observed.context)
    facts = dict(observed.provenance.facts)
    head = current["parents"] or "none"  # Staged capture: the parent is HEAD itself.
    ref = facts.get("ref") or "detached"
    reasons, notes = [], []
    if base["action"] is not None:
        try:
            preparation = find(case, base["action"])
        except LedgislateError as error:
            return {**base, "passed": False, "reasons": [f"{error.code}: {error.message}"]}
        reasons += problems(case, preparation, now=ledger.now(),
                            observed_content=str(observed.content_id))
        expected = dict(preparation.intent.expected_external_state)
        if expected.get("head") != head:
            reasons.append("head_moved")
        if expected.get("ref") != ref:
            reasons.append("ref_changed")
        prepared = next((c for c in case.candidates
                         if str(c.content_id) == preparation.candidate_content), None)
    else:
        if case.state != "open":
            reasons.append(f"case_{case.state}")
        captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        assessment = assess(book, case.id, now=ledger.now(),
                            evidence=ledger.evidence_status(root, captures))
        if not assessment.ready:
            reasons.append("not_ready")
            reasons += [f"{g.gate}: {', '.join(g.reasons) or g.outcome}"
                        for g in assessment.gates if g.required and not g.ready]
        content = case.qualification.candidate.content_id
        if str(observed.content_id) != content:
            reasons.append("candidate_changed")
        prepared = next((c for c in reversed(case.candidates)
                         if str(c.content_id) == content), None)
        if prepared is not None:
            context = dict(prepared.context)
            if "amends" in context:
                if context["amends"] != current["parents"]:
                    reasons.append("head_moved")
            elif "parents" in context and context["parents"] != current["parents"]:
                reasons.append("parents_differ")
    if prepared is not None and "tree" in dict(prepared.context) \
            and dict(prepared.context)["tree"] != current["tree"]:
        reasons.append("tree_differs")
    if "message" in metadata_obligations(case.qualification.policy):
        notes.append("the final message is not available before commit-msg; it is not "
                     "checked here")
    notes.append("a pre-commit pass is not finalization; --no-verify and other tools "
                 "bypass this check")
    return {**base, "passed": not reasons, "reasons": list(dict.fromkeys(reasons)),
            "notes": notes, "candidate": str(observed.content_id), "tree": current["tree"],
            "head": head, "ref": ref}


def _integration_check(ledger, root, book, case, base, hook) -> dict:
    """The staged result of a merge in progress against its qualified integration."""
    content = case.qualification.candidate.content_id
    candidate = next((c for c in reversed(case.candidates) if str(c.content_id) == content),
                     case.candidates[-1])
    context = dict(candidate.context)
    mode = context.get("mode")
    try:
        merge = ledger.merge_state(os.getcwd())
        tree = ledger.index_tree(os.getcwd(), base["index"])
    except LedgislateError as error:
        return {**base, "passed": False, "reasons": [f"{error.code}: {error.message}"]}
    reasons, notes = [], []
    if mode == "fast-forward":
        reasons.append("fast_forward_makes_no_commit")
    elif hook == "pre-merge-commit" and mode != "merge":
        reasons.append("not_a_merge_integration")
    if merge["head"] != context.get("destination_tip"):
        reasons.append("head_moved")
    if mode == "merge" and merge["merge_head"] is None and hook == "pre-merge-commit":
        # Git writes MERGE_HEAD only after this hook; the exact result tree is
        # checked now, and both parents when the merge commit is observed.
        notes.append("the merged commit is not visible before the merge commit; its parents "
                     "are verified when post-merge observes it")
    elif mode == "merge" and merge["merge_head"] != context.get("source_tip"):
        reasons.append("not_merging_the_source_tip")
    if mode == "squash" and (merge["merge_head"] is not None or not merge["squash"]):
        reasons.append("not_a_staged_squash")
    if not candidate.inventory.complete:
        reasons.append("resolution_not_captured")
    if tree != context.get("result_tree"):
        reasons.append("tree_differs")
    if base["action"] is not None:
        try:
            preparation = find(case, base["action"])
        except LedgislateError as error:
            return {**base, "passed": False, "reasons": [f"{error.code}: {error.message}"]}
        reasons += problems(case, preparation, now=ledger.now())
    else:
        if case.state != "open":
            reasons.append(f"case_{case.state}")
        captures = tuple(sorted({e.capture for row in case.evidence for e in row.evidence}))
        assessment = assess(book, case.id, now=ledger.now(),
                            evidence=ledger.evidence_status(root, captures))
        if not assessment.ready:
            reasons.append("not_ready")
            reasons += [f"{g.gate}: {', '.join(g.reasons) or g.outcome}"
                        for g in assessment.gates if g.required and not g.ready]
    if "message" in metadata_obligations(case.qualification.policy):
        notes.append("the final message is not checked here")
    notes.append(f"a {hook} pass is not finalization; --no-verify and other tools bypass "
                 "this check")
    return {**base, "passed": not reasons, "reasons": list(dict.fromkeys(reasons)),
            "notes": notes, "tree": tree, "head": merge["head"], "ref": merge["ref"],
            "mode": mode}


def _summary(result) -> str:
    subject = " ".join(filter(None, (result["qualification"],
                                     result["action"] and f"action {result['action']}")))
    if not result["checked"]:
        verdict = "not checked"
    elif result["passed"]:
        verdict = f"candidate ready for {subject}"
    else:
        verdict = f"commit refused for {subject or 'the named action'}: " \
                  + "; ".join(result["reasons"])
    prefix = f"ledgislate {result['hook']}: "
    return "".join(prefix + line + "\n" for line in (verdict, *result["notes"]))


def _post_commit(ledger, state_root_option, hook="post-commit", squash=False) -> dict:
    """Account for the outcome that exists; spool whatever cannot be finished now.

    `post-merge` runs after a merge commit or a fast-forward, and after `git
    merge --squash` with the squash flag. A staged squash is not an outcome:
    nothing is observed, consumed or spooled for it.
    """
    handoff = {name: os.environ.get(name) or None for name in CONTEXT}
    repository = os.environ.get("LEDGISLATE_REPOSITORY") or os.getcwd()
    state = os.path.abspath(state_root(state_root_option))
    head = ledger.hook_head(os.getcwd())
    commit = head["commit"]
    result = {"hook": hook, "state_root": state, "commit": commit,
              "ref": head["ref"], "qualification": handoff["LEDGISLATE_QUALIFICATION"],
              "action": handoff["LEDGISLATE_ACTION"], "state": None, "spooled": None,
              "durable": True, "messages": []}
    say = result["messages"].append
    if squash:
        result["state"] = "squash_staged"
        say("a staged squash is not an action outcome and consumes nothing; its later commit "
            "is accounted for by post-commit")
        return result
    if handoff["LEDGISLATE_STATE_ROOT"] and \
            os.path.abspath(handoff["LEDGISLATE_STATE_ROOT"]) != state:
        say(f"commit {commit} belongs to another state root's action; not accounted here")
        return result
    try:
        root = ledger.admit_root(state)
    except LedgislateError as error:
        result["durable"] = False
        say(f"commit {commit} exists; its accounting was NOT recorded or spooled "
            f"({error.code}: {error.message})")
        say(_reconcile_advice(result, repository))
        return result
    matched, reason = _matched(ledger, root, result)
    entry = {"schema": 1, "id": _entry_id(result), "state": "pending" if matched else "unmatched",
             "hook": hook, "commit": commit, "ref": head["ref"],
             "repository": repository, "qualification": result["qualification"],
             "action": result["action"],
             "request": _hook_request(result) if matched else None, "reason": reason,
             "recorded_at": ledger.now()}
    try:
        # Written before any accounting starts, so an interruption anywhere after
        # this point leaves a durable, replayable record of the existing commit.
        ledger.save_spool_entry(root, entry)
        result["spooled"] = entry["id"]
    except LedgislateError as error:
        spool_error = error
    else:
        spool_error = None
    if not matched:
        result["state"] = "unmatched"
        say(f"commit {commit} matches no prepared action ({reason}); recorded as unmatched, "
            "not attributed to any open case" if spool_error is None else
            f"commit {commit} matches no prepared action ({reason}); the unmatched "
            f"observation could not be spooled ({spool_error.code}: {spool_error.message})")
        result["durable"] = spool_error is None
        return result
    outcome, error = _account(ledger, state, entry)
    if error is None:
        result["state"] = outcome
        if result["spooled"]:
            ledger.remove_spool_entry(root, entry["id"])
            result["spooled"] = None
        say(f"commit {commit} recorded for action {entry['action']}: {outcome}")
        return result
    result["state"] = "pending"
    say(f"commit {commit} exists; ledger accounting is pending ({error.code}: {error.message})")
    if spool_error is None:
        say(f"spooled as {entry['id']}; after fixing the cause run 'ledgislate hooks replay "
            f"--state-root {state}'; do not commit again")
    else:
        result["durable"] = False
        say(f"the observation could not be spooled either ({spool_error.code}: "
            f"{spool_error.message})")
        say(_reconcile_advice(result, repository))
    return result


def _matched(ledger, root, result) -> tuple[bool, str]:
    """Only an explicitly named case and its prepared action match; nothing is inferred."""
    if result["commit"] is None:
        return False, "no_commit"
    if result["qualification"] is None:
        return False, "no_action_named" if result["action"] is None else "action_without_qualification"
    if result["action"] is None:
        return False, "no_action_named"
    try:
        case = ledger.load_cases(root).get(parse_id(result["qualification"], "qualification"))
    except LedgislateError:
        return False, "unknown_qualification"
    if not any(p.action_id == result["action"] for p in case.preparations):
        return False, "action_not_prepared_in_case"
    return True, "accounting"


def _entry_id(result) -> str:
    import hashlib
    from ledgislate.domain.identity import canonical_json
    return hashlib.sha256(canonical_json(["ledgislate.hook-spool.v1", result["qualification"],
                                          result["action"], result["commit"],
                                          *([] if result["hook"] == "post-commit"
                                            else [result["hook"]])])).hexdigest()[:32]


def _hook_request(result) -> str:
    """One request identity per (action, commit): every duplicate callback replays it."""
    return f"hook-{result['hook']}-" + _entry_id(result)[:24]


def _account(ledger, state, entry):
    """Observe, then finalize an observed record; returns (state, error)."""
    from .commands import run_observation
    common = ["--state-root", state, "--qualification", entry["qualification"],
              "--repository", entry["repository"], "--action", entry["action"]]
    try:
        observed, _ = run_observation("observe", [*common, "--commit", entry["commit"],
                                                  "--request-id", entry["request"] + ":observe"],
                                      ledger)
        if observed["state"] != "observed":
            return observed["state"], None
        final, _ = run_observation("finalize", [*common, "--request-id",
                                                entry["request"] + ":finalize"], ledger)
        return final["state"], None
    except LedgislateError as error:
        return None, error


def _reconcile_advice(result, repository) -> str:
    if result["action"] and result["qualification"]:
        return (f"do not commit again; once the state root is writable (after any required "
                f"storage recovery) run 'ledgislate action "
                f"reconcile --state-root {result['state_root']} --qualification "
                f"{result['qualification']} --repository {repository} --action "
                f"{result['action']} --commit {result['commit']}'")
    return "do not commit again; the commit is not attributed to any case"


def _spool_command(sub, argv, ledger) -> tuple[dict, int]:
    parser = _parser(f"hooks {sub}")
    if sub == "discard":
        parser.add_argument("--entry", required=True)
    args = parser.parse_args(argv)
    state = os.path.abspath(state_root(args.state_root))
    root = ledger.admit_root(state)
    entries = ledger.load_spool(root)
    if sub == "spool":
        return {"entries": entries,
                "pending": sum(e["state"] == "pending" for e in entries),
                "unmatched": sum(e["state"] == "unmatched" for e in entries),
                "refused": sum(e["state"] == "refused" for e in entries)}, 0
    if sub == "discard":
        entry = next((e for e in entries if e["id"] == args.entry), None)
        if entry is None:
            raise InvalidRequest(f"no spool entry {args.entry}")
        if entry["state"] not in ("unmatched", "refused"):
            raise Conflict("only an unmatched or refused entry can be discarded; replay a "
                           "pending one so it is accounted for")
        ledger.remove_spool_entry(root, entry["id"])
        return {"discarded": entry["id"], "hook": entry["hook"],
                "commit": entry.get("commit")}, 0
    replayed, failed = [], []
    for entry in entries:
        if entry["state"] != "pending":
            continue
        if entry["hook"] == "post-rewrite":
            failure = _import_entry(ledger, root, entry)
            if failure is None:
                ledger.remove_spool_entry(root, entry["id"])
                replayed.append({"entry": entry["id"], "hook": "post-rewrite",
                                 "request": entry["request"], "state": "imported"})
            else:
                failed.append({"entry": entry["id"], "hook": "post-rewrite",
                               "error": {"code": failure[0], "message": failure[1]}})
            continue
        outcome, error = _account(ledger, state, entry)
        if error is None:
            ledger.remove_spool_entry(root, entry["id"])
            replayed.append({"entry": entry["id"], "commit": entry["commit"],
                             "action": entry["action"], "state": outcome})
        else:
            failed.append({"entry": entry["id"], "commit": entry["commit"],
                           "action": entry["action"],
                           "error": {"code": error.code, "message": error.message}})
    return {"replayed": replayed, "failed": failed,
            "unmatched": sum(e["state"] == "unmatched" for e in entries)}, 1 if failed else 0


# With no action token, a reference transaction is neither checked nor blocked:
# fetches, resets, rebases and other tools update refs without any Ledgislate
# context, and guessing an action for them would be worse than not checking.
ABSENT_TOKEN_POLICY = "allow-unchecked"
_ZERO = frozenset("0")


def _reference_transaction(ledger, state_root_option, phase, text) -> dict:
    """A short check of the token's own ref transition; never writes the ledger.

    Only the `prepared` phase can stop Git. Only lines updating the prepared
    action's ref *from its prepared HEAD* are its transition; every other ref,
    and an update of that ref from another value, is out of scope. No ledger
    lock is taken and no ref-updating Git command runs, so Git's ref locks and
    the ledger's writer lock are never held in opposite orders.
    """
    phase = phase[0] if phase else None
    handoff = {name: os.environ.get(name) or None for name in CONTEXT}
    result = {"hook": "reference-transaction", "phase": phase, "checked": [],
              "refused": False, "reasons": [], "messages": [],
              "policy": ABSENT_TOKEN_POLICY}
    if handoff["LEDGISLATE_QUALIFICATION"] is None or handoff["LEDGISLATE_ACTION"] is None:
        return result  # The explicit absent-token policy: allowed, unchecked, silent.
    state = os.path.abspath(state_root(state_root_option))
    if handoff["LEDGISLATE_STATE_ROOT"] and \
            os.path.abspath(handoff["LEDGISLATE_STATE_ROOT"]) != state:
        return result
    if phase not in ("prepared", "committed", "aborted"):
        return result  # "preparing" and future phases: the prepared phase decides.
    say = result["messages"].append
    try:
        root = ledger.admit_root(state)
        case = ledger.load_cases(root).get(parse_id(handoff["LEDGISLATE_QUALIFICATION"],
                                                    "qualification"))
        preparation = find(case, handoff["LEDGISLATE_ACTION"])
    except LedgislateError as error:
        say(f"the action token names no usable preparation ({error.code}); reference "
            "updates are not checked")
        return result
    expected = dict(preparation.intent.expected_external_state)
    scope = "HEAD" if expected.get("ref") == "detached" else expected.get("ref")
    head = expected.get("head")
    algorithm = (head or "sha1:x").split(":", 1)[0] if head != "none" else "sha1"
    updates = []
    for line in text.splitlines():
        parts = line.split(" ", 2)
        if len(parts) == 3 and parts[2] == scope:
            updates.append(parts)
    if not updates:
        return result  # Unrelated refs only: out of scope, never blocked.
    for old, new, ref in updates:
        if set(old) <= _ZERO:
            # No old value was asserted: the ref's current value is the old one.
            current = ledger.ref_value(os.getcwd(), ref)
        else:
            current = f"{algorithm}:{old}"
        if (current or "none") != head:
            say(f"{ref} {phase}: not the prepared transition from {head}; not enforced")
            continue
        result["checked"].append(ref)
        if phase != "prepared":
            say(f"{ref} update {phase} for action {preparation.action_id}; observation "
                "and finalization belong to post-commit/post-merge or the wrapper")
            continue
        reasons = list(problems(case, preparation, now=ledger.now()))
        reasons += _new_value_reasons(ledger, case, preparation, new, algorithm)
        if reasons:
            result["refused"] = True
            result["reasons"] += reasons
            say(f"refused {ref} -> {new} for action {preparation.action_id}: "
                + "; ".join(dict.fromkeys(reasons)))
        else:
            say(f"{ref} -> {new} matches prepared action {preparation.action_id}")
    result["reasons"] = list(dict.fromkeys(result["reasons"]))
    return result


def _new_value_reasons(ledger, case, preparation, new, algorithm) -> list[str]:
    """Whether the proposed new value is the prepared outcome, by kind."""
    if set(new) <= _ZERO:
        return ["ref_deleted"]
    if new.startswith("ref:"):
        return ["not_an_object_update"]
    prepared = next((c for c in case.candidates
                     if str(c.content_id) == preparation.candidate_content), None)
    context = dict(prepared.context) if prepared is not None else {}
    kind = preparation.intent.kind
    target = f"{algorithm}:{new}"
    if kind == "git.fast_forward":
        return [] if target == context.get("source_tip") else ["new_differs"]
    inspected = ledger.inspect_commit(os.getcwd(), target, None)
    if inspected is None:
        return ["object_missing"]
    keys = ("tree", "parents") if kind == "git.commit" else ("result_tree", "result_parents")
    reasons = []
    if keys[0] in context and inspected["tree"] != context[keys[0]]:
        reasons.append("tree_differs")
    if keys[1] in context and inspected["parents"] != context[keys[1]]:
        reasons.append("parents_differ")
    return reasons


def _instructions(name, line):
    return f"add this line to your existing {name} hook to forward to Ledgislate: {line}"


def _install(ledger, root, state, context, args) -> dict:
    directory = context["hooks_dir"]
    if args.scope != context["scope"]:
        where = (f"core.hooksPath ({context['config_scope']} configuration)"
                 if context["scope"] == "hooks-path" else
                 "the repository's common hooks directory, shared by every worktree")
        raise InvalidRequest(f"hooks for this worktree run from {directory}, set by {where}; "
                             f"pass --scope {context['scope']} to install there explicitly")
    names = list(dict.fromkeys(args.hook))
    if not names:
        raise InvalidRequest("name each hook to install with --hook")
    unknown = [n for n in names if n not in context["supported"]]
    if unknown:
        raise InvalidRequest("Ledgislate forwards only " + ", ".join(sorted(context["supported"]))
                             + "; not " + ", ".join(unknown))
    unsupported = [n for n in names if not context["supported"][n]]
    if unsupported:
        raise UnsupportedCapability(f"{context['git_version']} does not run: "
                                    + ", ".join(unsupported))
    import ledgislate
    runtime = str(Path(ledgislate.__file__).resolve().parents[1])
    absolute_state = os.path.abspath(state)
    manifest, version = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory,
                                       {"scope": context["scope"], "created_directory": False,
                                        "hooks": {}})
    request = _request(args, ledger)
    planned, unchanged, refused = {}, [], []
    for name in names:
        path = os.path.join(directory, name)
        data = ledger.hook_script(name, absolute_state, sys.executable, runtime)
        current = ledger.read_hook(path)
        owned = install["hooks"].get(name)
        if current is None:
            planned[name] = data
        elif owned is not None and _digest(current) == owned["sha256"] == _digest(data):
            unchanged.append(name)
        else:
            line = data.decode().splitlines()[-1]
            refused.append({"hook": name, "path": path,
                            "reason": "edited Ledgislate hook" if owned else "existing hook",
                            "instructions": _instructions(name, line)})
    if refused:
        # Refuse the whole request before writing anything: no partial composition.
        raise Conflict("existing hooks are left untouched: " + "; ".join(
            f"{r['path']} ({r['reason']}); {r['instructions']}" for r in refused))
    installed = []
    for name, data in planned.items():
        # Ownership is recorded before the file exists, so an interrupted install
        # can still be removed: uninstall checks the exact bytes, not the record.
        install["hooks"][name] = {"sha256": _digest(data), "state": "pending",
                                  "request": request}
        manifest["installs"][directory] = install
        version = ledger.save_hook_manifest(root, manifest, version)
        created = ledger.write_hook(os.path.join(directory, name), data)
        install["created_directory"] = install["created_directory"] or created
        install["hooks"][name]["state"] = "installed"
        version = ledger.save_hook_manifest(root, manifest, version)
        installed.append(name)
    return {"hooks_dir": directory, "scope": context["scope"],
            "config_scope": context["config_scope"], "installed": installed,
            "already_installed": unchanged, "request_id": request,
            "note": "cooperative accounting only: --no-verify and uninstrumented paths "
                    "bypass hooks"}


def _uninstall(ledger, root, context, args) -> dict:
    directory = context["hooks_dir"]
    manifest, version = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory)
    if install is None:
        return {"hooks_dir": directory, "removed": [], "left_in_place": [], "missing": []}
    names = list(dict.fromkeys(args.hook)) or sorted(install["hooks"])
    removed, kept, missing = [], [], []
    for name in names:
        owned = install["hooks"].get(name)
        if owned is None:
            continue
        outcome = ledger.remove_hook(os.path.join(directory, name), owned["sha256"])
        {"removed": removed, "edited": kept, "missing": missing}[outcome].append(name)
        del install["hooks"][name]  # An edited file is the person's now.
    if not install["hooks"]:
        del manifest["installs"][directory]
        if install["created_directory"] and Path(directory).is_dir() \
                and not any(Path(directory).iterdir()):
            Path(directory).rmdir()
    ledger.save_hook_manifest(root, manifest, version)
    return {"hooks_dir": directory, "removed": removed, "left_in_place": kept,
            "missing": missing}


def _status(ledger, root, context, args) -> dict:
    directory = context["hooks_dir"]
    manifest, _ = ledger.hook_manifest(root)
    install = manifest["installs"].get(directory, {"hooks": {}})
    rows = []
    for name in sorted(set(install["hooks"]) | set(args.hook)):
        owned = install["hooks"].get(name)
        current = ledger.read_hook(os.path.join(directory, name))
        state = ("absent" if current is None else
                 "foreign" if owned is None else
                 "owned" if _digest(current) == owned["sha256"] else "edited")
        rows.append({"hook": name, "state": state, "recorded": owned is not None})
    return {"hooks_dir": directory, "scope": context["scope"],
            "config_scope": context["config_scope"], "worktree": context["worktree"],
            "git_version": context["git_version"],
            "supported": sorted(n for n, ok in context["supported"].items() if ok),
            "unsupported": sorted(n for n, ok in context["supported"].items() if not ok),
            "hooks": rows,
            "spool": {state: sum(e["state"] == state for e in ledger.load_spool(root))
                      for state in ("pending", "unmatched", "refused")},
            # Only owned, unchanged hooks that this Git runs count as coverage.
            "accounting": [COVERAGE[r["hook"]] for r in rows
                           if r["state"] == "owned" and r["hook"] in COVERAGE
                           and context["supported"].get(r["hook"])],
            "not_covered": list(NOT_COVERED),
            "reference_transaction_without_token": ABSENT_TOKEN_POLICY,
            "coverage": "cooperative: only commits run with these hooks are seen; "
                        "--no-verify and other tools bypass them"}


def _digest(data: bytes) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(data).hexdigest()


__all__ = ["run_hooks"]
