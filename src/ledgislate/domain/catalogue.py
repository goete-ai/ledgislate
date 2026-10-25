"""Lossless authored gate/profile Markdown and validated, localized byte edits.

This parser admits policy definitions, not results. In particular a checked
template box never supplies a runtime completion or a qualification disposition.
Parsing and editing operate on supplied bytes and perform no filesystem I/O.
"""

from bisect import bisect_right
from dataclasses import dataclass, replace
import json
import math
import re
import string
import unicodedata

from .report_contract import ReportPolicy
from .errors import InvalidRequest
from .selectors import Selector, parse_selector


class CatalogueError(InvalidRequest):
    """An invalid authored catalogue, with a UTF-8 byte position."""

    def __init__(self, message: str, source: bytes = b"", offset: int = 0) -> None:
        self.offset = offset
        prefix = source[:offset].decode("utf-8", errors="replace")
        lines = re.split(r"\r\n|\r|\n", prefix)
        self.line = len(lines)
        self.column = len(lines[-1]) + 1
        super().__init__(f"{message} (line {self.line}, column {self.column}, byte {offset})")


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """Half-open byte offsets into the exact original catalogue source."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class InputExclusion:
    """Paths that cannot affect one gate, with the author's reason (24.01).

    An exclusion only classifies paths no input set and no global irrelevance
    rule names; it never removes a declared or global input of its gate.
    """

    include: tuple[Selector, ...]
    reason: str

    def __post_init__(self) -> None:
        if (not isinstance(self.include, tuple) or not self.include
                or any(not isinstance(item, Selector) for item in self.include)):
            raise InvalidRequest("an input exclusion names at least one selector")
        if not isinstance(self.reason, str) or len(self.reason.strip()) < 10:
            raise InvalidRequest("an input exclusion needs a written reason")

    def matches(self, path: bytes) -> bool:
        return any(item.matches(path) for item in self.include)


@dataclass(frozen=True, slots=True)
class InputNormalization:
    """Paths whose identity one gate takes after a named, versioned normalizer (24.02)."""

    include: tuple[Selector, ...]
    normalizer: str

    def __post_init__(self) -> None:
        from .normalizers import require
        if (not isinstance(self.include, tuple) or not self.include
                or any(not isinstance(item, Selector) for item in self.include)):
            raise InvalidRequest("a normalization names at least one selector")
        require(self.normalizer)

    def matches(self, path: bytes) -> bool:
        return any(item.matches(path) for item in self.include)


@dataclass(frozen=True, slots=True)
class InputContract:
    mode: str = "candidate"
    sets: tuple[str, ...] | None = None
    context: tuple[str, ...] | None = None
    artifacts: tuple[str, ...] | None = None
    exclude: tuple[InputExclusion, ...] = ()
    normalize: tuple[InputNormalization, ...] = ()

    def __post_init__(self) -> None:
        if (not isinstance(self.normalize, tuple)
                or any(not isinstance(item, InputNormalization) for item in self.normalize)):
            raise InvalidRequest("input normalizations are InputNormalization values")
        if self.normalize and self.mode != "declared":
            raise InvalidRequest("inputs.normalize is only valid in declared mode")
        if (not isinstance(self.exclude, tuple)
                or any(not isinstance(item, InputExclusion) for item in self.exclude)):
            raise InvalidRequest("input exclusions are InputExclusion values")
        if self.exclude and self.mode != "declared":
            raise InvalidRequest("inputs.exclude is only valid in declared mode")

    def normalizer(self, path: bytes) -> str | None:
        """The normalizer of the first rule naming `path`, if any (one per path)."""
        return next((rule.normalizer for rule in self.normalize if rule.matches(path)), None)

    def exclusion(self, path: bytes) -> tuple[int, InputExclusion] | None:
        """The first per-gate rule that excludes `path`, by its index."""
        return next(((index, rule) for index, rule in enumerate(self.exclude)
                     if rule.matches(path)), None)


@dataclass(frozen=True, slots=True)
class EvidencePolicy:
    # None means unspecified. It does not authorize every evidence type.
    accept: tuple[str, ...] | None = None
    report: ReportPolicy | None = None
    execution: str | None = None

    def __post_init__(self) -> None:
        if self.execution not in (None, "exit_zero"):
            raise InvalidRequest("evidence.execution must be exit_zero when present")
        if self.execution is not None and self.report is not None:
            raise InvalidRequest("choose an execution outcome rule or a structured report rule")
        if self.report is not None and not isinstance(self.report, ReportPolicy):
            raise InvalidRequest("evidence.report must be a ReportPolicy")


@dataclass(frozen=True, slots=True)
class AuthoredWeight:
    """An explicitly authored wall-clock estimate, never a measurement.

    Milliseconds keep the authored and stored representation exact. An explicit
    zero is a known estimate; absence of this value means no authored estimate.
    """

    duration_ms: int
    mode: str = "fallback"

    def __post_init__(self) -> None:
        if type(self.duration_ms) is not int or self.duration_ms < 0:
            raise InvalidRequest("weight.duration_ms must be a nonnegative integer")
        if not isinstance(self.mode, str) or self.mode not in ("fallback", "override"):
            raise InvalidRequest("weight.mode must be fallback or override")


@dataclass(frozen=True, slots=True)
class GateDefinition:
    id: str
    title: str
    description: str
    template_checked: bool
    required: bool
    requires: tuple[str, ...]
    after: tuple[str, ...]
    consumes: tuple[str, ...]
    inputs: InputContract
    evidence: EvidencePolicy
    span: SourceSpan
    header_span: SourceSpan
    title_span: SourceSpan
    metadata_span: SourceSpan
    description_span: SourceSpan
    matrix: tuple[tuple[str, tuple[str, ...]], ...] | None = None
    # Decisions other than a result that policy permits: waiver, not_applicable.
    satisfaction: tuple[str, ...] = ()
    weight: AuthoredWeight | None = None
    # 27.06: the retention class for evidence recorded for this gate.
    retention: str | None = None


@dataclass(frozen=True, slots=True)
class ProfileDefinition:
    id: str
    title: str
    description: str
    action: str
    gates: tuple[str, ...]
    span: SourceSpan
    header_span: SourceSpan
    title_span: SourceSpan
    metadata_span: SourceSpan
    description_span: SourceSpan
    requirements: tuple[tuple[str, str], ...] = ()
    allow_empty: bool = False
    max_gate_weight_ms: int | None = None


@dataclass(frozen=True, slots=True)
class Catalogue:
    source: bytes
    gates: tuple[GateDefinition, ...]
    profiles: tuple[ProfileDefinition, ...]


@dataclass(frozen=True, slots=True)
class _Line:
    start: int
    end: int
    text: str
    ending: bytes


_GATE_ID = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_PROFILE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_MATRIX_AXIS = re.compile(r"[a-z][a-z0-9_-]*\Z")
_GATE_HEADER = re.compile(r" {0,3}- \[([ xX])\] \*\*([^\s]+) — (.+)\*\*[ \t]*\Z")
_PROFILE_HEADER = re.compile(r" {0,3}## Profile ([^\s]+) — (.+?)[ \t]*\Z")
_GATE_LIKE = re.compile(r" {0,3}[-+*][ \t]+\[[^\]]*\]")
_PROFILE_LIKE = re.compile(r" {0,3}#{1,6}[ \t]+Profile(?:[ \t]|$)", re.IGNORECASE)
_HEADING = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
_RESERVED = re.compile(r"<!--[ \t\r\n]*(gate|profile)[ \t\r\n]*:", re.IGNORECASE)
_RESERVED_LIKE = re.compile(rb"<!--[ \t\r\n]*(gate|profile)(?=[ \t\r\n:]|$)", re.IGNORECASE)
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)\Z")
_PARAGRAPH_BREAK = re.compile(
    r" {0,3}(?:<!--|(?:\*[ \t]*){3,}$|(?:_[ \t]*){3,}$|"
    r"(?:-[ \t]*){3,}$|(?:=+|-+)[ \t]*$)"
)
_LIST_ITEM = re.compile(r" {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]+")
_QUOTE = re.compile(r" {0,3}>[ \t]?(.*)\Z")
_GATE_FIELDS = frozenset({"id", "required", "requires", "after", "consumes", "inputs", "evidence", "matrix",
                          "satisfaction", "weight", "retention"})
_SATISFACTION_KINDS = frozenset({"waiver", "not_applicable"})
_PROFILE_FIELDS = frozenset({"id", "action", "gates", "requirements", "allow_empty",
                             "max_gate_weight_ms"})
_EVIDENCE_KINDS = frozenset({"message", "file", "directory", "execution"})
_REQUIREMENT_KINDS = frozenset({"required", "optional", "disabled"})


def _error(message: str, source: bytes, offset: int) -> CatalogueError:
    return CatalogueError(message, source, offset)


def _lines(source: bytes) -> tuple[_Line, ...]:
    lines = []
    for match in re.finditer(rb"[^\r\n]*(?:\r\n|\r|\n|$)", source):
        if match.start() == match.end():
            continue
        raw = match.group()
        content = raw.rstrip(b"\r\n")
        lines.append(_Line(match.start(), match.end(), content.decode("utf-8"), raw[len(content):]))
    return tuple(lines)


def _valid_unicode(value: str) -> bool:
    return not any(0xD800 <= ord(char) <= 0xDFFF or
                   (unicodedata.category(char) == "Cc" and char not in "\t\r\n\u0085")
                   for char in value)


def _indented_code(text: str) -> bool:
    width = 0
    for char in text:
        if char == " ":
            width += 1
        elif char == "\t":
            width += 4 - width % 4
        else:
            break
        if width >= 4:
            return True
    return False


def _inline_limits(lines: tuple[_Line, ...], source_end: int) -> tuple[int, ...]:
    """Bound code-span lookahead to its paragraph, never a later definition.

    Block recognition precedes inline recognition. A matching backtick in a
    later paragraph, heading, list, quote, code block or HTML comment cannot
    turn an earlier unmatched backtick into a code span.
    """
    # A list/quote starts a new paragraph, but its own inline content can
    # continue. Classify quote bodies without changing any authored bytes.
    kinds = []
    previous_quote = 0
    for index, line in enumerate(lines):
        text = line.text.removeprefix("\ufeff") if index == 0 else line.text
        quote_depth = 0
        while quote := _QUOTE.fullmatch(text):
            quote_depth += 1
            text = quote[1]
        fence = _FENCE.fullmatch(text)
        hard = (not text.strip(" \t") or _HEADING.match(text) or _GATE_LIKE.match(text)
                or _PROFILE_LIKE.match(text) or _indented_code(text)
                or _PARAGRAPH_BREAK.match(text)
                or (fence and (fence[1][0] != "`" or "`" not in fence[2])))
        start = hard or _LIST_ITEM.match(text) or (quote_depth and quote_depth != previous_quote)
        kinds.append((hard, start))
        previous_quote = quote_depth
    limits = [source_end] * len(lines)
    boundary = source_end
    for index in range(len(lines) - 1, -1, -1):
        hard, start = kinds[index]
        limits[index] = lines[index].end if hard else boundary
        if start:
            boundary = lines[index].start
    return tuple(limits)


def _comments(text: str, source: bytes, offset: int, limit: int,
              start: int = 0) -> tuple[bool, int]:
    """Scan real comments, returning open-comment state and continued code end.

    Backslash escapes apply outside code, and a code span closes only with an
    equal-length backtick run. Real comments consume their own contents without
    interpreting either escapes or code. All returned offsets remain byte based.
    """
    cursor = start
    while cursor < len(text):
        if text[cursor] == "\\" and cursor + 1 < len(text) and text[cursor + 1] in string.punctuation:
            cursor += 2
            continue
        if text[cursor] == "`":
            end = cursor + 1
            while end < len(text) and text[end] == "`":
                end += 1
            byte_start = offset + len(text[:cursor].encode("utf-8"))
            run = end - cursor
            closing = re.compile(rb"(?<!`)`{" + str(run).encode("ascii") + rb"}(?!`)").search(
                source, byte_start + run, limit)
            if closing:
                byte_end = closing.end()
                if byte_end > offset + len(text.encode("utf-8")):
                    return False, byte_end
                cursor = len(source[offset:byte_end].decode("utf-8"))
                continue
            cursor = end  # An unmatched run is ordinary prose.
            continue
        if not text.startswith("<!--", cursor):
            cursor += 1
            continue
        comment_start = offset + len(text[:cursor].encode("utf-8"))
        if _RESERVED_LIKE.match(source, comment_start):
            raise _error("orphan or misplaced reserved metadata comment", source,
                         comment_start)
        close = text.find("-->", cursor + 4)
        if close < 0:
            return True, 0
        cursor = close + 3
    return False, 0


def _valid_id(value: object, *, profile: bool = False) -> bool:
    if not isinstance(value, str):
        return False
    pattern = _PROFILE_ID if profile else _GATE_ID
    return bool(pattern.fullmatch(value)) and all(part not in {".", ".."} for part in value.split("/"))


def _text(value: object, label: str, source: bytes, offset: int) -> str:
    if not isinstance(value, str) or not value.strip() or not _valid_unicode(value):
        raise _error(f"{label} must be a nonblank Unicode string", source, offset)
    return value


def _string_list(value: object, label: str, source: bytes, offset: int,
                 *, identities: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise _error(f"{label} must be an array", source, offset)
    result = tuple(_text(item, label, source, offset) for item in value)
    if any(any(char.isspace() for char in item) for item in result):
        raise _error(f"{label} values must not contain whitespace", source, offset)
    if identities and any(not _valid_id(item) for item in result):
        raise _error(f"{label} contains an invalid gate ID", source, offset)
    if len(set(result)) != len(result):
        raise _error(f"{label} contains duplicate values", source, offset)
    return result


def _object(value: object, fields: frozenset[str], label: str,
            source: bytes, offset: int) -> dict:
    if not isinstance(value, dict):
        raise _error(f"{label} must be an object", source, offset)
    unknown = value.keys() - fields
    if unknown:
        raise _error(f"unknown {label} fields: {', '.join(sorted(unknown))}", source, offset)
    return value


def _json(body: str, source: bytes, offset: int) -> dict:
    def pairs(items: list) -> dict:
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def constant(value: str) -> None:
        raise ValueError(f"non-finite JSON number: {value}")

    try:
        parsed = json.loads(body, object_pairs_hook=pairs, parse_constant=constant)
    except json.JSONDecodeError as error:
        raise _error(f"malformed metadata JSON: {error.msg}", source,
                     offset + len(body[:error.pos].encode("utf-8"))) from error
    except (ValueError, RecursionError) as error:
        raise _error(f"invalid metadata JSON: {error}", source, offset) from error
    pending = [parsed]
    while pending:
        item = pending.pop()
        if isinstance(item, str) and not _valid_unicode(item):
            raise _error("malformed Unicode in metadata", source, offset)
        if isinstance(item, float) and not math.isfinite(item):
            raise _error("non-finite metadata number", source, offset)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return parsed


def _inputs(value: object, source: bytes, offset: int) -> InputContract:
    data = _object(value, frozenset({"mode", "sets", "context", "artifacts", "exclude",
                                     "normalize"}), "inputs", source, offset)
    mode = data.get("mode")
    if not isinstance(mode, str) or mode not in {"candidate", "declared", "artifact"}:
        raise _error("inputs.mode must be candidate, declared or artifact", source, offset)
    values = {name: _string_list(data[name], f"inputs.{name}", source, offset)
              if name in data else None for name in ("sets", "context", "artifacts")}
    if mode == "declared" and not values["sets"]:
        raise _error("declared inputs require a nonempty explicit sets array", source, offset)
    if mode == "artifact" and not values["artifacts"]:
        raise _error("artifact inputs require a nonempty explicit artifacts array", source, offset)
    if mode != "declared" and values["sets"] is not None:
        raise _error("inputs.sets is only valid in declared mode", source, offset)
    if mode == "candidate" and values["artifacts"] is not None:
        raise _error("candidate mode does not accept inputs.artifacts", source, offset)
    exclude = ()
    if "exclude" in data:
        if mode != "declared":
            raise _error("inputs.exclude is only valid in declared mode", source, offset)
        rules = data["exclude"]
        if not isinstance(rules, list) or not rules:
            raise _error("inputs.exclude is a nonempty array of {include, reason} rules",
                         source, offset)
        parsed = []
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict) or set(rule) != {"include", "reason"} or (
                    not isinstance(rule["include"], list) or not rule["include"]):
                raise _error(f"inputs.exclude[{index}] has a nonempty include array and a "
                             "reason", source, offset)
            try:
                parsed.append(InputExclusion(tuple(parse_selector(item)
                                                   for item in rule["include"]),
                                             rule["reason"]))
            except InvalidRequest as error:
                raise _error(f"inputs.exclude[{index}]: {error.message}", source, offset) from None
        exclude = tuple(parsed)
    normalize = ()
    if "normalize" in data:
        if mode != "declared":
            raise _error("inputs.normalize is only valid in declared mode", source, offset)
        rules = data["normalize"]
        if not isinstance(rules, list) or not rules:
            raise _error("inputs.normalize is a nonempty array of {include, normalizer} rules",
                         source, offset)
        parsed = []
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict) or set(rule) != {"include", "normalizer"} or (
                    not isinstance(rule["include"], list) or not rule["include"]):
                raise _error(f"inputs.normalize[{index}] has a nonempty include array and a "
                             "normalizer", source, offset)
            try:
                parsed.append(InputNormalization(tuple(parse_selector(item)
                                                       for item in rule["include"]),
                                                 rule["normalizer"]))
            except InvalidRequest as error:
                raise _error(f"inputs.normalize[{index}]: {error.message}", source,
                             offset) from None
        normalize = tuple(parsed)
    return InputContract(mode=mode, **values, exclude=exclude, normalize=normalize)


def _matrix(value: object, source: bytes, offset: int
            ) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if not isinstance(value, dict) or not value:
        raise _error("gate matrix must be a nonempty object", source, offset)
    axes = []
    for name, raw_values in value.items():
        if not _MATRIX_AXIS.fullmatch(name):
            raise _error("matrix axis names must match [a-z][a-z0-9_-]*", source, offset)
        values = _string_list(raw_values, f"matrix.{name}", source, offset)
        if not values:
            raise _error(f"matrix.{name} must contain at least one value", source, offset)
        axes.append((name, tuple(sorted(values))))
    return tuple(sorted(axes))


def _weight(value: object, source: bytes, offset: int) -> AuthoredWeight:
    data = _object(value, frozenset({"duration_ms", "mode"}), "weight", source, offset)
    try:
        return AuthoredWeight(data.get("duration_ms"), data.get("mode", "fallback"))
    except InvalidRequest as error:
        raise _error(str(error), source, offset) from error


def _requirements(value: object, source: bytes, offset: int) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, dict):
        raise _error("profile requirements must be an object", source, offset)
    requirements = []
    for identity, disposition in value.items():
        if not _valid_id(identity):
            raise _error("profile requirements contains an invalid gate ID", source, offset)
        if not isinstance(disposition, str) or disposition not in _REQUIREMENT_KINDS:
            raise _error("profile requirements values must be required, optional or disabled", source, offset)
        requirements.append((identity, disposition))
    return tuple(sorted(requirements))


def _definition(kind: str, identity: str, title: str, checked: bool, metadata: dict,
                source: bytes, header: SourceSpan, title_span: SourceSpan,
                comment: SourceSpan) -> GateDefinition | ProfileDefinition:
    data = _object(metadata, _GATE_FIELDS if kind == "gate" else _PROFILE_FIELDS,
                   kind, source, comment.start)
    if "id" not in data or data["id"] != identity:
        raise _error(f"{kind} metadata ID must match its heading", source, comment.start)
    empty = SourceSpan(comment.end, comment.end)
    common = dict(id=identity, title=title, description="", span=SourceSpan(header.start, comment.end),
                  header_span=header, title_span=title_span, metadata_span=comment,
                  description_span=empty)
    if kind == "profile":
        action = _text(data.get("action"), "profile action", source, comment.start)
        if any(char.isspace() for char in action):
            raise _error("profile action must not contain whitespace", source, comment.start)
        gates = _string_list(data.get("gates"), "profile gates", source, comment.start,
                             identities=True)
        requirements = _requirements(data.get("requirements", {}), source, comment.start)
        allow_empty = data.get("allow_empty", False)
        if type(allow_empty) is not bool:
            raise _error("profile allow_empty must be a boolean", source, comment.start)
        maximum = data.get("max_gate_weight_ms")
        if "max_gate_weight_ms" in data and (type(maximum) is not int or maximum < 0):
            raise _error("profile max_gate_weight_ms must be a nonnegative integer",
                         source, comment.start)
        return ProfileDefinition(**common, action=action, gates=gates,
                                 requirements=requirements, allow_empty=allow_empty,
                                 max_gate_weight_ms=maximum)
    required = data.get("required", True)
    if type(required) is not bool:
        raise _error("gate required must be a boolean", source, comment.start)
    edges = {name: _string_list(data.get(name, []), name, source, comment.start,
                               identities=True) for name in ("requires", "after", "consumes")}
    inputs = _inputs(data["inputs"], source, comment.start) if "inputs" in data else InputContract()
    matrix = _matrix(data["matrix"], source, comment.start) if "matrix" in data else None
    weight = _weight(data["weight"], source, comment.start) if "weight" in data else None
    retention = data.get("retention")
    if retention is not None and (not isinstance(retention, str)
                                  or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", retention)):
        raise _error("gate retention is a retention class name", source, comment.start)
    satisfaction = _string_list(data.get("satisfaction", []), "satisfaction", source,
                                comment.start)
    if any(item not in _SATISFACTION_KINDS for item in satisfaction):
        raise _error("satisfaction lists waiver and/or not_applicable", source, comment.start)
    satisfaction = tuple(sorted(satisfaction))
    evidence = EvidencePolicy()
    if "evidence" in data:
        value = _object(data["evidence"], frozenset({"accept", "report", "execution"}), "evidence", source, comment.start)
        accept = _string_list(value.get("accept"), "evidence.accept", source, comment.start)
        if any(item not in _EVIDENCE_KINDS for item in accept):
            raise _error("unknown evidence acceptance kind", source, comment.start)
        report = None
        if "report" in value:
            spec = _object(value["report"], frozenset({"no_skips", "complete_inventory", "required_rows"}),
                           "evidence.report", source, comment.start)
            rows = _string_list(spec.get("required_rows", []), "evidence.report.required_rows",
                                source, comment.start)
            try:
                report = ReportPolicy(spec.get("no_skips", True), spec.get("complete_inventory", True), rows)
            except InvalidRequest as error:
                raise _error(str(error), source, comment.start) from None
        try:
            if "execution" in value and value["execution"] != "exit_zero":
                raise InvalidRequest("evidence.execution must be exit_zero")
            evidence = EvidencePolicy(accept, report, value.get("execution"))
        except InvalidRequest as error:
            raise _error(str(error), source, comment.start) from None
    return GateDefinition(**common, template_checked=checked, required=required,
                          inputs=inputs, evidence=evidence, matrix=matrix,
                          satisfaction=satisfaction, weight=weight, retention=retention,
                          **edges)


def _metadata(lines: tuple[_Line, ...], index: int, kind: str, source: bytes
              ) -> tuple[dict, SourceSpan, int]:
    while index < len(lines) and not lines[index].text.strip(" \t"):
        index += 1
    if index == len(lines):
        raise _error(f"{kind} heading requires metadata", source, len(source))
    line = lines[index]
    stripped = line.text.lstrip(" ")
    indent = len(line.text) - len(stripped)
    match = _RESERVED.match(stripped)
    if indent > 3 or match is None or match.group(1) != kind:
        raise _error(f"{kind} heading requires its own metadata after blank lines", source, line.start)
    start = line.start + indent
    body_start = start + len(match.group().encode("utf-8"))
    end = source.find(b"-->", body_start)
    if end < 0:
        raise _error("unterminated reserved metadata comment", source, start)
    raw_body = source[body_start:end]
    if b"<!--" in raw_body or b"--" in raw_body:
        raise _error("unsafe delimiter inside metadata comment; use JSON Unicode escapes", source, body_start)
    last = index
    while last < len(lines) and lines[last].end < end + 3:
        last += 1
    if last == len(lines):
        raise _error("unterminated reserved metadata comment", source, start)
    last_content_end = lines[last].end - len(lines[last].ending)
    if source[end + 3:last_content_end].strip(b" \t"):
        raise _error("reserved metadata comment must occupy its own lines", source, end + 3)
    body = raw_body.decode("utf-8")
    return _json(body, source, body_start), SourceSpan(start, end + 3), last + 1


def parse_catalogue(source: bytes) -> Catalogue:
    """Parse UTF-8 bytes without normalization, execution, I/O or readiness inference.

    Definitions use canonical headings followed by their reserved JSON comment,
    with only blank lines in between. Other prose and ordinary HTML comments are
    opaque. ATX headings bound acceptance prose. Indented and fenced examples do
    not define gates or profiles. An unclosed fence extends to end of file, as
    in CommonMark, so its apparent definitions remain prose.
    """
    if not isinstance(source, bytes):
        raise CatalogueError("catalogue source must be bytes")
    try:
        decoded = source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise _error("catalogue is not valid UTF-8", source, error.start) from error
    if not _valid_unicode(decoded):
        bad = next(index for index, char in enumerate(decoded) if not _valid_unicode(char))
        raise _error("invalid control character in catalogue", source, len(decoded[:bad].encode("utf-8")))
    lines = _lines(source)
    inline_limits = _inline_limits(lines, len(source))
    records = []
    boundaries = []
    seen = {"gate": set(), "profile": set()}
    fence = None
    comment = False
    code_until = 0
    index = 0
    while index < len(lines):
        line = lines[index]
        text = line.text
        content_start = line.start
        if index == 0 and text.startswith("\ufeff"):
            text = text[1:]
            content_start += 3
        if fence is not None:
            close = re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(fence[1]) + r",}[ \t]*", text)
            if close:
                fence = None
            index += 1
            continue
        if comment:
            close = text.find("-->")
            if close >= 0:
                comment, code_until = _comments(text, source, content_start,
                                               inline_limits[index], close + 3)
            index += 1
            continue
        if line.start < code_until:
            if code_until < line.end:
                start = len(source[content_start:code_until].decode("utf-8"))
                comment, code_until = _comments(text, source, content_start,
                                               inline_limits[index], start)
            index += 1
            continue
        opening = _FENCE.fullmatch(text)
        if opening and (opening.group(1)[0] != "`" or "`" not in opening.group(2)):
            fence = (opening.group(1)[0], len(opening.group(1)))
            index += 1
            continue
        gate = _GATE_HEADER.fullmatch(text)
        profile = _PROFILE_HEADER.fullmatch(text)
        match = gate or profile
        if match:
            kind = "gate" if gate else "profile"
            identity = match.group(2) if gate else match.group(1)
            title_group = 3 if gate else 2
            title = match.group(title_group)
            if not _valid_id(identity, profile=kind == "profile"):
                raise _error(f"invalid {kind} ID", source, content_start)
            if identity in seen[kind]:
                raise _error(f"duplicate {kind} ID: {identity}", source, content_start)
            _text(title, f"{kind} title", source, content_start)
            if any(token in title for token in ("<!--", "-->", "--!>")):
                raise _error("HTML comment delimiters are not allowed in titles", source, content_start)
            seen[kind].add(identity)
            header = SourceSpan(content_start, line.end - len(line.ending))
            title_span = SourceSpan(content_start + len(text[:match.start(title_group)].encode("utf-8")),
                                    content_start + len(text[:match.end(title_group)].encode("utf-8")))
            metadata, comment_span, following = _metadata(lines, index + 1, kind, source)
            value = _definition(kind, identity, title, bool(gate and gate.group(1).lower() == "x"),
                                metadata, source, header, title_span, comment_span)
            records.append((value, following))
            boundaries.append(content_start)
            index = following
            continue
        if _GATE_LIKE.match(text) or _PROFILE_LIKE.match(text):
            raise _error("malformed reserved definition heading", source, content_start)
        # An indented code example is opaque, including its apparent metadata.
        if _indented_code(text):
            index += 1
            continue
        if _HEADING.match(text):
            boundaries.append(content_start)
        comment, code_until = _comments(text, source, content_start, inline_limits[index])
        index += 1
    gates = []
    profiles = []
    for value, following in records:
        position = bisect_right(boundaries, value.metadata_span.end)
        limit = boundaries[position] if position < len(boundaries) else len(source)
        body_lines = []
        for line_index in range(following, len(lines)):
            line = lines[line_index]
            if line.start >= limit:
                break
            body_lines.append(line)
        first = 0
        last = len(body_lines)
        while first < last and not body_lines[first].text.strip(" \t"):
            first += 1
        while last > first and not body_lines[last - 1].text.strip(" \t"):
            last -= 1
        if first < last:
            body_span = SourceSpan(body_lines[first].start,
                                   body_lines[last - 1].end - len(body_lines[last - 1].ending))
        else:
            body_span = SourceSpan(limit, limit)
        description = source[body_span.start:body_span.end].decode("utf-8")
        value = replace(value, description=description, description_span=body_span,
                        span=SourceSpan(value.header_span.start, max(value.metadata_span.end, body_span.end)))
        (gates if isinstance(value, GateDefinition) else profiles).append(value)
    return Catalogue(source, tuple(gates), tuple(profiles))


def _newline(source: bytes, definition: GateDefinition | ProfileDefinition) -> bytes:
    # The addressed heading determines the edit's local newline convention.
    tail = source[definition.header_span.end:]
    if tail.startswith(b"\r\n"):
        return b"\r\n"
    if tail.startswith(b"\r"):
        return b"\r"
    return b"\n"


def _comment(kind: str, metadata: dict, source: bytes, offset: int) -> bytes:
    """Encode a metadata object as comment-safe ASCII JSON."""
    try:
        encoded = json.dumps(metadata, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError) as error:
        raise _error(f"replacement metadata is not JSON: {error}", source, offset) from error
    # HTML comment delimiters remain inert even inside JSON strings.
    encoded = encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    encoded = encoded.replace("--", "\\u002d\\u002d")
    return ("<!-- " + kind + ": " + encoded + " -->").encode("ascii")


def _admitted(document: object, kind: object) -> None:
    if not isinstance(document, Catalogue):
        raise CatalogueError("document must be a parsed Catalogue")
    # Do not trust caller-forged or dataclasses.replace-modified source spans.
    if parse_catalogue(document.source) != document:
        raise CatalogueError("catalogue values do not match their original source", document.source)
    if not isinstance(kind, str) or kind not in {"gate", "profile"}:
        raise CatalogueError("definition kind must be gate or profile", document.source)


def _unchanged(before: tuple, after: tuple, result: bytes) -> None:
    """Every definition in `before` must survive with exactly its meaning."""
    if len(before) != len(after) or any(
            type(old) is not type(new) or _meaning(old) != _meaning(new)
            for old, new in zip(before, after)):
        raise CatalogueError("authoring change altered an unaddressed definition", result)


def add_definition(document: Catalogue, kind: str, identity: str, *, title: str,
                   metadata: dict, description: str = "") -> Catalogue:
    """Append one new definition, leaving every existing byte in place.

    The stable ID must be unused for its kind. The whole result is reparsed and
    must contain exactly the previous definitions plus the requested one with
    the requested meaning; text that parses as anything else is rejected.
    """
    _admitted(document, kind)
    source = document.source
    existing = document.gates if kind == "gate" else document.profiles
    if not isinstance(identity, str) or not _valid_id(identity, profile=kind == "profile"):
        raise _error(f"invalid {kind} ID", source, len(source))
    if any(item.id == identity for item in existing):
        raise _error(f"{kind} ID already exists: {identity}", source, len(source))
    _text(title, "title", source, len(source))
    if any(char in title for char in "\r\n") or any(
            token in title for token in ("<!--", "-->", "--!>")):
        raise _error("title must occupy one line", source, len(source))
    if not isinstance(metadata, dict):
        raise _error("metadata must be an object", source, len(source))
    if not isinstance(description, str) or not _valid_unicode(description):
        raise _error("description must be valid Unicode text", source, len(source))
    newline = b"\r\n" if b"\r\n" in source else b"\r" if b"\r" in source else b"\n"
    heading = (f"- [ ] **{identity} — {title}**" if kind == "gate"
               else f"## Profile {identity} — {title}").encode("utf-8")
    block = heading + newline + newline + _comment(kind, metadata, source, len(source)) + newline
    if description:
        block += newline + description.encode("utf-8") + newline
    separator = b""
    if source and not source.endswith((b"\r", b"\n")):
        separator = newline + newline
    elif source and not source.endswith((newline + newline,)):
        separator = newline
    result = source + separator + block
    edited = parse_catalogue(result)
    old = document.gates + document.profiles
    kept = tuple(item for item in edited.gates + edited.profiles
                 if not (item.id == identity
                         and isinstance(item, GateDefinition if kind == "gate"
                                        else ProfileDefinition)))
    _unchanged(old, kept, result)
    added = next((item for item in (edited.gates if kind == "gate" else edited.profiles)
                  if item.id == identity), None)
    if added is None or added.title != title or added.description != description:
        raise CatalogueError("added definition does not parse as requested", result)
    return edited


def remove_definition(document: Catalogue, kind: str, identity: str) -> Catalogue:
    """Remove one definition's heading, metadata and acceptance prose.

    Bytes outside that block are untouched and every other definition keeps its
    meaning. References to the removed ID are not rewritten here; a whole
    proposal is validated for dangling references before it can be published.
    """
    _admitted(document, kind)
    source = document.source
    definition = next((item for item in (document.gates if kind == "gate" else document.profiles)
                       if item.id == identity), None)
    if definition is None:
        raise CatalogueError(f"unknown {kind} ID: {identity}", source)
    end = max(definition.metadata_span.end, definition.description_span.end
              if definition.description else definition.metadata_span.end)
    # Take the rest of the final line and the blank lines that follow it.
    while end < len(source):
        stop = min((position for position in (source.find(b"\r", end), source.find(b"\n", end))
                    if position >= 0), default=len(source))
        if source[end:stop].strip(b" \t"):
            break
        end = stop + (2 if source[stop:stop + 2] == b"\r\n" else 1)
        end = min(end, len(source))
    line_start = max(source.rfind(b"\r", 0, definition.header_span.start),
                     source.rfind(b"\n", 0, definition.header_span.start)) + 1
    if source[line_start:definition.header_span.start].strip(b" \t\xef\xbb\xbf"):
        line_start = definition.header_span.start
    start = definition.header_span.start if line_start == 0 else line_start
    result = source[:start] + source[end:]
    edited = parse_catalogue(result)
    remaining = tuple(item for item in document.gates + document.profiles if item is not definition)
    _unchanged(remaining, edited.gates + edited.profiles, result)
    return edited


def replace_definition(document: Catalogue, kind: str, identity: str, *,
                       title: str | None = None, description: str | None = None,
                       metadata: dict | None = None) -> Catalogue:
    """Return a fully revalidated catalogue with only addressed byte ranges changed.

    ``metadata`` replaces the whole metadata object and must retain the stable ID.
    ``None`` means leave a field untouched; an empty description removes its body.
    Callers publish the returned bytes using their separate publication boundary.
    """
    if not isinstance(document, Catalogue):
        raise CatalogueError("document must be a parsed Catalogue")
    # Do not trust caller-forged or dataclasses.replace-modified source spans.
    admitted = parse_catalogue(document.source)
    if admitted != document:
        raise CatalogueError("catalogue values do not match their original source", document.source)
    if not isinstance(kind, str) or kind not in {"gate", "profile"}:
        raise CatalogueError("definition kind must be gate or profile", document.source)
    definitions = document.gates if kind == "gate" else document.profiles
    definition = next((item for item in definitions if item.id == identity), None)
    if definition is None:
        raise CatalogueError(f"unknown {kind} ID: {identity}", document.source)
    edits = []
    if title is not None:
        _text(title, "title", document.source, definition.title_span.start)
        if any(char in title for char in "\r\n") or any(token in title for token in ("<!--", "-->", "--!>")):
            raise _error("title must occupy one line", document.source, definition.title_span.start)
        edits.append((definition.title_span, title.encode("utf-8")))
    if metadata is not None:
        if not isinstance(metadata, dict):
            raise _error("replacement metadata must be an object", document.source, definition.metadata_span.start)
        edits.append((definition.metadata_span,
                      _comment(kind, metadata, document.source, definition.metadata_span.start)))
    if description is not None:
        if not isinstance(description, str) or not _valid_unicode(description):
            raise _error("description must be valid Unicode text", document.source,
                         definition.description_span.start)
        replacement = description.encode("utf-8")
        if definition.description_span.start == definition.description_span.end and replacement:
            newline = _newline(document.source, definition)
            before = document.source[:definition.description_span.start]
            if before and not before.endswith((b"\r", b"\n")):
                replacement = newline + newline + replacement
            elif before and not before.endswith((newline + newline,)):
                replacement = newline + replacement
            if definition.description_span.end < len(document.source):
                replacement += newline + newline
        edits.append((definition.description_span, replacement))
    result = document.source
    for span, replacement in sorted(edits, key=lambda pair: pair[0].start, reverse=True):
        result = result[:span.start] + replacement + result[span.end:]
    edited = parse_catalogue(result)
    # Description/title text may contain reserved syntax. Do not let an edit add,
    # remove or rename any other definition through an accidental Markdown parse.
    if (tuple(item.id for item in edited.gates) != tuple(item.id for item in document.gates) or
            tuple(item.id for item in edited.profiles) != tuple(item.id for item in document.profiles)):
        raise CatalogueError("localized edit changed catalogue identities", result)
    for old, new in zip(document.gates + document.profiles, edited.gates + edited.profiles):
        target = old.id == identity and isinstance(old, GateDefinition if kind == "gate" else ProfileDefinition)
        if target:
            if title is not None and new.title != title:
                raise CatalogueError("replacement title changed its parsed meaning", result, new.title_span.start)
            if description is not None and new.description != description:
                raise CatalogueError("replacement description is not a standalone acceptance body", result,
                                     new.description_span.start)
        elif _meaning(old) != _meaning(new):
            raise CatalogueError("localized edit changed an unaddressed definition", result, new.header_span.start)
    return edited


def _meaning(value: GateDefinition | ProfileDefinition) -> tuple:
    common = (value.id, value.title, value.description)
    if isinstance(value, GateDefinition):
        return common + (value.template_checked, value.required, value.requires, value.after,
                         value.consumes, value.inputs, value.evidence, value.matrix,
                         value.satisfaction, value.weight, value.retention)
    return common + (value.action, value.gates, value.requirements, value.allow_empty,
                     value.max_gate_weight_ms)
