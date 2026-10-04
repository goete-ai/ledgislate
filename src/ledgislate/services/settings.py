"""One precedence rule for ordinary settings: explicit, workspace, then default.

Settings are display and location choices, not policy. A key that is present
wins even when its value is empty or false; only an absent key falls through.
Unknown keys and wrongly typed values are rejected rather than ignored, and a
ceiling set by the user cannot be raised by workspace or explicit input.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from ledgislate.domain.errors import InvalidRequest

SOURCES = ("explicit", "workspace", "default")


@dataclass(frozen=True, slots=True)
class Setting:
    name: str
    value: object
    source: str


def resolve_settings(defaults: Mapping[str, object], *,
                     workspace: Mapping[str, object] | None = None,
                     explicit: Mapping[str, object] | None = None,
                     ceilings: Mapping[str, int] | None = None) -> tuple[Setting, ...]:
    """Return every setting with the layer that supplied it, sorted by name."""
    if not isinstance(defaults, Mapping) or not defaults:
        raise InvalidRequest("settings need a nonempty table of defaults")
    layers = (("explicit", explicit or {}), ("workspace", workspace or {}),
              ("default", defaults))
    ceilings = ceilings or {}
    for source, layer in layers:
        if not isinstance(layer, Mapping):
            raise InvalidRequest(f"{source} settings must be a mapping")
        unknown = sorted(set(layer) - set(defaults))
        if unknown:
            raise InvalidRequest(f"unknown {source} setting: {', '.join(map(str, unknown))}")
    if set(ceilings) - set(defaults):
        raise InvalidRequest("a ceiling names an unknown setting")
    resolved = []
    for name in sorted(defaults):
        kind = type(defaults[name])
        source, value = next((source, layer[name]) for source, layer in layers if name in layer)
        if type(value) is not kind:
            raise InvalidRequest(
                f"{source} setting {name} must be {kind.__name__}, not {type(value).__name__}")
        if name in ceilings:
            if kind is not int or type(ceilings[name]) is not int:
                raise InvalidRequest(f"a ceiling applies only to an integer setting: {name}")
            if value > ceilings[name]:
                raise InvalidRequest(
                    f"{source} setting {name}={value} exceeds the user ceiling {ceilings[name]}")
        resolved.append(Setting(name, value, source))
    return tuple(resolved)


AUTHORING_DEFAULTS = {"catalogue": "GATES.md", "preview_limit": 200}


def authoring_settings(*, workspace: Mapping[str, object] | None = None,
                       explicit: Mapping[str, object] | None = None,
                       ceilings: Mapping[str, int] | None = None) -> dict[str, Setting]:
    """Settings used by catalogue authoring, resolved by the shared precedence."""
    settings = {item.name: item for item in resolve_settings(
        AUTHORING_DEFAULTS, workspace=workspace, explicit=explicit, ceilings=ceilings)}
    name = settings["catalogue"].value
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise InvalidRequest("the catalogue setting names one file in the state root")
    if settings["preview_limit"].value < 1:
        raise InvalidRequest("preview_limit must be positive")
    return settings
