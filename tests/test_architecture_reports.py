"""Real public API isolation checks and deliberately broken production copies."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.architecture.reports import check_reports

ROOT = Path(__file__).resolve().parents[1]


class PublicReportContracts(unittest.TestCase):
    def test_delivered_api_reports_are_immutable_and_detached(self):
        report = check_reports(ROOT)
        self.assertTrue(report["ok"])
        self.assertEqual(report["factory"], "ledgislate.api.v1.runtime_info")
        self.assertEqual(report["returncode"], 0)
        self.assertIn("bypass_isolation", report["checks"])

    def rejected_variant(self, name, replacement, diagnostic, *, extra_files=None):
        with tempfile.TemporaryDirectory(prefix="ledgislate-api-control-") as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / "src", root / "src", ignore=shutil.ignore_patterns("__pycache__"))
            path = root / "src/ledgislate/services/introspection.py"
            before = path.read_text(encoding="utf-8")
            after = replacement(before)
            self.assertNotEqual(after, before, "negative control did not change its input")
            path.write_text(after, encoding="utf-8")
            for relative, text in (extra_files or {}).items():
                (root / relative).write_text(text, encoding="utf-8")
            artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
            evidence = Path(artifacts) / self.id() / name if artifacts else None
            if evidence:
                evidence.mkdir(parents=True)
                shutil.copytree(root / "src", evidence / "src")
                (evidence / "original.input").write_text(before, encoding="utf-8")
            try:
                with self.assertRaisesRegex(ValueError, diagnostic) as caught:
                    check_reports(root)
                outcome = {"detected": True, "diagnostic": str(caught.exception), "variant": name}
            except BaseException:
                if evidence:
                    (evidence / "outcome.json").write_text(json.dumps({"detected": False, "variant": name}))
                raise
            if evidence:
                (evidence / "outcome.json").write_text(json.dumps(outcome, indent=2) + "\n")

    def test_cached_service_owned_report_is_rejected(self):
        def replacement(text):
            text = text.replace('return RuntimeInfo(__version__, ("help", "version", "capabilities"))',
                                'return _cached')
            return text + '\n_cached = RuntimeInfo(__version__, ("help", "version", "capabilities"))\n'
        self.rejected_variant("cached-report", replacement, "detached values")

    def test_mutable_nested_payload_is_rejected(self):
        self.rejected_variant("mutable-capabilities", lambda text: text.replace(
            '("help", "version", "capabilities")', '["help", "version", "capabilities"]'),
            "mutable report payload")

    def test_additional_service_owned_mutable_payload_is_rejected(self):
        runtime = (ROOT / "src/ledgislate/domain/runtime.py").read_text(encoding="utf-8")
        runtime = runtime.replace("from dataclasses import dataclass", "from dataclasses import dataclass, field")
        runtime += "\n    engine_state: list = field(default_factory=list)\n"
        def replacement(text):
            text = text.replace('RuntimeInfo(__version__, ("help", "version", "capabilities"))',
                                'RuntimeInfo(__version__, ("help", "version", "capabilities"), _engine_state)')
            return text + "\n_engine_state = []\n"
        self.rejected_variant("additional-engine-state", replacement, "report field inventory",
                              extra_files={"src/ledgislate/domain/runtime.py": runtime})

    def test_additional_public_attribute_is_rejected(self):
        runtime = (ROOT / "src/ledgislate/domain/runtime.py").read_text(encoding="utf-8")
        runtime += "\nRuntimeInfo.engine_state = []\n"
        self.rejected_variant("additional-public-state", lambda text: text + "\n",
                              "public report attribute inventory",
                              extra_files={"src/ledgislate/domain/runtime.py": runtime})
