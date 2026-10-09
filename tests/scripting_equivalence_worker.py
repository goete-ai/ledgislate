"""Run the exact service/API/CLI equivalence suite with an installed runtime.

The acceptance launcher copies this worker and its test inputs to a directory
without product source. Python's isolated mode excludes caller imports; this
worker additionally binds installed files and every loaded product module to the
non-editable distribution and the source manifest supplied by the launcher.
"""

from __future__ import annotations

import argparse
import hashlib
from importlib import metadata
import json
from pathlib import Path
import sys
import unittest

MODULES = ("test_scripting_equivalence", "test_scripting_equivalence_faults")


def digest(path):
    raw = path.read_bytes()
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def outside(path, forbidden):
    return not any(path == root or root in path.parents for root in forbidden)


def installed_runtime(expected, forbidden):
    """Reject editable installs, source leakage and stale installed products."""
    import ledgislate

    distribution = metadata.distribution("ledgislate")
    direct_url = json.loads(distribution.read_text("direct_url.json") or "{}")
    if direct_url.get("dir_info", {}).get("editable", False):
        raise AssertionError("Semantic equivalence requires a non-editable installation")
    recorded = {str(path) for path in distribution.files or ()
                if str(path).startswith("ledgislate/") and str(path).endswith(".py")}
    if recorded != set(expected):
        raise AssertionError("Installed distribution's Python inventory differs from tested source: "
                             f"{sorted(recorded ^ set(expected))}")
    runtime = {}
    for name, identity in expected.items():
        path = Path(distribution.locate_file(name)).resolve()
        if not outside(path, forbidden):
            raise AssertionError(f"Installed runtime resolves to forbidden test/source tree: {path}")
        if digest(path) != identity:
            raise AssertionError(f"Installed runtime differs from tested source bytes: {name}")
        runtime[name] = path
    if Path(ledgislate.__file__).resolve() != runtime["ledgislate/__init__.py"]:
        raise AssertionError("Imported product is not the verified installed distribution")
    package = runtime["ledgislate/__init__.py"].parent
    actual = {path.resolve() for path in package.rglob("*.py")}
    if actual != set(runtime.values()):
        raise AssertionError("Installed package contains unrecorded or missing Python source")
    return runtime, distribution.version


def module_origins(runtime):
    admitted = set(runtime.values())
    origins = {}
    for name, module in sorted(sys.modules.items()):
        if name != "ledgislate" and not name.startswith("ledgislate."):
            continue
        filename = getattr(module, "__file__", None)
        if filename is None or Path(filename).resolve() not in admitted:
            raise AssertionError(f"Product module escaped verified installation: {name}: {filename}")
        origins[name] = str(Path(filename).resolve())
    return origins


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--forbidden-root", type=Path, required=True)
    args = parser.parse_args()
    tests = Path(__file__).resolve().parent
    suite_root = tests.parent
    forbidden = (args.forbidden_root.resolve(), suite_root)
    if (suite_root / "src").exists():
        raise AssertionError("Installed test copy must not contain a source runtime")
    if not sys.flags.isolated or not sys.flags.dont_write_bytecode:
        raise AssertionError("Installed worker must run with -I -B")
    expected = json.loads(args.runtime_manifest.read_text(encoding="utf-8"))
    runtime, version = installed_runtime(expected, forbidden)
    sys.path.insert(0, str(tests))
    suite = unittest.defaultTestLoader.loadTestsFromNames(MODULES)
    discovered = [test.id() for test in flatten(suite)]
    if not discovered or len(discovered) != len(set(discovered)):
        raise AssertionError("Equivalence discovery must be nonempty with unique case IDs")
    print(json.dumps({"mode": "installed", "python": sys.executable,
                      "version": version, "modules": MODULES,
                      "runtime_manifest": digest(args.runtime_manifest),
                      "test_inputs": {path.name: digest(path)
                                      for path in sorted(tests.glob("*.py"))},
                      "product_origins": module_origins(runtime),
                      "discovered_ids": discovered}, sort_keys=True), flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    origins = module_origins(runtime)
    # Checks are observational; their execution may not rewrite installed code.
    installed_runtime(expected, forbidden)
    passed = (result.wasSuccessful() and not result.skipped
              and result.testsRun == len(discovered))
    print(json.dumps({"mode": "installed", "tests_run": result.testsRun,
                      "failures": len(result.failures), "errors": len(result.errors),
                      "skips": len(result.skipped), "passed": passed,
                      "product_origins": origins}, sort_keys=True), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
