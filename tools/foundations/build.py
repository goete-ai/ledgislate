"""Build and install exact foundation inputs through a real source distribution.

No build tools are runtime dependencies. The caller supplies an interpreter with
the development build frontend and backend; installation is offline into a fresh
venv. Archives, commands, logs and failed reports survive workspace cleanup.
"""
from __future__ import annotations

import ast
import base64
import configparser
import csv
from email.parser import BytesParser
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tarfile
import traceback
import zipfile

from tools.checks.errors import CheckError, InputChanged
from tools.checks.isolation import capture_inputs, materialize_inputs, retain_inputs
from tools.checks.process import run_process


_BUILD_FILES = {"pyproject.toml", "MANIFEST.in", "README.md"}
_SDIST_FILES = _BUILD_FILES | {
    "tests/test_bootstrap.py", "tests/bootstrap_probe.py", "tests/foundations_worker.py",
    "tools/run_bootstrap_checks.py", "tools/run_domain_checks.py", "tools/run_checks.py",
    "tools/check_architecture.py", "tools/validate_bundle.py", "tools/run_foundations_checks.py",
    "spec/reference_model.py", "spec/invalidation-cases.json", "spec/requirements.json",
}
_SDIST_TREES = ("tools/checks", "tools/architecture", "tools/foundations")
_TEST_PATTERNS = ("test_domain_*.py", "test_check_*.py", "test_architecture_*.py", "test_foundations_*.py")
_EGG_INFO = "src/ledgislate.egg-info"
_GENERATED_SOURCES = _EGG_INFO + "/SOURCES.txt"


def _is_sdist_input(name: str) -> bool:
    parts = PurePosixPath(name).parts
    return (name in _SDIST_FILES
            or any(name == tree or name.startswith(tree + "/") for tree in _SDIST_TREES)
            or (len(parts) == 2 and parts[0] == "doc" and name.endswith(".md"))
            or (len(parts) == 2 and parts[0] == "tests"
                and any(fnmatch.fnmatchcase(parts[1], pattern) for pattern in _TEST_PATTERNS)))


def identity(path: Path) -> dict:
    raw = path.read_bytes()
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _relative(name: str) -> PurePosixPath:
    if (not name or "\\" in name or "\0" in name or name.startswith("/")
            or any(part in ("", ".", "..") for part in name.split("/"))):
        raise ValueError(f"unsafe archive member: {name!r}")
    return PurePosixPath(name)


def extract_sdist(archive: Path, destination: Path) -> Path:
    """Validate the entire tar inventory before extracting to a new directory.

    Only ordinary files/directories with a single root are accepted. No link,
    duplicate member, file-as-parent or existing destination can be traversed.
    """
    if destination.exists() or destination.is_symlink():
        raise ValueError("sdist extraction requires a new destination")
    with tarfile.open(archive) as stream:
        members = stream.getmembers()
        names = {}
        roots = set()
        for member in members:
            # Tar directory entries may carry their conventional trailing slash.
            name = member.name.rstrip("/") if member.isdir() else member.name
            relative = _relative(name)
            if not (member.isfile() or member.isdir()) or name in names:
                raise ValueError(f"duplicate or nonordinary sdist member: {name}")
            names[name] = member
            roots.add(relative.parts[0])
        if len(roots) != 1:
            raise ValueError("sdist requires exactly one root")
        root_name = next(iter(roots))
        if root_name in names and not names[root_name].isdir():
            raise ValueError("sdist root must be a directory")
        for name in names:
            for parent in PurePosixPath(name).parents:
                if str(parent) in names and not names[str(parent)].isdir():
                    raise ValueError(f"sdist file used as parent: {parent}")
        destination.mkdir(parents=True)
        for name, member in names.items():
            target = destination.joinpath(*PurePosixPath(name).parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                source = stream.extractfile(member)
                if source is None:
                    raise ValueError(f"sdist file has no data: {name}")
                with source, target.open("xb") as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o777)
        return destination / root_name


def runtime_payload(source: Path) -> dict[str, bytes]:
    """Capture the entire ordinary runtime tree, rejecting hidden extra payload."""
    directory = source / "src" / "ledgislate"
    manifest = capture_inputs(source, ("src/ledgislate",))
    expected = {}
    for name, row in manifest.items():
        if row["type"] == "directory":
            continue
        if row["type"] != "file" or not name.endswith(".py"):
            raise ValueError(f"unexpected runtime input: {name}")
        raw = (source / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise InputChanged(f"runtime input changed: {name}")
        expected[PurePosixPath(name).relative_to("src").as_posix()] = raw
    if not expected or not directory.is_dir() or "ledgislate/__init__.py" not in expected:
        raise ValueError("runtime package is empty or missing")
    return expected


def _version(payload: dict[str, bytes]) -> str:
    tree = ast.parse(payload["ledgislate/_version.py"])
    values = [ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign)
              and any(isinstance(target, ast.Name) and target.id == "__version__"
                      for target in node.targets)]
    if len(values) != 1 or not isinstance(values[0], str) or not values[0]:
        raise ValueError("version must have one literal string definition")
    return values[0]


