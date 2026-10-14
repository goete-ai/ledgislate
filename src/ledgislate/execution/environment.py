"""Explicit runner facts; no ambient environment dump or version probes.

The only values called observed are facts obtained by this runner itself:
its runtime platform/interpreter, configured launch environment and supervisor
options. Tool/service/data version strings from callers stay declarations.
"""

import os
import platform
import sys

from ledgislate.domain.environments import (EnvironmentDeclarations, EnvironmentFact,
                                            EnvironmentSnapshot)
from ledgislate.domain.executions import CapturePolicy, Command
from ledgislate.domain.identity import canonical_json


def observe_environment(command: Command, declarations: EnvironmentDeclarations, *,
                        runner_version: str, capture_policy: CapturePolicy,
                        mode: str, require_immutable: bool,
                        executable: str | None, ticket_environment=()) -> EnvironmentSnapshot:
    """Capture before publication, outside locks and only on explicit execution.

    Configured child values are not a probe of subsequent child state. Executable
    resolution observes a path, not the version/bytes of that executable or its
    transitive libraries. No hostname, user name, credential or ambient variable
    is read. Unknown external inputs are never filled from the ticket's wishes.
    """
    declared = declarations.snapshot(variables=command.effective_environment,
                                    redacted_variables=command.redacted_environment)
    facts = list(declared.facts)
    facts += [EnvironmentFact("environment:declared:ticket:" + name, value, "declaration_v1")
              for name, value in ticket_environment]
    observed = (
        ("platform", "system", platform.system(), "runtime_platform_v1"),
        ("platform", "release", platform.release(), "runtime_platform_v1"),
        ("platform", "machine", platform.machine(), "runtime_platform_v1"),
        ("toolchain", "runner_python", platform.python_version(), "runner_interpreter_v1"),
        ("toolchain", "runner_python_implementation", sys.implementation.name, "runner_interpreter_v1"),
        ("runner", "version", runner_version, "runner_configuration_v1"),
        ("runner", "source_mode", mode, "runner_configuration_v1"),
        ("runner", "require_immutable", canonical_json(require_immutable).decode(), "runner_configuration_v1"),
        ("runner", "argv", canonical_json(command.argv).decode(), "runner_configuration_v1"),
        ("runner", "cwd", command.cwd, "runner_configuration_v1"),
        ("runner", "environment_whitelist", canonical_json(declared.whitelist).decode(),
         "runner_configuration_v1"),
        ("runner", "path_search", dict(command.effective_environment).get("PATH", os.defpath),
         "executable_resolution_v1"),
    )
    facts += [EnvironmentFact(f"environment:observed:{category}:{name}", None if not value and category in ("platform", "toolchain") else value, method,
                              "unavailable" if not value and category in ("platform", "toolchain") else None)
              for category, name, value, method in observed]
    facts += [EnvironmentFact("environment:observed:runner:" + field, str(getattr(capture_policy, field)),
                              "runner_configuration_v1")
              for field in ("timeout_ms", "max_output_bytes", "terminate_grace_ms", "drain_timeout_ms")]
    facts += [EnvironmentFact("environment:observed:variable:" + name, value, "launch_environment_v1")
              for name, value in command.effective_environment]
    facts += [EnvironmentFact("environment:observed:variable:" + name, None,
                              "launch_environment_v1", "redacted") for name in command.redacted_environment]
    facts.append(EnvironmentFact("environment:observed:executable:path", executable,
                                 "executable_resolution_v1", None if executable is not None else "not_resolved"))
    return EnvironmentSnapshot(tuple(facts), declared.whitelist)
