"""Read-only local-link validation for maintained documentation and examples.

This is a deliberately local Markdown/HTML link checker, not a renderer or a web
crawler. Historical verification snapshots are not documentation source inputs.
"""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit


_FOLDERS = ("doc", "spec", "examples", "tools")
_ESCAPE = re.compile(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~ ])")


def _blank(text: str) -> str:
    return "".join("\n" if char == "\n" else " " for char in text)


def _without_comments(text: str) -> str:
    """Mask real comments without treating code-span literals as HTML syntax.

    Keep inline code text here because it contributes to Markdown heading slugs.
    Comments take precedence over backticks inside their bodies; a backtick in
    a comment must not consume its closing delimiter or later document content.
    """
    output = list(text)
    cursor = 0
    while cursor < len(text):
        if text[cursor] == "\\":
            cursor += 2
            continue
        if text.startswith("<!--", cursor):
            closing = text.find("-->", cursor + 4)
            end = len(text) if closing < 0 else closing + 3
            output[cursor:end] = _blank(text[cursor:end])
            cursor = end
            continue
        if text[cursor] == "`":
            run = re.match(r"`+", text[cursor:])[0]
            end = cursor + len(run)
            pattern = re.compile(r"(?<!`)" + re.escape(run) + r"(?!`)")
            closing = pattern.search(text, end)
            cursor = closing.end() if closing else end
            continue
        cursor += 1
    return "".join(output)


def _prose(text: str) -> str:
    """Mask comments, fenced blocks and indented code, preserving line offsets."""
    output = []
    fence = None
    indented = False
    blank_before = True
    for line in text.splitlines(keepends=True):
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line.rstrip("\r\n"))
        if fence is not None:
            output.append(_blank(line))
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence) and not match[2].strip():
                fence = None
        elif match and not (match[1][0] == "`" and "`" in match[2]):
            fence = match[1]
            output.append(_blank(line))
        elif (line.startswith("    ") or line.startswith("\t")) and (blank_before or indented):
            indented = True
            output.append(_blank(line))
        else:
            indented = indented and not line.strip()
            output.append(line)
        blank_before = not line.strip()
    return _without_comments("".join(output))


def _without_code(text: str) -> str:
    output = list(text)
    cursor = 0
    while cursor < len(text):
        if text[cursor] == "\\":
            cursor += 2
            continue
        if text[cursor] != "`":
            cursor += 1
            continue
        run = re.match(r"`+", text[cursor:])[0]
        end = cursor + len(run)
        pattern = re.compile(r"(?<!`)" + re.escape(run) + r"(?!`)")
        closing = pattern.search(text, end)
        if closing:
            output[cursor:closing.end()] = _blank(text[cursor:closing.end()])
            cursor = closing.end()
        else:
            cursor = end
    return "".join(output)


def _label(text: str) -> str:
    return " ".join(_ESCAPE.sub(r"\1", unescape(text)).split()).casefold()


def _destination(text: str, start: int, *, inline: bool) -> tuple[str, int] | None:
    """Parse a destination and optional title; start follows '(' for inline."""
    cursor = start
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if cursor == len(text):
        return None
    if text[cursor] == "<":
        begin = cursor + 1
        cursor = begin
        while cursor < len(text) and text[cursor] not in ">\n":
            cursor += 2 if text[cursor] == "\\" else 1
        if cursor >= len(text) or text[cursor] != ">":
            return None
        target = text[begin:cursor]
        cursor += 1
    else:
        begin = cursor
        depth = 0
        while cursor < len(text):
            char = text[cursor]
            if char == "\\" and cursor + 1 < len(text):
                cursor += 2
                continue
            if char.isspace() or char == ")" and depth == 0:
                break
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            cursor += 1
        if depth:
            return None
        target = text[begin:cursor]
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if cursor < len(text) and text[cursor] in "\"'(":
        closing = ")" if text[cursor] == "(" else text[cursor]
        cursor += 1
        while cursor < len(text) and text[cursor] != closing:
            cursor += 2 if text[cursor] == "\\" else 1
        if cursor >= len(text):
            return None
        cursor += 1
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
    if inline:
        if cursor >= len(text) or text[cursor] != ")":
            return None
        cursor += 1
    elif cursor != len(text):
        return None
    return _ESCAPE.sub(r"\1", unescape(target)), cursor


