"""Read-only gate cost estimates with exact captured-run provenance.

The measurement population is deliberately local to one case, exact gate
instance and its current contract. No Result, imported report, asserted timing,
host environment or wall-clock timestamp participates in the calculation.
Durable execution claim order defines recency; a delayed terminal publication
does not make an older invocation the newest sample.
"""

from dataclasses import dataclass, replace

from .cases import Case
from .catalogue import AuthoredWeight
from .errors import InvalidRequest
from .executions import ExecutionRun
from .identity import digest_value
from .weight_limits import WeightLimitEntry, WeightLimitReport


RULE = "median_last_5_successful_captures_v1"
WINDOW = 5


@dataclass(frozen=True, slots=True)
class WeightSample:
    """An exact execution, identified by its persisted ticket and request."""

    run_id: str
    request: str
    candidate: str
    epoch: int
    duration_ms: int


@dataclass(frozen=True, slots=True)
class ExcludedRun:
    run_id: str
    request: str
    reason: str


@dataclass(frozen=True, slots=True)
class EnvironmentWeight:
    """One explicitly declared execution environment and invocation cohort.

    Empty environment declarations stay empty; they do not certify a host or
    toolchain. Including argv, cwd, executable and source mode prevents cheap
    unrelated invocations or different materializations from being averaged.
    """

    id: str
    ticket_environment: tuple[tuple[str, str], ...]
    command_environment: tuple[tuple[str, str], ...]
    argv: tuple[str, ...]
    cwd: str
    executable: str | None
    execution_mode: str
    materialization_profile: str
    runner: str | None
    duration_ms: int | None
    samples: tuple[WeightSample, ...]


@dataclass(frozen=True, slots=True)
class GateWeight:
    """Detached explanation of a weight, independent of gate satisfaction."""

    source: str
    duration_ms: int | None
    rule: str
    reason: str
    environment: str | None
    authored: AuthoredWeight | None
    samples: tuple[WeightSample, ...]
    environments: tuple[EnvironmentWeight, ...]
    excluded: tuple[ExcludedRun, ...]
    explanation: str


def _absolute_parts(path: str) -> tuple[str, ...]:
    """Normalize a recorded absolute POSIX path without consulting the filesystem."""
    parts: list[str] = []
    for part in path.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
    return tuple(parts)


def _crosses_captured_symlink(run: ExecutionRun, root: tuple[str, ...]) -> bool:
    """Detect an opaque source link before any later '..' can erase it.

    An execution inventory keeps link identities, not their target bytes.
    Lexical normalization therefore cannot say where traversal through a link
    would end. Retain the exact recorded executable in that case instead of
    consulting today's filesystem or giving an external tool a source identity.
    """
    base = tuple(part.encode("utf-8") for part in root)
    links = {base + tuple(entry.path.split(b"/")) for entry in run.inputs.inventory.entries
             if entry.type == "symlink"}
    if not links:
        return False
    parts: list[bytes] = []
    for part in run.executable.encode("utf-8").split(b"/"):
        if part in (b"", b"."):
            continue
        if part == b"..":
            if parts:
                parts.pop()
        else:
            parts.append(part)
            if tuple(parts) in links:
                return True
    return False


def _executable_identity(run: ExecutionRun) -> str | None:
    if run.executable is None:
        return None
    # Each private materialization has a fresh absolute root. The runner keeps
    # that exact path in its receipt, but it cannot identify a cost cohort:
    # './check' in two materializations is the same source-relative invocation.
    # Preserve traversals through captured links before reducing '..': a link
    # may change the depth or location from which the OS applies those parents.
    # Plain parent traversal still normalizes before the containment check.
    root = _absolute_parts(run.inputs.root)
    if _crosses_captured_symlink(run, root):
        return run.executable
    executable = _absolute_parts(run.executable)
    if executable[:len(root)] == root and len(executable) > len(root):
        return "source:" + "/".join(executable[len(root):])
    return "/" + "/".join(executable)


def _environment(run: ExecutionRun) -> EnvironmentWeight:
    facts = dict(run.receipt.facts) if run.receipt is not None else {}
    ticket_environment = tuple(sorted(run.ticket.environment))
    body = {
        "schema": "ledgislate.weight-environment.v1",
        "ticket_environment": ticket_environment,
        "command_environment": run.command.effective_environment,
        "argv": run.command.argv,
        "cwd": run.command.cwd,
        "executable": _executable_identity(run),
        "execution_mode": run.inputs.mode,
        "materialization_profile": run.inputs.profile,
        "runner": facts.get("runner"),
    }
    return EnvironmentWeight(
        str(digest_value(body)), ticket_environment, run.command.effective_environment,
        run.command.argv, run.command.cwd, body["executable"], run.inputs.mode,
        run.inputs.profile, facts.get("runner"), None, ())


