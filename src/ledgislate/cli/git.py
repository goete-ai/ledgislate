"""`ledgislate git commit`: one real Git commit wrapped in one durable action (12.02).

The wrapper composes the existing operations rather than adding a shadow action
ledger: `action prepare` freezes the exact invocation, Git runs with no ledger
lock held, then `action observe`/`finalize` record what actually happened.
Around Git, two publications under the wrapper's request ID make a retry safe:

- `launch` is published *before* Git starts. Without it, Git never ran for this
  request; with it, Git is never started again for this request.
- `exit` keeps Git's exit status, so a crash after a failed Git can still be
  recorded as a verified abort rather than an unknown outcome.

A final `complete` receipt replays exactly. Until it exists, a retry settles
from durable facts and the prepared ref: a matching commit is observed and
finalized; nothing is committed twice. Git's own output goes to stderr
untouched; stdout carries only the machine receipt.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import replace

from ledgislate.domain.action_states import ActionRecord, record_observation
from ledgislate.domain.errors import Conflict, InvalidRequest, LedgislateError
from ledgislate.domain.identity import TypedID, canonical_json
from ledgislate.domain.preparations import cancel as cancel_preparation, find
from ledgislate.services import commit_capture
from ledgislate.services.execution import _body, _found, _publish

from . import commands
from .commands import (_case_id, _case_options, _parser, _pin_token, _record_of, _request,
                       _with_case, state_root)

DEFAULT_TTL = commands.DEFAULT_TTL
# Hooks run by this Git inherit these names; they identify the outer action so a
# cooperating hook can re-enter the ledger (no lock is held) and observe it.
HANDOFF = ("LEDGISLATE_STATE_ROOT", "LEDGISLATE_QUALIFICATION", "LEDGISLATE_ACTION",
           "LEDGISLATE_REQUEST_ID", "LEDGISLATE_REPOSITORY", "LEDGISLATE_WRAPPER_PID")
GUARD = "LEDGISLATE_GIT_WRAPPER"

ADVICE = {
    "finalized": "nothing to do: the commit is verified and the action is finalized",
    "aborted": "Git failed and produced no commit; fix the cause and run the wrapper "
               "again with a new request ID",
    "observed-unqualified": "do not commit again; the commit exists but does not match "
                            "the qualified candidate and cannot consume it",
    "unresolved": "do not commit again; inspect with 'action diagnose' and reconcile",
    "pending": "do not run git commit again; repeat this exact request to finish the "
               "ledger accounting, or run 'action reconcile'",
    "not_launched": "Git was not run; the preparation is no longer valid, so qualify "
                    "the current candidate and use a new request ID",
}


def run_git(argv: list[str], ledger) -> tuple[dict, int]:
    if argv and argv[0] == "merge":
        from .merge import run_merge
        return run_merge(argv[1:], ledger)
    if not argv or argv[0] != "commit":
        raise InvalidRequest("use 'git commit [options] -- GIT-COMMIT-ARGUMENTS' or 'git merge'")
    argv = argv[1:]
    options, git_args = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) \
        if "--" in argv else (argv, None)
    parser = _parser("git commit")
    _case_options(parser)
    parser.add_argument("--action")
    parser.add_argument("--request-id")
    parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)
    args = parser.parse_args(options)
    if git_args is None:
        raise InvalidRequest("give the exact 'git commit' arguments after '--' (possibly none)")
    if os.environ.get(GUARD):
        raise InvalidRequest("refusing a nested 'ledgislate git commit' inside a Git hook of "
                             "another wrapped commit; observe the outer action instead")
    if args.repository is None or not os.path.isabs(args.repository):
        raise InvalidRequest("git commit runs in the absolute --repository directory")
    if args.index is not None and not os.path.isabs(args.index):
        raise InvalidRequest("--index is an absolute path")
    if args.ttl <= 0:
        raise InvalidRequest("--ttl is a positive number of seconds")
    if args.action is not None and not args.action.strip():
        raise InvalidRequest("--action is nonblank")
    document = json.dumps(git_args)
    commit_capture.arguments(document)  # Same argv grammar as capture, before anything else.
    state = state_root(args.state_root)
    root = ledger.admit_root(state)
    book = ledger.load_cases(root)
    request = _request(args, ledger)
    case_id = _prepared_case(args, ledger, root, book, request) or _case_id(args, ledger,
                                                                         root, book)
    case = book.get(case_id)
    kinds = {case.qualification.population.action if case.qualification.population else None,
             case.candidates[-1].kind if case.candidates else None}
    if kinds != {"git.commit"}:
        # Refuse before preparing: any other action kind cannot be verified as
        # the outcome of the Git commit this wrapper would run.
        raise InvalidRequest("the wrapper performs only git.commit; this case qualifies "
                             + ", ".join(sorted(str(k) for k in kinds)))
    action = args.action or "git-commit-" + hashlib.sha256(
        canonical_json(["ledgislate.git-commit.v1", request])).hexdigest()[:24]
    body = _body("git.commit", request, qualification=str(case_id), action=action,
                 repository=args.repository, index=args.index, argv=git_args, ttl=args.ttl)
    wrapper = _Wrapper(ledger, root, state, case_id, action, request, body, args, document)
    return wrapper.run()


def _prepared_case(args, ledger, root, book, request):
    """On retry, the case this request already prepared, even once finalized.

    Finalization closes and unselects the case, so the repository's current
    case can no longer name it; the exact prepare request still does.
    """
    if args.qualification is not None or args.request_id is None:
        return None
    holders = [c.id for c in book.history(commands.context_of(args, ledger, root), archived=True)
               if any(p.request == request + ":prepare" for p in c.preparations)]
    return holders[0] if len(holders) == 1 else None


class _Wrapper:
    def __init__(self, ledger, root, state, case_id, action, request, body, args, document):
        self.ledger, self.root, self.state = ledger, root, state
        self.case_id, self.action, self.request, self.body = case_id, action, request, body
        self.args, self.document = args, document
        self.git_args = json.loads(body)["argv"]

    # -- the composed public commands, each with a derived exact request ID ----

    def _common(self) -> list[str]:
        common = ["--state-root", self.state, "--qualification", str(self.case_id),
                  "--repository", self.args.repository, "--action", self.action]
        return common + (["--index", self.args.index] if self.args.index else [])

    def _prepare_request(self) -> str:
        return self.request + ":prepare"

    def _prepare(self) -> None:
        commands.run_preparation("prepare", [*self._common(), "--commit-args", self.document,
                                             "--ttl", str(self.args.ttl),
                                             "--request-id", self._prepare_request()],
                                 self.ledger)

    def _verify(self) -> list[str]:
        result, _ = commands.run_preparation("verify", [*self._common(), "--commit-args",
                                                        self.document], self.ledger)
        return result["problems"]

    def _observe(self, commit: str) -> dict:
        result, _ = commands.run_observation("observe", [*self._common(), "--commit", commit,
                                                         "--request-id",
                                                         self.request + ":observe"],
                                             self.ledger)
        return result

    def _finalize(self) -> dict:
        result, _ = commands.run_observation("finalize", [*self._common(), "--request-id",
                                                          self.request + ":finalize"],
                                             self.ledger)
        return result

    # -- phases ---------------------------------------------------------------

    def run(self) -> tuple[dict, int]:
        completed = _found(self.ledger, self.root, self.body, "complete")
        if completed is not None:
            return completed, 0 if completed["ledger_outcome"] == "finalized" else 1
        launched = _found(self.ledger, self.root, self.body, "launch")
        if launched is None:
            refused = self._ensure_prepared()
            if refused is not None:
                return refused
            launched = _publish(self.ledger, self.root, self.body, "launch", lambda b: b,
                                lambda b: {"phase": "launched", "action": self.action,
                                           "qualification": str(self.case_id)})
            exit_facts = self._launch()
        else:
            exit_facts = _found(self.ledger, self.root, self.body, "exit")
            exit_facts = None if exit_facts is None else {
                k: v for k, v in exit_facts.items()
                if k not in ("schema", "workflow", "request_id", "phase", "publication")}
        return self._settle(exit_facts)

    def _ensure_prepared(self):
        case = self.ledger.load_cases(self.root).get(self.case_id)
        existing = next((p for p in case.preparations if p.action_id == self.action), None)
        if existing is None:
            self._prepare()  # Refusals (not ready, unsupported argv) stop here: Git never ran.
            existing = find(self.ledger.load_cases(self.root).get(self.case_id), self.action)
        elif existing.request != self._prepare_request():
            raise Conflict(f"action {self.action} was prepared by another request; "
                           "use a new --action or request ID")
        # Last check before launch, also right after preparing: a reset, policy
        # change, moved ref or drifted index/source since capture refuses here,
        # while Git can still be withheld. A race after this point is observed.
        problems = self._verify() if existing.state == "active" else [existing.state]
        if not problems:
            return None
        if existing.state == "active":
            self.ledger.transact(self.root, commands.operation_for(self.request + ":cancel"),
                canonical_json({"cancel": str(self.case_id), "action": self.action,
                                "reason": "wrapper preflight"}),
                lambda book: cancel_preparation(book, self.case_id, self.action,
                                                "git commit wrapper preflight: "
                                                + ", ".join(problems)))
            self.ledger.unpin(self.root, _pin_token(existing.request))
        return self._complete(external="not_run", ledger_outcome="not_launched",
                              exit_facts=None, problems=problems), 1

    def _executable(self) -> str:
        case = self.ledger.load_cases(self.root).get(self.case_id)
        preparation = find(case, self.action)
        candidate = next(c for c in reversed(case.candidates)
                         if str(c.content_id) == preparation.candidate_content)
        # The same executable that captured and qualified the invocation.
        return dict(candidate.provenance.facts).get("git") or "git"

    def _command(self, git: str) -> list[str]:
        return [git, "commit", *self.git_args]

    def _before_settle(self, exit_facts):
        """A subclass may settle a stopped operation itself; None continues."""
        return None

    def _launch(self) -> dict:
        git = self._executable()
        environment = dict(os.environ)
        environment.update(zip(HANDOFF, (os.path.abspath(self.state), str(self.case_id),
                                         self.action, self.request, self.args.repository,
                                         str(os.getpid()))))
        environment[GUARD] = "1"
        if self.args.index is not None:
            environment["GIT_INDEX_FILE"] = self.args.index
        interrupted = False
        try:
            # Standard input and error stay the caller's (editors, prompts, Git's
            # messages); Git's stdout joins stderr so stdout is only the receipt.
            process = subprocess.Popen(self._command(git),
                                       cwd=self.args.repository, env=environment, stdout=2)
        except OSError as error:
            facts = {"exit_status": None, "signal": None, "interrupted": False,
                     "launch_error": f"{type(error).__name__}: {error}"}
        else:
            while True:
                try:
                    returncode = process.wait()
                    break
                except KeyboardInterrupt:  # The terminal signals Git too; wait for its end.
                    interrupted = True
            facts = {"exit_status": returncode if returncode >= 0 else None,
                     "signal": -returncode if returncode < 0 else None,
                     "interrupted": interrupted}
        try:
            _publish(self.ledger, self.root, self.body, "exit", lambda b: b,
                     lambda b: {"phase": "exited", **facts})
        except LedgislateError:
            pass  # Git has run; settling reports the ledger failure as pending accounting.
        return facts

    def _settle(self, exit_facts: dict | None) -> tuple[dict, int]:
        """Record the verified outcome; never run Git again for this request."""
        stopped = self._before_settle(exit_facts)
        if stopped is not None:
            return stopped
        try:
            case = self.ledger.load_cases(self.root).get(self.case_id)
            preparation = find(case, self.action)
            record = _record_of(case, self.action)
            if record is not None and record.state in ("finalized", "aborted"):
                return self._finish(exit_facts, record.state, record)
            if record is not None and dict(record.observations).get(
                    self._outcome(exit_facts) if exit_facts else "") == "unresolved":
                return self._finish(exit_facts, "unresolved", record,
                                    observed={"reasons": ["ref_moved_after_git_failure"]})
            adapter = self.ledger.action_adapter(preparation.intent.kind)
            prepared = next((c for c in reversed(case.candidates)
                             if str(c.content_id) == preparation.candidate_content), None)
            current = adapter.verify(preparation.intent, prepared,
                                     {"repository": self.args.repository}, None,
                                     explicit=False)
            failed = exit_facts is not None and exit_facts["exit_status"] != 0
            if failed and current.status != "not_performed":
                # Git failed, yet the ref moved: another writer's commit is there.
                # It is not this action's outcome and is never observed as one.
                self._unresolved(preparation, exit_facts)
                return self._finish(exit_facts, "unresolved", None,
                                    observed={"reasons": ["ref_moved_after_git_failure"]})
            if current.status == "not_performed":
                if exit_facts is None:  # Launched, crashed before its exit was recorded.
                    return self._pending(exit_facts, None, "git_exit_unknown_no_commit")
                if exit_facts["exit_status"] == 0:
                    return self._pending(exit_facts, None, "git_succeeded_without_commit")
                self._abort(preparation, exit_facts)
                return self._finish(exit_facts, "aborted", None)
            if current.status != "present":
                return self._pending(exit_facts, None, current.reason)
            observed = self._observe(current.outcome)
            if observed["state"] == "observed":
                final = self._finalize()
                return self._finish(exit_facts, final["state"], None, final=final)
            return self._finish(exit_facts, observed["state"], None, observed=observed)
        except LedgislateError as error:
            return self._pending(exit_facts, error, None)

    @staticmethod
    def _outcome(exit_facts) -> str:
        status = exit_facts["exit_status"]
        return (f"git-exit:{status}" if status is not None else
                f"git-signal:{exit_facts['signal']}" if exit_facts["signal"] else
                "git-not-launched")

    def _unresolved(self, preparation, exit_facts) -> None:
        outcome = self._outcome(exit_facts)

        def change(book):
            case = book.get(self.case_id)
            known = _record_of(case, self.action)
            record = record_observation(known or ActionRecord(preparation.intent), outcome,
                                        "unresolved")
            actions = tuple(record if r is known else r for r in case.actions)
            return _with_case(book, replace(case, actions=actions + (() if known else
                                                                     (record,))))

        self.ledger.transact(self.root, commands.operation_for(self.request + ":unresolved"),
                             canonical_json({"unresolved": str(self.case_id),
                                             "action": self.action, "outcome": outcome}), change)

    def _abort(self, preparation, exit_facts) -> None:
        outcome = self._outcome(exit_facts)

        def change(book):
            case = book.get(self.case_id)
            known = _record_of(case, self.action)
            aborted = record_observation(known or ActionRecord(preparation.intent), outcome,
                                         "aborted")
            actions = tuple(aborted if r is known else r for r in case.actions)
            book = _with_case(book, replace(case, actions=actions + (() if known else
                                                                     (aborted,))))
            if find(book.get(self.case_id), self.action).state == "active":
                book = cancel_preparation(book, self.case_id, self.action,
                                          f"git commit failed ({outcome}); no commit was made")
            return book

        # Verified first: the prepared ref still names the prepared HEAD.
        self.ledger.transact(self.root, commands.operation_for(self.request + ":abort"),
                             canonical_json({"abort": str(self.case_id), "action": self.action,
                                             "outcome": outcome}), change)
        self.ledger.unpin(self.root, _pin_token(preparation.request))

    # -- receipts ---------------------------------------------------------------

    def _finish(self, exit_facts, state, record, *, final=None, observed=None):
        case = self.ledger.load_cases(self.root).get(self.case_id)
        record = _record_of(case, self.action)
        result = None if record is None or record.result is None else dict(record.result.facts)
        failed = exit_facts is not None and exit_facts["exit_status"] != 0
        external = ("failed" if state == "aborted" or (failed and result is None) else
                    "succeeded" if result is not None else "unknown")
        receipt = self._complete(
            external=external, ledger_outcome=state, exit_facts=exit_facts,
            commit=result.get("commit") if result else None,
            rewrite=commands.rewrite_of(record) if record is not None else None,
            reasons=list((observed or {}).get("reasons", ())),
            already_finalized=bool((final or {}).get("already_finalized")),
            case_state=case.state)
        return receipt, 0 if state == "finalized" else 1

    def _complete(self, *, external, ledger_outcome, exit_facts, problems=(), commit=None,
                  reasons=(), already_finalized=False, case_state=None, rewrite=None):
        facts = self._facts(external, ledger_outcome, exit_facts, commit=commit,
                            problems=problems, reasons=reasons,
                            already_finalized=already_finalized, case_state=case_state)
        facts["rewrite"] = rewrite
        return _publish(self.ledger, self.root, self.body, "complete", lambda b: b,
                        lambda b: facts)

    def _pending(self, exit_facts, error, reason):
        """External facts are known or uncertain; the ledger has not settled them yet.

        No final receipt is published, so repeating the exact request resumes
        here (without running Git) once the cause is fixed or the outcome visible.
        """
        record = None
        try:
            record = _record_of(self.ledger.load_cases(self.root).get(self.case_id),
                                self.action)
        except LedgislateError:
            pass
        result = None if record is None or record.result is None else dict(record.result.facts)
        failed = exit_facts is not None and exit_facts["exit_status"] not in (None, 0)
        external = "succeeded" if result is not None else "failed" if failed else "unknown"
        facts = self._facts(external, "pending", exit_facts,
                            commit=result.get("commit") if result else None,
                            reasons=[reason] if reason else [],
                            state=record.state if record is not None else "prepared")
        if error is not None:
            facts["ledger_error"] = {"code": error.code, "message": error.message}
        return facts, 1

    def _facts(self, external, ledger_outcome, exit_facts, *, commit=None, problems=(),
               reasons=(), already_finalized=False, case_state=None, state=None):
        return {"qualification": str(self.case_id), "action": self.action,
                "request_id": self.request, "repository": self.args.repository,
                "index": self.args.index, "argv": list(self.git_args),
                "git": None if exit_facts is None else dict(exit_facts),
                "external_outcome": external, "ledger_outcome": ledger_outcome,
                "state": state or ledger_outcome, "commit": commit,
                "problems": list(problems), "reasons": list(reasons),
                "already_finalized": already_finalized, "case_state": case_state,
                "rewrite": None,
                "advice": ADVICE[ledger_outcome]}


__all__ = ["GUARD", "HANDOFF", "run_git"]
