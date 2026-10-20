"""Artifact integrity regressions; the gate performs the one actual full build."""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import tarfile
import tempfile
import unittest
import zipfile

from tools.checks.errors import InputChanged, UnavailableEnvironment
from tools.checks.isolation import capture_inputs
from tools.foundations.build import (
    _unchanged, _wheel_unchanged, build_distribution, extract_sdist, runtime_payload,
    verify_sdist_inputs, verify_wheel,
)


class DistributionIntegrity(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ledgislate-build-contract-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        self.artifacts = Path(artifacts) / self.id() if artifacts else self.root / "artifacts"
        self.artifacts.mkdir(parents=True)

    def tar(self, members):
        path = self.artifacts / "input.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            for name, kind, payload in members:
                info = tarfile.TarInfo(name)
                info.mode = 0o755 if kind == "directory" else 0o644
                if kind == "directory":
                    info.type = tarfile.DIRTYPE
                elif kind == "symlink":
                    info.type = tarfile.SYMTYPE
                    info.linkname = payload
                elif kind == "hardlink":
                    info.type = tarfile.LNKTYPE
                    info.linkname = payload
                else:
                    info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload) if kind == "file" else None)
        return path

    def wheel(self, *, extra=None, metadata=None, altered=None, corrupt_record=False, missing_record=False):
        expected = {"ledgislate/__init__.py": b"__version__ = '0.1.0'\n"}
        prefix = "ledgislate-0.1.0.dist-info/"
        payload = expected | {
            prefix + "METADATA": metadata or (
                b"Metadata-Version: 2.4\nName: ledgislate\nVersion: 0.1.0\nRequires-Python: >=3.11\n\n"),
            prefix + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
            prefix + "entry_points.txt": b"[console_scripts]\nledgislate = ledgislate.wiring:main\n",
            prefix + "top_level.txt": b"ledgislate\n",
        }
        payload.update(extra or {})
        payload.update(altered or {})
        record = io.StringIO(newline="")
        writer = csv.writer(record)
        for name, raw in payload.items():
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
            writer.writerow([name, "sha256=" + ("wrong" if corrupt_record else digest), str(len(raw))])
        if not missing_record:
            writer.writerow([prefix + "RECORD", "", ""])
        payload[prefix + "RECORD"] = record.getvalue().encode()
        path = self.artifacts / "input.whl"
        with zipfile.ZipFile(path, "w") as archive:
            for name, raw in payload.items():
                archive.writestr(name, raw)
        return path, expected

    def assert_wheel_rejected(self, **kwargs):
        wheel, expected = self.wheel(**kwargs)
        with self.assertRaises(ValueError):
            verify_wheel(wheel, expected, "0.1.0")

    def test_sdist_extraction_preserves_bytes_with_one_root(self):
        archive = self.tar([
            ("ledgislate-0.1.0", "directory", b""),
            ("ledgislate-0.1.0/src/example.py", "file", b"print('unicode: \xe2\x98\x83')\n"),
        ])
        extracted = extract_sdist(archive, self.root / "extracted")
        self.assertEqual(extracted.name, "ledgislate-0.1.0")
        self.assertEqual((extracted / "src/example.py").read_bytes(), b"print('unicode: \xe2\x98\x83')\n")

    def test_sdist_traversal_rejected_before_any_extraction(self):
        archive = self.tar([("safe/a", "file", b"safe"), ("safe/../../escape", "file", b"bad")])
        with self.assertRaises(ValueError):
            extract_sdist(archive, self.root / "extracted")
        self.assertFalse((self.root / "extracted").exists())

    def test_sdist_links_rejected_before_any_extraction(self):
        for kind in ("symlink", "hardlink"):
            with self.subTest(kind=kind):
                archive = self.tar([("safe/link", kind, "../../escape")])
                with self.assertRaises(ValueError):
                    extract_sdist(archive, self.root / "extracted")
                self.assertFalse((self.root / "extracted").exists())

    def test_sdist_duplicate_member_rejected(self):
        archive = self.tar([("root/a", "file", b"first"), ("root/a", "file", b"second")])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            extract_sdist(archive, self.root / "extracted")
        self.assertFalse((self.root / "extracted").exists())

    def test_sdist_multiple_roots_and_file_parent_rejected(self):
        for members in (
                [("root/a", "file", b"a"), ("other/a", "file", b"a")],
                [("root/a", "file", b"a"), ("root/a/b", "file", b"b")]):
            with self.subTest(members=members):
                with self.assertRaises(ValueError):
                    extract_sdist(self.tar(members), self.root / "extracted")
                self.assertFalse((self.root / "extracted").exists())

    def test_sdist_refuses_existing_destination_without_writes(self):
        target = self.root / "extracted"
        target.mkdir()
        (target / "sentinel").write_bytes(b"unchanged")
        with self.assertRaises(ValueError):
            extract_sdist(self.tar([("root/a", "file", b"a")]), target)
        self.assertEqual(list(target.iterdir()), [target / "sentinel"])
        self.assertEqual((target / "sentinel").read_bytes(), b"unchanged")

    def test_sdist_cannot_omit_or_change_captured_development_input(self):
        source = self.root / "source"
        source.mkdir()
        for name in ("README.md", "MANIFEST.in", "pyproject.toml"):
            (source / name).write_bytes(b"build input\n")
        (source / "tests").mkdir()
        (source / "tests/test_domain_required.py").write_bytes(b"assert True\n")
        (source / "TASKS.md").write_bytes(b"not a distributed runtime tracker\n")
        original = capture_inputs(source, (".",))
        extracted = self.root / "extracted"
        extracted.mkdir()
        for name in ("README.md", "MANIFEST.in", "pyproject.toml"):
            (extracted / name).write_bytes((source / name).read_bytes())
        (extracted / "tests").mkdir()
        with self.assertRaisesRegex(InputChanged, "omitted or changed"):
            verify_sdist_inputs(extracted, original)
        (extracted / "tests/test_domain_required.py").write_bytes(b"assert False\n")
        with self.assertRaises(InputChanged):
            verify_sdist_inputs(extracted, original)
        (extracted / "tests/test_domain_required.py").write_bytes(b"assert True\n")
        required = verify_sdist_inputs(extracted, original)
        self.assertIn("tests/test_domain_required.py", required)
        self.assertNotIn("TASKS.md", required)
        (source / "tests/foundations_worker.py").write_bytes(b"# required isolated worker\n")
        original = capture_inputs(source, (".",))
        with self.assertRaisesRegex(InputChanged, "foundations_worker.py"):
            verify_sdist_inputs(extracted, original)
        (extracted / "tests/foundations_worker.py").write_bytes(b"# required isolated worker\n")
        self.assertIn("tests/foundations_worker.py", verify_sdist_inputs(extracted, original))

    def test_wheel_accepts_exact_payload_metadata_and_record(self):
        wheel, expected = self.wheel()
        result = verify_wheel(wheel, expected, "0.1.0")
        self.assertEqual(result["files"], ["ledgislate/__init__.py"])
        self.assertIs(result["record_verified"], True)
        self.assertEqual(result["runtime_dependencies"], [])

    def test_wheel_rejects_extra_queuetie_payload(self):
        self.assert_wheel_rejected(extra={"queuetie/__init__.py": b""})

    def test_wheel_rejects_runtime_tampering_with_consistent_record(self):
        self.assert_wheel_rejected(altered={"ledgislate/__init__.py": b"tampered = True\n"})

    def test_wheel_rejects_dependency_or_duplicate_identity(self):
        base = b"Metadata-Version: 2.4\nName: ledgislate\nVersion: 0.1.0\nRequires-Python: >=3.11\n"
        for extra in (b"Requires-Dist: queuetie\n", b"Name: impostor\n", b"Requires-Python: >=3.9\n"):
            with self.subTest(extra=extra):
                self.assert_wheel_rejected(metadata=base + extra + b"\n")

    def test_wheel_rejects_corrupt_or_incomplete_record(self):
        with self.subTest(case="digest"):
            self.assert_wheel_rejected(corrupt_record=True)
        with self.subTest(case="inventory"):
            self.assert_wheel_rejected(missing_record=True)

    def test_wheel_rejects_extra_entrypoint_group(self):
        self.assert_wheel_rejected(altered={"ledgislate-0.1.0.dist-info/entry_points.txt":
            b"[console_scripts]\nledgislate = ledgislate.wiring:main\n[plugins]\nhook = foreign:main\n"})

    def test_wheel_rejects_symlink_payload_even_with_valid_bytes(self):
        wheel, expected = self.wheel()
        with zipfile.ZipFile(wheel) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        with zipfile.ZipFile(wheel, "w") as archive:
            for name, raw in entries.items():
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(entry, raw)
        with self.assertRaisesRegex(ValueError, "ordinary"):
            verify_wheel(wheel, expected, "0.1.0")

    def test_fresh_runtime_capture_detects_added_file_and_source_rewrite(self):
        package = self.root / "src/ledgislate"
        package.mkdir(parents=True)
        (package / "__init__.py").write_bytes(b"original = True\n")
        initial = runtime_payload(self.root)
        (package / "added.py").write_bytes(b"extra = True\n")
        self.assertNotEqual(runtime_payload(self.root), initial)
        (package / "added.py").unlink()
        original = capture_inputs(self.root, ("src",))
        (package / "__init__.py").write_bytes(b"modified = True\n")
        with self.assertRaises(InputChanged):
            _unchanged(original, self.root)

    def test_runtime_capture_rejects_noncode_payload(self):
        package = self.root / "src/ledgislate"
        package.mkdir(parents=True)
        (package / "__init__.py").write_bytes(b"")
        (package / "payload.so").write_bytes(b"unexpected native code")
        with self.assertRaisesRegex(ValueError, "unexpected runtime"):
            runtime_payload(self.root)

    def generated_inventory_fixture(self, *, authored_inventory=False):
        source = self.root / "source"
        source.mkdir()
        files = {"README.md": b"readme\n", "MANIFEST.in": b"manifest\n",
                 "pyproject.toml": b"project\n", "src/ledgislate/__init__.py": b"runtime\n",
                 "tests/foundations_worker.py": b"worker\n", "tools/foundations/build.py": b"builder\n"}
        for name, raw in files.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        inventory = "\n".join(sorted(files)) + "\n"
        if authored_inventory:
            (source / "src/ledgislate.egg-info").mkdir()
            (source / "src/ledgislate.egg-info/SOURCES.txt").write_text(inventory)
        original = capture_inputs(source, (".",))
        extracted = self.root / "extracted"
        shutil.copytree(source, extracted)
        (extracted / "src/ledgislate.egg-info").mkdir(exist_ok=True)
        (extracted / "src/ledgislate.egg-info/SOURCES.txt").write_text(inventory)
        (extracted / "src/ledgislate.egg-info/PKG-INFO").write_bytes(b"generated metadata\n")
        (extracted / "setup.cfg").write_bytes(b"generated setup\n")
        before = capture_inputs(extracted, (".",))
        return original, before, extracted

    def test_wheel_allows_only_generated_source_inventory_rewrite(self):
        original, before, extracted = self.generated_inventory_fixture()
        inventory = extracted / "src/ledgislate.egg-info/SOURCES.txt"
        inventory.write_text(inventory.read_text() + "setup.cfg\n")
        _wheel_unchanged(original, before, extracted)
        for name in ("src/ledgislate/__init__.py", "tests/foundations_worker.py",
                     "tools/foundations/build.py", "MANIFEST.in", "src/ledgislate.egg-info/PKG-INFO"):
            with self.subTest(changed=name):
                target = extracted / name
                old = target.read_bytes()
                target.write_bytes(old + b"changed\n")
                with self.assertRaises(InputChanged):
                    _wheel_unchanged(original, before, extracted)
                target.write_bytes(old)
        (extracted / "src/ledgislate.egg-info/unexpected").write_bytes(b"extra metadata\n")
        with self.assertRaisesRegex(InputChanged, "metadata population"):
            _wheel_unchanged(original, before, extracted)

    def test_generated_inventory_cannot_drop_required_runtime_or_worker(self):
        original, before, extracted = self.generated_inventory_fixture()
        path = extracted / "src/ledgislate.egg-info/SOURCES.txt"
        initial = path.read_text()
        for name in ("src/ledgislate/__init__.py", "tests/foundations_worker.py"):
            with self.subTest(omitted=name):
                path.write_text(initial.replace(name + "\n", ""))
                with self.assertRaisesRegex(InputChanged, "omitted or duplicated"):
                    _wheel_unchanged(original, before, extracted)

    def test_authored_source_inventory_cannot_use_generated_metadata_allowance(self):
        original, before, extracted = self.generated_inventory_fixture(authored_inventory=True)
        path = extracted / "src/ledgislate.egg-info/SOURCES.txt"
        path.write_text(path.read_text() + "setup.cfg\n")
        with self.assertRaisesRegex(InputChanged, "changed original input"):
            _wheel_unchanged(original, before, extracted)

    def test_missing_build_environment_retains_nonpassing_attempt_and_exact_inputs(self):
        source = self.root / "source"
        package = source / "src/ledgislate"
        package.mkdir(parents=True)
        (package / "__init__.py").write_bytes(b"__version__ = '0.1.0'\n")
        (package / "_version.py").write_bytes(b"__version__ = '0.1.0'\n")
        before = capture_inputs(source, (".",))
        output = self.artifacts / "missing-environment"
        with self.assertRaises(UnavailableEnvironment):
            build_distribution(source, self.root / "work", output, self.root / "missing-python")
        report = json.loads((output / "build-report.json").read_text())
        self.assertIs(report["ok"], False)
        self.assertIs(report["source_unchanged"], True)
        self.assertEqual(capture_inputs(source, (".",)), before)
        self.assertEqual(json.loads((output / "inputs/manifest.json").read_text()), before)
        self.assertTrue((output / "build-tools/command.json").is_file())
        self.assertIn("unavailable", (output / "build-tools/result.json").read_text())


if __name__ == "__main__":
    unittest.main()
