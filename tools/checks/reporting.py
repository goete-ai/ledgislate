"""Independent, conservative accounting for isolated unittest processes.

The append-only journal is flushed before a test starts and after every observed
event. A process killed inside a test therefore leaves its discovery and start
records. This module does not import the application or its ledger.
"""
from __future__ import annotations

from collections import Counter
import json
import functools
from pathlib import Path
import platform
import sys
import traceback
from typing import Iterable, Sequence
import unittest


SCHEMA = 1
OUTCOMES = frozenset({
    "passed", "failed", "error", "skipped", "expected_failure",
    "unexpected_success", "interrupted",
})
_TEST_HOOKS = (
    "run", "__call__", "setUp", "tearDown", "setUpClass", "tearDownClass",
    "asyncSetUp", "asyncTearDown", "_callSetUp", "_callTestMethod",
    "_callTearDown", "_callCleanup", "doCleanups", "doClassCleanups",
)
_SKIP_WRAPPER_CODE = unittest.skip("source provenance")(lambda: None).__code__


def _integer(value: object) -> bool:
    return type(value) is int and value >= 0


def _identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _constant(value: str) -> None:
    raise ValueError(f"nonfinite JSON value: {value}")


def read_events(path: str | Path) -> list[dict]:
    """Read a journal, retaining valid rows and explicit corruption findings.

    A missing file, incomplete final line, duplicate JSON key or malformed row
    becomes a protocol error rather than an exception that loses earlier rows.
    """
    events = []
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        return [{"event": "protocol_error", "message": f"journal unreadable: {exc}"}]
    for line_number, raw in enumerate(data.splitlines(keepends=True), 1):
        try:
            if not raw.endswith(b"\n"):
                raise ValueError("incomplete final journal line")
            item = json.loads(
                raw.decode("utf-8"), object_pairs_hook=_object,
                parse_constant=_constant,
            )
            if not isinstance(item, dict):
                raise ValueError("journal row must be an object")
            events.append(item)
        except (UnicodeError, ValueError) as exc:
            events.append({
                "event": "protocol_error",
                "message": f"journal line {line_number}: {exc}",
            })
    return events


