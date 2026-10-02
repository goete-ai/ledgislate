#!/usr/bin/env python3
"""Emit a proposed v1 reset request. Does not execute or modify a ledger."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys


def make_request(snapshot: dict, gate_ids: list[str] | None, reason: str, request_id: str) -> dict:
    if not isinstance(reason,str) or not isinstance(request_id,str) or not reason.strip() or not request_id.strip(): raise ValueError('Reason and request ID must be nonblank')
    available={g['id']:g for g in snapshot['gates']}
    if len(available)!=len(snapshot['gates']): raise ValueError('Duplicate snapshot gate')
    selected=list(available) if gate_ids is None else list(gate_ids)
    if len(selected)!=len(set(selected)): raise ValueError('Duplicate requested gate')
    if set(selected)-set(available): raise ValueError('Unknown requested gate')
    for key in ('revision','population_revision'):
        if type(snapshot[key]) is not int or snapshot[key]<0: raise ValueError('Invalid snapshot revision')
    for gate in available.values():
        if type(gate['epoch']) is not int or gate['epoch']<0: raise ValueError('Invalid epoch')
    q=snapshot['qualification_id']
    expected={k:snapshot[k] for k in ('revision','candidate_id','policy_revision','population_revision')}
    return {'schema':1,'request_id':request_id,'expected':{q:expected},'operations':[
        {'op':'reset','qualification_id':q,'gate_ids':selected,
         'expected_epochs':{i:available[i]['epoch'] for i in selected},'reason':reason}]}


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--snapshot',type=Path,required=True)
    choice=p.add_mutually_exclusive_group(required=True)
    choice.add_argument('--all',action='store_true')
    choice.add_argument('--gate',action='append',dest='gates')
    p.add_argument('--reason',required=True);p.add_argument('--request-id',required=True)
    a=p.parse_args()
    try:
        data=make_request(json.loads(a.snapshot.read_text(encoding='utf-8')),None if a.all else a.gates,a.reason,a.request_id)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        p.error(str(exc))
    json.dump(data,sys.stdout,indent=2,ensure_ascii=True);sys.stdout.write('\n')
    return 0


if __name__=='__main__': raise SystemExit(main())
