"""Run frozen foundational tests against one explicitly admitted runtime.

Installed rows have no source package in their test root. The independent journal
accounts for tests; this worker additionally binds their actual loaded package to
its before/after payload identity. Neither file alone is sufficient for a pass.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import traceback


def payload_identity(runtime_root: Path) -> dict:
    package = runtime_root / "ledgislate"
    if not package.is_dir() or package.is_symlink():
        raise ValueError("runtime must contain an ordinary ledgislate package")
    identity = {}
    for path in sorted(package.rglob("*")):
        if "__pycache__" in path.relative_to(package).parts or path.suffix in {".pyc", ".pyo"}:
            raise ValueError("runtime payload may not contain interpreter caches")
        if path.is_symlink():
            raise ValueError("runtime payload may not contain symlinks")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("runtime payload contains a special file")
        data = path.read_bytes()
        identity[path.relative_to(runtime_root).as_posix()] = {
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        }
    if "ledgislate/__init__.py" not in identity:
        raise ValueError("runtime payload is missing its initializer")
    return identity


def module_origins(runtime_root: Path) -> dict:
    package = runtime_root / "ledgislate"
    origins = {}
    for name, module in sorted(tuple(sys.modules.items())):
        if name != "ledgislate" and not name.startswith("ledgislate."):
            continue
        filename = getattr(module, "__file__", None)
        if not filename:
            raise ValueError(f"runtime module has no file identity: {name}")
        path = Path(filename).resolve(strict=True)
        if not path.is_relative_to(package) or not path.is_file():
            raise ValueError(f"runtime module escaped admitted package: {name}: {path}")
        for directory in getattr(module, "__path__", ()):
            if not Path(directory).resolve(strict=True).is_relative_to(package):
                raise ValueError(f"runtime package search path escaped: {name}")
        data = path.read_bytes()
        origins[name] = {"path": str(path), "relative_path": path.relative_to(runtime_root).as_posix(),
                         "sha256": hashlib.sha256(data).hexdigest()}
    return origins


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--journal", required=True, type=Path)
    parser.add_argument("--mode", choices=("source", "installed"), required=True)
    parser.add_argument("--runtime-root", required=True, type=Path)
    parser.add_argument("--identity-output", required=True, type=Path)
    parser.add_argument("modules", nargs="*")
    args = parser.parse_args()
    identity = {"schema": 1, "passed": False, "mode": args.mode,
                "executable": sys.executable, "command": list(sys.argv),
                "test_root": str(args.root), "runtime_root": str(args.runtime_root)}
    code = 1
    try:
        root = args.root.resolve(strict=True)
        runtime_root = args.runtime_root.resolve(strict=True)
        if args.mode == "installed" and (root / "src").exists():
            raise ValueError("installed test root must not contain a source package directory")
        if args.mode == "source" and runtime_root != root / "src":
            raise ValueError("source runtime root must be the frozen test root's src directory")
        if any(name == "ledgislate" or name.startswith("ledgislate.") for name in sys.modules):
            raise ValueError("runtime was imported before admission")
        identity["before"] = payload_identity(runtime_root)
        # Under -I -S this is the only admitted installed distribution location.
        # run_unittest prepends root/src; installed roots deliberately omit it.
        sys.path[:0] = [str(runtime_root), str(root), str(root / "tests")]
        os.environ["LEDGISLATE_FOUNDATIONS_MODE"] = args.mode
        os.environ["LEDGISLATE_FOUNDATIONS_RUNTIME_ROOT"] = str(runtime_root)
        os.environ["LEDGISLATE_TEST_PYTHON"] = sys.executable
        os.environ["LEDGISLATE_TEST_SOURCE"] = str(runtime_root) if args.mode == "source" else ""
        importlib.import_module("ledgislate")
        identity["loaded_before"] = module_origins(runtime_root)
        from tools.checks.reporting import run_unittest
        code = run_unittest(root, args.modules, args.journal)
        identity["loaded_after"] = module_origins(runtime_root)
        identity["after"] = payload_identity(runtime_root)
        if identity["before"] != identity["after"]:
            raise ValueError("runtime payload changed during execution")
        for origin in identity["loaded_after"].values():
            if origin["sha256"] != identity["before"][origin["relative_path"]]["sha256"]:
                raise ValueError("loaded runtime module does not match the admitted payload")
        identity["passed"] = code == 0
    except BaseException as exc:
        identity["error"] = f"{type(exc).__name__}: {exc}"
        identity["traceback"] = "".join(traceback.format_exception(exc))
        code = 1
    finally:
        identity["returncode"] = code
        args.identity_output.write_text(json.dumps(identity, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
