"""Explicit optimistic preconditions for a batch's inspected state.

Integer revisions retain the conservative whole-qualification contract. Field
expectations bind candidate/policy epochs, the full population, and a gate read
set. They are checked against one locked pre-request book, never incrementally
against the intermediate effects of the request itself.
"""

from dataclasses import asdict, dataclass

from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import parse_digest
from ledgislate.domain.revisions import (candidate_epoch, consumed_closure,
                                         gate_revisions, policy_epoch,
                                         population_revision)


@dataclass(frozen=True, slots=True)
class GateExpected:
    id: str
    epoch: int
    revision: str


@dataclass(frozen=True, slots=True)
class ExpectedFields:
    candidate_id: str
    candidate_epoch: int
    policy_revision: str
    policy_epoch: int
    population_revision: str
    gates: tuple[GateExpected, ...]
    revision: int | None = None


@dataclass(frozen=True, slots=True)
class GateBinding:
    gate: str
    before_epoch: int
    epoch: int
    before_revision: str
    revision: str


@dataclass(frozen=True, slots=True)
class QualificationBinding:
    qualification: str
    before_revision: int
    revision: int
    candidate_id: str
    candidate_epoch: int
    policy_revision: str
    policy_epoch: int
    population_revision: str
    gates: tuple[GateBinding, ...]


_REQUIRED = frozenset({'candidate_id', 'candidate_epoch', 'policy_revision',
                       'policy_epoch', 'population_revision', 'gates'})


def _number(value, where):
    if type(value) is not int or value < 0:
        raise InvalidRequest(f'{where} is a nonnegative integer')
    return value


def _text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise InvalidRequest(f'{where} is a nonblank string')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise InvalidRequest(f'{where} is not valid Unicode text') from None
    return value


def _digest(value, where):
    text = _text(value, where)
    digest = parse_digest(text)
    if digest.algorithm != 'sha256':
        raise InvalidRequest(f'{where} is a sha256 revision token')
    return text


def parse_expected(value, where):
    if type(value) is int:
        return _number(value, where)
    if type(value) is not dict:
        raise InvalidRequest(f'{where} is a revision or an explicit expected-fields object')
    if not _REQUIRED <= value.keys() or value.keys() - _REQUIRED - {'revision'}:
        raise InvalidRequest(f'{where} has missing or unknown expected fields')
    gates = value['gates']
    if type(gates) is not dict or not gates:
        raise InvalidRequest(f'{where}.gates binds at least one exact gate')
    rows = []
    for name, fields in gates.items():
        _text(name, f'{where}.gates key')
        if type(fields) is not dict or fields.keys() != {'epoch', 'revision'}:
            raise InvalidRequest(f'{where}.gates[{name!r}] needs exactly epoch and revision')
        rows.append(GateExpected(name, _number(fields['epoch'], f'{name}.epoch'),
                                 _digest(fields['revision'], f'{name}.revision')))
    return ExpectedFields(
        _text(value['candidate_id'], f'{where}.candidate_id'),
        _number(value['candidate_epoch'], f'{where}.candidate_epoch'),
        _text(value['policy_revision'], f'{where}.policy_revision'),
        _number(value['policy_epoch'], f'{where}.policy_epoch'),
        _digest(value['population_revision'], f'{where}.population_revision'),
        tuple(sorted(rows, key=lambda row: row.id)),
        _number(value['revision'], f'{where}.revision') if 'revision' in value else None)


def expected_json(value):
    if type(value) is int:
        return value
    result = {key: getattr(value, key) for key in _REQUIRED - {'gates'}}
    result['gates'] = {g.id: {'epoch': g.epoch, 'revision': g.revision} for g in value.gates}
    if value.revision is not None:
        result['revision'] = value.revision
    return result


def case_fields(case):
    q = case.qualification
    return {'candidate_id': q.candidate.id, 'candidate_epoch': candidate_epoch(case),
            'policy_revision': q.policy_id, 'policy_epoch': policy_epoch(case),
            'population_revision': population_revision(case)}


def expected_fields(case, gates):
    """Capture a detached exact read set, including consuming prerequisites."""
    names = consumed_closure(case, gates)
    revisions = gate_revisions(case)
    epochs = {g.id: g.epoch for g in case.qualification.gates}
    return {**case_fields(case),
            'gates': {g: {'epoch': epochs[g], 'revision': revisions[g]} for g in names}}


def validate_qualification_expected(case, expected):
    """Check captured qualification fences before resolving current targets.

    A target removed by a policy or population change belongs to a stale
    request. Validate these fences before classifying its absence as an
    invalid target in the current population.
    """
    q = case.qualification
    if type(expected) is int:
        if q.revision != expected:
            raise Conflict(f'case {case.id} is at revision {q.revision}, not {expected}')
        return
    for field, actual in case_fields(case).items():
        if getattr(expected, field) != actual:
            raise Conflict(f'case {case.id} {field} changed since the request was inspected')
    if expected.revision is not None and expected.revision != q.revision:
        raise Conflict(f'case {case.id} is at revision {q.revision}, not {expected.revision}')


def validate_expected(case, expected, required_gates):
    validate_qualification_expected(case, expected)
    if type(expected) is int:
        return
    q = case.qualification
    gates = {g.id: g for g in q.gates}
    bound = {g.id for g in expected.gates}
    missing = set(required_gates) - bound
    if missing:
        raise InvalidRequest('expected gates must bind every target and consumed prerequisite; '
                             f'missing {sorted(missing)[0]}')
    unknown = bound - gates.keys()
    if unknown:
        raise InvalidRequest(f'expected names unknown gate {sorted(unknown)[0]}')
    revisions = gate_revisions(case)
    for gate in expected.gates:
        if gate.epoch != gates[gate.id].epoch:
            raise Conflict(f'gate {gate.id} is at epoch {gates[gate.id].epoch}, not {gate.epoch}')
        if gate.revision != revisions[gate.id]:
            raise Conflict(f'gate {gate.id} revision changed since the request was inspected')


def binding(before, after, gates):
    old = {g.id: g for g in before.qualification.gates}
    new = {g.id: g for g in after.qualification.gates}
    old_revisions, new_revisions = gate_revisions(before), gate_revisions(after)
    return QualificationBinding(
        str(before.id), before.qualification.revision, after.qualification.revision,
        **case_fields(before), gates=tuple(
            GateBinding(g, old[g].epoch, new[g].epoch, old_revisions[g], new_revisions[g])
            for g in sorted(gates)))


def bindings_json(bindings):
    return [asdict(row) for row in bindings]


def bindings_from_json(rows):
    return tuple(QualificationBinding(
        **{key: value for key, value in row.items() if key != 'gates'},
        gates=tuple(GateBinding(**gate) for gate in row['gates'])) for row in rows)
