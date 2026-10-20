"""Exercise the delivered public report contract in a fresh isolated process."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import uuid

from tools.checks.isolation import TemporaryWorkspace
from tools.checks.process import run_process


# This fixed probe uses the public API only. New report factories must extend this
# inventory and their own mutation witnesses; a static frozen annotation is not
# evidence that a returned object is detached from service-owned state.
PROBE = r'''
from dataclasses import fields
import inspect
import json
import sys
sys.path.insert(0, sys.argv[1])
from ledgislate.api import v1 as api

expected_exports = {"RuntimeInfo", "runtime_info", "LedgislateError",
                    "InvalidRequest", "UnsupportedCapability",
                    # Task 09.01: errors and the ledger scripting surface.
                    "Conflict", "IntegrityFailure", "NotReady", "PendingRecovery",
                    "StorageFailure", "Ledger", "Qualification", "Batch", "Snapshot",
                    "GateSnapshot", "ResultSnapshot", "CandidateHandle", "EvidenceHandle",
                    "CaseSummary", "Event", "Effect", "Preview", "Receipt", "Readiness",
                    # Task 09.04: durable before/after revision bindings.
                    "GateBinding", "QualificationBinding",
                    # Task 22.01: detached cost and captured-run provenance.
                    "AuthoredWeight", "EnvironmentWeight", "ExcludedRun", "GateWeight",
                    "WeightSample", "WeightLimitEntry", "WeightLimitReport",
                    # Task 22.03: latest timed executions beside cost estimates.
                    "LatestExecution",
                    # Task 10.05: explicit execution workflows and immutable inputs.
                    "Command", "CapturePolicy", "EnvironmentDeclarations", "WorkflowReceipt",
                    # Task 23.01: explicit evidence withdrawal previews and receipts.
                    "CaseImpact", "HistoricalUse", "LostSelection", "WithdrawalPreview",
                    "WithdrawalReceipt"}
assert set(api.__all__) == expected_exports, "public export inventory changed; add report contracts"
# Every exported value type is a frozen, slotted dataclass; the handles refuse
# assignment. Dynamic witnesses over real nested values live in tests/test_api_v1.py.
from dataclasses import is_dataclass
values = ("Snapshot", "GateSnapshot", "ResultSnapshot", "CandidateHandle", "EvidenceHandle",
          "CaseSummary", "Event", "Effect", "Preview", "Receipt", "Readiness",
          "GateBinding", "QualificationBinding", "AuthoredWeight", "EnvironmentWeight",
          "ExcludedRun", "GateWeight", "WeightSample", "WeightLimitEntry", "WeightLimitReport",
          "LatestExecution", "Command", "CapturePolicy", "EnvironmentDeclarations", "WorkflowReceipt",
          "CaseImpact", "HistoricalUse", "LostSelection", "WithdrawalPreview", "WithdrawalReceipt")
for name in values:
    cls = getattr(api, name)
    assert is_dataclass(cls) and cls.__dataclass_params__.frozen, name + " is not frozen"
    assert "__slots__" in cls.__dict__, name + " exposes an attribute dictionary"
# Workflow documents are detached even when callers mutate nested JSON arrays.
receipt = api.WorkflowReceipt('{"execution":{"argv":["example"]}}')
view = receipt.document()
view["execution"]["argv"].append("client-edit")
assert receipt.document() == {"execution": {"argv": ["example"]}}
command = api.Command(("example",), environment=(("API_TOKEN", "never-retain"), ("LANG", "C")))
assert command.argv == ("example",)
assert "never-retain" not in repr(command)
assert command.environment == (("LANG", "C"),)
assert "API_TOKEN" in command.redacted_environment
assert api.CapturePolicy().timeout_ms > 0
assert api.EnvironmentDeclarations().toolchain == ()
for name in ("Ledger", "Qualification"):
    assert "__slots__" in getattr(api, name).__dict__, name + " handle is not slotted"
try:
    api.Ledger()
except api.InvalidRequest:
    pass
else:
    raise AssertionError("Ledger must be opened, not constructed")
assert {name for name in api.__all__ if inspect.isfunction(getattr(api, name))} == {"runtime_info"}
a = api.runtime_info()
b = api.runtime_info()
assert type(a) is api.RuntimeInfo and type(b) is api.RuntimeInfo, "unexpected report type"
assert {field.name for field in fields(a)} == {"version", "capabilities"}, "report field inventory changed"
assert set(type(a).__slots__) == {"version", "capabilities"}, "report slot inventory changed"
assert {name for name in dir(a) if not name.startswith("_")} == {"version", "capabilities"}, "public report attribute inventory changed"
assert type(a.version) is str and a.version, "version must be an immutable string"
assert type(a.capabilities) is tuple and all(type(x) is str for x in a.capabilities), "mutable report payload"
assert a == b and a is not b, "report factory must return detached values"
baseline = (b.version, b.capabilities)
for name, value in (("version", "client-edit"), ("capabilities", ("client-edit",))):
    try:
        setattr(a, name, value)
    except AttributeError:
        pass
    else:
        raise AssertionError("report field is ordinarily mutable: " + name)
assert not hasattr(a, "__dict__"), "report exposes a mutable attribute dictionary"
copy = {"version": a.version, "capabilities": list(a.capabilities)}
copy["capabilities"].append("client-copy-edit")
assert (api.runtime_info().version, api.runtime_info().capabilities) == baseline
# Even a caller bypassing frozen dataclass assignment can damage only its report.
object.__setattr__(a, "version", "bypassed-client-edit")
object.__setattr__(a, "capabilities", ["bypassed-client-edit"])
assert (b.version, b.capabilities) == baseline, "reports share writable state"
fresh = api.runtime_info()
assert (fresh.version, fresh.capabilities) == baseline, "client edit reached service-owned state"
print(json.dumps({"schema": 1, "ok": True, "factory": "ledgislate.api.v1.runtime_info",
                  "checks": ["export_inventory", "field_inventory", "immutable_payload", "frozen_fields",
                             "detached_instances", "detached_client_copy", "bypass_isolation",
                             "ledger_value_types", "workflow_value_types"]}))
'''


def check_reports(root: Path) -> dict:
    """Test actual current API values; do not import a future ledger implementation."""
    root = Path(root).resolve(strict=True)
    with TemporaryWorkspace(root) as workspace:
        artifacts = os.environ.get("LEDGISLATE_CHECK_ARTIFACTS")
        output = (Path(artifacts) / "public-reports" / uuid.uuid4().hex
                  if artifacts else workspace.state / "public-reports")
        result = run_process((sys.executable, "-I", "-S", "-B", "-c", PROBE, str(root / "src")),
                             cwd=workspace.workspace, env=workspace.env,
                             output_dir=output, timeout=30)
        if result.returncode != 0 or result.timed_out:
            detail = Path(result.stderr).read_text(encoding="utf-8", errors="replace")
            raise ValueError("Public report contract failed: " + detail.strip())
        try:
            facts = json.loads(Path(result.stdout).read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise ValueError("Public report probe did not return structured facts") from error
        if facts.get("schema") != 1 or facts.get("ok") is not True or len(facts.get("checks", [])) != 9:
            raise ValueError("Public report probe returned incomplete facts")
        return {**facts, "scope": "Runtime reports and public value-type inventory; real ledger and receipt detachment witnesses are in tests/test_api_v1.py and tests/test_batch_expectations.py",
                "command": list(result.command), "returncode": result.returncode}
