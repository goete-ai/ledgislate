"""Check runtime import direction without importing the runtime being checked.

This is an architectural lint, not a Python sandbox. The policy deliberately
rejects unresolved module imports and dynamic loading so a new loading mechanism
requires an explicit architecture decision instead of disappearing from the graph.
Standard-library internals and arbitrary reflective Python behavior are not traced.
"""
from __future__ import annotations

import ast
from pathlib import Path
import stat
import sys
import tomllib


# These modules supply values/algorithms, not filesystem, process, network or
# ambient-clock adapters. Their individual operations still require code review.
PURE_STDLIB = frozenset({
    "__future__", "abc", "base64", "bisect", "collections", "copy", "dataclasses",
    "decimal", "enum", "fractions", "functools", "hashlib", "hmac",
    "itertools", "json", "math", "operator", "re", "statistics", "string",
    "struct", "types", "typing", "unicodedata",
})

ALLOWED_LAYERS = {
    "metadata": frozenset({"metadata"}),
    "entrypoint": frozenset({"cli", "wiring", "metadata"}),
    "domain": frozenset({"domain", "ports"}),
    "ports": frozenset({"domain", "ports"}),
    "services": frozenset({"domain", "ports", "services", "metadata"}),
    "storage": frozenset({"domain", "ports", "storage"}),
    "adapters": frozenset({"domain", "ports", "services", "adapters", "storage"}),
    "execution": frozenset({"domain", "ports", "services", "execution", "storage"}),
    # D07: Ledger.open builds the real ledger through the composition root.
    "api": frozenset({"domain", "ports", "services", "api", "wiring", "metadata"}),
    "cli": frozenset({"domain", "ports", "services", "cli", "metadata"}),
    # D06: the composition root builds real port implementations for the CLI.
    "wiring": frozenset({"domain", "ports", "services", "storage", "adapters", "cli",
                         "execution", "wiring", "metadata"}),
}

_DYNAMIC_MODULES = frozenset({"builtins", "importlib", "runpy", "pkgutil"})
_DATABASE_MODULES = frozenset({"sqlite3", "_sqlite3", "dbm", "_dbm", "_gdbm", "shelve"})
_DYNAMIC_NAMES = frozenset({"__import__", "__builtins__", "eval", "exec", "compile"})
_DYNAMIC_ATTRIBUTES = frozenset({
    "__import__", "__builtins__", "__loader__", "import_module", "exec_module",
    "load_module", "spec_from_file_location", "spec_from_loader", "module_from_spec",
})


class ImportBoundaryError(ValueError):
    """A nonpassing architecture graph with machine-readable diagnostics."""

    def __init__(self, report: dict):
        self.report = report
        super().__init__("\n".join(report["violations"]))


def _layer(module: str) -> str:
    if module in {"ledgislate", "ledgislate._version"}:
        return "metadata"
    if module == "ledgislate.__main__":
        return "entrypoint"
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else "unknown"


