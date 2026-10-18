"""`ledgislate git merge`: one merge action from start to final commit (13.03).

One action identity runs through the whole merge:

- start, on a ready clean integration: prepare `git.merge`, run the real merge
  of the exact source tip with the candidate's merge configuration and
  strategy options, then observe and finalize the merge commit;
- start with `--no-commit`, or on a conflicted integration: record a merge
  handoff *before* Git runs, run `git merge --no-commit`, and stop. MERGE_HEAD
  is an intermediate state, never a completed merge;
- `refresh --resolution` captures the staged resolution; edits it made stale
  the affected checks, which are requalified as usual;
- `--continue --action A`: prepare A once the case is ready and the index is
  still exactly the captured resolution, run `git commit --no-edit`, and
  finalize only a commit whose tree and both parents match;
- `--abort --action A`: run `git merge --abort` and record the handoff aborted.

It reuses the commit wrapper's durable launch/exit/complete phases: Git runs
at most once per request ID and no ledger lock is held while it runs.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess

from ledgislate.domain.errors import Conflict, InvalidRequest, LedgislateError, UnsupportedCapability
from ledgislate.domain.handoffs import MergeHandoff, handoff_of, open_handoff, settle_handoff
from ledgislate.domain.identity import canonical_json
from ledgislate.domain.preparations import cancel as cancel_preparation
from ledgislate.services.execution import _body, _found, _publish

from . import commands
from .commands import _case_id, _case_options, _parser, _pin_token, _request, state_root
from .git import ADVICE, DEFAULT_TTL, GUARD, _Wrapper

MERGE_ADVICE = {
    **ADVICE,
    "finalized": "nothing to do: the merge commit is verified and the action is finalized",
    "handed_off": "the merge stopped before committing: resolve and stage any conflicts, "
                  "run 'refresh --resolution', requalify, then 'git merge --continue "
                  "--action ACTION' (or '--abort')",
    "merge_aborted": "the merge was abandoned; the case stays open",
}


def run_merge(argv: list[str], ledger) -> tuple[dict, int]:
    parser = _parser("git merge")
    _case_options(parser)
    parser.add_argument("--action")
    parser.add_argument("--request-id")
    parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)
    parser.add_argument("--message")
    parser.add_argument("--no-commit", action="store_true")
    parser.add_argument("--continue", dest="resume", action="store_true")
    parser.add_argument("--abort", action="store_true")
    args = parser.parse_args(argv)
    if os.environ.get(GUARD):
        raise InvalidRequest("refusing a nested wrapper inside a Git hook of a wrapped operation")
    if args.repository is None or not os.path.isabs(args.repository):
        raise InvalidRequest("git merge runs in the absolute --repository directory")
    if args.index is not None:
        raise InvalidRequest("a wrapped merge uses the worktree's own index")
    if args.resume and args.abort:
        raise InvalidRequest("--continue and --abort are different requests")
    if (args.resume or args.abort) and (args.no_commit or args.message):
        raise InvalidRequest("--continue/--abort take the started merge's options")
    if (args.resume or args.abort) and not args.action:
        raise InvalidRequest("name the started merge with --action")
    if args.ttl <= 0:
        raise InvalidRequest("--ttl is a positive number of seconds")
    state = state_root(args.state_root)
    root = ledger.admit_root(state)
    book = ledger.load_cases(root)
    case_id = _case_id(args, ledger, root, book)
    case = book.get(case_id)
    kinds = (case.qualification.population.action if case.qualification.population else None,
             case.candidates[-1].kind if case.candidates else None)
    if kinds != ("git.merge", "git.integration"):
        raise InvalidRequest("the merge wrapper performs a git.merge action for a git.integration "
                             f"case; this case is {kinds[0]} / {kinds[1]}")
    candidate = case.candidates[-1]
    context = dict(candidate.context)
    if context.get("mode") != "merge":
        raise UnsupportedCapability(f"{context.get('mode')} integrations are separate actions")
    if "merge_base" in context:
        raise UnsupportedCapability("git merge cannot use an explicitly chosen merge base; this "
                                    "integration cannot be performed by the wrapper")
    request = _request(args, ledger)
    action = args.action or "git-merge-" + hashlib.sha256(
        canonical_json(["ledgislate.git-merge.v1", request])).hexdigest()[:24]
    if args.abort:
        return _abort(ledger, root, state, case_id, action, request, args)
    phase = "continue" if args.resume else "start"
    body = _body("git.merge", request, qualification=str(case_id), action=action, phase=phase,
                 repository=args.repository, message=args.message, no_commit=args.no_commit,
                 ttl=args.ttl)
    wrapper = _MergeWrapper(ledger, root, state, case_id, action, request, body, args, phase)
    return wrapper.run()


class _MergeWrapper(_Wrapper):
    def __init__(self, ledger, root, state, case_id, action, request, body, args, phase):
        self.ledger, self.root, self.state = ledger, root, state
        self.case_id, self.action, self.request, self.body = case_id, action, request, body
        self.args, self.phase, self.document = args, phase, None
        self.git_args = []
        case = ledger.load_cases(root).get(case_id)
        self.context = dict(case.candidates[-1].context)
        self.complete = case.candidates[-1].inventory.complete
        self.handoff_mode = phase == "start" and (args.no_commit or not self.complete)

    # The preparation belongs to the action, so every --continue reuses it.
    def _prepare_request(self) -> str:
        return f"merge:{self.action}:prepare"

    def _common(self) -> list[str]:
        return ["--state-root", self.state, "--qualification", str(self.case_id),
                "--repository", self.args.repository, "--action", self.action]

    def _prepare(self) -> None:
        commands.run_preparation("prepare", [*self._common(), "--kind", "git.merge",
                                             "--ttl", str(self.args.ttl),
                                             "--request-id", self._prepare_request()],
                                 self.ledger)

    def _verify(self) -> list[str]:
        result, _ = commands.run_preparation("verify", self._common(), self.ledger)
        return result["problems"]

    def _executable(self) -> str:
        return shutil.which("git") or "git"

    def _command(self, git: str) -> list[str]:
        if self.phase == "continue":
            return [git, "commit", "--no-edit"]
        config = [part for key, value in self.ledger.merge_config()
                  for part in ("-c", f"{key}={value}")]
        options = [f"-X{o}" for o in json.loads(self.context.get("strategy_options", "[]"))]
        message = ["-m", self.args.message] if self.args.message else ["--no-edit"]
        stop = ["--no-commit"] if self.handoff_mode else []
        return [git, *config, "merge", "--no-ff", *stop, *options, *message,
                self.context["source_tip"].split(":", 1)[1]]

    # -- phases -------------------------------------------------------------------

    def run(self) -> tuple[dict, int]:
        completed = _found(self.ledger, self.root, self.body, "complete")
        if completed is not None:
            return completed, 0 if completed["ledger_outcome"] == "finalized" else 1
        launched = _found(self.ledger, self.root, self.body, "launch")
        if launched is None:
            refused = self._check()
            if refused is not None:
                return refused
            _publish(self.ledger, self.root, self.body, "launch", lambda b: b,
                     lambda b: {"phase": "launched", "action": self.action,
                                "qualification": str(self.case_id)})
            exit_facts = self._launch()
        else:
            exit_facts = _found(self.ledger, self.root, self.body, "exit")
            exit_facts = None if exit_facts is None else {
                k: v for k, v in exit_facts.items()
                if k not in ("schema", "workflow", "request_id", "phase", "publication")}
        return self._settle(exit_facts)

    def _check(self):
        """Everything verified before Git runs; refusals leave the repository alone."""
        merge = self.ledger.merge_state(self.args.repository)
        case = self.ledger.load_cases(self.root).get(self.case_id)
        if self.phase == "start":
            if merge["merge_head"] is not None:
                raise Conflict("a merge is already in progress in this repository")
            if merge["head"] != self.context["destination_tip"] or merge["ref"] is None:
                raise Conflict("check out the destination branch at its captured tip first")
            if self.handoff_mode:
                # The identity exists before Git runs, so a crash cannot lose it.
                self.ledger.transact(self.root, commands.operation_for(self.request + ":handoff"),
                    canonical_json({"handoff": str(self.case_id), "action": self.action}),
                    lambda book: open_handoff(book, self.case_id, MergeHandoff(
                        self.action, self.request, self.context["source_tip"], merge["ref"],
                        self.context["destination_tip"])))
                return None
            return self._ensure_prepared()
        handoff = handoff_of(case, self.action)
        if handoff is None or handoff.state != "in_progress":
            raise Conflict(f"merge action {self.action} is not a merge in progress")
        if merge["merge_head"] != handoff.source_tip or merge["head"] != handoff.destination_tip:
            raise Conflict("the repository is no longer stopped in this merge (MERGE_HEAD or HEAD "
                           "moved); abort it rather than committing something else")
        if merge["unmerged"]:
            raise InvalidRequest("unresolved conflicts remain: " + ", ".join(merge["unmerged"]))
        if not self.complete:
            raise InvalidRequest("capture the staged resolution with 'refresh --resolution' and "
                                 "requalify before continuing")
        if self.ledger.index_tree(self.args.repository) != self.context["result_tree"]:
            raise Conflict("the staged index differs from the qualified merge result; capture it "
                           "with 'refresh --resolution' and requalify the affected checks")
        return self._ensure_prepared()

    def _before_settle(self, exit_facts):
        merge = self.ledger.merge_state(self.args.repository)
        stopped = (merge["merge_head"] == self.context["source_tip"]
                   and merge["head"] == self.context["destination_tip"])
        if self.handoff_mode or (self.phase == "start" and stopped):
            if stopped:
                case = self.ledger.load_cases(self.root).get(self.case_id)
                if handoff_of(case, self.action) is None:  # A clean merge stopped anyway.
                    self.ledger.transact(
                        self.root, commands.operation_for(self.request + ":handoff"),
                        canonical_json({"handoff": str(self.case_id), "action": self.action}),
                        lambda book: open_handoff(book, self.case_id, MergeHandoff(
                            self.action, self.request, self.context["source_tip"], merge["ref"],
                            self.context["destination_tip"])))
                self.ledger.transact(
                    self.root, commands.operation_for(self.request + ":stopped"),
                    canonical_json({"stopped": str(self.case_id), "action": self.action,
                                    "conflicts": list(merge["unmerged"])}),
                    lambda book: settle_handoff(book, self.case_id, self.action, "in_progress",
                                                conflicts=merge["unmerged"]))
                return self._handoff_receipt(exit_facts, "handed_off", list(merge["unmerged"]))
            if self.handoff_mode and merge["head"] == self.context["destination_tip"]:
                # Git refused to start the merge (for example local changes).
                self._settle_handoff("aborted", f"git merge did not start: {exit_facts}")
                return self._handoff_receipt(exit_facts, "merge_aborted", [])
        if self.phase == "continue" and stopped and exit_facts is not None \
                and exit_facts["exit_status"] != 0:
            # The commit failed (for example a hook): the merge is still stopped, and
            # the action and its preparation stay usable for another --continue.
            return self._handoff_receipt(exit_facts, "handed_off", list(merge["unmerged"]))
        return None

    def _settle(self, exit_facts):
        result, code = super()._settle(exit_facts)
        if self.phase == "continue" and result.get("ledger_outcome") == "finalized":
            self._settle_handoff("completed", "merge commit verified and finalized")
        return result, code

    def _settle_handoff(self, state, reason):
        case = self.ledger.load_cases(self.root).get(self.case_id)
        known = handoff_of(case, self.action)
        if known is None or known.state == state:
            return
        self.ledger.transact(self.root, commands.operation_for(self.request + ":" + state),
                             canonical_json({"handoff": str(self.case_id), "action": self.action,
                                             "state": state}),
                             lambda book: settle_handoff(book, self.case_id, self.action, state,
                                                         reason=reason))

    def _handoff_receipt(self, exit_facts, outcome, conflicts):
        facts = self._facts("unknown", outcome, exit_facts, reasons=[])
        facts.update(external_outcome="merge_stopped" if outcome == "handed_off" else "failed",
                     conflicts=conflicts, advice=MERGE_ADVICE[outcome].replace(
                         "ACTION", self.action))
        return _publish(self.ledger, self.root, self.body, "complete", lambda b: b,
                        lambda b: facts), 1

    def _facts(self, external, ledger_outcome, exit_facts, **kwargs):
        facts = super()._facts(external, "pending" if ledger_outcome not in ADVICE else
                               ledger_outcome, exit_facts, **kwargs)
        facts.update(ledger_outcome=ledger_outcome, state=kwargs.get("state") or ledger_outcome,
                     phase=self.phase, source_tip=self.context["source_tip"],
                     destination_tip=self.context["destination_tip"], argv=self._command("git")[1:],
                     advice=MERGE_ADVICE.get(ledger_outcome, "").replace("ACTION", self.action))
        return facts


def _abort(ledger, root, state, case_id, action, request, args) -> tuple[dict, int]:
    body = _body("git.merge", request, qualification=str(case_id), action=action, phase="abort",
                 repository=args.repository)
    completed = _found(ledger, root, body, "complete")
    if completed is not None:
        return completed, 0
    case = ledger.load_cases(root).get(case_id)
    handoff = handoff_of(case, action)
    if handoff is None or handoff.state != "in_progress":
        raise Conflict(f"merge action {action} is not a merge in progress")
    merge = ledger.merge_state(args.repository)
    exit_status = None
    if merge["merge_head"] is not None:
        if merge["merge_head"] != handoff.source_tip:
            raise Conflict("another merge is in progress in this repository")
        _publish(ledger, root, body, "launch", lambda b: b, lambda b: {"phase": "launched"})
        exit_status = subprocess.run([shutil.which("git") or "git", "merge", "--abort"],
                                     cwd=args.repository, stdout=2).returncode
        merge = ledger.merge_state(args.repository)
    if merge["merge_head"] is not None or merge["head"] != handoff.destination_tip:
        raise Conflict("git merge --abort did not restore the destination; nothing was recorded")

    def change(book):
        book = settle_handoff(book, case_id, action, "aborted", reason="git merge --abort")
        current = book.get(case_id)
        if any(p.action_id == action and p.state == "active" for p in current.preparations):
            book = cancel_preparation(book, case_id, action, "merge aborted; no merge commit")
        return book

    ledger.transact(root, commands.operation_for(request + ":abort"),
                    canonical_json({"abort": str(case_id), "action": action}), change)
    prepared = next((p for p in case.preparations if p.action_id == action), None)
    if prepared is not None:
        ledger.unpin(root, _pin_token(prepared.request))
    facts = {"qualification": str(case_id), "action": action, "request_id": request,
             "phase": "abort", "git": {"exit_status": exit_status},
             "external_outcome": "aborted", "ledger_outcome": "merge_aborted",
             "advice": MERGE_ADVICE["merge_aborted"]}
    return _publish(ledger, root, body, "complete", lambda b: b, lambda b: facts), 0


__all__ = ["run_merge"]
