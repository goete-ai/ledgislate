"""Fresh-process bootstrap probe; this is test infrastructure, not runtime code.

The guard allows the interpreter to load package/standard-library code. It denies
workspace inspection, writes, network/process activity, and external code loading.
The caller uses -B so interpreter bytecode caching cannot cause unrelated writes.
"""
from __future__ import annotations

import contextlib
import importlib
import importlib.machinery
import io
import json
import os
from pathlib import Path
import runpy
import sys
import sysconfig


class ForbiddenActivity(RuntimeError):
    """The bootstrap crossed a boundary guarded by this probe."""

    def __init__(self, kind: str, detail: object = None):
        self.kind = kind
        super().__init__(kind if detail is None else f"{kind}: {detail}")


def main() -> None:
    request = json.loads(sys.argv[1])
    if any(name == "ledgislate" or name.startswith("ledgislate.") for name in sys.modules):
        raise AssertionError("Application was imported before bootstrap guards")
    source = request["source"]
    workspace = os.getcwd()
    if source:
        sys.path.insert(0, source)
        package_root = Path(source) / "ledgislate"
    else:
        package_root = Path(sysconfig.get_path("purelib")) / "ledgislate"
    if not package_root.is_dir():
        raise AssertionError(f"Missing package under test: {package_root}")

    # This enumeration belongs to the harness, before any application import.
    modules = []
    for filename in sorted(package_root.rglob("*.py")):
        parts = filename.relative_to(package_root.parent).with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        modules.append(".".join(parts))
    package_root = str(package_root)
    raw_code_roots = (
        package_root,
        sysconfig.get_path("stdlib"),
        sysconfig.get_path("platstdlib"),
    )
    # Homebrew and virtualenv paths can use aliases while code objects record
    # their real locations. Resolve the harness allowlist before installing it.
    code_roots = tuple(dict.fromkeys((*raw_code_roots,
                                     *(os.path.realpath(p) for p in raw_code_roots))))
    import_directories = tuple(path for path in sys.path if path)
    suffixes = (".py", ".pyc", *importlib.machinery.EXTENSION_SUFFIXES)
    stdlib_names = sys.stdlib_module_names | set(sys.builtin_module_names)
    # Standard-library optional probes that expect ImportError off their platform:
    # Python 3.11's `copy` tries Jython's PyStringMap, and Python 3.12's `platform`
    # tries Windows-only `_wmi`, which Linux builds omit from stdlib_module_names.
    # These exact names fail as not found; they never load external code.
    optional_probes = {"org", "org.python", "org.python.core", "_wmi"}
    # Precompiled outside the guard, so the exec positive control independently
    # checks code loading rather than being intercepted first as a file read.
    project_code = compile("raise AssertionError('project code ran')",
                           os.path.join(workspace, "workspace_plugin.py"), "exec")
    attempts: list[str] = []

    def deny(kind: str, detail: object = None) -> None:
        attempts.append(kind)
        raise ForbiddenActivity(kind, detail)

    def allowed_path(value: object, *, directory: bool = False) -> bool:
        if isinstance(value, int):
            return False
        try:
            path = os.fsdecode(os.fspath(value))
        except TypeError:
            return False
        if not os.path.isabs(path):
            return False
        path = os.path.normpath(path)
        roots = code_roots + (import_directories if directory else ())
        return any(path == root or path.startswith(root + os.sep) for root in roots)

    def audit(event: str, args: tuple[object, ...]) -> None:
        if event == "open":
            path, mode, flags = args
            writing = (isinstance(mode, str) and any(c in mode for c in "wax+"))
            writing |= bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
                                      os.O_TRUNC | os.O_APPEND))
            if writing:
                deny("filesystem write", path)
            if (not allowed_path(path) or
                    not os.fsdecode(os.fspath(path)).endswith(suffixes)):
                deny("workspace read", path)
        elif event in {"os.listdir", "os.scandir"}:
            if not allowed_path(args[0], directory=True):
                deny("workspace discovery", args[0])
        elif event in {
            "os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.link",
            "os.symlink", "os.chmod", "os.chown", "os.truncate", "os.utime",
        }:
            deny("filesystem write")
        elif event.startswith("socket."):
            deny("network")
        elif event in {"subprocess.Popen", "os.system", "os.fork", "os.posix_spawn", "os.exec"}:
            deny("process")
        elif event == "import":
            name = str(args[0])
            if name in optional_probes:
                return
            if name.split(".", 1)[0] not in stdlib_names | {"ledgislate"}:
                deny("external import", name)
        elif event == "exec":
            filename = args[0].co_filename
            if not filename.startswith("<") and not allowed_path(filename):
                deny("external code", filename)

    def guarded_path_call(original):
        def call(path, *args, **kwargs):
            if not allowed_path(path, directory=True):
                deny("workspace discovery", path)
            return original(path, *args, **kwargs)
        return call

    def forbidden_cwd():
        deny("workspace discovery")

    def install_guards() -> None:
        class ImportGuard:
            def find_spec(self, fullname, path=None, target=None):
                if fullname in optional_probes:
                    raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
                if fullname.split(".", 1)[0] not in stdlib_names | {"ledgislate"}:
                    deny("external import", fullname)
                return None

        sys.meta_path.insert(0, ImportGuard())
        sys.addaudithook(audit)
        for name in ("stat", "lstat", "access", "readlink"):
            setattr(os, name, guarded_path_call(getattr(os, name)))
        # importlib uses the native OS module directly, bypassing os.stat.
        importlib._bootstrap_external._os.stat = os.stat
        os.getcwd = forbidden_cwd
        os.getcwdb = forbidden_cwd

    action = request["action"]
    if action.startswith("control:"):
        # Preload control infrastructure only. Production import probes start in
        # separate processes and do not benefit from these control dependencies.
        control = action.removeprefix("control:")
        if control == "network":
            import socket
        elif control == "process":
            import subprocess
        install_guards()
        try:
            if control == "write":
                Path(workspace, "must-not-exist").write_text("unexpected")
            elif control == "mkdir":
                os.mkdir(os.path.join(workspace, "must-not-exist"))
            elif control == "read":
                Path(workspace, "ledgislate.toml").read_text()
            elif control == "stat":
                os.stat(os.path.join(workspace, "ledgislate.toml"))
            elif control == "listdir":
                os.listdir(workspace)
            elif control == "cwd":
                os.getcwd()
            elif control == "network":
                socket.socket()
            elif control == "process":
                subprocess.run([sys.executable, "-c", "pass"], check=True)
            elif control == "import":
                __import__("workspace_plugin")
            elif control == "dynamic_import":
                importlib.import_module("workspace_plugin")
            elif control == "exec":
                exec(project_code, {})
            else:
                raise AssertionError(f"Unknown control {control!r}")
        except ForbiddenActivity as error:
            print(json.dumps({"blocked": error.kind, "attempts": attempts}))
            return
        raise AssertionError(f"Sentinel failed its positive control: {control}")

    install_guards()
    output, errors = io.StringIO(), io.StringIO()
    result = {}
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        if action == "imports":
            for name in modules:
                importlib.import_module(name)
            result = {"modules": modules}
        elif action == "api":
            from dataclasses import FrozenInstanceError
            import ledgislate
            from ledgislate.api.v1 import (
                InvalidRequest, LedgislateError, RuntimeInfo,
                UnsupportedCapability, runtime_info,
            )
            info = runtime_info()
            assert isinstance(info, RuntimeInfo)
            assert info.version == ledgislate.__version__ == "0.1.0"
            assert info.capabilities == ("help", "version", "capabilities")
            assert isinstance(info.capabilities, tuple)
            try:
                info.version = "modified"
            except FrozenInstanceError:
                pass
            else:
                raise AssertionError("RuntimeInfo is mutable")
            for error_type, code in (
                (LedgislateError, "internal_error"),
                (InvalidRequest, "invalid_request"),
                (UnsupportedCapability, "unsupported_capability"),
            ):
                error = error_type("example failure")
                assert isinstance(error, LedgislateError)
                assert error.code == code
                assert error.message == "example failure"
                assert str(error) == "example failure"
            result = {"version": info.version, "capabilities": info.capabilities}
        elif action == "main":
            from ledgislate.cli import main as cli_main
            result = {"exit_code": cli_main(request["argv"])}
        elif action == "module":
            sys.argv = ["ledgislate", *request["argv"]]
            try:
                runpy.run_module("ledgislate", run_name="__main__")
            except SystemExit as error:
                result = {"exit_code": error.code}
            else:
                raise AssertionError("Module entry point did not terminate")
        else:
            raise AssertionError(f"Unknown action {action!r}")
    result.update(stdout=output.getvalue(), stderr=errors.getvalue(), attempts=attempts)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