def check_imports(root: Path) -> dict:
    """Return exact static import facts, or raise ``ImportBoundaryError``.

    ``root`` is the repository root. Files are parsed but never executed. Both
    relative and absolute imports, reexports and imports inside functions/guards
    are checked; package initializer execution is included as implicit graph edges.
    ``from module import value`` records the containing module, plus the child
    module when one exists. Star imports and unresolvable relative imports fail.
    """
    root = Path(root)
    package = root / "src" / "ledgislate"
    report = {"passed": False, "modules": [], "edges": [], "reachable": {},
              "violations": [], "policy": {
                  "allowed_layers": {key: sorted(value) for key, value in ALLOWED_LAYERS.items()},
                  "pure_stdlib": sorted(PURE_STDLIB),
                  "dynamic_loading": "rejected; static analysis is not a sandbox",
                  "database_modules": sorted(_DATABASE_MODULES),
                  "runtime_dependencies": [],
              }}
    violations = report["violations"]
    try:
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        if not isinstance(project, dict):
            raise TypeError("project must be a table")
        if project.get("dependencies") != [] or "dependencies" in project.get("dynamic", []):
            violations.append("pyproject.toml: D01 requires an explicit empty runtime dependencies list, without dynamic dependencies")
    except (OSError, UnicodeError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        violations.append(f"pyproject.toml: cannot inspect runtime dependency declaration: {exc}")
    if not package.is_dir() or package.is_symlink() or (root / "src").is_symlink():
        violations.append("src/ledgislate: expected an ordinary runtime package directory")
        raise ImportBoundaryError(report)
    modules = {}
    for path in sorted(package.rglob("*")):
        if "__pycache__" in path.relative_to(package).parts:
            continue
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            violations.append(f"{relative}: runtime symlinks are not inspectable package inputs")
            continue
        if path.is_dir():
            if not (path / "__init__.py").is_file():
                violations.append(f"{relative}: runtime subpackages require __init__.py")
            continue
        if not stat.S_ISREG(path.stat().st_mode):
            violations.append(f"{relative}: runtime special files are not inspectable")
            continue
        if path.suffix != ".py":
            if path.suffix in {".so", ".pyd", ".pyc"}:
                violations.append(f"{relative}: uninspectable runtime executable input")
            continue
        parts = list(path.relative_to(root / "src").with_suffix("").parts)
        is_package = parts[-1] == "__init__"
        if is_package:
            parts.pop()
        name = ".".join(parts)
        if name in modules:
            violations.append(f"{relative}: duplicate runtime module {name}")
            continue
        modules[name] = {"path": relative, "file": path, "package": is_package,
                         "layer": _layer(name)}
    if "ledgislate" not in modules:
        violations.append("src/ledgislate/__init__.py: runtime package initializer is missing")
    adjacency = {name: set() for name in modules}

    def edge(source, target, line, kind="import"):
        origin = modules[source]
        first = target.partition(".")[0]
        internal = first == "ledgislate"
        target_layer = _layer(target) if internal else "stdlib" if first in sys.stdlib_module_names else "external"
        fact = {"source": source, "path": origin["path"], "line": line,
                "target": target, "source_layer": origin["layer"],
                "target_layer": target_layer, "kind": kind}
        report["edges"].append(fact)
        label = f"{origin['path']}:{line}: {source} -> {target}"
        if internal:
            if target not in modules:
                violations.append(f"{label}: unresolved runtime module")
            else:
                adjacency[source].add(target)
                if kind != "package-initializer" and target_layer not in ALLOWED_LAYERS.get(origin["layer"], ()):
                    violations.append(f"{label}: forbidden {origin['layer']} -> {target_layer} edge")
                # Importing a submodule executes each package initializer first.
                for length in range(1, len(target.split("."))):
                    parent = ".".join(target.split(".")[:length])
                    if parent in modules and parent != source:
                        adjacency[source].add(parent)
                        report["edges"].append({**fact, "target": parent,
                                                "target_layer": modules[parent]["layer"],
                                                "kind": "package-initializer"})
        elif first in _DATABASE_MODULES and not (
                source == "ledgislate.storage.inspection_index" and first == "sqlite3"):
            violations.append(f"{label}: D02 file-based runtime excludes database modules under current policy")
        elif first in _DYNAMIC_MODULES:
            violations.append(f"{label}: dynamic loading/reflection module requires explicit policy review")
        elif target_layer == "external":
            violations.append(f"{label}: runtime may not import development tools or third-party dependencies")
        elif origin["layer"] in {"domain", "ports", "metadata"} and first not in PURE_STDLIB:
            violations.append(f"{label}: {origin['layer']} requires an approved pure standard-library module")

    for name, info in sorted(modules.items()):
        report["modules"].append({"name": name, "path": info["path"], "layer": info["layer"]})
        if info["layer"] not in ALLOWED_LAYERS:
            violations.append(f"{info['path']}: unknown runtime layer {info['layer']!r}; declare its architecture policy")
        try:
            tree = ast.parse(info["file"].read_bytes(), filename=info["path"])
        except (SyntaxError, UnicodeError, ValueError) as exc:
            violations.append(f"{info['path']}: cannot inspect Python source: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    edge(name, alias.name, node.lineno)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    current = name.split(".") if info["package"] else name.split(".")[:-1]
                    if node.level > len(current):
                        violations.append(f"{info['path']}:{node.lineno}: relative import escapes runtime package")
                        continue
                    base = ".".join(current[:len(current) - node.level + 1] + ([base] if base else []))
                edge(name, base, node.lineno, "from")
                for alias in node.names:
                    if alias.name == "*":
                        violations.append(f"{info['path']}:{node.lineno}: wildcard imports hide explicit architecture dependencies")
                    elif base.startswith("ledgislate") and base + "." + alias.name in modules:
                        edge(name, base + "." + alias.name, node.lineno, "from-submodule")
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in _DYNAMIC_NAMES:
                violations.append(f"{info['path']}:{node.lineno}: dynamic execution/loading name {node.id!r} is not inspectable")
            elif isinstance(node, ast.Attribute) and node.attr in _DYNAMIC_ATTRIBUTES:
                violations.append(f"{info['path']}:{node.lineno}: dynamic execution/loading attribute {node.attr!r} is not inspectable")
            elif isinstance(node, ast.Attribute) and node.attr == "modules":
                violations.append(f"{info['path']}:{node.lineno}: module registry reflection requires explicit policy review")

    # Report reachability including module reexports and package initializers.
    # A violation in an intermediate module is a failure even if the originating
    # module's immediate dependency was legal.
    for source in sorted(modules):
        reached = set()
        pending = list(adjacency[source])
        while pending:
            target = pending.pop()
            if target in reached:
                continue
            reached.add(target)
            pending.extend(adjacency[target] - reached)
        report["reachable"][source] = sorted(reached)
    report["passed"] = not violations
    if violations:
        raise ImportBoundaryError(report)
    return report
