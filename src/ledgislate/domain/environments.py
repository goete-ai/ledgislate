"""Non-file input identities, with declarations distinct from observations.

A digest identifies an exact claim, not the truth of a tool/service version.
Only explicitly named, known dimensions enter a gate projection. Redacted or
uncaptured dimensions have no equality token and cannot clear a required input.
This module does no environment discovery, I/O or process execution.
"""

from dataclasses import dataclass
import re

from .errors import InvalidRequest
from .identity import digest_value

Facts = tuple[tuple[str, str], ...]
PREFIX = "environment:"
CATEGORIES = ("toolchain", "platform", "runner", "variable", "service", "data", "executable", "ticket")
_SECRET = re.compile(r"(?:secret|password|passwd|passphrase|pwd|token|jwt|credential|"
                     r"authorization|(?:^|[_.-])auth(?:[_.-]|$)|(?:api|private|access|signing)"
                     r"[_.-]?key|cookie|session|dsn|webhook|netrc|"
                     r"(?:database|db|redis|mongo(?:db)?|amqp|broker)[_.-]?url)", re.IGNORECASE)


def text(value: object, label: str, *, empty: bool = False) -> None:
    if not isinstance(value, str) or (not empty and not value) or "\0" in value:
        raise InvalidRequest(f"{label} must be text without NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidRequest(f"{label} must be valid Unicode") from None


def sensitive(name: str) -> bool:
    """Conservative name filter, not a detector of secrets hidden in prose."""
    return (bool(_SECRET.search(name)) or name.upper() in {
        "SSH_AUTH_SOCK", "SSH_ASKPASS", "GIT_ASKPASS", "XAUTHORITY", "KRB5CCNAME"})


def names(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{label} must be an immutable tuple")
    for name in value:
        text(name, label)
    if len(set(value)) != len(value):
        raise InvalidRequest(f"{label} contains duplicate names")
    return tuple(sorted(value))


def pairs(value: object, label: str) -> Facts:
    if not isinstance(value, tuple):
        raise InvalidRequest(f"{label} must be immutable name/value pairs")
    for pair in value:
        if not isinstance(pair, tuple) or len(pair) != 2:
            raise InvalidRequest(f"{label} must contain name/value pairs")
        text(pair[0], f"{label} name")
        text(pair[1], f"{label} value", empty=True)
    if len({pair[0] for pair in value}) != len(value):
        raise InvalidRequest(f"{label} contains duplicate names")
    return tuple(sorted(value))


def dimension(value: str) -> None:
    text(value, "environment dimension")
    parts = value.split(":", 3)
    if (len(parts) != 4 or parts[0] != "environment"
            or parts[1] not in ("declared", "observed") or parts[2] not in CATEGORIES
            or not parts[3]):
        raise InvalidRequest("environment dimensions use environment:declared|observed:category:name")


@dataclass(frozen=True, slots=True)
class EnvironmentFact:
    """One namespaced value, or an explicit unknown/redacted observation.

    Observation methods describe their limited scope. Even observed launch
    variables do not assert that a child never changes its own environment.
    """

    dimension: str
    value: str | None
    method: str
    limitation: str | None = None

    def __post_init__(self) -> None:
        dimension(self.dimension)
        text(self.method, "environment fact method")
        if self.value is not None:
            text(self.value, "environment fact value", empty=True)
        if self.limitation is not None:
            text(self.limitation, "environment fact limitation")
        if (self.value is None) != (self.limitation is not None):
            raise InvalidRequest("unknown environment facts need a limitation, known facts have none")
        if sensitive(self.dimension.split(":", 3)[3]) and self.value is not None:
            # Drop the value before it can be serialized or hashed, including
            # when a trusted integration constructs facts directly.
            object.__setattr__(self, "value", None)
            object.__setattr__(self, "limitation", "redacted")
        if self.dimension.startswith(PREFIX + "declared:") and self.method != "declaration_v1":
            raise InvalidRequest("declared values must retain their declaration method")
        if self.dimension.startswith(PREFIX + "observed:") and self.method == "declaration_v1":
            raise InvalidRequest("a declaration is not an independently observed value")

    @property
    def identity(self) -> str | None:
        if self.value is None:
            return None
        return str(digest_value(["ledgislate.environment-fact.v1", self.dimension,
                                 self.method, self.value]))


@dataclass(frozen=True, slots=True)
class EnvironmentSnapshot:
    """A finite observation, never a claim to know every material input."""

    facts: tuple[EnvironmentFact, ...] = ()
    whitelist: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.facts, tuple) or any(not isinstance(f, EnvironmentFact) for f in self.facts):
            raise InvalidRequest("environment facts must be an immutable tuple of EnvironmentFact values")
        for fact in self.facts:
            fact.__post_init__()
        if len({f.dimension for f in self.facts}) != len(self.facts):
            raise InvalidRequest("environment snapshot has duplicate dimensions")
        object.__setattr__(self, "facts", tuple(sorted(self.facts, key=lambda f: f.dimension)))
        object.__setattr__(self, "whitelist", names(self.whitelist, "environment whitelist"))
        if any(sensitive(name) for name in self.whitelist):
            raise InvalidRequest("secret-named variables cannot enter the environment whitelist")
        for fact in self.facts:
            _, _, category, name = fact.dimension.split(":", 3)
            if category == "variable" and fact.value is not None and name not in self.whitelist:
                raise InvalidRequest("a captured variable must be explicitly whitelisted")

    @property
    def context(self) -> Facts:
        return tuple((fact.dimension, fact.identity) for fact in self.facts if fact.identity is not None)

    @property
    def content_id(self) -> str:
        return str(digest_value(["ledgislate.environment.v1", list(self.whitelist),
            [[f.dimension, f.value, f.method, f.limitation] for f in self.facts]]))


@dataclass(frozen=True, slots=True)
class EnvironmentDeclarations:
    """Explicit nonsecret tool/platform/flag/service/data declarations.

    ``redacted`` holds category:name pairs removed *before* persistence and
    hashing. Known secret-like names are removed automatically. Values remaining
    here are caller claims; the runner cannot accept caller-supplied observations.
    """

    toolchain: Facts = ()
    platform: Facts = ()
    runner_flags: Facts = ()
    services: Facts = ()
    data: Facts = ()
    redacted: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        dropped = set(names(self.redacted, "redacted declarations"))
        groups = (("toolchain", "toolchain"), ("platform", "platform"),
                  ("runner_flags", "runner"), ("services", "service"), ("data", "data"))
        for item in dropped:
            category, separator, name = item.partition(":")
            if not separator or category not in {g[1] for g in groups} or not name:
                raise InvalidRequest("redacted declarations use toolchain|platform|runner|service|data:name")
        for field, category in groups:
            values = pairs(getattr(self, field), field)
            dropped.update(f"{category}:{name}" for name, _ in values if sensitive(name))
            object.__setattr__(self, field, tuple((name, value) for name, value in values
                                                   if f"{category}:{name}" not in dropped))
        object.__setattr__(self, "redacted", tuple(sorted(dropped)))

    def snapshot(self, *, variables: Facts = (), redacted_variables: tuple[str, ...] = ()
                 ) -> EnvironmentSnapshot:
        variables = pairs(variables, "declared variables")
        dropped = set(names(redacted_variables, "redacted variables"))
        dropped.update(name for name, _ in variables if sensitive(name))
        allowed = tuple((name, value) for name, value in variables if name not in dropped)
        facts = [EnvironmentFact(f"environment:declared:{category}:{name}", value, "declaration_v1")
                 for category, values in (("toolchain", self.toolchain), ("platform", self.platform),
                     ("runner", self.runner_flags), ("service", self.services), ("data", self.data),
                     ("variable", allowed)) for name, value in values]
        facts += [EnvironmentFact("environment:declared:" + item, None, "declaration_v1", "redacted")
                  for item in self.redacted]
        facts += [EnvironmentFact("environment:declared:variable:" + name, None,
                                  "declaration_v1", "redacted") for name in sorted(dropped)]
        return EnvironmentSnapshot(tuple(facts), tuple(name for name, _ in allowed))


def projection_context(context: Facts, environment: EnvironmentSnapshot | None) -> Facts:
    """Merge typed non-file identities into the shared input-projection path."""
    values = pairs(context, "input context")
    if any(name.startswith(PREFIX) for name, _ in values):
        raise InvalidRequest("environment context requires a typed EnvironmentSnapshot")
    if environment is None:
        return values
    if not isinstance(environment, EnvironmentSnapshot):
        raise InvalidRequest("environment inputs require an EnvironmentSnapshot")
    environment.__post_init__()
    return tuple(sorted(values + environment.context))


@dataclass(frozen=True, slots=True)
class EnvironmentComparison:
    matched: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        seen = set()
        for field in ("matched", "changed", "unknown"):
            values = names(getattr(self, field), f"environment {field}")
            for value in values:
                dimension(value)
            if seen.intersection(values):
                raise InvalidRequest("environment comparison categories must be disjoint")
            seen.update(values)
            object.__setattr__(self, field, values)

    @property
    def status(self) -> str:
        # Unknown does not erase the explicit changed rows.
        return ("unknown" if self.unknown else "changed" if self.changed else
                "matched" if self.matched else "not_declared")


def compare_environment(projection, required: tuple[str, ...],
                        environment: EnvironmentSnapshot | None) -> EnvironmentComparison:
    """Compare actual facts with the original ticket, never a newer case policy."""
    from .contracts import Projection
    if not isinstance(projection, Projection):
        raise InvalidRequest("environment binding needs the ticket's Projection")
    expected = dict(projection.entries)
    if environment is not None and not isinstance(environment, EnvironmentSnapshot):
        raise InvalidRequest("environment binding needs an EnvironmentSnapshot")
    actual = dict(environment.context) if environment is not None else {}
    matched, changed, unknown = [], [], []
    for name in names(required, "required environment dimensions"):
        dimension(name)
        key = "context:" + name
        if name not in actual or key not in expected:
            unknown.append(name)
        elif expected[key] == actual[name]:
            matched.append(name)
        else:
            changed.append(name)
    return EnvironmentComparison(tuple(matched), tuple(changed), tuple(unknown))
