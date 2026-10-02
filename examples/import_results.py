#!/usr/bin/env python3
"""Emit a proposed v1 imported-result batch with original candidate/epoch bindings.

Reads supplied snapshots/reports only. It does not capture files or apply changes.
Relative evidence paths resolve against the supplied report's directory.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys


def make_request(snapshot: dict, report: dict, request_id: str, base: Path) -> dict:
    if not isinstance(request_id,str) or not request_id.strip(): raise ValueError('Request ID must be nonblank')
    if report['qualification_id']!=snapshot['qualification_id']: raise ValueError('Qualification mismatch')
    if report['candidate_id']!=snapshot['candidate_id']: raise ValueError('Original report candidate mismatch')
    gates={g['id']:g for g in snapshot['gates']}
    if len(gates)!=len(snapshot['gates']): raise ValueError('Duplicate snapshot gate')
    operations=[];seen=set()
    for row in report['results']:
        ident=row['gate_id']
        if ident in seen: raise ValueError('Duplicate result gate')
        seen.add(ident)
        if ident not in gates: raise ValueError('Unknown result gate')
        if type(row['epoch']) is not int or row['epoch']<0: raise ValueError('Invalid report epoch')
        if row['epoch']!=gates[ident]['epoch']: raise ValueError('Pre-reset report epoch mismatch')
        if row['outcome'] not in ('passed','failed','interrupted','not_run'): raise ValueError('Invalid outcome')
        if not isinstance(row['ticket_id'],str) or not row['ticket_id'].strip(): raise ValueError('Original ticket required')
        if not isinstance(row['summary'],str): raise ValueError('Summary string required')
        if not isinstance(row['evidence'],list) or not row['evidence']: raise ValueError('Evidence required')
        attachments=[]
        for evidence in row['evidence']:
            kind=evidence['kind']
            if kind not in ('file','directory'): raise ValueError('Expected file/directory report attachment')
            if not isinstance(evidence['path'],str) or not evidence['path'].strip(): raise ValueError('Evidence path required')
            raw=Path(evidence['path'])
            path=raw if raw.is_absolute() else base/raw
            attachments.append({'kind':kind,'path':str(path.resolve())})
        operations.append({'op':'record_result','qualification_id':snapshot['qualification_id'],
            'gate_id':ident,'expected_epoch':row['epoch'],'original_candidate_id':report['candidate_id'],
            'ticket_id':row['ticket_id'],'outcome':row['outcome'],'provenance':'imported_report',
            'message':row['summary'],'evidence':attachments})
    if not operations: raise ValueError('Report contains no results')
    expected={k:snapshot[k] for k in ('revision','candidate_id','policy_revision','population_revision')}
    return {'schema':1,'request_id':request_id,'expected':{snapshot['qualification_id']:expected},'operations':operations}


def main() -> int:
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--snapshot',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
    p.add_argument('--request-id',required=True);a=p.parse_args()
    try:
        request=make_request(json.loads(a.snapshot.read_text(encoding='utf-8')),
            json.loads(a.report.read_text(encoding='utf-8')),a.request_id,a.report.resolve().parent)
    except (OSError,ValueError,KeyError,TypeError) as exc:p.error(str(exc))
    json.dump(request,sys.stdout,indent=2,ensure_ascii=True);sys.stdout.write('\n');return 0


if __name__=='__main__':raise SystemExit(main())
