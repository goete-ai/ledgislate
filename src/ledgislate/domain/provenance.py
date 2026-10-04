"""Where evidence came from, recorded independently of the bytes it names.

Four origin classes are distinct, not ranks: a `manual_assertion` is a claim
someone made, an `imported_report` is material captured with the run,
candidate and epoch it declares, a `captured_execution` is a process the
explicit runner observed, and `derived` material was produced from other
evidence. A digest proves byte identity only. Caller input can never select
`captured_execution`: that origin needs an execution receipt issued by the
runner, and a verified receipt for an import adds a verification fact without
changing what the import is. Actor names supplied by a caller stay assertions.
"""

from dataclasses import dataclass

from .catalogue import EvidencePolicy
from .errors import InvalidRequest

ORIGINS = ("manual_assertion", "imported_report", "captured_execution", "derived")
Facts = tuple[tuple[str, str], ...]
_RUNNER = object()  # Issued only through `issue_execution_receipt`.


def _facts(value: object, label: str) -> Facts:
    if not isinstance(value, tuple) or any(
            not isinstance(pair, tuple) or len(pair) != 2
            or not all(isinstance(part, str) and part for part in pair) for pair in value):
        raise InvalidRequest(f"{label} must be an immutable tuple of nonblank string pairs")
    if len({pair[0] for pair in value}) != len(value):
        raise InvalidRequest(f"{label} contains a duplicate key")
    return tuple(sorted(value))