def _bracket_end(text: str, start: int) -> int | None:
    depth = 1
    cursor = start + 1
    while cursor < len(text):
        if text[cursor] == "\\":
            cursor += 2
            continue
        if text[cursor] == "[":
            depth += 1
        elif text[cursor] == "]":
            depth -= 1
            if depth == 0:
                return cursor
        cursor += 1
    return None


class _HTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors: set[str] = set()
        self.links: list[tuple[int, str, str]] = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if value is None:
                continue
            if key == "id" or tag == "a" and key == "name":
                self.anchors.add(value)
            if key == "href" or key == "src" and tag in {"img", "script", "iframe", "source"}:
                self.links.append((self.getpos()[0], value, "html"))

    handle_startendtag = handle_starttag


def _links(text: str, source: str) -> list[tuple[int, str, str]]:
    prose = _without_code(_prose(text))
    references = {}
    output = []
    definition = re.compile(r"^ {0,3}\[([^\]\n]+)\]:[ \t]*(.*)$", re.M)
    for match in definition.finditer(prose):
        parsed = _destination(match[2].rstrip("\r"), 0, inline=False)
        if parsed is None:
            raise ValueError(f"Malformed link definition: {source}:{prose.count(chr(10), 0, match.start()) + 1}")
        label = _label(match[1])
        if label in references and references[label] != parsed[0]:
            raise ValueError(f"Conflicting link definition: {source}: {label}")
        references[label] = parsed[0]
        output.append((prose.count("\n", 0, match.start()) + 1, parsed[0], "definition"))
    prose = definition.sub(lambda match: _blank(match[0]), prose)
    html = _HTML()
    html.feed(prose)
    output.extend(html.links)
    # Local angle destinations are accepted alongside normal URI autolinks.
    for match in re.finditer(r"<((?:\.{1,2}/|#)[^<>\s]+)>", prose):
        output.append((prose.count("\n", 0, match.start()) + 1, unescape(match[1]), "angle"))
    cursor = 0
    while cursor < len(prose):
        if prose[cursor] == "\\":
            cursor += 2
            continue
        if prose[cursor] != "[":
            cursor += 1
            continue
        end = _bracket_end(prose, cursor)
        if end is None:
            cursor += 1
            continue
        label = prose[cursor + 1:end]
        line = prose.count("\n", 0, cursor) + 1
        next_pos = end + 1
        if next_pos < len(prose) and prose[next_pos] == "(":
            parsed = _destination(prose, next_pos + 1, inline=True)
            if parsed is None:
                raise ValueError(f"Malformed inline link: {source}:{line}")
            output.append((line, parsed[0], "image" if cursor and prose[cursor - 1] == "!" else "inline"))
            if "[" in label:
                output.extend((line + nested_line - 1, target, kind)
                              for nested_line, target, kind in _links(label, source))
            cursor = parsed[1]
        elif next_pos < len(prose) and prose[next_pos] == "[":
            ref_end = _bracket_end(prose, next_pos)
            if ref_end is None:
                raise ValueError(f"Malformed reference link: {source}:{line}")
            reference = _label(prose[next_pos + 1:ref_end] or label)
            if reference not in references:
                raise ValueError(f"Undefined link reference: {source}:{line}: {reference}")
            output.append((line, references[reference], "reference"))
            cursor = ref_end + 1
        elif _label(label) in references:
            output.append((line, references[_label(label)], "reference"))
            cursor = end + 1
        else:
            cursor = end + 1
    return sorted(output)