def _exclusion(run: ExecutionRun, contract: str) -> str | None:
    if run.ticket.contract != contract:
        return "contract_changed"
    if run.state != "finished":
        return run.termination_reason or run.state
    if run.returncode != 0:
        return "nonzero_exit"
    if run.capture_policy is None or run.output_capture != "complete" or any(
            output is None or not output.complete for output in (run.stdout, run.stderr)):
        return "capture_incomplete_or_absent"
    if run.after is None or not run.after.complete or run.drift:
        return "source_drift_or_unknown"
    if run.duration_ms is None:
        return "duration_unknown"
    if (run.receipt is None
            or dict(run.receipt.facts).get("duration_method") != "monotonic_ns_v1"):
        return "measurement_receipt_absent"
    if len({name for name, _ in run.ticket.environment}) != len(run.ticket.environment):
        return "ambiguous_environment"
    return None


def _median(values: tuple[WeightSample, ...]) -> int:
    ordered = sorted(sample.duration_ms for sample in values)
    middle = len(ordered) // 2
    # Round an exact half-millisecond upward; never introduce floating point
    # into stored/report values or truncate a nonzero median to zero.
    return ordered[middle] if len(ordered) % 2 else (
        ordered[middle - 1] + ordered[middle] + 1) // 2


def gate_weight(case: Case, gate_id: str, *, environment_id: str | None = None) -> GateWeight:
    """Derive weight from authoritative executions and the frozen authored policy.

    Only the latest five eligible claims *in each cohort* contribute. Failed,
    interrupted, timed-out, incomplete, untimed and obsolete-contract runs are
    retained as exclusions. Resets and candidate changes leave cost history
    usable under the same contract but do not restore any result's applicability.

    A single measured cohort is selected automatically. Several cohorts require
    an explicit ID, unless an authored override supplies the gate's estimate.
    The available cohort reports remain visible even under an authored override.
    """
    if not isinstance(case, Case):
        raise InvalidRequest("gate weights require an admitted case")
    policy = case.qualification.policy
    revision = next((gate for gate in policy.gates if gate.instance_id == gate_id), None)
    if revision is None:
        raise InvalidRequest(f"unknown gate in this case: {gate_id}")
    return _gate_weight(revision, case.executions, environment_id=environment_id)


def _gate_weight(revision, executions: tuple[ExecutionRun, ...], *,
                 environment_id: str | None = None) -> GateWeight:
    """Use a target revision, not the old contract, when checking a refresh."""
    gate_id = revision.instance_id
    if environment_id is not None and (not isinstance(environment_id, str) or not environment_id):
        raise InvalidRequest("weight environment must be an exact reported environment ID")

    cohorts: dict[str, EnvironmentWeight] = {}
    eligible: dict[str, list[WeightSample]] = {}
    excluded: list[ExcludedRun] = []
    for run in executions:
        if run.ticket.gate != gate_id:
            continue
        # Domain admission and decoding guard the runner-issued receipt and its
        # duration. Recheck the value at this pure boundary as other evaluators do.
        run.__post_init__()
        reason = _exclusion(run, revision.contract)
        if run.ticket.contract == revision.contract:
            cohort = _environment(run)
            cohorts.setdefault(cohort.id, cohort)
            eligible.setdefault(cohort.id, [])
        if reason is not None:
            excluded.append(ExcludedRun(str(run.ticket.id), run.request, reason))
            continue
        eligible[cohort.id].append(WeightSample(
            str(run.ticket.id), run.request, run.ticket.candidate,
            run.ticket.epoch, run.duration_ms))

    reports = []
    for identity in sorted(cohorts):
        samples = eligible[identity]
        excluded.extend(ExcludedRun(sample.run_id, sample.request, "outside_recent_window")
                        for sample in samples[:-WINDOW])
        chosen = tuple(samples[-WINDOW:])
        reports.append(replace(cohorts[identity], samples=chosen,
                               duration_ms=_median(chosen) if chosen else None))
    environments = tuple(reports)
    measured = tuple(row for row in environments if row.samples)
    selected = None
    if environment_id is not None:
        selected = next((row for row in environments if row.id == environment_id), None)
        if selected is None:
            raise InvalidRequest(f"unknown weight environment: {environment_id}")
    elif len(measured) == 1:
        selected = measured[0]

    # Construct a detached authored value as well: even object.__setattr__ on a
    # returned report must not mutate its supplied case or a retained snapshot.
    authored = replace(revision.weight) if revision.weight is not None else None
    source, duration, samples = "unknown", None, ()
    if authored is not None and authored.mode == "override":
        source, duration = "authored", authored.duration_ms
        reason = "authored_override"
    elif selected is not None and selected.samples:
        source, duration, samples = "measured", selected.duration_ms, selected.samples
        reason = "captured_successful_parent_exits"
    elif environment_id is None and len(measured) > 1:
        reason = "multiple_environments_require_selection"
    elif authored is not None:
        source, duration = "authored", authored.duration_ms
        reason = "authored_fallback"
    else:
        reason = "no_eligible_captured_measurements_or_authored_weight"
    explanations = {
        "authored_override": "The frozen catalogue supplies an authored override; captured estimates remain visible below.",
        "authored_fallback": "The frozen catalogue supplies an authored fallback because this environment has no eligible measured estimate.",
        "captured_successful_parent_exits": "Median of the latest eligible captured successful parent exits in this environment; this estimates cost and does not establish gate satisfaction.",
        "multiple_environments_require_selection": "Several execution environments have measurements; select one reported environment ID to obtain a single measured weight.",
        "no_eligible_captured_measurements_or_authored_weight": "Weight is unknown: no eligible captured measurement or authored estimate is available.",
    }
    return GateWeight(source, duration, RULE, reason,
                      selected.id if selected is not None else environment_id,
                      authored, samples, environments, tuple(excluded), explanations[reason])


