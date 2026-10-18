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
SUBCOMMANDS = ("install", "uninstall", "status", "forward")


def run_hooks(argv: list[str], ledger) -> tuple[dict, int]:
    if not argv or argv[0] not in SUBCOMMANDS:
        raise InvalidRequest("use 'hooks install|uninstall|status|forward'")
    sub, argv = argv[0], argv[1:]
    if sub == "forward":
        return _forward(argv, ledger)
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
    if args.name != "pre-commit":
        # Accounting for the other hooks is a later member's; never block Git meanwhile.
        return {}, 0
    result = _pre_commit(ledger, args.state_root)
    sys.stderr.write(_summary(result))
    return result, 0 if result["passed"] else 1


# Hand-off names a hook may honour; the wrapper (12.02) exports all of them.
CONTEXT = ("LEDGISLATE_STATE_ROOT", "LEDGISLATE_QUALIFICATION", "LEDGISLATE_ACTION")


def _pre_commit(ledger, state_root_option) -> dict:
    """Check the effective candidate against a named action or case; record nothing."""
    handoff = {name: os.environ.get(name) or None for name in CONTEXT}
    state = os.path.abspath(state_root(state_root_option))
    base = {"hook": "pre-commit", "state_root": state, "qualification": None,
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
    lines = [f"ledgislate pre-commit: {verdict}", *result["notes"]]
    return "".join(f"ledgislate pre-commit: {line}\n" if i else line + "\n"
                   for i, line in enumerate(lines))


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
            "coverage": "cooperative: only commits run with these hooks are seen; "
                        "--no-verify and other tools bypass them"}


def _digest(data: bytes) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(data).hexdigest()


__all__ = ["run_hooks"]
