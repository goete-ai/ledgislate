"""Read-only requirement ownership checks, independent of tracker state.

References name delivered test definitions, not passing evidence. Planned product
verification remains assigned to concrete maintained catalogue tasks and gates.
"""
from __future__ import annotations

import ast
from pathlib import Path, PurePosixPath
import re

from tools.validate_bundle import catalogue, strict_json, unfenced


REQUIREMENT_IDS = tuple(f"R{number:02d}" for number in range(1, 37))
REQUIREMENT_TITLES = {
    'R01': 'Readable catalogue and native implementation tracker',
    'R02': 'Local workspace state and evidence outside Git',
    'R03': 'Stable qualification cases and candidate revisions',
    'R04': 'Exact effective staged/commit inputs',
    'R05': 'Branch and destination-bound merge qualification',
    'R06': 'Generic non-Git action flow',
    'R07': 'Message, file and directory evidence',
    'R08': 'Imported versus observed provenance',
    'R09': 'Immutable attempts/results and explicit current selections',
    'R10': 'Targeted, subset and all-instance reset',
    'R11': 'Pre-reset late runs/imports cannot clear new epochs',
    'R12': 'Integration-only edit preserves independent unit clearance',
    'R13': 'Shared files, new paths and non-content changes invalidate',
    'R14': 'Unknown coverage and incomplete inputs fail conservatively',
    'R15': 'Separate readiness/order/result dependencies',
    'R16': 'Policy revisions and explicit changed obligations',
    'R17': 'Waivers and not-applicable distinct from passes',
    'R18': 'Public temporary-script Python API',
    'R19': 'Language-neutral whole-request bulk protocol',
    'R20': 'Read-only explanations, previews and live invalidation',
    'R21': 'Optional captured executions and complete test reports',
    'R22': 'Prepare, observe and finalize an action once',
    'R23': 'Recover Git success with pending ledger accounting',
    'R24': 'Optional pre/post/ref hook integration',
    'R25': 'Amend, ff, squash and conflict-specific outcomes',
    'R26': 'Follow explicit rebase and rewrite lineage',
    'R27': 'Multiple configurable evidence compaction stages',
    'R28': 'Deletion, pins and shared-reference safety',
    'R29': 'Durable logical publication and exact idempotency',
    'R30': 'Coherent reads and explicit migrations/rebuild',
    'R31': 'Backup, export, import and integrity',
    'R32': 'No hidden code execution, network or privilege claims',
    'R33': 'Correctness-preserving scale, no silent semantic caps',
    'R34': 'Machine errors, safe text and shell conveniences',
    'R35': 'Real end-to-end, platform and exact-artifact acceptance',
    'R36': 'History survives reset, policy edits, rewrite and retention',
}
FIRST_CLASS_CAPABILITIES = {
    "reset": ("R10", "R11"),
    "selective_invalidation": ("R12", "R13", "R14"),
    "bulk_scripting": ("R18", "R19"),
    "evidence_lifecycle": ("R07", "R08", "R27", "R28", "R36"),
}
_ROW_FIELDS = {
    "id", "requirement", "implementation_tasks", "documents",
    "planned_verification", "production_status", "required",
    "verification_tasks", "test_references",
}
_HEADER = ("ID", "Required capability", "Implementation owners", "Planned verification",
           "Verification owners", "Delivered test references (limited scope)")


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{label}: expected nonblank trimmed text")
    if any(character in value for character in "|\n\r"):
        raise ValueError(f"{label}: table delimiters/newlines are not allowed")
    return value


def _strings(value: object, label: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{label}: expected a nonempty list")
    for entry in value:
        _text(entry, label)
    if len(set(value)) != len(value):
        raise ValueError(f"{label}: duplicate entries")
    return value


def _file(root: Path, relative: str, label: str) -> Path:
    path = PurePosixPath(relative)
    if (path.is_absolute() or ".." in path.parts or "\\" in relative
            or str(path) != relative or not path.parts):
        raise ValueError(f"{label}: unsafe relative path {relative!r}")
    candidate = root.joinpath(*path.parts)
    if not candidate.resolve().is_relative_to(root) or not candidate.is_file():
        raise ValueError(f"{label}: missing or escaping file {relative}")
    return candidate


def _test_reference(root: Path, reference: object, label: str) -> dict:
    if not isinstance(reference, dict) or set(reference) != {"id", "scope"}:
        raise ValueError(f"{label}: expected id and scope")
    ident = _text(reference["id"], label + "/id")
    scope = _text(reference["scope"], label + "/scope")
    match = re.fullmatch(r"(tests/test_[^/:]+\.py)::([A-Za-z_]\w*)\.(test_\w+)", ident)
    if not match:
        raise ValueError(f"{label}: expected tests/test_file.py::Class.test_method")
    path, class_name, method_name = match.groups()
    try:
        tree = ast.parse(_file(root, path, label).read_text(encoding="utf-8"), filename=path)
    except (OSError, UnicodeError, SyntaxError) as error:
        raise ValueError(f"{label}: unreadable test source {path}: {error}") from error
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name]
    methods = [node for cls in classes for node in cls.body
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method_name]
    if len(classes) != 1 or len(methods) != 1:
        raise ValueError(f"{label}: unresolved or ambiguous delivered test {ident}")
    return {"id": ident, "scope": scope, "path": path, "line": methods[0].lineno}


