"""Import policy witnesses against exact isolated copies of production files."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.architecture.imports import ImportBoundaryError, check_imports


class ImportArchitectureChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ledgislate-import-boundary-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        shutil.copytree(ROOT / "src", self.root / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "pyproject.toml", self.root / "pyproject.toml")
        artifact_root = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.artifacts = (Path(artifact_root) / self.id() if artifact_root
                          else Path(self.temporary.name) / "artifacts")
        self.artifacts.mkdir(parents=True)
        self.changes = {}
        self.baseline = self.input_identity()

    def input_identity(self):
        identities = {}
        for path in sorted((self.root / "src").rglob("*")) + [self.root / "pyproject.toml"]:
            relative = path.relative_to(self.root).as_posix()
            if path.is_symlink():
                identities[relative] = {"type": "symlink", "target": os.readlink(path)}
            elif path.is_file():
                identities[relative] = {"type": "file", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            elif path.is_dir():
                identities[relative] = {"type": "directory"}
        return identities

    def mutate(self, path, source, *, append=True):
        target = self.root / path
        before = target.read_bytes() if target.exists() else None
        target.parent.mkdir(parents=True, exist_ok=True)
        after = (before or b"") + source.encode("utf-8") if append else source.encode("utf-8")
        target.write_bytes(after)
        self.changes[path] = {"before_sha256": hashlib.sha256(before).hexdigest() if before is not None else None,
                              "after_sha256": hashlib.sha256(after).hexdigest()}

    def retain(self, label, report):
        directory = self.artifacts / label
        directory.mkdir()
        for relative in self.changes:
            destination = directory / "changed-inputs" / (relative + ".input")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((self.root / relative).read_bytes())
        (directory / "result.json").write_text(json.dumps({
            "checker": "tools.architecture.imports.check_imports", "changes": self.changes,
            "baseline_inputs": self.baseline, "checked_inputs": self.input_identity(),
            "report": report,
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    def reject(self, expected, label="negative-control"):
        try:
            report = check_imports(self.root)
        except ImportBoundaryError as exc:
            self.retain(label, exc.report)
            self.assertFalse(exc.report["passed"])
            self.assertIn(expected, str(exc))
            return exc.report
        self.retain(label, report)
        self.fail(f"Import checker accepted forbidden architecture: {expected}")

    def test_actual_runtime_has_an_explicit_allowed_graph(self):
        report = check_imports(self.root)
        self.retain("baseline", report)
        self.assertTrue(report["passed"])
        self.assertGreaterEqual(len(report["modules"]), 18)
        edges = {(edge["source"], edge["target"]) for edge in report["edges"]}
        self.assertIn(("ledgislate.api.v1", "ledgislate.services.introspection"), edges)
        self.assertIn(("ledgislate.domain.actions", "ledgislate.domain.contracts"), edges)
        self.assertIn("ledgislate.domain.runtime", report["reachable"]["ledgislate.api.v1"])

    def test_forbidden_absolute_domain_cli_edge_is_detected(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nimport ledgislate.cli\n")
        report = self.reject("forbidden domain -> cli edge")
        edge = next(item for item in report["edges"] if item["source"] == "ledgislate.domain.contracts"
                    and item["target"] == "ledgislate.cli" and item["kind"] == "import")
        self.assertEqual(edge["path"], "src/ledgislate/domain/contracts.py")
        self.assertGreater(edge["line"], 1)

    def test_relative_from_package_import_cannot_hide_storage(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom .. import storage\n")
        self.reject("forbidden domain -> storage edge")

    def test_relative_adapter_import_cannot_hide_git(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom ..adapters.git import capture\n")
        self.reject("forbidden domain -> adapters edge")

    def test_domain_cannot_read_files_through_standard_library(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom pathlib import Path\n")
        self.reject("domain requires an approved pure standard-library module")

    def test_domain_cannot_acquire_ambient_clock(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nimport time\n")
        self.reject("domain requires an approved pure standard-library module")

    def test_third_party_runtime_dependency_is_rejected(self):
        self.mutate("src/ledgislate/services/introspection.py", "\nimport requests\n")
        self.reject("runtime may not import development tools or third-party dependencies")

    def test_development_queuetie_is_not_a_runtime_dependency(self):
        self.mutate("src/ledgislate/services/introspection.py", "\nimport queuetie\n")
        self.reject("ledgislate.services.introspection -> queuetie")

    def test_development_harness_and_reference_model_are_not_runtime_dependencies(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom tools.checks import runner\nfrom spec import reference\n")
        report = self.reject("runtime may not import development tools or third-party dependencies")
        self.assertTrue(any(" -> tools.checks:" in reason for reason in report["violations"]))
        self.assertTrue(any(" -> spec:" in reason for reason in report["violations"]))

    def test_transitive_domain_reexport_cannot_hide_adapter_edge(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom .bridge import capture\n")
        self.mutate("src/ledgislate/domain/bridge.py", "from ledgislate.adapters.git import capture\n")
        report = self.reject("forbidden domain -> adapters edge")
        self.assertIn("ledgislate.adapters.git", report["reachable"]["ledgislate.domain.contracts"])
        self.assertTrue(any("domain/bridge.py:1:" in reason for reason in report["violations"]))

    def test_package_initializer_reexport_cannot_hide_cli_dependency(self):
        self.mutate("src/ledgislate/__init__.py", "\nfrom .cli import main\n")
        report = self.reject("forbidden metadata -> cli edge")
        self.assertIn("ledgislate.cli", report["reachable"]["ledgislate.domain.contracts"])
        self.assertTrue(any(edge["kind"] == "package-initializer" and edge["target"] == "ledgislate"
                            for edge in report["edges"]))

    def test_cli_and_api_cannot_import_each_other(self):
        self.mutate("src/ledgislate/cli/__init__.py", "\nfrom ledgislate.api.v1 import runtime_info\n")
        self.mutate("src/ledgislate/api/v1/__init__.py", "\nfrom ledgislate.cli import main\n")
        report = self.reject("forbidden cli -> api edge")
        self.assertTrue(any("forbidden api -> cli edge" in reason for reason in report["violations"]))

    def test_services_cannot_import_concrete_adapter(self):
        self.mutate("src/ledgislate/services/introspection.py", "\nimport ledgislate.adapters.files\n")
        self.reject("forbidden services -> adapters edge")

    def test_explicit_ports_and_adapter_to_service_direction_are_allowed(self):
        self.mutate("src/ledgislate/ports/__init__.py", "from typing import Protocol\nclass Clock(Protocol):\n    def now(self) -> float: ...\n")
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom ledgislate.ports import Clock\nfrom collections.abc import Sequence\n")
        self.mutate("src/ledgislate/adapters/files/__init__.py", "\nimport pathlib\nfrom ledgislate.services.introspection import runtime_info\n")
        self.mutate("src/ledgislate/execution/__init__.py", "\nimport subprocess\nimport socket\n")
        report = check_imports(self.root)
        self.retain("allowed-directions", report)
        self.assertTrue(report["passed"])

    def test_ports_cannot_smuggle_filesystem_dependency(self):
        self.mutate("src/ledgislate/ports/__init__.py", "import os\n")
        self.reject("ports requires an approved pure standard-library module")

    def test_composition_can_wire_execution_without_services_or_cli_importing_it(self):
        self.mutate("src/ledgislate/wiring/__init__.py", "\nimport ledgislate.execution\n")
        report = check_imports(self.root)
        self.retain("explicit-execution-composition", report)
        self.assertTrue(report["passed"])
        self.mutate("src/ledgislate/services/introspection.py", "\nimport ledgislate.execution\n")
        self.mutate("src/ledgislate/cli/__init__.py", "\nimport ledgislate.execution\n")
        report = self.reject("forbidden services -> execution edge")
        self.assertTrue(any("forbidden cli -> execution edge" in reason
                            for reason in report["violations"]))

    def test_type_checking_and_function_local_imports_are_checked(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import ledgislate.storage\ndef latent():\n    import ledgislate.cli\n")
        report = self.reject("forbidden domain -> storage edge")
        self.assertTrue(any("forbidden domain -> cli edge" in reason for reason in report["violations"]))

    def test_star_import_is_not_an_auditable_dependency(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom .errors import *\n")
        self.reject("wildcard imports hide explicit architecture dependencies")

    def test_dynamic_module_loader_and_aliased_loader_are_rejected(self):
        self.mutate("src/ledgislate/services/introspection.py", "\nfrom importlib import import_module as load\nload('ledgislate.cli')\n")
        self.reject("dynamic loading/reflection module requires explicit policy review")

    def test_builtin_loader_and_code_execution_are_rejected(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nloader = __import__\nloader('ledgislate.cli')\nexec('import ledgislate.storage')\n")
        report = self.reject("dynamic execution/loading name '__import__'")
        self.assertTrue(any("dynamic execution/loading name 'exec'" in reason for reason in report["violations"]))

    def test_module_registry_and_loader_attributes_are_rejected(self):
        self.mutate("src/ledgislate/services/introspection.py", "\nimport sys\nloaded = sys.modules['ledgislate.cli']\nloader.exec_module(loaded)\n")
        report = self.reject("module registry reflection requires explicit policy review")
        self.assertTrue(any("dynamic execution/loading attribute 'exec_module'" in reason for reason in report["violations"]))

    def test_unresolved_runtime_module_is_not_assumed_safe(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nimport ledgislate.domain.unwritten\n")
        self.reject("ledgislate.domain.unwritten: unresolved runtime module")

    def test_escaping_relative_import_is_rejected(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nfrom ....tools import checks\n")
        self.reject("relative import escapes runtime package")

    def test_new_layer_requires_explicit_architecture_policy(self):
        self.mutate("src/ledgislate/hidden.py", "value = 1\n")
        self.reject("unknown runtime layer 'hidden'")

    def test_database_modules_are_not_runtime_file_storage(self):
        self.mutate("src/ledgislate/storage/__init__.py", "\nimport sqlite3\nimport dbm\nimport shelve\n")
        report = self.reject("D02 file-based runtime excludes database modules")
        self.assertEqual(sum("D02 file-based runtime excludes database modules" in reason
                             for reason in report["violations"]), 3)

    def test_inspection_exception_does_not_allow_other_database_modules(self):
        report = check_imports(self.root)
        self.assertTrue(report["passed"])
        self.mutate("src/ledgislate/storage/inspection_index.py", "\nimport dbm\n")
        self.reject("D02 file-based runtime excludes database modules")

    def test_runtime_dependency_metadata_cannot_add_third_party_service(self):
        original = (self.root / "pyproject.toml").read_text()
        self.assertIn("dependencies = []", original)
        self.mutate("pyproject.toml", original.replace("dependencies = []", "dependencies = ['database-client']"), append=False)
        self.reject("D01 requires an explicit empty runtime dependencies list")

    def test_dynamic_dependency_metadata_is_not_assumed_empty(self):
        original = (self.root / "pyproject.toml").read_text()
        self.assertIn('dynamic = ["version"]', original)
        self.mutate("pyproject.toml", original.replace('dynamic = ["version"]', 'dynamic = ["version", "dependencies"]'), append=False)
        self.reject("without dynamic dependencies")

    def test_checker_parses_sources_without_executing_them(self):
        self.mutate("src/ledgislate/storage/__init__.py", "\nraise AssertionError('checker must not execute runtime')\n")
        report = check_imports(self.root)
        self.retain("nonexecuting-inspection", report)
        self.assertTrue(report["passed"])

    def test_unparseable_module_is_not_omitted(self):
        self.mutate("src/ledgislate/domain/contracts.py", "\nif : broken\n")
        self.reject("cannot inspect Python source")

    def test_duplicate_module_and_package_cannot_hide_forbidden_source(self):
        self.mutate("src/ledgislate/domain/errors/__init__.py", "import ledgislate.cli\n")
        self.reject("duplicate runtime module ledgislate.domain.errors")

    def test_missing_package_initializer_is_not_an_empty_pass(self):
        (self.root / "src/ledgislate/__init__.py").unlink()
        self.reject("runtime package initializer is missing")

    def test_symlink_module_is_not_followed_as_runtime_source(self):
        target = self.root / "src/ledgislate/domain/untracked.py"
        target.symlink_to(Path(self.temporary.name) / "outside.py")
        self.reject("runtime symlinks are not inspectable package inputs")
