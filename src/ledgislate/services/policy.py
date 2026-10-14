"""Capture policy revisions and propose explicit, weight-checked refreshes.

Pure Qualification-only callers have authored estimates, not captured runs.
Case-aware callers supply the exact case; the durable CLI rechecks its current
execution history inside the publication transaction, never a preview's result.
"""

from dataclasses import replace

from ledgislate.domain.cases import Case
from ledgislate.domain.catalogue import parse_catalogue
from ledgislate.domain.contracts import Qualification
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.policy import (Facts, PolicyChange, PolicySnapshot, ScopeDecision,
                                      capture_policy as _capture, compare_policies,
                                      _snapshot_policy)
from ledgislate.domain.profiles import resolve_profile
from ledgislate.domain.refresh import freeze_policy, refresh_policy
from ledgislate.domain.weights import policy_weight_limit


def capture_policy(source: bytes, profile_id: str, *, input_rules: Facts = (),
                   runners: Facts = ()) -> PolicySnapshot:
    """Admit a new profile policy with known authored estimates, before runs exist."""
    return _capture(resolve_profile(parse_catalogue(source), profile_id),
                    input_rules=input_rules, runners=runners)


def create_qualification(qualification: Qualification, source: bytes, profile_id: str, *,
                         input_rules: Facts = (), runners: Facts = ()) -> Qualification:
    """Bind a new qualification to the revision in force at its creation."""
    return freeze_policy(qualification, capture_policy(
        source, profile_id, input_rules=input_rules, runners=runners))


def _executions(qualification: Qualification, case: Case | None) -> tuple:
    if case is None:
        return ()
    if not isinstance(case, Case) or case.qualification != qualification:
        raise InvalidRequest("weight-aware refresh needs the case for this exact qualification")
    case.__post_init__()
    return case.executions


def _target(qualification: Qualification, source: bytes, input_rules: Facts,
            runners: Facts) -> PolicySnapshot:
    if not isinstance(qualification, Qualification) or qualification.policy is None:
        raise InvalidRequest("refresh requires a qualification with a frozen policy")
    return _snapshot_policy(resolve_profile(parse_catalogue(source),
        qualification.policy.population.profile_id), input_rules=input_rules, runners=runners)


def preview_refresh(qualification: Qualification, source: bytes, *, input_rules: Facts = (),
                    runners: Facts = (), case: Case | None = None) -> PolicyChange:
    """Report all changed obligations and any unsupported limit, without applying.

    Even an invalid weight proposal remains previewable: nothing selects cheap
    gates, discards unknown matrix cells or mutates the supplied qualification.
    """
    snapshot = _target(qualification, source, input_rules, runners)
    executions = _executions(qualification, case)
    limit = policy_weight_limit(snapshot, executions=executions)
    return replace(compare_policies(qualification.policy, snapshot),
                   weight_limit=limit if snapshot.max_gate_weight_ms is not None else None)


def propose_refresh(qualification: Qualification, source: bytes, *, reason: str,
                    expected_revision: int, expected_policy_id: str,
                    scope_decision: ScopeDecision | None = None, input_rules: Facts = (),
                    runners: Facts = (), case: Case | None = None) -> Qualification:
    """Refuse excessive/unknown required costs; exact scope decisions stay required.

    A scope decision can approve explicit removal of obligations or relaxing
    the ceiling. It cannot make an overweight or unknown target policy supported.
    """
    snapshot = _target(qualification, source, input_rules, runners)
    return refresh_policy(qualification, snapshot, reason=reason,
        expected_revision=expected_revision, expected_policy_id=expected_policy_id,
        scope_decision=scope_decision, executions=_executions(qualification, case))