def summarize(
    events: Iterable[dict], *, returncode: int | None,
    expected_ids: tuple[str, ...] | None = None,
    inputs_unchanged: bool = True, unavailable_reason: str | None = None,
    timed_out: bool = False,
) -> dict:
    """Require complete discovery, execution and terminal accounting to pass.

    Skips and expected failures are retained as their actual outcome classes;
    neither satisfies a required complete-suite row. ``expected_ids`` binds a
    caller's independent case inventory when supplied, including missing cases
    that discovery itself cannot detect.
    """
    errors: list[str] = []
    discovered: list[str] = []
    started: list[str] = []
    outcomes: dict[str, str] = {}
    outcome_rows: list[dict] = []
    fixtures: list[dict] = []
    subtests: list[dict] = []
    origins: dict[str, dict] = {}
    header = None
    finished = None
    discovery_seen = False
    active = None
    expected = None
    if expected_ids is not None:
        expected = list(expected_ids)
        if any(not _identifier(item) for item in expected):
            errors.append("expected IDs must be nonempty strings")
            expected = [item for item in expected if _identifier(item)]
        if len(expected) != len(set(expected)):
            errors.append("duplicate expected IDs")
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            errors.append(f"event {index} is not an object")
            continue
        kind = event.get("event")
        if not isinstance(kind, str):
            errors.append(f"event {index} has an invalid event name")
            continue
        if event.get("schema") != SCHEMA or type(event.get("schema")) is not int:
            errors.append(f"event {index} has an invalid schema")
        if not _integer(event.get("seq")) or event["seq"] != index:
            errors.append(f"event {index} has an invalid sequence")
        if finished is not None:
            errors.append(f"event {index} occurs after the finished footer")
        if kind != "header" and header is None:
            errors.append(f"event {index} precedes the header")
        if kind == "header":
            if index != 0 or header is not None:
                errors.append("header must occur exactly once at the beginning")
            header = event
        elif kind == "discovery":
            if discovery_seen or started or outcomes or fixtures:
                errors.append("discovery must occur once before execution")
            discovery_seen = True
            ids = event.get("ids")
            if not isinstance(ids, list) or any(not _identifier(item) for item in ids):
                errors.append("discovery IDs must be a list of nonempty strings")
            else:
                if len(ids) != len(set(ids)):
                    errors.append("duplicate discovered IDs")
                discovered.extend(ids)
                sources = event.get("origins")
                if not isinstance(sources, dict) or set(sources) != set(ids):
                    errors.append("discovery must account for every test's source origin")
                else:
                    for identifier, origin in sources.items():
                        if not isinstance(origin, dict) or not _identifier(origin.get("module")):
                            errors.append(f"invalid test origin: {identifier}")
                            continue
                        source = origin.get("path")
                        if origin.get("kind") == "source":
                            if (
                                not _identifier(source) or source.startswith("/")
                                or any(part in {"", ".", ".."} for part in source.split("/"))
                                or Path(source).suffix not in {".py", ".pyw"}
                            ):
                                errors.append(f"invalid source-relative origin: {identifier}")
                        elif origin.get("kind") == "loader_error":
                            if origin.get("module") != "unittest.loader" or source is not None:
                                errors.append(f"invalid loader diagnostic origin: {identifier}")
                        else:
                            errors.append(f"unknown test origin kind: {identifier}")
                        origins[identifier] = origin
        elif kind in {"start", "outcome", "subtest", "fixture"}:
            if not discovery_seen:
                errors.append(f"{kind} precedes discovery")
            identifier = event.get("id")
            if not _identifier(identifier):
                errors.append(f"{kind} has an invalid ID")
                continue
            if kind == "start":
                if identifier not in discovered:
                    errors.append(f"undiscovered test started: {identifier}")
                if identifier in started:
                    errors.append(f"duplicate start: {identifier}")
                if active is not None:
                    errors.append(f"test started before prior terminal outcome: {identifier}")
                started.append(identifier)
                active = identifier
                continue
            outcome = event.get("outcome")
            if not isinstance(outcome, str) or outcome not in OUTCOMES:
                errors.append(f"{kind} has an invalid outcome: {identifier}")
                continue
            if kind == "outcome":
                if identifier != active or identifier not in started:
                    errors.append(f"terminal outcome without active start: {identifier}")
                if identifier in outcomes:
                    errors.append(f"duplicate terminal outcome: {identifier}")
                else:
                    outcomes[identifier] = outcome
                outcome_rows.append(event)
                active = None
            elif kind == "subtest":
                if event.get("parent_id") != active or active is None:
                    errors.append(f"subtest without active parent: {identifier}")
                subtests.append(event)
            else:
                if active is not None or identifier in discovered:
                    errors.append(f"fixture outcome conflicts with test execution: {identifier}")
                if outcome == "passed":
                    errors.append("fixture events cannot substitute for passing tests")
                fixtures.append(event)
        elif kind == "finished":
            if not discovery_seen:
                errors.append("finished footer precedes discovery")
            if active is not None:
                errors.append("finished footer has an active unterminated test")
            if not _integer(event.get("tests_run")) or event["tests_run"] != len(started):
                errors.append("finished test count does not match starts")
            if type(event.get("successful")) is not bool:
                errors.append("finished successful flag must be boolean")
            finished = event
        elif kind == "protocol_error":
            errors.append(str(event.get("message", "worker protocol failure")))
        else:
            errors.append(f"unknown journal event: {kind!r}")
    if header is None:
        errors.append("missing header")
    if not discovery_seen:
        errors.append("missing discovery")
    if not discovered:
        errors.append("zero discovered tests")
    if finished is None:
        errors.append("missing finished footer")
    expected_set = set(discovered if expected is None else expected)
    discovered_set = set(discovered)
    missing = sorted(
        (expected_set - discovered_set)
        | ((expected_set | discovered_set) - set(started))
        | ((expected_set | discovered_set) - set(outcomes))
    )
    unexpected = sorted((discovered_set | set(started) | set(outcomes)) - expected_set)
    rejected: list[str] = []
    if missing:
        rejected.append("missing required cases or terminal outcomes")
    if unexpected:
        rejected.append("unexpected cases differ from the required inventory")
    if any(value != "passed" for value in outcomes.values()):
        rejected.append("nonpassing test outcomes")
    for identifier, origin in origins.items():
        if origin.get("kind") == "loader_error" and outcomes.get(identifier) != "error":
            errors.append(f"loader diagnostic cannot become a passing test: {identifier}")
    if any(event.get("outcome") != "passed" for event in subtests):
        rejected.append("nonpassing subtest outcomes")
    if fixtures:
        rejected.append("fixture failures or skips")
    if finished is not None and finished.get("successful") is not True:
        rejected.append("unittest did not report success")
    if returncode != 0 or type(returncode) is not int:
        rejected.append("worker did not exit successfully")
    if inputs_unchanged is not True:
        rejected.append("inputs changed during execution")
    if timed_out:
        rejected.append("worker timed out")
    if unavailable_reason is not None:
        rejected.append("required environment unavailable")
    if errors:
        rejected.append("invalid or incomplete event protocol")
    passed = not rejected
    status = "passed" if passed else "failed"
    if errors:
        status = "invalid"
    if timed_out or returncode is None or (type(returncode) is int and returncode < 0):
        status = "interrupted"
    if unavailable_reason is not None:
        status = "unavailable"
    return {
        "schema": SCHEMA, "passed": passed, "status": status,
        "discovered_ids": discovered, "started_ids": started,
        "executed_ids": list(started), "expected_ids": expected,
        "outcomes": outcomes, "outcome_rows": outcome_rows,
        "counts": dict(sorted(Counter(outcomes.values()).items())),
        "subtests": subtests, "fixtures": fixtures,
        "origins": origins,
        "missing_ids": missing, "unexpected_ids": unexpected,
        "protocol_errors": errors, "rejection_reasons": rejected,
        "returncode": returncode, "inputs_unchanged": inputs_unchanged,
        "unavailable_reason": unavailable_reason, "timed_out": timed_out,
        "header": header, "finished": finished,
    }


