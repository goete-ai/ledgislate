"""Gate regressions using real subprocess journals and rejected exact inputs."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from tools.checks.isolation import capture_inputs
from tools.foundations.runner import INPUTS, detected_mutation, qualify, run_gate, run_row

ROOT = Path(__file__).resolve().parents[1]
WITNESS = "test_sample.Example.test_case"


class FoundationAccounting(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-foundation-row-")
        self.addCleanup(temporary.cleanup)
        # Resolved: on macOS /var is an alias of /private/var, where modules load.
        self.temporary = Path(temporary.name).resolve()
        self.root = self.temporary / "fixture"
        (self.root / "tests").mkdir(parents=True)
        (self.root / "src/ledgislate").mkdir(parents=True)
        (self.root / "src/ledgislate/__init__.py").write_text("VALUE = 7\n", encoding="utf-8")
        shutil.copytree(ROOT / "tools/checks", self.root / "tools/checks",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "tests/foundations_worker.py", self.root / "tests/foundations_worker.py")
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.outputs = Path(artifacts) / self.id() if artifacts else self.temporary / "outputs"
        self.outputs.mkdir(parents=True)
        self.environment = {key: value for key, value in os.environ.items()
                            if key in ("PATH", "HOME", "TMPDIR", "LEDGISLATE_PROCESS_REGISTRY")}

    def module(self, statement):
        (self.root / "tests/test_sample.py").write_text(
            "import unittest\nfrom pathlib import Path\nimport ledgislate\n"
            "class Example(unittest.TestCase):\n    def test_case(self):\n"
            + "\n".join("        " + line for line in statement.splitlines()) + "\n", encoding="utf-8")

    def row(self, name, **kwargs):
        return run_row(self.root, self.root / "src", Path(sys.executable), self.outputs / name,
                       mode="source", modules=("test_sample",), expected=kwargs.pop("expected", (WITNESS,)),
                       environment=self.environment, **kwargs)

    def test_passing_row_binds_runtime_test_bytes_and_real_journal(self):
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        row = self.row("passed")
        self.assertTrue(row["passed"], row)
        self.assertTrue(row["runtime_verified"])
        self.assertEqual(row["tests"]["outcomes"], {WITNESS: "passed"})
        runtime = json.loads((self.outputs / "passed/runtime-identity.json").read_text())
        self.assertEqual(runtime["before"], runtime["after"])
        self.assertTrue(runtime["loaded_after"]["ledgislate"]["path"].startswith(str(self.root)))
        manifest = json.loads((self.outputs / "passed/inputs/manifest.json").read_text())
        digest = manifest["tests/test_sample.py"]["sha256"]
        self.assertEqual((self.outputs / "passed/inputs/objects" / (digest + ".input")).read_bytes(),
                         (self.root / "tests/test_sample.py").read_bytes())
        self.assertFalse(detected_mutation(row, WITNESS))

    def test_missing_independently_required_case_cannot_pass(self):
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        absent = "test_sample.Example.test_absent"
        row = self.row("missing", expected=(WITNESS, absent))
        self.assertFalse(row["passed"])
        self.assertEqual(row["process"]["returncode"], 0)
        self.assertIn(absent, row["tests"]["missing_ids"])

    def test_interpreter_alias_keeps_command_path_and_verifies_actual_binary(self):
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        alias = self.temporary / "python-alias"
        alias.symlink_to(Path(sys.executable))
        row = run_row(self.root, self.root / "src", alias, self.outputs / "alias",
                      mode="source", modules=("test_sample",), expected=(WITNESS,), environment=self.environment)
        self.assertTrue(row["passed"], row)
        self.assertEqual(row["command"][0], str(alias))

    def test_only_completed_assertion_failure_detects_mutation(self):
        for name, statement in (("failure", "self.assertEqual(ledgislate.VALUE, 8)"),
                                ("error", "raise ValueError('actual error is not detection')"),
                                ("skip", "self.skipTest('required environment unavailable')")):
            with self.subTest(name=name):
                self.module(statement)
                row = self.row(name)
                self.assertFalse(row["passed"])
                self.assertEqual(detected_mutation(row, WITNESS), name == "failure")
                self.assertTrue(row["runtime_verified"])
                if name == "failure":
                    partial = copy.deepcopy(row)
                    partial["tests"]["finished"] = None
                    self.assertFalse(detected_mutation(partial, WITNESS))

    def test_runtime_drift_invalidates_even_a_successful_assertion(self):
        self.module("Path(ledgislate.__file__).write_text('VALUE = 8\\n')\nself.assertEqual(ledgislate.VALUE, 7)")
        row = self.row("drift")
        self.assertFalse(row["passed"])
        self.assertEqual(row["tests"]["outcomes"], {WITNESS: "passed"})
        self.assertFalse(row["runtime_verified"])
        self.assertFalse(row["runtime_inputs"]["unchanged"])

    def test_installed_source_leakage_is_rejected_before_discovery(self):
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        row = run_row(self.root, self.root / "src", Path(sys.executable), self.outputs / "leak",
                      mode="installed", modules=("test_sample",), expected=(WITNESS,), environment=self.environment)
        self.assertFalse(row["passed"])
        self.assertFalse(row["runtime_verified"])
        self.assertEqual(row["tests"]["discovered_ids"], [])
        self.assertEqual(row["process"]["returncode"], 1)

    def test_interrupted_row_cannot_count_as_mutant_detection(self):
        self.module("import os, signal\nos.kill(os.getpid(), signal.SIGKILL)")
        row = self.row("interrupted")
        self.assertFalse(row["passed"])
        self.assertEqual(row["tests"]["started_ids"], [WITNESS])
        self.assertIsNone(row["tests"]["finished"])
        self.assertFalse(detected_mutation(row, WITNESS))

    def test_new_attempt_never_overwrites_existing_evidence(self):
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        self.assertTrue(self.row("retained")["passed"])
        original = (self.outputs / "retained/report.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.row("retained")
        self.assertEqual((self.outputs / "retained/report.json").read_bytes(), original)

    def test_missing_build_environment_is_a_retained_blocker(self):
        row = run_gate(ROOT, self.outputs / "unavailable", self.temporary / "missing-python")
        self.assertFalse(row["passed"])
        self.assertEqual(row["status"], "unavailable")
        self.assertIn("external build interpreter unavailable", row["unavailable"])
        self.assertEqual(row["rows"], {})
        self.assertTrue((self.outputs / "unavailable/inputs/manifest.json").is_file())
        self.assertTrue(row["source_inputs"]["unchanged"])
        self.assertTrue(row["tracker_unchanged"])

    def test_frozen_runtime_excludes_stale_generated_build_metadata(self):
        for name in INPUTS:
            path = self.root / name
            if path.exists():
                continue
            if Path(name).suffix:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("captured input\n", encoding="utf-8")
            else:
                path.mkdir(parents=True)
        metadata = self.root / "src/ledgislate.egg-info"
        metadata.mkdir()
        stale = metadata / "SOURCES.txt"
        stale.write_text("stale prior build inventory\n", encoding="utf-8")
        before = capture_inputs(self.root, INPUTS)
        stale.write_text("regenerated build inventory\n", encoding="utf-8")
        self.assertEqual(capture_inputs(self.root, INPUTS), before)
        (self.root / "src/ledgislate/new_runtime.py").write_text("VALUE = 9\n", encoding="utf-8")
        self.assertNotEqual(capture_inputs(self.root, INPUTS), before)

    def test_empty_or_partial_gate_cannot_qualify(self):
        self.assertFalse(qualify({}))
        self.module("self.assertEqual(ledgislate.VALUE, 7)")
        source = self.row("source")
        self.assertTrue(source["passed"])
        incomplete = {"rows": {"source": source}, "build": {"ok": True, "source_unchanged": True},
                      "inputs_unchanged": True, "tracker_unchanged": True, "build_sources_hidden": True}
        self.assertFalse(qualify(incomplete), "source-only evidence must not qualify the gate")