def _metadata(raw: bytes, version: str) -> None:
    metadata = BytesParser().parsebytes(raw)
    expected = {"Name": "ledgislate", "Version": version, "Requires-Python": ">=3.11"}
    if any(metadata.get_all(key) != [value] for key, value in expected.items()):
        raise ValueError("incorrect distribution identity or supported Python")
    if metadata.get_all("Requires-Dist"):
        raise ValueError("runtime dependencies are forbidden")


def verify_wheel(wheel: Path, expected: dict[str, bytes], version: str) -> dict:
    """Require exact runtime bytes, known metadata and a complete SHA-256 RECORD."""
    prefix = f"ledgislate-{version}.dist-info/"
    metadata_names = {prefix + name for name in (
        "METADATA", "WHEEL", "entry_points.txt", "top_level.txt", "RECORD")}
    with zipfile.ZipFile(wheel) as stream:
        members = stream.infolist()
        names = [member.filename for member in members]
        if len(names) != len(set(names)):
            raise ValueError("duplicate wheel members")
        for member in members:
            _relative(member.filename)
            mode = member.external_attr >> 16
            if member.is_dir() or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                raise ValueError("wheel members must be ordinary files")
        if set(names) != set(expected) | metadata_names:
            raise ValueError(f"unexpected wheel payload: {set(names) ^ (set(expected) | metadata_names)}")
        for name, raw in expected.items():
            if stream.read(name) != raw:
                raise ValueError(f"wheel source mismatch: {name}")
        _metadata(stream.read(prefix + "METADATA"), version)
        wheel_metadata = BytesParser().parsebytes(stream.read(prefix + "WHEEL"))
        if (wheel_metadata.get_all("Wheel-Version") != ["1.0"]
                or wheel_metadata.get_all("Root-Is-Purelib") != ["true"]
                or wheel_metadata.get_all("Tag") != ["py3-none-any"]):
            raise ValueError("wheel must be pure Python with the expected tag")
        entry_points = configparser.ConfigParser(interpolation=None)
        entry_points.read_string(stream.read(prefix + "entry_points.txt").decode("utf-8"))
        if (entry_points.sections() != ["console_scripts"] or entry_points.defaults()
                or dict(entry_points["console_scripts"]) != {"ledgislate": "ledgislate.wiring:main"}):
            raise ValueError("incorrect console entry point")
        if stream.read(prefix + "top_level.txt") != b"ledgislate\n":
            raise ValueError("unexpected top-level installed package")
        records = list(csv.reader(io.StringIO(stream.read(prefix + "RECORD").decode("utf-8"))))
        if (any(len(row) != 3 for row in records)
                or len(records) != len(names) or {row[0] for row in records} != set(names)):
            raise ValueError("wheel RECORD does not cover the exact inventory")
        for name, digest, size in records:
            if name == prefix + "RECORD":
                if digest or size:
                    raise ValueError("wheel RECORD must leave its own identity empty")
                continue
            raw = stream.read(name)
            actual = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b"=").decode()
            if digest != "sha256=" + actual or size != str(len(raw)):
                raise ValueError(f"wheel RECORD mismatch: {name}")
    return {"files": sorted(expected), "version": version, "requires_python": ">=3.11",
            "runtime_dependencies": [], "record_verified": True}


def _unchanged(original: dict, root: Path) -> None:
    """Check every original input; build-generated metadata may be added."""
    for name, before in original.items():
        current = capture_inputs(root, (name,))[name]
        if {key: value for key, value in current.items() if key != "selected"} != {
                key: value for key, value in before.items() if key != "selected"}:
            raise InputChanged(f"build changed original input: {name}")


def verify_sdist_inputs(extracted: Path, original: dict) -> list[str]:
    """The archive must carry all captured foundational development/build inputs.

    Tracker state and retained historical verification are intentionally outside
    the distribution, as are scaffold-only tests and the frozen task seeder.
    Foundation test families and tooling packages are captured as populations;
    additions cannot silently disappear from the source distribution. Runtime
    byte equality is independently checked by ``runtime_payload``.
    """
    required = []
    for name, row in original.items():
        if not _is_sdist_input(name):
            continue
        target = extracted / name
        if row["type"] == "directory":
            if target.is_symlink() or not target.is_dir():
                raise InputChanged(f"sdist omitted development directory: {name}")
        elif row["type"] != "file":
            raise ValueError(f"nonordinary distribution input: {name}")
        else:
            if target.is_symlink() or not target.is_file() or identity(target) != {
                    key: row[key] for key in ("bytes", "sha256")}:
                raise InputChanged(f"sdist omitted or changed development input: {name}")
            required.append(name)
    if not _BUILD_FILES.issubset(required):
        raise ValueError("source omitted required distribution build files")
    return sorted(required)