@dataclass(frozen=True, slots=True)
class ExecutionReceipt:
    """What the runner observed: the run, its candidate, epoch and facts."""

    run_id: str
    candidate_id: str
    epoch: int
    facts: Facts
    _issuer: object

    def __post_init__(self) -> None:
        if self._issuer is not _RUNNER:
            raise InvalidRequest("an execution receipt is issued only by the runner")
        for name in ("run_id", "candidate_id"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise InvalidRequest(f"execution receipt {name} must be nonblank")
        if type(self.epoch) is not int or self.epoch < 0:
            raise InvalidRequest("execution receipt epoch must be a nonnegative integer")
        object.__setattr__(self, "facts", _facts(self.facts, "execution facts"))


def issue_execution_receipt(run_id: str, candidate_id: str, epoch: int,
                            facts: Facts = ()) -> ExecutionReceipt:
    """For the execution service only (sequence 10): record an observed run.

    This is API discipline over trusted in-process code, not a sandbox; it
    keeps request decoding and ordinary callers from minting the origin.
    """
    return ExecutionReceipt(run_id, candidate_id, epoch, facts, _RUNNER)


@dataclass(frozen=True, slots=True)
class Origin:
    """Provenance of one attachment.

    `claimed_*` fields are what the material or caller declares; for an import
    they come from the report and are preserved verbatim. `attached_at` is when
    it was attached, which is never treated as when it ran. `verification`
    holds facts from an explicit trusted receipt verifier, if any.
    """

    kind: str
    actor: str | None = None
    claimed_run: str | None = None
    claimed_candidate: str | None = None
    claimed_epoch: int | None = None
    attached_at: str | None = None
    execution: ExecutionReceipt | None = None
    derived_from: tuple[str, ...] = ()
    verification: Facts = ()

    def __post_init__(self) -> None:
        if self.kind not in ORIGINS:
            raise InvalidRequest(f"unknown evidence origin: {self.kind!r}")
        for name in ("actor", "claimed_run", "claimed_candidate", "attached_at"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise InvalidRequest(f"{name} must be a nonblank string when present")
        if self.claimed_epoch is not None and (
                type(self.claimed_epoch) is not int or self.claimed_epoch < 0):
            raise InvalidRequest("claimed epoch must be a nonnegative integer")
        if self.kind == "captured_execution":
            if not isinstance(self.execution, ExecutionReceipt):
                raise InvalidRequest("captured execution needs a runner-issued execution receipt")
            self.execution.__post_init__()
            if (self.claimed_run, self.claimed_candidate, self.claimed_epoch) != (
                    self.execution.run_id, self.execution.candidate_id, self.execution.epoch):
                raise InvalidRequest("captured execution claims must equal its receipt")
        elif self.execution is not None:
            raise InvalidRequest("only captured execution carries an execution receipt")
        if (self.kind == "derived") != bool(self.derived_from):
            raise InvalidRequest("derived evidence, and only derived evidence, names its sources")
        if not isinstance(self.derived_from, tuple) or any(
                not isinstance(item, str) or not item for item in self.derived_from):
            raise InvalidRequest("derived sources are nonblank attachment IDs")
        object.__setattr__(self, "verification", _facts(self.verification, "verification facts"))


_REQUEST_FIELDS = frozenset({"kind", "actor", "run", "candidate", "epoch", "attached_at"})


def origin_from_request(value: object) -> Origin:
    """Decode caller-supplied provenance; execution can never be chosen here."""
    if type(value) is not dict or not value.keys() <= _REQUEST_FIELDS or "kind" not in value:
        raise InvalidRequest("provenance request has missing or unknown fields")
    if value["kind"] == "captured_execution":
        raise InvalidRequest("a request cannot label evidence as directly observed execution; "
                             "attach it as an imported report")
    if value["kind"] not in ("manual_assertion", "imported_report"):
        raise InvalidRequest(f"a request may supply manual_assertion or imported_report, "
                             f"not {value['kind']!r}")
    return Origin(value["kind"], value.get("actor"), value.get("run"), value.get("candidate"),
                  value.get("epoch"), value.get("attached_at"))


def import_report(report_claims: Facts, declared: Origin) -> Origin:
    """Combine what a report declares about itself with what the caller declares.

    The report's own run, candidate and epoch are preserved; a caller value
    that contradicts the report is refused rather than silently preferred.
    """
    if not isinstance(declared, Origin) or declared.kind != "imported_report":
        raise InvalidRequest("an import is declared with an imported_report origin")
    claims = dict(_facts(report_claims, "report claims"))
    merged = {}
    for field, key in (("claimed_run", "run"), ("claimed_candidate", "candidate"),
                       ("claimed_epoch", "epoch")):
        caller = getattr(declared, field)
        report = claims.get(key)
        if field == "claimed_epoch" and report is not None:
            if not report.isdigit():
                raise InvalidRequest("report epoch is not a nonnegative integer")
            report = int(report)
        if report is not None and caller is not None and report != caller:
            raise InvalidRequest(f"declared {key} {caller!r} contradicts the report's {report!r}")
        merged[field] = report if report is not None else caller
    return Origin("imported_report", declared.actor, merged["claimed_run"],
                  merged["claimed_candidate"], merged["claimed_epoch"], declared.attached_at,
                  verification=declared.verification)


def with_verification(origin: Origin, facts: Facts) -> Origin:
    """Add a trusted verifier's facts; the origin class is unchanged."""
    if not isinstance(origin, Origin):
        raise InvalidRequest("verification annotates an Origin")
    if origin.verification:
        raise InvalidRequest("this origin already carries verification facts")
    return Origin(origin.kind, origin.actor, origin.claimed_run, origin.claimed_candidate,
                  origin.claimed_epoch, origin.attached_at, origin.execution,
                  origin.derived_from, facts)


def admissible(policy: EvidencePolicy, evidence_kind: str, origin: Origin, *,
               candidate_id: str, epoch: int) -> tuple[bool, str]:
    """Decide whether evidence can satisfy a gate for this candidate and epoch.

    `accept` names evidence kinds. `execution` is satisfied only by a captured
    execution; message, file and directory evidence of any non-execution origin
    satisfies only a gate that accepts that kind. Evidence whose claimed or
    observed candidate or epoch differs, or is unknown, cannot satisfy it.
    """
    if not isinstance(policy, EvidencePolicy) or not isinstance(origin, Origin):
        raise InvalidRequest("admission needs an evidence policy and an origin")
    if evidence_kind not in ("message", "file", "directory"):
        raise InvalidRequest(f"unknown evidence kind: {evidence_kind!r}")
    accept = policy.accept
    if origin.kind == "captured_execution":
        satisfied = accept is None or "execution" in accept or evidence_kind in accept
    else:
        satisfied = accept is None or evidence_kind in accept
    if not satisfied:
        return False, (f"gate accepts {', '.join(accept)}; {origin.kind} {evidence_kind} "
                       "evidence does not satisfy it")
    if origin.kind in ("imported_report", "captured_execution"):
        if origin.claimed_candidate is None or origin.claimed_epoch is None:
            return False, "the report does not identify its candidate and epoch"
        if (origin.claimed_candidate, origin.claimed_epoch) != (candidate_id, epoch):
            return False, "the report belongs to a different candidate or epoch"
    return True, ""