class _Journal:
    def __init__(self, path: Path) -> None:
        # Never replace an earlier failed or interrupted attempt.
        self.stream = path.open("x", encoding="utf-8", newline="\n")
        self.sequence = 0

    def emit(self, event: str, **fields: object) -> None:
        row = {"schema": SCHEMA, "seq": self.sequence, "event": event, **fields}
        self.stream.write(json.dumps(row, ensure_ascii=True, allow_nan=False) + "\n")
        self.stream.flush()
        self.sequence += 1

    def close(self) -> None:
        self.stream.close()


class _Result(unittest.TestResult):
    def __init__(self, journal: _Journal) -> None:
        super().__init__()
        self.journal = journal
        self.current = None
        self.details: list[dict] = []
        self.started: list[str] = []
        self.terminals: list[tuple[str, str]] = []

    def startTest(self, test: unittest.TestCase) -> None:
        super().startTest(test)
        self.current = test.id()
        self.started.append(self.current)
        self.details = []
        self.journal.emit("start", id=self.current)

    def stopTest(self, test: unittest.TestCase) -> None:
        priority = (
            "interrupted", "error", "failed", "unexpected_success", "skipped",
            "expected_failure", "passed",
        )
        kinds = {item["outcome"] for item in self.details}
        terminal = next((kind for kind in priority if kind in kinds), "interrupted")
        self.terminals.append((test.id(), terminal))
        self.journal.emit("outcome", id=test.id(), outcome=terminal, details=self.details)
        self.current = None
        self.details = []
        super().stopTest(test)

    def _record(self, test: unittest.TestCase, outcome: str, detail: str = "") -> None:
        row = {"outcome": outcome, "detail": detail}
        if test.id() == self.current:
            self.details.append(row)
        elif getattr(test, "test_case", None) is not None:
            parent = test.test_case.id()
            self.journal.emit("subtest", id=test.id(), parent_id=parent, **row)
            self.details.append(row)
        else:
            self.journal.emit("fixture", id=test.id(), **row)

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self._record(test, "passed")

    def addFailure(self, test: unittest.TestCase, err: tuple) -> None:
        super().addFailure(test, err)
        self._record(test, "failed", self._exc_info_to_string(err, test))

    def addError(self, test: unittest.TestCase, err: tuple) -> None:
        super().addError(test, err)
        self._record(test, "error", self._exc_info_to_string(err, test))

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        self._record(test, "skipped", reason)

    def addExpectedFailure(self, test: unittest.TestCase, err: tuple) -> None:
        super().addExpectedFailure(test, err)
        self._record(test, "expected_failure", self._exc_info_to_string(err, test))

    def addUnexpectedSuccess(self, test: unittest.TestCase) -> None:
        super().addUnexpectedSuccess(test)
        self._record(test, "unexpected_success")

    def addSubTest(self, test: unittest.TestCase, subtest: unittest.TestCase, err: tuple | None) -> None:
        super().addSubTest(test, subtest, err)
        outcome = "passed" if err is None else (
            "failed" if issubclass(err[0], test.failureException) else "error"
        )
        detail = "" if err is None else self._exc_info_to_string(err, test)
        self.journal.emit("subtest", id=subtest.id(), parent_id=test.id(), outcome=outcome, detail=detail)
        if err is not None:
            self.details.append({"outcome": outcome, "detail": detail})