def policy_weight_limit(policy, *, executions: tuple[ExecutionRun, ...] = ()) -> WeightLimitReport:
    """Check the full required population using only admitted capture history.

    No display/environment selector is accepted here: ambiguous cohorts stay
    unknown. An authored override remains an explicit, receipted policy choice.
    """
    from .policy import PolicySnapshot
    if not isinstance(policy, PolicySnapshot):
        raise InvalidRequest("weight limits require a frozen policy snapshot")
    policy.__post_init__()
    if (not isinstance(executions, tuple)
            or any(not isinstance(run, ExecutionRun) for run in executions)
            or len({run.ticket.id for run in executions}) != len(executions)):
        raise InvalidRequest("weight limits require distinct captured execution records")
    for run in executions:
        run.__post_init__()
    # An unlimited policy has no budget checks, avoiding cost-history work on
    # ordinary case transitions. Individual gate weights remain inspectable.
    entries = []
    if policy.max_gate_weight_ms is not None:
        for revision in policy.gates:
            if revision.requirement != "required":
                continue
            weight = _gate_weight(revision, executions)
            entries.append(WeightLimitEntry(
                revision.instance_id, weight.duration_ms, weight.source, weight.reason,
                weight.rule, tuple(sample.run_id for sample in weight.samples)
                if weight.source == "measured" else ()))
    return WeightLimitReport(policy.population.profile_id, policy.max_gate_weight_ms,
                             tuple(entries))


def case_weight_limit(case: Case) -> WeightLimitReport:
    """A fresh detached check; a later measurement cannot reuse an old pass bit."""
    if not isinstance(case, Case):
        raise InvalidRequest("weight limits require an admitted case")
    return policy_weight_limit(case.qualification.policy, executions=case.executions)


@dataclass(frozen=True, slots=True)
class LatestExecution:
    """The newest timed capture of one gate instance, whatever its outcome.

    This is an observation, not an estimate: it may be ineligible (failed,
    timed out, under an old contract) and never changes a derived weight.
    """

    gate_id: str
    run_id: str | None
    duration_ms: int | None
    state: str | None


def latest_executions(case: Case, report: WeightLimitReport) -> tuple[LatestExecution, ...]:
    """One row per checked gate of a weight limit report, in report order."""
    if not isinstance(case, Case) or not isinstance(report, WeightLimitReport):
        raise InvalidRequest("latest executions need an admitted case and its limit report")
    newest: dict[str, ExecutionRun] = {}
    for run in case.executions:  # Durable claim order: the last one is the newest.
        if run.duration_ms is not None:
            newest[run.ticket.gate] = run
    rows = []
    for entry in report.gates:
        run = newest.get(entry.gate_id)
        rows.append(LatestExecution(entry.gate_id, None, None, None) if run is None else
                    LatestExecution(entry.gate_id, str(run.ticket.id), run.duration_ms,
                                    run.state))
    return tuple(rows)
