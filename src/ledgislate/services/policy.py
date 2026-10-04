"""Capture policy revisions from catalogue bytes and propose explicit refreshes.

These internal services add no discovery, configuration activation or durable
publication. A future case publisher installs the returned proposals.
"""

from ledgislate.domain.catalogue import parse_catalogue
from ledgislate.domain.contracts import Qualification
from ledgislate.domain.errors import InvalidRequest
from ledgislate.domain.policy import (Facts, PolicyChange, PolicySnapshot, ScopeDecision,
                                      capture_policy as _capture, compare_policies)
from ledgislate.domain.profiles import resolve_profile
from ledgislate.domain.refresh import freeze_policy, refresh_policy


def capture_policy(source: bytes, profile_id: str, *, input_rules: Facts = (),
                   runners: Facts = ()) -> PolicySnapshot:
    """Freeze the effective revision of one profile in the supplied bytes."""
    return _capture(resolve_profile(parse_catalogue(source), profile_id),
                    input_rules=input_rules, runners=runners)


def create_qualification(qualification: Qualification, source: bytes, profile_id: str, *,
                         input_rules: Facts = (), runners: Facts = ()) -> Qualification:
    """Bind a new qualification to the revision in force at its creation."""
    return freeze_policy(qualification, capture_policy(
        source, profile_id, input_rules=input_rules, runners=runners))


def preview_refresh(qualification: Qualification, source: bytes, *, input_rules: Facts = (),
                    runners: Facts = ()) -> PolicyChange:
    """Report exact changed obligations without proposing any transition."""
    if not isinstance(qualification, Qualification) or qualification.policy is None:
        raise InvalidRequest("refresh preview requires a qualification with a frozen policy")
    return compare_policies(qualification.policy, capture_policy(
        source, qualification.policy.population.profile_id,
        input_rules=input_rules, runners=runners))


def propose_refresh(qualification: Qualification, source: bytes, *, reason: str,
                    expected_revision: int, expected_policy_id: str,
                    scope_decision: ScopeDecision | None = None, input_rules: Facts = (),
                    runners: Facts = ()) -> Qualification:
    """Reconcile an open qualification with the current authored catalogue."""
    if not isinstance(qualification, Qualification) or qualification.policy is None:
        raise InvalidRequest("refresh requires a qualification with a frozen policy")
    return refresh_policy(qualification, capture_policy(
        source, qualification.policy.population.profile_id,
        input_rules=input_rules, runners=runners), reason=reason,
        expected_revision=expected_revision, expected_policy_id=expected_policy_id,
        scope_decision=scope_decision)
