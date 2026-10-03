"""Independent authored case inventory; never import or execute test modules."""
from __future__ import annotations

import ast
import json
from pathlib import Path


DOMAIN_MODULES = ("test_domain_contracts", "test_domain_fixtures", "test_domain_replay", "test_domain_actions")
SOURCE_MODULES = (
    "test_bootstrap", *DOMAIN_MODULES,
    "test_check_isolation", "test_check_process", "test_check_reporting", "test_check_runner",
    "test_architecture_imports", "test_architecture_links", "test_architecture_requirements",
    "test_architecture_reports", "test_architecture_cli", "test_foundations_build",
    "test_foundations_integration", "test_foundations_inventory", "test_foundations_runner",
)
INSTALLED_MODULES = ("test_bootstrap", *DOMAIN_MODULES, "test_foundations_integration")


def expected_ids(root: Path, modules: tuple[str, ...]) -> tuple[str, ...]:
    """Inventory supported direct unittest methods and the forty fixture cases.

    The controller retains this inventory before execution and requires the
    worker's discovery and terminal outcomes to match it. This intentionally
    rejects unsupported discovery hooks rather than importing them to guess.
    """
    if (not isinstance(modules, tuple) or not modules
            or any(not isinstance(name, str) or name not in SOURCE_MODULES for name in modules)
            or len(set(modules)) != len(modules)):
        raise ValueError("expected a nonempty, unique selection of foundation modules")
    root = Path(root)
    found = []
    for module in modules:
        try:
            tree = ast.parse((root / "tests" / (module + ".py")).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, SyntaxError) as error:
            raise ValueError(f"cannot inventory {module}: {error}") from error
        classes = set()
        module_ids = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "load_tests":
                raise ValueError(f"unsupported discovery hook: {module}.load_tests")
            if not isinstance(node, ast.ClassDef):
                continue
            methods = [item for item in node.body
                       if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and item.name.startswith("test")]
            direct = (len(node.bases) == 1 and isinstance(node.bases[0], ast.Attribute)
                      and isinstance(node.bases[0].value, ast.Name)
                      and node.bases[0].value.id == "unittest" and node.bases[0].attr == "TestCase")
            if not direct:
                if methods or node.bases:
                    raise ValueError(f"unsupported test inheritance: {module}.{node.name}")
                continue
            if node.name in classes:
                raise ValueError(f"duplicate test class: {module}.{node.name}")
            classes.add(node.name)
            if node.decorator_list or any(not isinstance(item, (
                    ast.FunctionDef, ast.AsyncFunctionDef, ast.Expr, ast.Pass)) for item in node.body):
                raise ValueError(f"unsupported test class construction: {module}.{node.name}")
            module_ids.extend(f"{module}.{node.name}.{method.name}" for method in methods)
        if module == "test_domain_fixtures":
            if "ProductionInvalidationCases" not in classes:
                raise ValueError("missing generated fixture test class")
            try:
                cases = json.loads((root / "spec/invalidation-cases.json").read_text(encoding="utf-8"))["cases"]
                ids = [case["id"] for case in cases]
            except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
                raise ValueError(f"cannot inventory fixture IDs: {error}") from error
            if ids != [f"I{number:02d}" for number in range(1, 41)]:
                raise ValueError("fixture IDs must remain unique, ordered I01 through I40")
            module_ids.extend(f"{module}.ProductionInvalidationCases.test_{identifier}" for identifier in ids)
        if not module_ids or len(module_ids) != len(set(module_ids)):
            raise ValueError(f"empty or duplicate authored inventory: {module}")
        found.extend(module_ids)
    return tuple(sorted(found))