def _test_cases(suite: unittest.TestSuite) -> tuple[unittest.TestCase, ...]:
    cases = []
    stack = [iter(suite)]
    while stack:
        try:
            test = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if isinstance(test, unittest.TestSuite):
            stack.append(iter(test))
        else:
            cases.append(test)
    return tuple(cases)


def _origins(cases: Sequence[unittest.TestCase], root: Path) -> tuple[dict, list[str]]:
    """Bind real test classes to captured source, not ambient installed tests."""
    origins = {}
    errors = []
    for test in cases:
        identifier = test.id()
        # unittest deliberately manufactures this diagnostic when import/name
        # loading fails. It may run to record its exception, but cannot qualify
        # as a successful test sourced outside the captured input root.
        if type(test) is unittest.loader._FailedTest:
            origins[identifier] = {
                "kind": "loader_error", "module": "unittest.loader", "path": None,
            }
            continue
        function_case = isinstance(test, unittest.FunctionTestCase)
        actual_test = test._testFunc if function_case else getattr(test, test._testMethodName)
        module_name = (
            getattr(actual_test, "__module__", None)
            if type(test) is unittest.FunctionTestCase else type(test).__module__
        )
        module = sys.modules.get(module_name)
        source = getattr(module, "__file__", None)
        try:
            if not isinstance(source, str):
                raise ValueError("module has no source filename")
            resolved = Path(source).resolve(strict=True)
            relative = resolved.relative_to(root)
            if not resolved.is_file() or resolved.suffix not in {".py", ".pyw"}:
                raise ValueError("module origin is not a regular Python source file")
            callables = {"test": _callable_sources(actual_test, root, allow_framework=False)}
            for role in _TEST_HOOKS:
                implementation = getattr(test, role, None)
                if implementation is not None:
                    callables[role] = _callable_sources(implementation, root, allow_framework=True)
            if function_case:
                for role in ("_setUpFunc", "_tearDownFunc"):
                    implementation = getattr(test, role, None)
                    if implementation is not None:
                        callables[role] = _callable_sources(implementation, root, allow_framework=False)
            fixture_module = sys.modules.get(type(test).__module__)
            for role in ("setUpModule", "tearDownModule"):
                implementation = getattr(fixture_module, role, None)
                if implementation is not None:
                    callables[role] = _callable_sources(implementation, root, allow_framework=False)
            origins[identifier] = {
                "kind": "source", "module": module_name, "path": relative.as_posix(),
                "callables": callables,
            }
        except (OSError, ValueError, RuntimeError) as exc:
            errors.append(f"test origin outside captured source or unavailable: {identifier}: {exc}")
    return origins, errors