def _anchors(text: str, *, markdown: bool) -> set[str]:
    prose = _prose(text) if markdown else text
    html = _HTML()
    html.feed(_without_code(prose) if markdown else prose)
    anchors = set(html.anchors)
    if not markdown:
        return anchors
    headings = []
    lines = prose.splitlines()
    for index, line in enumerate(lines):
        atx = re.match(r"^ {0,3}#{1,6}(?:[ \t]+(.*?)|[ \t]*)$", line)
        if atx:
            headings.append(re.sub(r"[ \t]+#+[ \t]*$", "", atx[1] or ""))
        elif index and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", line) and lines[index - 1].strip():
            headings.append(lines[index - 1].strip())
    generated = set()
    for heading in headings:
        rendered = re.sub(r"!?\[([^\]]+)\]\([^)]*\)", r"\1", heading)
        rendered = _ESCAPE.sub(r"\1", unescape(re.sub(r"<[^>]+>", "", rendered)))
        slug = "".join(char for char in rendered.lower()
                       if unicodedata.category(char)[0] in "LMN" or char in " _-").replace(" ", "-")
        candidate, suffix = slug, 0
        while candidate in generated:
            suffix += 1
            candidate = f"{slug}-{suffix}"
        generated.add(candidate)
        anchors.add(candidate)
    return anchors


def check_links(root: Path) -> dict:
    """Validate local targets/fragments; return facts or raise a diagnostic ValueError.

    Scope: README.md and Markdown recursively in doc/spec/examples/tools. Remote
    schemes and protocol-relative URLs are classified but never fetched. Local
    paths must stay within root, including resolved symlinks. Fragment checks use
    Markdown heading slugs, explicit HTML IDs and HTML anchor names.
    """
    root = Path(root).resolve()
    if not root.is_dir() or not (root / "README.md").is_file():
        raise ValueError("Link check requires a source root with README.md")
    documents = [root / "README.md"]
    for folder in _FOLDERS:
        directory = root / folder
        if directory.exists():
            if not directory.resolve().is_relative_to(root):
                raise ValueError(f"Documentation directory escapes root: {folder}")
            documents.extend(sorted(directory.rglob("*.md")))
    facts = []
    fragments = 0
    remote = 0
    cache = {}
    for path in documents:
        source = path.relative_to(root).as_posix()
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"Documentation source escapes root: {source}")
        text = path.read_text(encoding="utf-8")
        for line, target, kind in _links(text, source):
            diagnostic = f"{source}:{line} -> {target}"
            try:
                parsed = urlsplit(target)
            except ValueError as exc:
                raise ValueError(f"Malformed local link: {diagnostic}: {exc}") from exc
            if parsed.scheme.lower() == "file":
                raise ValueError(f"Absolute local link is forbidden: {diagnostic}")
            if parsed.scheme or parsed.netloc:
                remote += 1
                continue
            try:
                local = unquote(parsed.path, errors="strict")
                fragment = unquote(parsed.fragment, errors="strict")
            except UnicodeError as exc:
                raise ValueError(f"Invalid link encoding: {diagnostic}") from exc
            if "\x00" in local or "\\" in local or local.startswith("/"):
                raise ValueError(f"Unsafe local link: {diagnostic}")
            destination = (path.parent / local).resolve() if local else path.resolve()
            if not destination.is_relative_to(root):
                raise ValueError(f"Local link escapes root: {diagnostic}")
            if not destination.exists():
                raise ValueError(f"Broken local link: {diagnostic}")
            if fragment:
                suffix = destination.suffix.lower()
                if suffix not in {".md", ".html", ".htm"} or not destination.is_file():
                    raise ValueError(f"Cannot verify local fragment in this target type: {diagnostic}")
                if destination not in cache:
                    cache[destination] = _anchors(destination.read_text(encoding="utf-8"), markdown=suffix == ".md")
                if fragment not in cache[destination]:
                    raise ValueError(f"Broken local fragment: {diagnostic}")
                fragments += 1
            facts.append({"source": source, "line": line, "target": target, "kind": kind,
                          "destination": destination.relative_to(root).as_posix(), "fragment": fragment})
    return {"schema": 1, "ok": True, "scope": ["README.md", *[folder + "/**/*.md" for folder in _FOLDERS]],
            "documents": [path.relative_to(root).as_posix() for path in documents],
            "checked_local_links": len(facts), "checked_fragments": fragments,
            "remote_links_not_fetched": remote, "links": facts}
