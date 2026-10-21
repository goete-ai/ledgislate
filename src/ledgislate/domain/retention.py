"""Retention policy classes, ordered stages and clock-explicit evaluation (16.01).

Retention governs how stored evidence is represented over time; it never
changes whether a result is valid for its inputs. A policy is an explicit
snapshot (with a digest identity) of named classes, each an ordered list of
stages. Every stage's kind is fixed by its operation, so a configuration
cannot present lossy summarization as compression:

- `lossless-pack` is `lossless` (bytes stay exactly recoverable);
- `retain-declared-derivatives` is `lossy-derivative` (new derived objects);
- `delete-payloads` is `payload-deletion` (bytes become unavailable).

Stages are strictly ordered by age and never become less lossy. Age is
measured from the latest applicable closure or use of every reference, in
UTC seconds, against a clock the caller injects; nothing here reads a clock,
the filesystem or a ledger. Evaluation is pure and only reports what is due:
applying a stage is explicit maintenance (16.03-16.06), so changing a policy
or reading anything never deletes evidence.

Conservative rules: an open (or reopened) case, an explicit pin or any other
supplied hold blocks lossy and deleting stages; a reference whose time is
after `now` (clock rollback or skew) makes eligibility uncertain, which
blocks every stage; and when references belong to classes with different
schedules, the least lossy due stage wins. A class the policy does not define
keeps original representations.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from .errors import InvalidRequest
from .identity import canonical_json, digest_bytes

SCHEMA = 1
DAY = 86400
KINDS = ("original", "lossless", "lossy-derivative", "payload-deletion")
OPERATIONS = {"lossless-pack": "lossless",
              "retain-declared-derivatives": "lossy-derivative",
              "delete-payloads": "payload-deletion"}
DEFAULT_CLASS = "default"
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")


def rank(kind: str) -> int:
    return KINDS.index(kind)


@dataclass(frozen=True, slots=True)
class Stage:
    after_days: int
    operation: str

    def __post_init__(self) -> None:
        if type(self.after_days) is not int or not 0 <= self.after_days <= 36500:
            raise InvalidRequest("a retention stage's after_days is a whole number of days "
                                 "from 0 to 36500")
        if self.operation not in OPERATIONS:
            raise InvalidRequest(f"unknown retention operation {self.operation!r}; use "
                                 + ", ".join(OPERATIONS))

    @property
    def kind(self) -> str:
        return OPERATIONS[self.operation]


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """An explicit retention snapshot: classes of ordered stages."""

    classes: tuple[tuple[str, tuple[Stage, ...]], ...]
    clock: str = "utc"
    age_origin: str = "closed-use"
    skew_seconds: int = 0
    max_bytes: int | None = None  # Aggregate stored-evidence budget (25.01).
    automatic: bool = False  # Apply budget maintenance after writes (25.02).

    def __post_init__(self) -> None:
        if self.clock != "utc":
            raise InvalidRequest("retention clock is utc")
        if self.age_origin != "closed-use":
            raise InvalidRequest("retention age_origin is closed-use (the latest closure or "
                                 "use of every reference)")
        if type(self.skew_seconds) is not int or not 0 <= self.skew_seconds <= DAY:
            raise InvalidRequest("retention skew_seconds is 0 to 86400")
        if self.max_bytes is not None and (type(self.max_bytes) is not int
                                           or self.max_bytes <= 0):
            raise InvalidRequest("retention max_bytes is a positive number of bytes")
        if type(self.automatic) is not bool:
            raise InvalidRequest("retention automatic is true or false")
        if self.automatic and self.max_bytes is None:
            raise InvalidRequest("retention automatic maintenance needs a max_bytes budget")
        names = [name for name, _ in self.classes]
        if len(set(names)) != len(names) or any(not _NAME.fullmatch(n) for n in names):
            raise InvalidRequest("retention classes have distinct lowercase names")
        for name, stages in self.classes:
            _ordered(name, stages)
        object.__setattr__(self, "classes", tuple(sorted(self.classes)))

    def stages(self, name: str) -> tuple[Stage, ...] | None:
        return dict(self.classes).get(name)

    def operations(self, names) -> frozenset[str]:
        """Operations every one of these classes configures; an undefined class has none."""
        sets = [{s.operation for s in (self.stages(n) or ())} for n in names]
        return frozenset(set.intersection(*sets)) if sets else frozenset()

    @property
    def digest(self) -> str:
        """The snapshot identity recorded with every evaluation and receipt."""
        return str(digest_bytes(canonical_json(encode_policy(self))))


def _ordered(name: str, stages) -> None:
    if not isinstance(stages, tuple) or any(not isinstance(s, Stage) for s in stages):
        raise InvalidRequest(f"retention class {name} is a tuple of stages")
    for earlier, later in zip(stages, stages[1:]):
        if later.after_days <= earlier.after_days:
            raise InvalidRequest(f"retention class {name}: stage thresholds must strictly "
                                 "increase")
        if rank(later.kind) <= rank(earlier.kind):
            raise InvalidRequest(f"retention class {name}: {later.operation} cannot follow "
                                 f"{earlier.operation}; stages only become more lossy")


@dataclass(frozen=True, slots=True)
class Reference:
    """One live or historical use of a stored object, as the caller found it.

    `closed_at` and `used_at` are UTC seconds; an open case has no closure and
    holds the object. `holds` names any other reason to keep it (a current
    selection, a staged request, a prepared or unresolved action).
    """

    case: str
    open: bool
    retention_class: str
    closed_at: int | None = None
    used_at: int | None = None
    holds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.case, str) or not self.case:
            raise InvalidRequest("a retention reference names its case")
        if type(self.open) is not bool:
            raise InvalidRequest("a retention reference says whether its case is open")
        if not isinstance(self.retention_class, str) or not _NAME.fullmatch(self.retention_class):
            raise InvalidRequest("a retention reference names a lowercase class")
        for value in (self.closed_at, self.used_at):
            if value is not None and (type(value) is not int or value < 0):
                raise InvalidRequest("retention times are nonnegative UTC seconds")
        if not self.open and self.closed_at is None:
            raise InvalidRequest("a closed case's reference records its closure time")
        if not isinstance(self.holds, tuple) or any(not isinstance(h, str) or not h
                                                   for h in self.holds):
            raise InvalidRequest("retention holds are nonblank names")

    @property
    def origin(self) -> int | None:
        times = [t for t in (self.closed_at, self.used_at) if t is not None]
        return max(times) if times else None


def evaluate(policy: RetentionPolicy, references: tuple[Reference, ...], *, now: int,
             pins: tuple[str, ...] = (), current: str = "original") -> dict:
    """What retention would make due for one object at `now`; never applies it.

    `current` is the object's present representation kind: nothing here ever
    proposes going back, and a policy that would now keep originals longer
    reports that it cannot restore what an earlier stage already removed.
    """
    if not isinstance(policy, RetentionPolicy):
        raise InvalidRequest("evaluate an explicit RetentionPolicy snapshot")
    if type(now) is not int or now < 0:
        raise InvalidRequest("the injected clock gives nonnegative UTC seconds")
    if current not in KINDS:
        raise InvalidRequest(f"unknown current representation {current!r}")
    if not isinstance(references, tuple) or not references or any(
            not isinstance(r, Reference) for r in references):
        raise InvalidRequest("evaluate at least one reference")
    holds = sorted({*(f"pin:{p}" for p in pins),
                    *(f"open_case:{r.case}" for r in references if r.open),
                    *(f"{h}:{r.case}" for r in references for h in r.holds)})
    origins = [r.origin for r in references if not r.open]
    origin = max(origins) if origins and None not in origins else None
    result = {"policy": policy.digest, "now": now, "origin": origin, "holds": holds,
              "uncertain": False, "classes": {}, "current": current,
              "validity": "unaffected: retention never changes whether a result applies"}
    if origin is not None and origin > now + policy.skew_seconds:
        # The clock moved back (or skewed) past a recorded time: age is unknown,
        # so no stage may become eligible.
        result.update(uncertain=True, age_seconds=None, due=current, operation=None,
                      advance=False, reason="clock_behind_recorded_time")
        return result
    age = None if origin is None else max(0, now - origin)
    result["age_seconds"] = age
    due_by_class = {}
    for name in sorted({r.retention_class for r in references}):
        stages = policy.stages(name)
        stage = None
        if stages and age is not None:
            reached = [s for s in stages if age >= s.after_days * DAY]
            stage = reached[-1] if reached else None
        due_by_class[name] = {"defined": stages is not None,
                              "operation": stage.operation if stage else None,
                              "kind": stage.kind if stage else "original"}
    result["classes"] = due_by_class
    # Class conflicts resolve to the least lossy due stage, deterministically.
    chosen = min(due_by_class.values(), key=lambda c: (rank(c["kind"]), c["operation"] or ""))
    kind, operation = chosen["kind"], chosen["operation"]
    result["class_conflict"] = len({c["kind"] for c in due_by_class.values()}) > 1
    if holds and rank(kind) > rank("lossless"):
        # Held evidence stays fully inspectable: only a lossless stage may apply.
        lossless = [s for name in due_by_class for s in (policy.stages(name) or ())
                    if s.kind == "lossless" and age is not None and age >= s.after_days * DAY]
        kind, operation = (("lossless", lossless[0].operation) if lossless
                           else ("original", None))
        result["reason"] = "held"
    if rank(kind) < rank(current):
        result["reason"] = "already_beyond_policy: nothing is restored"
        kind, operation = current, None
    result.update(due=kind, operation=operation, advance=rank(kind) > rank(current))
    result.setdefault("reason", "due" if result["advance"] else "nothing_due")
    return result


# --- configuration --------------------------------------------------------------

_KEYS = {"clock", "age_origin", "skew_seconds", "stages", "classes", "max_bytes", "automatic"}


def _stages(raw, label) -> tuple[Stage, ...]:
    if type(raw) is not list:
        raise InvalidRequest(f"{label} is a list of stages")
    stages = []
    for item in raw:
        if type(item) is not dict or set(item) != {"after_days", "operation"}:
            raise InvalidRequest(f"each {label} entry has exactly after_days and operation")
        stages.append(Stage(item["after_days"], item["operation"]))
    return tuple(stages)


def parse_retention(config: dict) -> RetentionPolicy | None:
    """The `[retention]` table of a parsed `ledgislate.toml`, strictly; None if absent.

    Top-level `[[retention.stages]]` define the `default` class (results with
    no more specific class). `[retention.classes.NAME]` define others, for
    example `failing` or `release`. Unknown keys and operations are refused;
    nothing is filled in with permissive defaults.
    """
    if type(config) is not dict:
        raise InvalidRequest("configuration is a table")
    raw = config.get("retention")
    if raw is None:
        return None
    if type(raw) is not dict or set(raw) - _KEYS:
        raise InvalidRequest("[retention] accepts clock, age_origin, skew_seconds, stages, "
                             "classes, max_bytes and automatic")
    classes = []
    if "stages" in raw:
        classes.append((DEFAULT_CLASS, _stages(raw["stages"], "retention.stages")))
    named = raw.get("classes", {})
    if type(named) is not dict:
        raise InvalidRequest("[retention.classes] is a table of named classes")
    for name, body in named.items():
        if name == DEFAULT_CLASS:
            raise InvalidRequest("the default class is [[retention.stages]]")
        if type(body) is not dict or set(body) != {"stages"}:
            raise InvalidRequest(f"retention class {name} has exactly stages")
        classes.append((name, _stages(body["stages"], f"retention.classes.{name}.stages")))
    return RetentionPolicy(tuple(classes), raw.get("clock", "utc"),
                           raw.get("age_origin", "closed-use"), raw.get("skew_seconds", 0),
                           raw.get("max_bytes"), raw.get("automatic", False))


def encode_policy(policy: RetentionPolicy) -> dict:
    return {"schema": SCHEMA, "clock": policy.clock, "age_origin": policy.age_origin,
            "skew_seconds": policy.skew_seconds,
            "classes": {name: [{"after_days": s.after_days, "operation": s.operation,
                                "kind": s.kind} for s in stages]
                        for name, stages in policy.classes},
            # 25.01; absent when unset, so earlier snapshot identities are unchanged.
            **({"max_bytes": policy.max_bytes} if policy.max_bytes is not None else {}),
            # 25.02; likewise absent unless enabled.
            **({"automatic": True} if policy.automatic else {})}


__all__ = ["DEFAULT_CLASS", "KINDS", "OPERATIONS", "Reference", "RetentionPolicy", "Stage",
           "encode_policy", "evaluate", "parse_retention"]