def _callable_sources(implementation: object, root: Path, *, allow_framework: bool) -> list[str]:
    """Check both decorated entry code and its wrapped function, if present.

    A local subclass's module is not evidence for inherited ambient test code.
    Framework defaults are recognized by function identity; test entry functions
    must contain captured source even when wrapped by unittest's skip decorator.
    """
    framework = set()
    if allow_framework:
        classes = (unittest.TestCase, unittest.FunctionTestCase, unittest.IsolatedAsyncioTestCase)
        for cls in classes:
            for role in _TEST_HOOKS:
                candidate = getattr(cls, role, None)
                if candidate is not None:
                    framework.add(getattr(candidate, "__func__", candidate))
    pending = [implementation]
    visited = set()
    sources = []
    captured = False
    while pending:
        current = pending.pop()
        current = getattr(current, "__func__", current)
        if id(current) in visited:
            raise ValueError("callable wrapper cycle prevents source accounting")
        visited.add(id(current))
        if isinstance(current, functools.partial):
            pending.append(current.func)
            continue
        wrapped = getattr(current, "__wrapped__", None)
        if wrapped is not None:
            pending.append(wrapped)
        code = getattr(current, "__code__", None)
        try:
            default = current in framework
        except TypeError:
            default = False
        if default:
            sources.append("stdlib:unittest")
            continue
        if code is _SKIP_WRAPPER_CODE and wrapped is not None:
            sources.append("stdlib:unittest.skip")
            continue
        if code is None:
            raise ValueError("callable has no captured Python source code")
        resolved = Path(code.co_filename).resolve(strict=True)
        relative = resolved.relative_to(root)
        if not resolved.is_file() or resolved.suffix not in {".py", ".pyw"}:
            raise ValueError("callable origin is not a regular Python source file")
        captured = True
        sources.append(relative.as_posix())
    if not allow_framework and not captured:
        raise ValueError("actual test callable has no captured source")
    return sorted(set(sources))


def run_unittest(root: str | Path, modules: Sequence[str], journal: str | Path) -> int:
    """Discover and execute names from an explicitly supplied isolated root.

    The orchestrator owns source copying, before/after manifests and process
    termination. This worker owns the actual unittest event observations.
    """
    root = Path(root).resolve()
    writer = _Journal(Path(journal))
    result = _Result(writer)
    original_path = list(sys.path)
    writer.emit(
        "header", root=str(root), modules=list(modules),
        executable=sys.executable, python=sys.version, platform=platform.platform(),
    )
    try:
        sys.path[:0] = [str(root / "tests"), str(root / "src"), str(root)]
        suite = unittest.TestLoader().loadTestsFromNames(list(modules))
        cases = _test_cases(suite)
        ids = tuple(test.id() for test in cases)
        origins, origin_errors = _origins(cases, root)
        writer.emit("discovery", ids=list(ids), origins=origins)
        for message in origin_errors:
            writer.emit("protocol_error", message=message)
        if not ids:
            writer.emit("protocol_error", message="zero discovered tests")
        elif len(ids) != len(set(ids)):
            writer.emit("protocol_error", message="duplicate discovered IDs")
        elif not origin_errors:
            suite.run(result)
        successful = (
            bool(ids)
            and len(ids) == len(set(ids))
            and not origin_errors
            and result.wasSuccessful()
            and not result.skipped
            and not result.expectedFailures
            and result.testsRun == len(ids)
            and sorted(result.started) == sorted(ids)
            and sorted(identifier for identifier, _ in result.terminals) == sorted(ids)
            and all(outcome == "passed" for _, outcome in result.terminals)
        )
        writer.emit("finished", tests_run=result.testsRun, successful=successful)
        return 0 if successful else 1
    except BaseException as exc:
        writer.emit(
            "protocol_error", message=f"worker interrupted: {type(exc).__name__}: {exc}",
            traceback="".join(traceback.format_exception(exc)),
        )
        return 1
    finally:
        sys.path[:] = original_path
        writer.close()
