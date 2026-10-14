"""Explicit per-required-instance cost ceilings, separate from readiness.

A ceiling never selects a population. Callers supply every required instance,
including missing runtime and matrix rows. Unknown durations cannot establish
support. Reports retain the exact scalar basis and contributing execution IDs.
"""

from dataclasses import dataclass

from .errors import InvalidRequest


SCOPE = "each_required_instance"


def validate_maximum(value: int | None) -> None:
    if value is not None and (type(value) is not int or value < 0):
        raise InvalidRequest("max_gate_weight_ms must be a nonnegative integer or absent")


@dataclass(frozen=True, slots=True)
class WeightLimitEntry:
    gate_id: str
    duration_ms: int | None
    source: str
    reason: str
    rule: str = "authored_v1"
    sample_runs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.gate_id, str) or not self.gate_id:
            raise InvalidRequest("a weight limit entry needs an exact gate instance ID")
        validate_maximum(self.duration_ms)
        if self.source not in ("authored", "measured", "unknown"):
            raise InvalidRequest("a weight limit entry needs an explicit weight source")
        if (self.duration_ms is None) != (self.source == "unknown"):
            raise InvalidRequest("unknown weights have no duration; known weights need one")
        if not all(isinstance(value, str) and value for value in (self.reason, self.rule)):
            raise InvalidRequest("a weight limit entry needs its reason and derivation rule")
        if (not isinstance(self.sample_runs, tuple)
                or any(not isinstance(value, str) or not value for value in self.sample_runs)
                or len(set(self.sample_runs)) != len(self.sample_runs)):
            raise InvalidRequest("weight sample runs must be distinct immutable execution IDs")
        if self.source != "measured" and self.sample_runs:
            raise InvalidRequest("only a measured limit entry may claim execution samples")


@dataclass(frozen=True, slots=True)
class WeightLimitReport:
    """A frozen check, not permission to waive or filter any obligation.

    Derived fields are rechecked on decoding just like policy identities. A
    report can describe an unsupported proposal; only require_supported admits
    it for authoring/capture/refresh. Runtime reports never alter clearance.
    """

    profile_id: str
    max_gate_weight_ms: int | None
    gates: tuple[WeightLimitEntry, ...]
    scope: str = SCOPE
    status: str = ""
    exceeded: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.profile_id, str) or not self.profile_id:
            raise InvalidRequest("a weight limit report needs its profile ID")
        validate_maximum(self.max_gate_weight_ms)
        if self.scope != SCOPE:
            raise InvalidRequest("weight limits apply to each required instance, not a total")
        if (not isinstance(self.gates, tuple)
                or any(not isinstance(row, WeightLimitEntry) for row in self.gates)
                or len({row.gate_id for row in self.gates}) != len(self.gates)):
            raise InvalidRequest("weight checks need distinct immutable required gate entries")
        for row in self.gates:
            row.__post_init__()
        maximum = self.max_gate_weight_ms
        exceeded = tuple(row.gate_id for row in self.gates
                         if maximum is not None and row.duration_ms is not None
                         and row.duration_ms > maximum)
        unknown = tuple(row.gate_id for row in self.gates
                        if maximum is not None and row.duration_ms is None)
        status = ("unlimited" if maximum is None else "exceeded" if exceeded else
                  "unknown" if unknown else "within_limit")
        for name, expected, empty in (("status", status, ""),
                                      ("exceeded", exceeded, ()), ("unknown", unknown, ())):
            if getattr(self, name) not in (empty, expected):
                raise InvalidRequest("weight limit report differs from its required weights")
            object.__setattr__(self, name, expected)

    @property
    def supported(self) -> bool:
        return self.status in ("unlimited", "within_limit")

    def require_supported(self) -> None:
        """Refuse an unknown or excessive requirement with exact diagnostics."""
        self.__post_init__()
        if self.supported:
            return
        values = {row.gate_id: row.duration_ms for row in self.gates}
        details = []
        if self.exceeded:
            details.append("exceeded: " + ", ".join(
                f"{name}={values[name]} ms" for name in self.exceeded))
        if self.unknown:
            details.append("unknown: " + ", ".join(self.unknown))
        raise InvalidRequest(
            f"profile {self.profile_id} maximum gate weight {self.max_gate_weight_ms} ms "
            f"is not supported ({'; '.join(details)}); no required gates were removed")