def _cells(requirement: dict) -> tuple[str, ...]:
    references = "; ".join(f"{item['id']} — {item['scope']}"
                           for item in requirement["test_references"]) or "None yet"
    return (requirement["id"], requirement["requirement"],
            ", ".join(requirement["implementation_tasks"]), requirement["planned_verification"],
            ", ".join(requirement["verification_tasks"]), references)


def _check_document(root: Path, requirements: list[dict]) -> None:
    path = _file(root, "doc/requirements.md", "Requirement document")
    text = unfenced(path.read_text(encoding="utf-8"))
    tables = [tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
              for line in text.splitlines() if line.strip().startswith("|")]
    expected = [_HEADER] + [_cells(requirement) for requirement in requirements]
    actual = [cells for cells in tables if not all(re.fullmatch(r":?-+:?", cell) for cell in cells)]
    if actual != expected:
        for index, (left, right) in enumerate(zip(actual, expected)):
            if left != right:
                raise ValueError(f"Requirement document drift at row {index}: expected {right[0]}")
        raise ValueError("Requirement document drift: missing or extra crosswalk rows")


def check_requirements(root: Path) -> dict:
    """Validate required capability ownership and return JSON-serializable facts.

    This reads TASKS.md definitions through the existing structural parser; it
    neither consults nor reconstructs native Queuetie task status or ordering.
    """
    root = root.resolve()
    try:
        data = strict_json(_file(root, "spec/requirements.json", "Requirements").read_text(encoding="utf-8"))
        tasks, _ = catalogue(_file(root, "TASKS.md", "Task catalogue"))
        if not isinstance(data, dict) or set(data) != {"schema", "scope", "requirements"}:
            raise ValueError("Requirements: expected schema, scope and requirements")
        if type(data["schema"]) is not int or data["schema"] != 2:
            raise ValueError("Requirements: unsupported schema (expected 2)")
        _text(data["scope"], "Requirements scope")
        requirements = data["requirements"]
        if not isinstance(requirements, list) or any(not isinstance(row, dict) for row in requirements):
            raise ValueError("Requirements: expected a list of requirement objects")
        ids = [row.get("id") for row in requirements]
        if ids != list(REQUIREMENT_IDS):
            raise ValueError("Requirement identity/order mismatch: require exactly R01 through R36")
        references = []
        for row in requirements:
            ident = row["id"]
            if set(row) != _ROW_FIELDS:
                raise ValueError(f"{ident}: missing or unknown requirement fields")
            if row["required"] is not True:
                raise ValueError(f"{ident}: required capability cannot be optional")
            if row["production_status"] != "pending":
                raise ValueError(f"{ident}: full-product implementation must remain pending")
            _text(row["requirement"], ident + "/requirement")
            if row["requirement"] != REQUIREMENT_TITLES[ident]:
                raise ValueError(f"{ident}: stable required capability definition changed")
            _text(row["planned_verification"], ident + "/planned_verification")
            for field in ("implementation_tasks", "verification_tasks"):
                owners = _strings(row[field], ident + "/" + field)
                for owner in owners:
                    if owner not in tasks:
                        raise ValueError(f"{ident}/{field}: unknown task {owner}")
                    if field == "implementation_tasks" and owner.startswith("G"):
                        raise ValueError(f"{ident}: implementation owner must be a concrete task, not {owner}")
                    if field == "verification_tasks":
                        section = re.search(r"^\*\*Verification and completion evidence:\*\*(.*?)(?=^\*\*|\Z)",
                                            tasks[owner]["block"], re.M | re.S)
                        if not section or not section[1].strip():
                            raise ValueError(f"{ident}: verification owner {owner} has no verification obligation")
            for document in _strings(row["documents"], ident + "/documents"):
                _file(root, "doc/" + document, ident + "/documents")
            if not isinstance(row["test_references"], list):
                raise ValueError(f"{ident}/test_references: expected a list")
            resolved = [_test_reference(root, item, ident + "/test_references") for item in row["test_references"]]
            if len({item["id"] for item in resolved}) != len(resolved):
                raise ValueError(f"{ident}: duplicate delivered test references")
            references.extend({"requirement": ident, **item} for item in resolved)
        _check_document(root, requirements)
    except (OSError, UnicodeError) as error:
        raise ValueError(f"Unreadable requirement inputs: {error}") from error
    return {
        "ok": True,
        "requirements": len(requirements),
        "required_ids": list(REQUIREMENT_IDS),
        "first_class_capabilities": {key: list(value) for key, value in FIRST_CLASS_CAPABILITIES.items()},
        "implementation_tasks": sorted({owner for row in requirements for owner in row["implementation_tasks"]}),
        "verification_tasks": sorted({owner for row in requirements for owner in row["verification_tasks"]}),
        "test_references": references,
        "production_status": "pending",
        "scope": "Required ownership and static test references only; no product verification or completion claim.",
    }