def _wheel_unchanged(original: dict, before: dict, extracted: Path) -> None:
    """Permit one backend-owned inventory rewrite, never an authored input edit.

    Setuptools regenerates the source inventory when building from an sdist;
    its generated ``setup.cfg`` can now appear in that inventory. Only this exact
    metadata file may change, and only when absent from the frozen authored tree.
    Other metadata, its population, and every authored input remain protected.
    """
    after_metadata = capture_inputs(extracted, (_EGG_INFO,))
    before_names = {name for name in before if name == _EGG_INFO or name.startswith(_EGG_INFO + "/")}
    if set(after_metadata) != before_names:
        raise InputChanged("wheel build changed generated metadata population")
    generated = before.get(_GENERATED_SOURCES)
    if generated is None or generated["type"] != "file" or after_metadata[_GENERATED_SOURCES]["type"] != "file":
        raise InputChanged("wheel build requires an ordinary generated source inventory")
    protected = before if _GENERATED_SOURCES in original else {
        name: row for name, row in before.items() if name != _GENERATED_SOURCES}
    _unchanged(protected, extracted)
    required = set(verify_sdist_inputs(extracted, original))
    required.update(name for name, row in original.items()
                    if name.startswith("src/ledgislate/") and row["type"] == "file")
    inventory = (extracted / _GENERATED_SOURCES).read_text(encoding="utf-8").splitlines()
    if not inventory or len(inventory) != len(set(inventory)) or not required.issubset(inventory):
        raise InputChanged("generated source inventory omitted or duplicated required inputs")
    for name in inventory:
        target = extracted.joinpath(*_relative(name).parts)
        if target.is_symlink() or not target.is_file():
            raise InputChanged(f"generated source inventory names a nonordinary input: {name}")


