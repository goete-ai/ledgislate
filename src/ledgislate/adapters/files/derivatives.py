"""Explicit lossy derivatives whose every claim is checkable (16.04).

A derivative is new evidence derived from one original capture by a declared,
versioned transformation with an explicit configuration. Its document records
the source (capture, object, size), the transformation identity and config,
the facts it extracted and a completeness annotation: which facts are known,
which are unknown because the source did not state them, and what was
dropped. It is always lossy and never the original.

Built-in transformations are deterministic and run only when explicitly
requested; nothing here calls a model or any external code. Because they are
deterministic, a derivative document — whether produced here or supplied by
other explicit code — is accepted only if recomputing the transformation from
the verified source bytes yields exactly its facts and completeness. A
document cannot claim a fact its source lacks, mark an unknown field as
known, or hide truncation. Free text a tool wants to keep goes in
`annotation`, which is stored as unverified and never read as a fact.

Transformations:

- `junit-summary.v1`: totals of a JUnit XML report and the names of failing
  test cases (up to `max_failures`, default 50). A total is known only if
  every suite states it; otherwise it is unknown, never guessed.
- `log-excerpts.v1`: the lines of a text log containing any of `patterns`
  (up to `max_lines`, default 200), with line numbers, the totals and whether
  anything was dropped.
"""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree

from ledgislate.domain.errors import InvalidRequest

SCHEMA = 1
KIND = "ledgislate-derivative"
TOTALS = ("tests", "failures", "errors", "skipped")
MAX_SOURCE = 64 << 20


def _config(config, allowed: dict) -> dict:
    if config is None:
        config = {}
    if type(config) is not dict or set(config) - set(allowed):
        raise InvalidRequest("transformation config accepts " + ", ".join(sorted(allowed)))
    merged = {**{k: v for k, (v, _) in allowed.items()}, **config}
    for name, (_, check) in allowed.items():
        if not check(merged[name]):
            raise InvalidRequest(f"transformation config {name} is invalid")
    return merged


def junit_summary(source: bytes, config=None) -> tuple[dict, dict]:
    config = _config(config, {"max_failures": (50, lambda v: type(v) is int and 0 <= v <= 10000)})
    try:
        root = ElementTree.fromstring(source)
    except ElementTree.ParseError as error:
        raise InvalidRequest(f"the source is not a complete JUnit XML report: {error}") from None
    suites = [root] if root.tag == "testsuite" else (
        root.findall("testsuite") if root.tag == "testsuites" else None)
    if suites is None:
        raise InvalidRequest("the source is not a JUnit report (no testsuite element)")
    facts, known, unknown = {"suites": len(suites)}, ["suites"], []
    for name in TOTALS:
        values = [suite.get(name) for suite in suites]
        if suites and all(v is not None and v.isdigit() for v in values):
            facts[name] = sum(int(v) for v in values)
            known.append(name)
        else:
            unknown.append(name)  # The source does not state it for every suite.
    failing = [f"{case.get('classname', '')}::{case.get('name', '')}"
               for suite in suites for case in suite.iter("testcase")
               if case.find("failure") is not None or case.find("error") is not None]
    facts["failing_cases"] = failing[:config["max_failures"]]
    known.append("failing_cases")
    dropped = {"failing_cases": len(failing) - len(facts["failing_cases"])}
    completeness = {"lossy": True, "known": sorted(known), "unknown": sorted(unknown),
                    "truncated": dropped["failing_cases"] > 0, "dropped": dropped}
    return facts, completeness


def log_excerpts(source: bytes, config=None) -> tuple[dict, dict]:
    config = _config(config, {
        "patterns": (["error", "fail", "Traceback"],
                     lambda v: type(v) is list and v and all(isinstance(p, str) and p for p in v)),
        "max_lines": (200, lambda v: type(v) is int and 1 <= v <= 100000)})
    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidRequest("the source log is not UTF-8 text") from None
    lines = text.splitlines()
    matched = [(number, line) for number, line in enumerate(lines, 1)
               if any(p in line for p in config["patterns"])]
    kept = matched[:config["max_lines"]]
    facts = {"total_lines": len(lines), "matched_lines": len(matched),
             "excerpts": [{"line": n, "text": t} for n, t in kept],
             "ends_with_newline": text.endswith("\n") or not text}
    completeness = {"lossy": True, "known": sorted(facts), "unknown": [],
                    "truncated": len(kept) < len(matched),
                    "dropped": {"unmatched_lines": len(lines) - len(matched),
                                "matched_lines": len(matched) - len(kept)}}
    return facts, completeness


TRANSFORMATIONS = {"junit-summary.v1": junit_summary, "log-excerpts.v1": log_excerpts}


def derive(transformation: str, config, source: bytes, *, capture: str, object_id: str) -> dict:
    """Run one declared transformation over verified source bytes."""
    function = TRANSFORMATIONS.get(transformation)
    if function is None:
        raise InvalidRequest(f"unknown transformation {transformation!r}; declared: "
                             + ", ".join(sorted(TRANSFORMATIONS)))
    if not isinstance(source, bytes) or len(source) > MAX_SOURCE:
        raise InvalidRequest("a transformation reads at most 64 MiB of source bytes")
    facts, completeness = function(source, config)
    return {"schema": SCHEMA, "kind": KIND,
            "transformation": {"id": transformation, "config": config or {}},
            "source": {"capture": capture, "object": object_id, "size": len(source)},
            "facts": facts, "completeness": completeness, "annotation": None}


def verify(document: object, source: bytes, *, capture: str, object_id: str) -> dict:
    """Accept a supplied derivative only if its claims recompute exactly from the source."""
    fields = {"schema", "kind", "transformation", "source", "facts", "completeness",
              "annotation"}
    if type(document) is not dict or set(document) != fields or document["schema"] != SCHEMA \
            or document["kind"] != KIND:
        raise InvalidRequest("a derivative document has exactly schema, kind, transformation, "
                             "source, facts, completeness and annotation")
    transformation = document["transformation"]
    if type(transformation) is not dict or set(transformation) != {"id", "config"}:
        raise InvalidRequest("a derivative names its transformation id and config")
    annotation = document["annotation"]
    if annotation is not None and not isinstance(annotation, str):
        raise InvalidRequest("a derivative annotation is free text or null")
    expected = derive(transformation["id"], transformation["config"], source,
                      capture=capture, object_id=object_id)
    if document["source"] != expected["source"]:
        raise InvalidRequest("the derivative names another source capture, object or size")
    if document["facts"] != expected["facts"]:
        claimed, actual = document["facts"], expected["facts"]
        extra = sorted(set(claimed) - set(actual)) if type(claimed) is dict else []
        raise InvalidRequest("the derivative claims facts its source does not support"
                             + (f" (not in the source: {', '.join(extra)})" if extra else ""))
    if document["completeness"] != expected["completeness"]:
        raise InvalidRequest("the derivative's completeness annotation does not match its "
                             "source (unknown or dropped facts cannot be claimed complete)")
    return {**expected, "annotation": annotation}


__all__ = ["KIND", "TRANSFORMATIONS", "derive", "verify"]
