"""20.02: the release builder's input selection and artifact verifiers.

`tools/build_release.py` builds the source ZIP, sdist and wheel from frozen
maintained inputs; its full run is retained evidence. These checks drive its
verifiers with real archives made here: the distributed set keeps the Queuetie
records and excludes caches, locks, evidence and the local Codette config;
modes come from Git, not the working tree; a changed, missing, extra or
forbidden member, a dependency or license claim, or a non-runtime wheel
payload is reported.
"""

import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from tools import build_release as release

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def entry(raw=b"x\n", mode="0o644"):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "mode": mode}


def record_line(name, raw):
    hashed = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
    return f"{name},sha256={hashed},{len(raw)}"


class Fixture(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)


class InputSelection(Fixture):
    def repo(self, files):
        root = self.base / "repo"
        for name, (raw, mode) in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(raw)
            (root / name).chmod(mode)
        subprocess.run(["git", "init", "-q", str(root)], check=True, env=GIT_ENV)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, env=GIT_ENV)
        return root

    def test_git_modes_are_authoritative_not_the_working_tree_umask(self):
        root = self.repo({"README.md": (b"r\n", 0o644), "tools/run.py": (b"x\n", 0o755)})
        (root / "README.md").chmod(0o600)  # A restrictive umask; Git still says 0644.
        self.assertEqual(release.maintained(root), {"README.md": "0o644", "tools/run.py": "0o755"})
        rows = release.maintained_rows(root, release.maintained(root))
        self.assertEqual(rows["README.md"], entry(b"r\n", "0o644"))

    def test_tracked_caches_locks_and_evidence_are_refused(self):
        for name in ("src/__pycache__/m.cpython-311.pyc", ".task-lock", "verification/r.json",
                     "src/m.pyc"):
            with self.subTest(name=name):
                shutil.rmtree(self.base / "repo", ignore_errors=True)
                root = self.repo({"README.md": (b"r\n", 0o644), name: (b"c\n", 0o644)})
                with self.assertRaisesRegex(ValueError, "tracked"):
                    release.maintained(root)

    def test_distributed_keeps_queuetie_records_and_excludes_the_codette_config(self):
        manifest = {name: entry() for name in (
            "src/ledgislate/__init__.py", "tests/test_x.py", "doc/a.md", "spec/s.json",
            "examples/e.py", "tools/t.py", "codette.toml", *release.QUEUETIE_RECORDS)}
        chosen = release.distributed(manifest)
        self.assertNotIn("codette.toml", chosen)
        self.assertTrue(set(release.QUEUETIE_RECORDS) <= set(chosen))
        for missing in ("TASKS.md", "task-state.json", "examples/e.py"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                release.distributed({k: v for k, v in manifest.items() if k != missing})

    def test_an_external_release_checkout_supplies_the_frozen_inputs(self):
        files = {name: (b"fixture\n", 0o644) for name in (
            "tests/test_x.py", "doc/a.md", "spec/s.json", "examples/e.py",
            "tools/t.py", *release.QUEUETIE_RECORDS)}
        files.update({"src/ledgislate/_version.py": (b'__version__ = "0.1.0"\n', 0o644),
                      "pyproject.toml": ((ROOT / "pyproject.toml").read_bytes(), 0o644)})
        source = self.repo(files)
        output = self.base / "release"
        argv = ["build_release.py", "--source-root", str(source), "--output-dir", str(output),
                "--build-python", sys.executable, "--archive-only"]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(release.main(), 1)  # Partial builds never pass.
        report = json.loads((output / "report.json").read_text())
        self.assertEqual(report["source_root"], str(source.resolve()))
        self.assertEqual(report["status"], "archive_only")
        self.assertFalse(report["passed"])
        self.assertEqual(report["build_driver"]["sha256"],
                         hashlib.sha256(Path(release.__file__).read_bytes()).hexdigest())
        members = release.zip_members(Path(report["steps"]["zip"]["path"]), "ledgislate-0.1.0")
        self.assertEqual(set(members), set(files))
        self.assertEqual(members["doc/a.md"], entry(b"fixture\n"))

    def test_the_real_declarations_claim_no_dependency_or_license(self):
        self.assertEqual(release.declaration_problems((ROOT / "pyproject.toml").read_bytes()), [])
        for text, problem in ((b'dependencies = ["requests"]', "runtime dependencies"),
                              (b'license = "MIT"', "declares license"),
                              (b'requires-python = ">=3.9"', "requires-python")):
            altered = (ROOT / "pyproject.toml").read_bytes()
            key = text.split(b" = ")[0]
            lines = [line for line in altered.splitlines()
                     if not line.startswith(key + b" =")]
            index = lines.index(b"[project]") + 1
            lines.insert(index, text)
            with self.subTest(problem=problem):
                self.assertTrue(any(problem in p for p in
                                    release.declaration_problems(b"\n".join(lines))))


class ArchiveComparison(Fixture):
    def tree(self):
        source = self.base / "frozen"
        files = {"README.md": (b"r\n", "0o644"), "tools/run.py": (b"#!x\n", "0o755")}
        for name, (raw, mode) in files.items():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_bytes(raw)
        return source, {name: entry(raw, mode) for name, (raw, mode) in files.items()}

    def test_the_zip_is_deterministic_and_keeps_bytes_and_modes(self):
        source, inputs = self.tree()
        first, second = self.base / "a.zip", self.base / "b.zip"
        release.write_zip(source, inputs, "ledgislate-0.1.0", first)
        release.write_zip(source, inputs, "ledgislate-0.1.0", second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        members = release.zip_members(first, "ledgislate-0.1.0")
        self.assertEqual(members, inputs)
        self.assertTrue(release.compare("zip", members, inputs)["ok"])

    def test_changed_missing_extra_and_forbidden_members_are_reported(self):
        _, inputs = self.tree()
        members = dict(inputs)
        members["README.md"] = entry(b"other\n")
        members["tools/run.py"] = {**inputs["tools/run.py"], "mode": "0o644"}
        members["stray.txt"] = entry()
        members["src/__pycache__/m.pyc"] = entry()
        result = release.compare("zip", members, {**inputs, "doc/a.md": entry()})
        self.assertFalse(result["ok"])
        self.assertEqual((result["changed"], result["missing"]),
                         (["README.md", "tools/run.py"], ["doc/a.md"]))
        self.assertEqual(result["unexpected"], ["src/__pycache__/m.pyc", "stray.txt"])
        self.assertEqual(result["forbidden"], ["src/__pycache__/m.pyc"])

    def test_sdist_allows_only_setuptools_generated_metadata(self):
        _, inputs = self.tree()
        archive = self.base / "s.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            for name, raw, mode in (("README.md", b"r\n", 0o644), ("tools/run.py", b"#!x\n", 0o755),
                                    ("PKG-INFO", b"m\n", 0o644),
                                    ("src/ledgislate.egg-info/SOURCES.txt", b"s\n", 0o644),
                                    ("codette.toml", b"c\n", 0o644)):
                info = tarfile.TarInfo("ledgislate-0.1.0/" + name)
                info.size, info.mode = len(raw), mode
                stream.addfile(info, io.BytesIO(raw))
        members = release.sdist_members(archive, "ledgislate-0.1.0")
        result = release.compare("sdist", members, inputs, release.sdist_generated)
        self.assertEqual((result["unexpected"], result["forbidden"]),
                         (["codette.toml"], ["codette.toml"]))


class WheelAndMetadata(Fixture):
    METADATA = (b"Metadata-Version: 2.4\nName: ledgislate\nVersion: 0.1.0\n"
                b"Requires-Python: >=3.11\n")

    def wheel(self, extra=(), metadata=METADATA, record=True):
        prefix = "ledgislate-0.1.0.dist-info/"
        files = {"ledgislate/__init__.py": b"VALUE = 1\n",
                 prefix + "METADATA": metadata,
                 prefix + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
                 prefix + "entry_points.txt": b"[console_scripts]\nledgislate = ledgislate.wiring:main\n",
                 prefix + "top_level.txt": b"ledgislate\n", **dict(extra)}
        lines = [record_line(name, raw) for name, raw in files.items()] + [prefix + "RECORD,,"]
        if not record:
            lines = lines[1:]
        files[prefix + "RECORD"] = ("\n".join(lines) + "\n").encode()
        path = self.base / "w.whl"
        with zipfile.ZipFile(path, "w") as stream:
            for name, raw in files.items():
                stream.writestr(name, raw)
        runtime = {"ledgislate/__init__.py": hashlib.sha256(b"VALUE = 1\n").hexdigest()}
        return path, runtime

    def test_an_exact_runtime_wheel_has_no_problems(self):
        path, runtime = self.wheel()
        self.assertEqual(release.wheel_problems(path, runtime, "0.1.0"), [])

    def test_tools_tests_or_queuetie_in_the_wheel_are_reported(self):
        for name in ("tools/run_checks.py", "tests/test_x.py", "queuetie/__init__.py"):
            with self.subTest(name=name):
                path, runtime = self.wheel(extra={name: b"x\n"})
                self.assertTrue(any("payload" in p for p in
                                    release.wheel_problems(path, runtime, "0.1.0")))

    def test_dependencies_licenses_and_incomplete_records_are_reported(self):
        for added, problem in ((b"Requires-Dist: requests\n", "Requires-Dist"),
                               (b"License-Expression: MIT\n", "License-Expression"),
                               (b"Classifier: License :: OSI Approved\n", "classifier")):
            with self.subTest(problem=problem):
                path, runtime = self.wheel(metadata=self.METADATA + added)
                self.assertTrue(any(problem in p for p in
                                    release.wheel_problems(path, runtime, "0.1.0")))
        path, runtime = self.wheel(record=False)
        self.assertIn("RECORD does not cover the exact inventory",
                      release.wheel_problems(path, runtime, "0.1.0"))

    def test_metadata_requires_the_identity_and_supported_python(self):
        self.assertEqual(release.metadata_problems(self.METADATA, "0.1.0"), [])
        self.assertTrue(release.metadata_problems(self.METADATA, "0.2.0"))
        self.assertTrue(release.metadata_problems(
            self.METADATA.replace(b">=3.11", b">=3.8"), "0.1.0"))


if __name__ == "__main__":
    unittest.main()
