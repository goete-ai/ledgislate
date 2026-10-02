"""Small pure reference model for the declared UTF-8 fixture subset.

No Git, storage, process capture or production API is implemented here.
Expected fixture outcomes are authored independently of this model.
"""
from __future__ import annotations
import copy
import fnmatch
import hashlib
import json
from typing import Any


def _parts(path: str) -> list[str]:
    if not isinstance(path, str) or not path or '\x00' in path or path.startswith('/'):
        raise ValueError('Expected a nonempty relative logical path')
    parts=path.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise ValueError('Empty/dot path segments are not admitted')
    path.encode('utf-8', errors='strict')
    return parts


def matches(selector: str | dict[str,str], path: str) -> bool:
    value=_parts(path)
    if isinstance(selector,dict):
        if len(selector)!=1:
            raise ValueError('A selector has exactly one kind')
        kind, pattern=next(iter(selector.items()))
        if kind=='literal':
            _parts(pattern)
            return path==pattern
        if kind=='prefix':
            if not isinstance(pattern,str) or not pattern.endswith('/'):
                raise ValueError('A prefix ends in /')
            _parts(pattern[:-1])
            return path.startswith(pattern)
        if kind!='glob':
            raise ValueError('Unknown selector kind')
    else:
        pattern=selector
    atoms=_parts(pattern)
    if any(('**' in a and a!='**') or any(c in a for c in '[]{}') for a in atoms):
        raise ValueError('Unsupported glob syntax')
    def closure(states: set[int]) -> set[int]:
        out=set(states); todo=list(states)
        while todo:
            i=todo.pop()
            if i<len(atoms) and atoms[i]=='**' and i+1 not in out:
                out.add(i+1);todo.append(i+1)
        return out
    states=closure({0})
    for segment in value:
        following=set()
        for i in states:
            if i==len(atoms): continue
            if atoms[i]=='**': following.add(i)
            elif fnmatch.fnmatchcase(segment.encode('utf-8'),atoms[i].encode('utf-8')):
                following.add(i+1)
        states=closure(following)
    return len(atoms) in closure(states)


def set_matches(definition: dict, path: str) -> bool:
    return (any(matches(s,path) for s in definition.get('include',[]))
            and not any(matches(s,path) for s in definition.get('exclude',[])))


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=True,
                         separators=(',',':'),allow_nan=False).encode()).hexdigest()


def evaluate(case: dict) -> dict[str,dict]:
    before,after=case['before'],case['after']
    for path in set(before)|set(after): _parts(path)
    policy=case['policy']; sets=policy['sets']; gates=case['gates']
    changed=sorted(p for p in set(before)|set(after) if before.get(p)!=after.get(p))
    def known(path: str) -> bool:
        # Whole-candidate gates do not count as dependency classification.
        return (any(set_matches(d,path) for d in sets.values()) or
                any(set_matches(d,path) for d in policy.get('irrelevant',[])))
    unknown=[p for p in changed if not known(p)]
    out={}
    for ident,g in gates.items():
        result=g.get('selected')
        state='current';reasons=[]
        if result is None:
            state='missing';reasons=['no-selected-result']
        elif result['epoch']!=g['epoch']:
            state='reset_required';reasons=['epoch-mismatch']
        elif result['outcome']!='passed':
            state=result['outcome'];reasons=['selected-result-not-passed']
        elif not result.get('evidence_available',True):
            state='unavailable';reasons=['required-evidence-unavailable']
        elif not case.get('complete',True):
            state='unknown';reasons=['incomplete-inventory']
        elif g.get('contract','v1')!=result.get('contract','v1'):
            state='stale';reasons=['input-contract-changed']
        elif unknown and g.get('required',True):
            state='unknown';reasons=['unclassified-change:'+p for p in unknown]
        else:
            names=set(g.get('sets',[])) | set(policy.get('global_sets',[]))
            if names-set(sets): raise ValueError('Unknown named input set')
            def selected(path: str) -> bool:
                return g['mode']=='candidate' or any(set_matches(sets[n],path) for n in names)
            a={p:before[p] for p in before if selected(p)}
            b={p:after[p] for p in after if selected(p)}
            context_keys=g.get('context_keys',[])
            bc=case.get('before_context',{});ac=case.get('after_context',{})
            if any(k not in bc or k not in ac for k in context_keys):
                state='unknown';reasons=['missing-context']
            elif _digest(a)!=_digest(b):
                state='stale';reasons=['changed-input:'+p for p in changed if selected(p)]
            elif any(bc[k]!=ac[k] for k in context_keys):
                state='stale';reasons=['context-changed']
        out[ident]={'state':state,'ready':state=='current','reasons':reasons}
    # The reference model intentionally uses a straightforward topological scan.
    pending=set(gates)
    while pending:
        ready=[i for i in pending if all(e['gate'] not in pending for e in gates[i].get('consumes',[]))
               and all(p not in pending for p in gates[i].get('requires',[]))]
        if not ready: raise ValueError('Cyclic dependency graph')
        for i in ready:
            for edge in gates[i].get('consumes',[]):
                p=edge['gate']
                if p not in gates: raise ValueError('Unknown consumed gate')
                selection=gates[p].get('selected')
                mismatch=(not selection or selection.get('id')!=edge['result_id']
                          or gates[p]['epoch']!=edge['epoch'] or not out[p]['ready'])
                if mismatch and out[i]['state']=='current':
                    out[i]={'state':'stale','ready':False,'reasons':['consumed-result-changed:'+p]}
            for p in gates[i].get('requires',[]):
                if p not in gates: raise ValueError('Unknown prerequisite')
                if not out[p]['ready']:
                    out[i]['ready']=False;out[i]['reasons'].append('prerequisite-not-ready:'+p)
            pending.remove(i)
    return out


def reset(snapshot: dict, *, gates: list[str], reason: str, expected_revision: int,
          request_id: str) -> tuple[dict,dict]:
    """Pure model of epoch reset, including retry identity; never writes files."""
    if not isinstance(reason,str) or not reason.strip(): raise ValueError('Reason required')
    if not isinstance(request_id,str) or not request_id.strip(): raise ValueError('Request ID required')
    if len(set(gates))!=len(gates): raise ValueError('Duplicate gate')
    body={'gates':gates,'reason':reason,'expected_revision':expected_revision}
    fingerprint=_digest(body)
    prior=snapshot.get('requests',{}).get(request_id)
    if prior:
        if prior['fingerprint']!=fingerprint: raise ValueError('Request conflict')
        receipt=copy.deepcopy(prior);receipt['already_applied']=True
        return copy.deepcopy(snapshot),receipt
    if type(expected_revision) is not int or expected_revision<0: raise ValueError('Invalid revision')
    if snapshot['revision']!=expected_revision: raise ValueError('Stale revision')
    if set(gates)-set(snapshot['gates']): raise ValueError('Unknown gate')
    result=copy.deepcopy(snapshot);effects=[]
    for ident in gates:
        g=result['gates'][ident];old=g['epoch'];g['epoch']+=1;g['selected']=None
        effects.append({'gate':ident,'before_epoch':old,'after_epoch':g['epoch']})
    if gates: result['revision']+=1
    receipt={'fingerprint':fingerprint,'effects':effects,'already_applied':False}
    result.setdefault('requests',{})[request_id]=receipt
    return result,copy.deepcopy(receipt)
