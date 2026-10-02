"""Strict stdlib validation for the delivered example subset, not a runtime API."""
from __future__ import annotations

def _keys(value: dict, expected: set[str]) -> None:
    if not isinstance(value,dict) or set(value)!=expected:raise ValueError('Unexpected/missing fields')
def _text(v) -> None:
    if not isinstance(v,str) or not v.strip():raise ValueError('Nonblank string required')
def _number(v) -> None:
    if type(v) is not int or v<0:raise ValueError('Nonnegative integer required')

def validate(request: dict) -> None:
    _keys(request,{'schema','request_id','expected','operations'})
    if type(request['schema']) is not int or request['schema']!=1:raise ValueError('Unsupported schema')
    _text(request['request_id'])
    if not isinstance(request['expected'],dict) or not request['expected']:raise ValueError('Expected snapshots required')
    for q,s in request['expected'].items():
        _text(q);_keys(s,{'revision','candidate_id','policy_revision','population_revision'})
        _number(s['revision']);_number(s['population_revision']);_text(s['candidate_id']);_text(s['policy_revision'])
    if not isinstance(request['operations'],list) or not request['operations']:raise ValueError('Operations required')
    for op in request['operations']:
        if not isinstance(op,dict):raise ValueError('Operation object required')
        q=op.get('qualification_id');_text(q)
        if q not in request['expected']:raise ValueError('Unbound qualification')
        if op.get('op')=='reset':
            _keys(op,{'op','qualification_id','gate_ids','expected_epochs','reason'})
            _text(op['reason']);ids=op['gate_ids']
            if not isinstance(ids,list):raise ValueError('Gate ID list required')
            for g in ids:_text(g)
            if len(ids)!=len(set(ids)):raise ValueError('Duplicate gate')
            if not isinstance(op['expected_epochs'],dict) or set(ids)!=set(op['expected_epochs']):raise ValueError('Exact epoch targets required')
            for epoch in op['expected_epochs'].values():_number(epoch)
        elif op.get('op')=='record_result':
            _keys(op,{'op','qualification_id','gate_id','expected_epoch','original_candidate_id','ticket_id','outcome','provenance','message','evidence'})
            for k in ('gate_id','original_candidate_id','ticket_id'):_text(op[k])
            _number(op['expected_epoch'])
            if op['outcome'] not in ('passed','failed','interrupted','not_run'):raise ValueError('Invalid outcome')
            if op['provenance']!='imported_report':raise ValueError('Example imports cannot claim captured execution')
            if op['original_candidate_id']!=request['expected'][q]['candidate_id']:raise ValueError('Original candidate mismatch')
            if not isinstance(op['message'],str):raise ValueError('Message string required')
            if not isinstance(op['evidence'],list) or not op['evidence']:raise ValueError('Evidence required')
            for ev in op['evidence']:
                _keys(ev,{'kind','path'})
                if ev['kind'] not in ('file','directory'):raise ValueError('Invalid attachment kind')
                _text(ev['path'])
        else:raise ValueError('Unsupported example operation')
