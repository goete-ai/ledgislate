"""Versioned content normalizers a gate may opt into per path pattern (24.02).

A normalizer maps a file's bytes to a normalized identity that a gate's input
projection uses in place of the raw content identity, so a change the gate
cannot observe does not stale it. Normalizers are reviewed product code, run
in-process, and are conservative: when a file cannot be normalized with
certainty (binary, undecodable, unparsable) the normalizer returns None and
the raw identity is used, so any change counts. The identity names the
normalizer and its version; upgrading one is a new identity and therefore a
policy revision. No project-supplied normalizer code is ever loaded.

- `whitespace@1` turns CRLF and CR line endings into LF and removes trailing
  spaces and tabs from every line. Files containing a NUL byte are binary.
- `python-comments@1` removes ordinary comments found by the standard
  `tokenize` module and the whitespace before them, keeping every line, so
  line numbers never move: editing, adding or removing a trailing comment or
  the text of a comment line is ignored, while adding or removing a whole
  line is a change. Docstrings and every other string are untouched. These
  comments are kept as significant: a shebang, an encoding declaration on
  line 1 or 2, pragmas (`type:`, `noqa`, `pragma`, `pylint:`, `fmt:`,
  `isort:`, `mypy:`, `pyright:`, `ruff:`, `nosec`, `pyre-`) and anything
  containing `>>>`. The detected source encoding and any byte-order mark are
  part of the identity.
"""

from __future__ import annotations

import hashlib
import io
import re
import tokenize

from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain import normalizers as registry

_PRAGMA = re.compile(rb"#\s*(type:|noqa|pragma|pylint:|fmt:|isort:|mypy:|pyright:|ruff:|"
                     rb"nosec|pyre-)", re.IGNORECASE)
_CODING = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+")


def _identity(name: str, *parts: bytes) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big") + part)
    return f"{name}=sha256:{digest.hexdigest()}"


def whitespace_v1(data: bytes) -> str | None:
    if b"\0" in data:
        return None  # Binary content is never normalized.
    lines = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
    return _identity("whitespace@1", b"\n".join(line.rstrip(b" \t") for line in lines))


def _significant(comment: bytes, row: int) -> bool:
    if row == 1 and comment.startswith(b"#!"):
        return True
    if row <= 2 and _CODING.match(comment):
        return True
    return bool(_PRAGMA.match(comment)) or b">>>" in comment


def python_comments_v1(data: bytes) -> str | None:
    if b"\0" in data:
        return None
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        tokens = list(tokenize.tokenize(io.BytesIO(data).readline))
    except (SyntaxError, tokenize.TokenError, UnicodeDecodeError, LookupError, ValueError):
        return None  # A file that does not tokenize counts as changed.
    lines = data.splitlines(keepends=True)
    cuts: dict[int, int] = {}
    for token in tokens:
        if token.type != tokenize.COMMENT:
            continue
        row, col = token.start
        raw = token.string.encode(encoding)
        if _significant(raw, row):
            continue
        line = lines[row - 1]
        try:
            text = line.decode(encoding)
        except UnicodeDecodeError:
            return None
        if text[col:].rstrip("\r\n") != token.string:
            return None  # The comment must run to the end of its physical line.
        cuts[row] = len(text[:col].encode(encoding))
    if not cuts:
        body = data
    else:
        kept = []
        for number, line in enumerate(lines, 1):
            if number in cuts:
                ending = line[len(line.rstrip(b"\r\n")):]
                line = line[:cuts[number]].rstrip(b" \t\f") + ending
            kept.append(line)
        body = b"".join(kept)
    bom = b"bom" if data.startswith(b"\xef\xbb\xbf") else b""
    return _identity("python-comments@1", encoding.encode("ascii"), bom, body)


NORMALIZERS = {"whitespace@1": whitespace_v1, "python-comments@1": python_comments_v1}
MAX_BYTES = 8_388_608  # Larger files keep their raw identity.


if set(NORMALIZERS) != registry.NAMES:
    raise InvalidRequest("normalizer implementations differ from the registered identities")


def normalize(name: str, data: bytes | None) -> str | None:
    """The normalized identity of `data`, or None when the raw identity must be used."""
    registry.require(name)
    if data is None or len(data) > MAX_BYTES:
        return None
    if name not in NORMALIZERS:
        raise InvalidRequest(f"normalizer {name} has no implementation")
    return NORMALIZERS[name](data)


__all__ = ["MAX_BYTES", "NORMALIZERS", "normalize"]