def build_distribution(source: Path, work: Path, output: Path, build_python: Path) -> dict:
    """Retain a real sdist -> wheel -> fresh installation chain or raise.

    The returned paths live until the caller removes ``work``. ``output`` must be
    new and is retained independently; its report starts nonpassing before work.
    Build subprocesses have 300-second bounds and managed process-group cleanup.
    """
    source = source.resolve(strict=True)
    work, output = work.absolute(), output.absolute()
    build_python = build_python.absolute()  # Do not resolve a venv interpreter symlink.
    if (work == source or source in work.parents or output == source or source in output.parents
            or work == output or work in output.parents or output in work.parents):
        raise ValueError("source, work and retained output must be separate trees")
    if work.exists() or work.is_symlink() or output.exists() or output.is_symlink():
        raise ValueError("build work and output directories must be new")
    output.mkdir(parents=True)
    report = {"schema": 1, "ok": False, "source": str(source), "commands": []}

    def save():
        pending = output / "build-report.pending"
        pending.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        pending.replace(output / "build-report.json")

    save()
    original = None
    try:
        original = capture_inputs(source, (".",))
        retain_inputs(source, original, output / "inputs")
        expected = runtime_payload(source)
        version = _version(expected)
        work.mkdir(parents=True)
        copy = work / "build-source"
        materialize_inputs(output / "inputs", original, copy)
        outside = work / "outside"
        outside.mkdir()
        for name in ("home", "tmp"):
            (work / name).mkdir()
        environment = {key: value for key, value in os.environ.items()
                       if key in ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL")}
        environment.update(HOME=str(work / "home"), TMPDIR=str(work / "tmp"),
                           PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
                           PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1")

        def run(name, command):
            report["commands"].append({"name": name, "command": command,
                                       "cwd": str(outside), "logs": str(output / name)})
            save()
            result = run_process(command, cwd=outside, output_dir=output / name,
                                 timeout=300, env=environment)
            report["commands"][-1].update(returncode=result.returncode, outcome=result.outcome)
            save()
            if result.outcome != "passed":
                raise CheckError(f"{name} {result.outcome}; see {output / name}")
            return Path(result.stdout).read_bytes()

        tools = run("build-tools", [str(build_python), "-I", "-B", "-c",
            "import importlib.metadata,json,sys;print(json.dumps({'python':sys.version,"
            "'executable':sys.executable,'tools':{name:importlib.metadata.version(name) "
            "for name in ('build','setuptools','pip','packaging','pyproject_hooks')}}))"])
        report["build_environment"] = json.loads(tools)
        artifacts = output / "artifacts"
        artifacts.mkdir()
        run("build-sdist", [str(build_python), "-I", "-B", "-m", "build", "--sdist",
                            "--no-isolation", "--outdir", str(artifacts), str(copy)])
        _unchanged(original, copy)
        if runtime_payload(copy) != expected:
            raise InputChanged("sdist build changed runtime population")
        sdists = list(artifacts.glob("*.tar.gz"))
        if len(sdists) != 1:
            raise ValueError("build must produce exactly one sdist")
        sdist = sdists[0]
        report["sdist"] = {"path": str(sdist), **identity(sdist)}
        save()
        extracted = extract_sdist(sdist, work / "extracted")
        if runtime_payload(extracted) != expected:
            raise ValueError("sdist runtime differs from frozen source")
        _metadata((extracted / "PKG-INFO").read_bytes(), version)
        report["sdist_development_inputs"] = verify_sdist_inputs(extracted, original)
        extracted_before = capture_inputs(extracted, (".",))
        retain_inputs(extracted, extracted_before, output / "sdist-inputs")
        metadata_before = capture_inputs(extracted, (_EGG_INFO,))
        retain_inputs(extracted, metadata_before, output / "generated-metadata-before")
        report["generated_metadata"] = {
            "allowed_rewrite": _GENERATED_SOURCES if _GENERATED_SOURCES not in original else None,
            "before": metadata_before,
        }
        save()
        run("build-wheel", [str(build_python), "-I", "-B", "-m", "build", "--wheel",
                            "--no-isolation", "--outdir", str(artifacts), str(extracted)])
        metadata_after = capture_inputs(extracted, (_EGG_INFO,))
        retain_inputs(extracted, metadata_after, output / "generated-metadata-after")
        report["generated_metadata"].update(after=metadata_after, changes={
            name: {"before": metadata_before.get(name), "after": metadata_after.get(name)}
            for name in sorted(set(metadata_before) | set(metadata_after))
            if metadata_before.get(name) != metadata_after.get(name)})
        save()
        _wheel_unchanged(original, extracted_before, extracted)
        if runtime_payload(extracted) != expected:
            raise InputChanged("wheel build changed runtime population")
        wheels = list(artifacts.glob("*.whl"))
        if len(wheels) != 1:
            raise ValueError("build must produce exactly one wheel")
        wheel = wheels[0]
        report["wheel"] = {"path": str(wheel), **identity(wheel),
                           **verify_wheel(wheel, expected, version)}
        save()
        installed = work / "installed"
        run("create-install-env", [str(build_python), "-I", "-B", "-m", "venv", str(installed)])
        python = installed / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        run("install-wheel", [str(python), "-I", "-B", "-m", "pip", "--isolated", "install",
                              "--no-index", "--no-deps", "--no-compile", str(wheel)])
        installed_data = json.loads(run("installed-identity", [str(python), "-I", "-B", "-c",
            "import importlib.metadata,importlib.util,json,ledgislate,pathlib,sys;"
            "from ledgislate.api.v1 import runtime_info;"
            "info=runtime_info();package=pathlib.Path(ledgislate.__file__).resolve();"
            "assert package.is_relative_to(pathlib.Path(sys.prefix));"
            "assert ledgislate.__version__==importlib.metadata.version('ledgislate')==info.version;"
            "assert importlib.metadata.requires('ledgislate') is None;"
            "assert importlib.util.find_spec('queuetie') is None;"
            "print(json.dumps({'python':sys.version,'executable':sys.executable,"
            "'package_file':str(package),'version':info.version,'capabilities':info.capabilities}))"]))
        runtime_root = Path(installed_data["package_file"]).parent.parent
        actual = {path.relative_to(runtime_root).as_posix(): path.read_bytes()
                  for path in (runtime_root / "ledgislate").rglob("*") if path.is_file()}
        if actual != expected:
            raise InputChanged("installed runtime does not match exact wheel payload")
        if identity(sdist) != {key: report["sdist"][key] for key in ("bytes", "sha256")}:
            raise InputChanged("sdist artifact changed during verification")
        if identity(wheel) != {key: report["wheel"][key] for key in ("bytes", "sha256")}:
            raise InputChanged("wheel artifact changed during verification")
        report.update(installed_python=str(python), runtime_root=str(runtime_root),
                      extracted_root=str(extracted), build_source=str(copy), installed=installed_data,
                      installed_runtime={name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                                         for name, raw in expected.items()}, ok=True)
    except BaseException as exc:
        report.update(ok=False, error=f"{type(exc).__name__}: {exc}")
        (output / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
    finally:
        if original is not None:
            try:
                report["source_unchanged"] = capture_inputs(source, (".",)) == original
            except Exception as exc:
                report["source_unchanged"] = False
                report["source_error"] = str(exc)
            report["ok"] = report["ok"] and report["source_unchanged"]
        save()
    if not report["ok"]:
        raise InputChanged("frozen build source changed")
    return report
