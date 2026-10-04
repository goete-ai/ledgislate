"""Version 1 path selectors and input sets, matched on exact path bytes.

A selector is a literal path, a directory prefix ending in `/`, or a glob over
whole logical paths: `*` matches zero or more non-slash bytes, `?` exactly one
non-slash byte, and a segment that is exactly `**` matches zero or more whole
segments (a trailing `**` after a directory matches one or more, so `src/**`
selects what is inside `src`, not a file named `src`). Dotfiles are ordinary. Backslash is an ordinary byte, not an escape;
characters such as `[`, `{` and `!` are rejected in globs so that they never
gain host meanings, and a literal selector matches them exactly. Nothing is
case-folded, normalized or passed to a shell or the host glob. A set is the
union of its includes minus its excludes, and an exclusion never removes a
path selected by a global set.
"""

from dataclasses import dataclass
import base64

from .errors import InvalidRequest

_RESERVED = frozenset(b"[]{}!")


def _path(value: bytes, label: str) -> bytes:
    if not isinstance(value, bytes) or not value:
        raise InvalidRequest(f"{label} is a nonempty byte path")
    if value.startswith(b"/") or b"\0" in value:
        raise InvalidRequest(f"{label} must be relative without NUL bytes: {value!r}")
    for part in value.split(b"/"):
        if part in (b"", b".", b".."):
            raise InvalidRequest(f"{label} has an empty, '.' or '..' segment: {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class Selector:
    kind: str     # literal, prefix or glob
    pattern: bytes

    def __post_init__(self) -> None:
        if self.kind not in ("literal", "prefix", "glob"):
            raise InvalidRequest(f"unknown selector kind: {self.kind!r}")
        if self.kind == "prefix":
            if not isinstance(self.pattern, bytes) or not self.pattern.endswith(b"/"):
                raise InvalidRequest("a prefix selector ends with '/'")
            _path(self.pattern[:-1], "prefix")
            return
        _path(self.pattern, self.kind)
        if self.kind == "glob":
            if _RESERVED & set(self.pattern):
                raise InvalidRequest("globs do not support [, ], {, } or !; use a literal")
            for part in self.pattern.split(b"/"):
                if b"**" in part and part != b"**":
                    raise InvalidRequest("'**' must be a whole path segment")

    def matches(self, path: bytes) -> bool:
        if not isinstance(path, bytes):
            raise InvalidRequest("selectors match byte paths")
        if self.kind == "literal":
            return path == self.pattern
        if self.kind == "prefix":
            return path.startswith(self.pattern)
        segments = self.pattern.split(b"/")
        if len(segments) > 1 and segments[-1] == b"**":
            # A trailing '**' selects descendants, not the directory name itself.
            segments = segments[:-1] + [b"*", b"**"]
        return _glob(segments, path.split(b"/"))


def _segment(pattern: bytes, name: bytes) -> bool:
    """Match one segment with `*` and `?`, iteratively over byte positions."""
    p = n = 0
    star, mark = -1, 0
    while n < len(name):
        if p < len(pattern) and pattern[p] in (ord("?"), name[n]) and pattern[p] != ord("*"):
            p, n = p + 1, n + 1
        elif p < len(pattern) and pattern[p] == ord("*"):
            star, mark, p = p, n, p + 1
        elif star != -1:
            p, mark = star + 1, mark + 1
            n = mark
        else:
            return False
    while p < len(pattern) and pattern[p] == ord("*"):
        p += 1
    return p == len(pattern)


def _glob(pattern: list[bytes], parts: list[bytes]) -> bool:
    """Match segments where `**` spans zero or more whole segments."""
    reachable = {0}
    for part in parts:
        expanded = set()
        frontier = list(reachable)
        while frontier:  # A '**' may also match zero segments.
            index = frontier.pop()
            if index in expanded:
                continue
            expanded.add(index)
            if index < len(pattern) and pattern[index] == b"**":
                frontier.append(index + 1)
        nxt = set()
        for index in expanded:
            if index < len(pattern):
                if pattern[index] == b"**":
                    nxt.add(index)
                elif _segment(pattern[index], part):
                    nxt.add(index + 1)
        reachable = nxt
        if not reachable:
            return False
    while True:
        extra = {i + 1 for i in reachable if i < len(pattern) and pattern[i] == b"**"} - reachable
        if not extra:
            break
        reachable |= extra
    return len(pattern) in reachable


def parse_selector(value: object) -> Selector:
    """Admit the policy forms: a glob string, or one of literal/prefix/glob/base64."""
    if isinstance(value, str):
        return Selector("glob", _encode(value))
    if type(value) is dict and len(value) == 1:
        (key, item), = value.items()
        if key in ("literal", "prefix", "glob") and isinstance(item, str):
            return Selector(key, _encode(item))
        if key == "literal_base64" and isinstance(item, str):
            try:
                raw = base64.b64decode(item, validate=True)
            except ValueError:
                raise InvalidRequest("literal_base64 is not valid base64") from None
            return Selector("literal", raw)
    raise InvalidRequest(f"a selector is a glob string or one literal/prefix/glob/literal_base64 "
                         f"object, not {value!r}")


def _encode(text: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidRequest("selector text is not valid Unicode") from None


@dataclass(frozen=True, slots=True)
class InputSet:
    name: str
    include: tuple[Selector, ...]
    exclude: tuple[Selector, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise InvalidRequest("an input set has a name")
        for group in (self.include, self.exclude):
            if not isinstance(group, tuple) or any(not isinstance(s, Selector) for s in group):
                raise InvalidRequest("include and exclude are tuples of selectors")
        if not self.include:
            raise InvalidRequest(f"input set {self.name} includes nothing")


def select(paths, sets: tuple[InputSet, ...], *, global_sets: tuple[InputSet, ...] = ()
           ) -> frozenset[bytes]:
    """The paths a gate's sets select; global sets are added after exclusions."""
    chosen = set()
    for group in sets:
        for path in paths:
            if any(s.matches(path) for s in group.include) and not any(
                    s.matches(path) for s in group.exclude):
                chosen.add(path)
    for group in global_sets:
        for path in paths:
            if any(s.matches(path) for s in group.include):
                chosen.add(path)
    return frozenset(chosen)


def changed_paths(old: bytes | None, new: bytes | None) -> tuple[bytes, ...]:
    """A rename or move affects both its old and its new path."""
    return tuple(sorted({p for p in (old, new) if p is not None}))
