"""Independent accounting for the execution sequence's source/installed rows.

This development module never imports the runtime or executes a catalogue. The
public worker's direct test methods are inventoried from syntax before execution.
Source regression modules are explicitly scoped; unrelated later release suites
are not silently made part of this sequence gate.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from pathlib import Path

from tools.checks.reporting import summarize

FAMILIES = (
    "test_execution_", "test_candidate_", "test_catalogue_", "test_evidence_",
    "test_qualification_", "test_policy_", "test_invalidation_", "test_reset_",
    "test_storage_", "test_cli_", "test_api_", "test_batch_", "test_action_",
    "test_architecture_", "test_check_", "test_domain_", "test_profile_", "test_graph_",
    "test_weight_",
)
SINGLES = ("test_bootstrap", "test_authored_weights", "test_gate_weights")
EXCLUDE = frozenset({"test_execution_workflows"})  # Same worker has separate exact public rows.


def source_modules(root: Path) -> tuple[str, ...]:
    names = {p.stem for p in (root / "tests").glob("test_*.py")}
    missing = [family for family in FAMILIES if not any(n.startswith(family) for n in names)]
    if missing or not set(SINGLES) <= names:
        raise ValueError("missing required execution regression modules: " + repr(missing or set(SINGLES) - names))
    return tuple(sorted(n for n in names if n not in EXCLUDE and
                        (n in SINGLES or n.startswith(FAMILIES))))


def input_paths(root: Path) -> tuple[str, ...]:
    ignored = {".git", "__pycache__", ".venv", "build", "dist"}
    return tuple(sorted(p.name for p in root.iterdir() if p.name not in ignored
                        and not p.name.endswith(".egg-info")))


def public_expected_ids(worker: Path) -> tuple[str, ...]:
    """Refuse empty, duplicate or dynamic discovery rather than guessing coverage."""
    tree = ast.parse(worker.read_text(encoding="utf-8"), filename=str(worker))
    if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "load_tests"
           for n in tree.body):
        raise ValueError("public worker cannot replace the required discovery inventory")
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    if len(classes) != 1 or classes[0].name != "Workflows":
        raise ValueError("public worker must have exactly its authored Workflows test class")
    cls = classes[0]
    if cls.decorator_list or len(cls.bases) != 1 or ast.unparse(cls.bases[0]) != "unittest.TestCase":
        raise ValueError("public worker requires direct unittest.TestCase methods")
    ids = tuple(sorted("__main__.Workflows." + n.name for n in cls.body
                       if isinstance(n, ast.FunctionDef) and n.name.startswith("test")))
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("public worker has empty or duplicate required case IDs")
    return ids


def require_modules(summary: dict, modules: tuple[str, ...]) -> None:
    ids = summary.get("discovered_ids", ())
    missing = [module for module in modules if not any(i.startswith(module + ".") for i in ids)]
    if not summary.get("passed") or missing:
        raise ValueError("execution regression row incomplete or nonpassing; missing modules: " + repr(missing))



def require_source(report: dict, modules: tuple[str, ...]) -> None:
    """Case success cannot conceal cleanup or controller failure."""
    require_modules(report.get("tests", {}), modules)
    if report.get("passed") is not True:
        detail = report.get("controller_error", report.get("status", "missing status"))
        raise ValueError("execution source controller did not pass: " + str(detail))


def accounting_controls(events: list[dict], expected: tuple[str, ...]) -> list[dict]:
    """A real positive journal must be rejected after each completeness mutation."""
    if not summarize(events, returncode=0, expected_ids=expected)["passed"]:
        raise ValueError("accounting controls require an actually complete positive journal")
    controls = []
    for name in ("missing-required-case", "duplicate-discovery", "required-skip", "missing-footer",
                 "nonzero-exit", "input-drift"):
        changed = deepcopy(events)
        code, stable = 0, True
        if name == "missing-required-case":
            ident = expected[0]
            changed = [e for e in changed if e.get("id") != ident and e.get("parent_id") != ident]
            discovery = next(e for e in changed if e["event"] == "discovery")
            discovery["ids"].remove(ident)
            discovery["origins"].pop(ident)
            next(e for e in changed if e["event"] == "finished")["tests_run"] -= 1
            for seq, row in enumerate(changed):
                row["seq"] = seq
        elif name == "duplicate-discovery":
            next(e for e in changed if e["event"] == "discovery")["ids"].append(expected[0])
        elif name == "required-skip":
            next(e for e in changed if e["event"] == "outcome")["outcome"] = "skipped"
        elif name == "missing-footer":
            changed.pop()
        elif name == "nonzero-exit":
            code = 1
        else:
            stable = False
        result = summarize(changed, returncode=code, expected_ids=expected, inputs_unchanged=stable)
        controls.append({"name": name, "detected": not result["passed"],
                         "reasons": result["rejection_reasons"], "missing_ids": result["missing_ids"]})
        if result["passed"]:
            raise ValueError("undetected required accounting mutation: " + name)
    return controls
