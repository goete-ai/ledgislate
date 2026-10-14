"""Generic test-report values and fail-closed validation, without I/O.

The expected inventory and shard allocation are issued with a ticket, not taken
on trust from the report being checked. A report is a final manifest plus complete
shard documents. Manifest digests identify canonical JSON shard values; the
attachment separately retains the digest of the exact imported bytes. Neither
kind of digest authenticates a reporter or proves that its assertions are true.
"""

from dataclasses import dataclass
import json

from .errors import InvalidRequest
from .identity import canonical_json, digest_value, parse_digest

FORMAT = "ledgislate.test-report"
VERSION = 1
MAX_BYTES = 8 * 1024 * 1024
MAX_CASES = 100_000
MAX_SHARDS = 1024
OUTCOMES = ("passed", "failed", "error", "skipped", "not_run", "interrupted")


def _text(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 4096:
        raise InvalidRequest(f"{label} must be nonblank text of at most 4096 characters")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise InvalidRequest(f"{label} must be valid Unicode") from None


def _flag(value: object, label: str) -> None:
    if type(value) is not bool:
        raise InvalidRequest(f"{label} must be a boolean")


def _names(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{label} must be an immutable tuple")
    for item in value:
        _text(item, label)
    if len(set(value)) != len(value):
        raise InvalidRequest(f"duplicate {label}")
    return tuple(sorted(value))


@dataclass(frozen=True, slots=True, order=True)
class TestInstance:
    """An exact case identity in an exact matrix row; neither is normalized."""

    row: str
    case: str

    def __post_init__(self) -> None:
        _text(self.row, "test matrix row")
        _text(self.case, "test case ID")

    def document(self) -> list[str]:
        return [self.row, self.case]


def _instances(value: object, label: str) -> tuple[TestInstance, ...]:
    if not isinstance(value, tuple) or len(value) > MAX_CASES or any(
            not isinstance(item, TestInstance) for item in value):
        raise InvalidRequest(f"{label} must be an immutable tuple of at most {MAX_CASES} test instances")
    if len(set(value)) != len(value):
        raise InvalidRequest(f"duplicate IDs in {label}")
    return tuple(sorted(value))


@dataclass(frozen=True, slots=True)
class ReportPolicy:
    no_skips: bool = True
    complete_inventory: bool = True
    required_rows: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _flag(self.no_skips, "report no_skips")
        _flag(self.complete_inventory, "report complete_inventory")
        object.__setattr__(self, "required_rows", _names(self.required_rows, "required matrix rows"))

    def document(self) -> dict:
        return {"no_skips": self.no_skips, "complete_inventory": self.complete_inventory,
                "required_rows": list(self.required_rows)}

    @property
    def digest(self) -> str:
        return str(digest_value(["ledgislate.report-policy.v1", self.document()]))


@dataclass(frozen=True, slots=True)
class ShardPlan:
    id: str
    expected: tuple[TestInstance, ...]

    def __post_init__(self) -> None:
        _text(self.id, "shard ID")
        object.__setattr__(self, "expected", _instances(self.expected, "expected cases"))

    def document(self) -> dict:
        return {"id": self.id, "expected": [item.document() for item in self.expected]}


@dataclass(frozen=True, slots=True)
class ReportPlan:
    """Independent expected inventory, frozen before an imported/local run.

    For the built-in runner, run_id is the string form of its ticket ID. External
    runners use their original run ID. A new run/attempt needs a new ticket and
    plan; shard retries cannot silently replace an earlier outcome in a merge.
    """

    run_id: str
    shards: tuple[ShardPlan, ...]
    inventory_complete: bool = True

    def __post_init__(self) -> None:
        _text(self.run_id, "planned run ID")
        _flag(self.inventory_complete, "planned inventory completeness")
        if not isinstance(self.shards, tuple) or len(self.shards) > MAX_SHARDS or any(
                not isinstance(item, ShardPlan) for item in self.shards):
            raise InvalidRequest(f"planned shards must be a tuple of at most {MAX_SHARDS} ShardPlan values")
        if len({item.id for item in self.shards}) != len(self.shards):
            raise InvalidRequest("duplicate planned shard IDs")
        _instances(tuple(case for shard in self.shards for case in shard.expected), "planned cases")
        object.__setattr__(self, "shards", tuple(sorted(self.shards, key=lambda item: item.id)))

    def document(self) -> dict:
        return {"run_id": self.run_id, "inventory_complete": self.inventory_complete,
                "shards": [item.document() for item in self.shards]}

    @property
    def digest(self) -> str:
        return str(digest_value(["ledgislate.report-plan.v1", self.document()]))


@dataclass(frozen=True, slots=True)
class ReportBinding:
    ticket: str
    run: str
    qualification: str
    candidate: str
    gate: str
    epoch: int
    contract: str
    inputs: str
    plan: str

    def __post_init__(self) -> None:
        for name in ("ticket", "run", "qualification", "candidate", "gate", "contract"):
            _text(getattr(self, name), f"report {name}")
        if type(self.epoch) is not int or self.epoch < 0:
            raise InvalidRequest("report epoch must be a nonnegative integer")
        for value in (self.inputs, self.plan):
            parse_digest(value)

    def document(self) -> dict:
        return {name: getattr(self, name) for name in (
            "ticket", "run", "qualification", "candidate", "gate", "epoch", "contract", "inputs", "plan")}


@dataclass(frozen=True, slots=True)
class TestOutcome:
    instance: TestInstance
    outcome: str
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.instance, TestInstance):
            raise InvalidRequest("a case outcome names a test instance")
        if not isinstance(self.outcome, str) or self.outcome not in OUTCOMES:
            raise InvalidRequest("unknown test outcome")
        if not isinstance(self.reason, str):
            raise InvalidRequest("test outcome reason must be text")
        if self.reason:
            _text(self.reason, "test outcome reason")

    def document(self) -> dict:
        return {"instance": self.instance.document(), "outcome": self.outcome, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class ReportShard:
    id: str
    binding: ReportBinding
    expected: tuple[TestInstance, ...]
    discovered: tuple[TestInstance, ...]
    executed: tuple[TestInstance, ...]
    outcomes: tuple[TestOutcome, ...]
    inventory_complete: bool
    complete: bool
    exit_status: int | None

    def __post_init__(self) -> None:
        _text(self.id, "report shard ID")
        if not isinstance(self.binding, ReportBinding):
            raise InvalidRequest("a shard retains its original report binding")
        for name in ("expected", "discovered", "executed"):
            object.__setattr__(self, name, _instances(getattr(self, name), name))
        if not isinstance(self.outcomes, tuple) or len(self.outcomes) > MAX_CASES or any(
                not isinstance(item, TestOutcome) for item in self.outcomes):
            raise InvalidRequest("shard outcomes must be a bounded immutable tuple of TestOutcome")
        _instances(tuple(item.instance for item in self.outcomes), "case outcomes")
        object.__setattr__(self, "outcomes", tuple(sorted(self.outcomes, key=lambda item: item.instance)))
        _flag(self.inventory_complete, "shard inventory completeness")
        _flag(self.complete, "shard report completeness")
        if self.exit_status is not None and type(self.exit_status) is not int:
            raise InvalidRequest("shard exit_status must be an integer or null")

    def document(self) -> dict:
        return {"id": self.id, "binding": self.binding.document(),
                "expected": [item.document() for item in self.expected],
                "discovered": [item.document() for item in self.discovered],
                "executed": [item.document() for item in self.executed],
                "outcomes": [item.document() for item in self.outcomes],
                "inventory_complete": self.inventory_complete, "complete": self.complete,
                "exit_status": self.exit_status}


@dataclass(frozen=True, slots=True)
class ReportCheck:
    """A policy validation, not a selected result or an execution observation."""

    status: str
    reasons: tuple[str, ...]
    binding: ReportBinding | None = None
    shards: tuple[ReportShard, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in ("valid", "invalid", "unsupported"):
            raise InvalidRequest("unknown structured report validation status")
        object.__setattr__(self, "reasons", _names(self.reasons, "report validation reasons"))
        if (self.status == "valid") == bool(self.reasons):
            raise InvalidRequest("valid reports have no failures; other statuses need reasons")
        if self.binding is not None and not isinstance(self.binding, ReportBinding):
            raise InvalidRequest("a checked report retains its original binding")
        if not isinstance(self.shards, tuple) or any(not isinstance(s, ReportShard) for s in self.shards):
            raise InvalidRequest("a report check retains immutable shard observations")
        if self.status == "valid" and (self.binding is None or not self.shards):
            raise InvalidRequest("a valid report needs its binding and shards")


@dataclass(frozen=True, slots=True)
class ReportProof:
    """Admitted validation reference carried by a result through pure evaluation.

    Issued by the shared result operation from a recorded validation, never from
    caller JSON. Like projections, this is an admitted domain fact, not a Python
    security boundary. Durable readers rebuild it only from verified case bytes.
    """

    validation: str
    report_digest: str
    policy_digest: str
    binding: ReportBinding

    def __post_init__(self) -> None:
        for value in (self.validation, self.report_digest, self.policy_digest):
            parse_digest(value)
        if not isinstance(self.binding, ReportBinding):
            raise InvalidRequest("report proof needs the original binding")


def _object(value: object, fields: set[str], label: str) -> dict:
    if type(value) is not dict or value.keys() != fields:
        raise InvalidRequest(f"{label} has missing or unknown fields")
    return value


def _list(value: object, label: str, limit: int = MAX_CASES) -> list:
    if type(value) is not list or len(value) > limit:
        raise InvalidRequest(f"{label} must be a list of at most {limit} entries")
    return value


def _instance(value: object) -> TestInstance:
    if type(value) is not list or len(value) != 2:
        raise InvalidRequest("a test instance must be [matrix-row, case-ID]")
    return TestInstance(*value)


def _binding(value: object) -> ReportBinding:
    return ReportBinding(**_object(value, {
        "ticket", "run", "qualification", "candidate", "gate", "epoch", "contract", "inputs", "plan"},
        "report binding"))


def _shard(value: object) -> ReportShard:
    data = _object(value, {"id", "binding", "expected", "discovered", "executed", "outcomes",
                           "inventory_complete", "complete", "exit_status"}, "report shard")
    outcomes = []
    for raw in _list(data["outcomes"], "outcomes"):
        item = _object(raw, {"instance", "outcome", "reason"}, "case outcome")
        outcomes.append(TestOutcome(_instance(item["instance"]), item["outcome"], item["reason"]))
    return ReportShard(data["id"], _binding(data["binding"]),
                       *(tuple(_instance(item) for item in _list(data[name], name))
                         for name in ("expected", "discovered", "executed")),
                       tuple(outcomes), data["inventory_complete"], data["complete"], data["exit_status"])


def _pairs(items):
    value = {}
    for key, item in items:
        if key in value:
            raise InvalidRequest("duplicate JSON object key in report")
        value[key] = item
    return value


def _constant(value):
    raise InvalidRequest("non-finite JSON number in report")


def report_document(binding: ReportBinding, shards: tuple[ReportShard, ...], *, complete: bool = True) -> dict:
    """Serialize already attributed shards; this never rebinds or deduplicates them."""
    _flag(complete, "report completeness")
    documents = [shard.document() for shard in shards]
    return {"format": FORMAT, "schema_version": VERSION,
            "manifest": {"binding": binding.document(), "complete": complete,
                         "shards": [{"id": item["id"], "digest": str(digest_value(item))}
                                    for item in documents]}, "shards": documents}


def check_report(data: bytes, *, plan: ReportPlan | None, binding: ReportBinding | None,
                 policy: ReportPolicy) -> ReportCheck:
    """Validate structure, original identities, shard integrity and required work.

    Malformed/unsupported bytes produce explicit nonpassing records and remain
    attachable. Limits are refusals, never truncated successful validations.
    The final manifest must enumerate all planned shards, each with its original
    ticket/run binding. A shard cannot certify another shard's missing work.
    """
    if not isinstance(data, bytes) or not isinstance(policy, ReportPolicy):
        raise InvalidRequest("report validation needs exact bytes and a ReportPolicy")
    if len(data) > MAX_BYTES:
        return ReportCheck("invalid", ("report exceeds the 8 MiB validation limit",))
    original = None
    shards = ()
    try:
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
        if type(raw) is not dict or raw.get("format") != FORMAT:
            return ReportCheck("unsupported", ("unsupported report format; attachment only",))
        if type(raw.get("schema_version")) is not int or raw["schema_version"] != VERSION:
            return ReportCheck("unsupported", ("unsupported report version; attachment only",))
        _object(raw, {"format", "schema_version", "manifest", "shards"}, "report")
        manifest = _object(raw["manifest"], {"binding", "complete", "shards"}, "report manifest")
        original = _binding(manifest["binding"])
        _flag(manifest["complete"], "manifest completeness")
        entries = _list(manifest["shards"], "manifest shards", MAX_SHARDS)
        digests = {}
        for entry in entries:
            _object(entry, {"id", "digest"}, "manifest shard")
            _text(entry["id"], "manifest shard ID")
            parse_digest(entry["digest"])
            if entry["id"] in digests:
                raise InvalidRequest("duplicate manifest shard ID")
            digests[entry["id"]] = entry["digest"]
        raw_shards = _list(raw["shards"], "report shards", MAX_SHARDS)
        shards = tuple(_shard(item) for item in raw_shards)
        if len({s.id for s in shards}) != len(shards):
            raise InvalidRequest("duplicate report shard ID")
        if len(set(digests) ^ {s.id for s in shards}):
            raise InvalidRequest("manifest and supplied shard identities differ")
        for item, shard in zip(raw_shards, shards):
            if str(digest_value(item)) != digests[shard.id]:
                raise InvalidRequest("corrupted shard manifest digest")
        # Admit canonical JSON types throughout, including unused numeric fields.
        canonical_json(raw)
        for name in ("expected", "discovered", "executed"):
            _instances(tuple(i for s in shards for i in getattr(s, name)), f"merged {name}")
        _instances(tuple(o.instance for s in shards for o in s.outcomes), "merged outcomes")
    except (InvalidRequest, UnicodeError, ValueError, TypeError, RecursionError) as error:
        # Diagnostics deliberately do not echo raw payloads or arbitrary keys.
        message = str(error) if isinstance(error, InvalidRequest) else "malformed or truncated report JSON"
        return ReportCheck("invalid", (message[:4096],), original)

    reasons = set()
    if plan is None or binding is None:
        reasons.add("expected inventory was not bound before execution")
    else:
        if original != binding:
            reasons.add("report binding differs from the original ticket/run/candidate/inputs/plan")
        if plan.digest != original.plan:
            reasons.add("report expected-plan digest differs from the issued plan")
        planned = {s.id: s.expected for s in plan.shards}
        if set(planned) != {s.id for s in shards}:
            reasons.add("missing or unexpected planned shards")
        for shard in shards:
            if shard.expected != planned.get(shard.id):
                reasons.add("shard expected inventory differs from the issued plan")
        if policy.complete_inventory and not plan.inventory_complete:
            reasons.add("issued expected inventory is incomplete")
    if not manifest["complete"]:
        reasons.add("report manifest is truncated or unfinished")
    expected = {i for s in shards for i in s.expected}
    executed = {i for s in shards for i in s.executed}
    if not expected:
        reasons.add("zero expected test cases")
    if not executed:
        reasons.add("zero executed test cases")
    if not any(o.outcome == "passed" and o.instance in s.executed for s in shards for o in s.outcomes):
        reasons.add("zero passing executed test cases")
    for row in policy.required_rows:
        if not any(i.row == row for i in expected):
            reasons.add("a required matrix row has no expected cases")
        if not any(i.row == row for i in executed):
            reasons.add("a required matrix row has no executed cases")
    for shard in shards:
        if shard.binding != original:
            reasons.add("merged shard belongs to another original binding")
        if not shard.complete:
            reasons.add("a report shard is truncated or unfinished")
        if shard.exit_status != 0:
            reasons.add("a shard did not report exit zero")
        if policy.complete_inventory and not shard.inventory_complete:
            reasons.add("a shard discovery inventory is incomplete")
        expected, discovered, executed = map(set, (shard.expected, shard.discovered, shard.executed))
        outcomes = {o.instance: o.outcome for o in shard.outcomes}
        if not expected <= discovered:
            reasons.add("missing expected cases in discovery")
        if policy.complete_inventory and expected != discovered:
            reasons.add("discovery does not match the complete expected inventory")
        if set(outcomes) != discovered:
            reasons.add("missing or unexpected case outcomes")
        if not executed <= discovered:
            reasons.add("executed cases were not discovered")
        if any(i not in executed and outcome != "skipped" for i, outcome in outcomes.items()):
            reasons.add("a non-skipped outcome lacks execution")
        if any(outcomes.get(i) not in ("passed", "failed", "error", "interrupted", "skipped") for i in executed):
            reasons.add("an executed case has no consistent terminal outcome")
        for instance, outcome in outcomes.items():
            if outcome not in ("passed", "skipped"):
                reasons.add("failing, interrupted or not-run case outcomes")
            if outcome == "skipped" and (policy.no_skips or instance.row in policy.required_rows):
                reasons.add("skipped required cases")
    return ReportCheck("invalid" if reasons else "valid", tuple(sorted(reasons)), original, shards)
