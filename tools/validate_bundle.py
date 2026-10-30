#!/usr/bin/env python3
"""Read-only structural validation of the maintained Ledgislate design bundle.

This is not a production ledger validator or a replacement for native Queuetie.
TASKS.md is authoritative after creation. Use --initial-scaffold only to verify
the archived first-creation contract against its frozen seed.
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path
import sys
import tomllib
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def strict_json(text: str):
    def pairs(values):
        out = {}
        for key, value in values:
            if key in out:
                raise ValueError(f'Duplicate JSON key: {key}')
            out[key] = value
        return out
    return json.loads(text, object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def load(path: Path):
    return strict_json(path.read_text(encoding='utf-8'))


def unfenced(text: str) -> str:
    """Mask fenced examples without changing offsets used by block extraction."""
    output = []
    fence = None
    for line in text.splitlines(keepends=True):
        match = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
        if fence:
            output.append(''.join('\n' if ch == '\n' else ' ' for ch in line))
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence):
                fence = None
        elif match:
            fence = match[1]
            output.append(''.join('\n' if ch == '\n' else ' ' for ch in line))
        else:
            output.append(line)
    return ''.join(output)


def catalogue(path: Path):
    text = unfenced(path.read_text(encoding='utf-8'))
    pattern = re.compile(r'^- \[([ xX])\] \*\*([A-Za-z0-9.]+) — (.+?)\*\*\s*$', re.M)
    matches = list(pattern.finditer(text))
    tasks = {}
    for index, match in enumerate(matches):
        ident = match[2]
        if ident in tasks:
            raise ValueError(f'Duplicate task: {ident}')
        end = matches[index+1].start() if index+1<len(matches) else len(text)
        block = text[match.end():end]
        metadata = re.search(r'<!-- task: (\{[^\n]*\}) -->', block)
        if not metadata:
            raise ValueError(f'Missing task metadata: {ident}')
        tasks[ident] = dict(id=ident, complete=match[1]!=' ', title=match[3],
                            metadata=strict_json(metadata[1]), block=block)
    seq_pattern = re.compile(r'^## Sequence ([a-z0-9-]+) — (.+?)\s*\n\s*<!-- sequence: (\{[^\n]*\}) -->', re.M)
    sequences = {}
    for match in seq_pattern.finditer(text):
        if match[1] in sequences:
            raise ValueError(f'Duplicate sequence: {match[1]}')
        sequences[match[1]] = strict_json(match[3])['items']
    return tasks, sequences


def planned(tasks: dict) -> dict:
    for ident, task in tasks.items():
        if task['metadata'].get('disposition', 'planned') not in ('planned', 'unplanned', 'rejected'):
            raise ValueError('Unknown planning disposition: '+ident)
    return {i:t for i,t in tasks.items()
            if t['metadata'].get('disposition', 'planned') == 'planned'}


def check_graph(tasks: dict, sequences: dict) -> int:
    delivery = planned(tasks)
    delivery_ids = set(delivery)
    declared = {i:set(t['metadata']['requires']+t['metadata']['after']) for i,t in tasks.items()}
    if any(deps-set(tasks) for deps in declared.values()):
        raise ValueError('Unknown graph dependency')
    edges = {i:deps & delivery_ids for i,deps in declared.items() if i in delivery}
    membership = set()
    for name, members in sequences.items():
        for ident in members:
            if ident not in tasks or ident in membership:
                raise ValueError(f'Unknown or duplicate sequence member: {name}/{ident}')
            membership.add(ident)
        active = [i for i in members if i in delivery]
        for before, after in zip(active, active[1:]):
            edges[after].add(before)
    if membership & delivery_ids != delivery_ids:
        raise ValueError('Some tasks have no sequence')
    for ident in delivery:
        if ident.startswith('G'):
            group=ident[1:].split('.')[0]
            edges[ident].update(i for i in delivery if i.startswith(group+'.'))
    missing={i:len(deps) for i,deps in edges.items()}
    dependants={i:[] for i in delivery}
    for i,deps in edges.items():
        for dep in deps: dependants[dep].append(i)
    frontier=[i for i,count in missing.items() if not count]; visited=0
    while frontier:
        ident=frontier.pop();visited+=1
        for other in dependants[ident]:
            missing[other]-=1
            if not missing[other]:frontier.append(other)
    if visited!=len(delivery):raise ValueError('Cyclic implementation graph')
    return sum(map(len,edges.values()))


def validate(root: Path=ROOT, *, initial_scaffold: bool=False) -> dict:
    root=root.resolve()
    required=['README.md','TASKS.md','TODO.md','DONE.md','task-state.json',
              'task-policy.json','queuetie.toml','doc/evidence-history.md',
              'doc/pitch.md','doc/vision.md','doc/glossary.md','doc/architecture.md']
    for name in required:
        if not (root/name).is_file():raise ValueError(f'Missing file: {name}')
    tasks,sequences=catalogue(root/'TASKS.md')
    if not tasks or not sequences:raise ValueError('Missing task catalogue or sequences')
    delivery=planned(tasks)
    for ident,task in delivery.items():
        for label in ('Implementation scope','Acceptance criteria',
                      'Verification and completion evidence','Dependencies and boundaries'):
            section=re.search(r'^\*\*'+re.escape(label)+r':\*\*(.*?)(?=^\*\*|\Z)',
                              task['block'],re.M|re.S)
            if not section or not section[1].strip():
                raise ValueError('Missing task contract: '+ident+'/'+label)
    if initial_scaffold:
        if len(tasks)!=132 or len(sequences)!=21:raise ValueError('Unexpected initial plan counts')
        if any(t['complete'] for t in tasks.values()):raise ValueError('Initial production tasks must remain pending')
        seed=load(root/'tools/plan-seed.json')
        if {t['id'] for t in seed['tasks']}!=set(tasks):raise ValueError('Seed identity mismatch')
        for original in seed['tasks']:
            task=tasks[original['id']]
            expected={k:original[k] for k in ('requires','after','priority','unit')}
            if task['metadata']!=expected or task['title']!=original['title']:
                raise ValueError('Initial seed definition mismatch: '+original['id'])
            for field in ('scope','acceptance','verification','boundary'):
                if original[field] not in task['block']:
                    raise ValueError('Missing task contract: '+original['id']+'/'+field)
        for sequence in seed['sequences']:
            if sequences.get(sequence['name'])!=sequence['items']:raise ValueError('Seed sequence mismatch')
    edges=check_graph(tasks,sequences)
    requirements=load(root/'spec/requirements.json')['requirements']
    if len(requirements)!=36 or len({r['id'] for r in requirements})!=36:
        raise ValueError('Requirement identity/count mismatch')
    for requirement in requirements:
        if not requirement['implementation_tasks'] or set(requirement['implementation_tasks'])-set(tasks):
            raise ValueError('Missing requirement owner')
        if requirement['production_status']!='pending':raise ValueError('False implementation status')
        for name in requirement['documents']:
            if not (root/'doc'/name).is_file():raise ValueError('Missing requirement document: '+name)
    links=0
    markdown=[root/'README.md',root/'TASKS.md',root/'TODO.md']
    for folder in ('doc','spec','examples','tools'):
        markdown.extend((root/folder).rglob('*.md'))
    for path in markdown:
        text=unfenced(path.read_text(encoding='utf-8'))
        for match in re.finditer(r'(?<!!)\[[^\]\n]*\]\(([^)\n]+)\)',text):
            target=match[1].split(' "',1)[0].strip('<>')
            parsed=urlsplit(target)
            if parsed.scheme or not parsed.path:continue
            destination=(path.parent/unquote(parsed.path)).resolve()
            if not destination.is_relative_to(root) or not destination.exists():
                raise ValueError(f'Broken local link: {path.relative_to(root)} -> {target}')
            links+=1
    json_count=0
    for folder in ('spec','examples','tools'):
        for path in (root/folder).rglob('*.json'):
            load(path);json_count+=1
    for path in [root/'task-state.json',root/'task-policy.json']:
        load(path);json_count+=1
    for path in root.rglob('*.toml'):
        tomllib.loads(path.read_text(encoding='utf-8'))
    # Pure fixtures and request subset only; no Git operations or ledger mutation.
    sys.path.insert(0,str(root))
    try:
        from spec.reference_model import evaluate
        from spec.request_validation import validate as validate_request
        cases=load(root/'spec/invalidation-cases.json')['cases']
        if len(cases)!=40 or len({c['id'] for c in cases})!=40:raise ValueError('Fixture count/identity mismatch')
        for case in cases:
            actual=evaluate(case)
            if {g:r['state'] for g,r in actual.items()}!=case['expected_states']:
                raise ValueError('Fixture state mismatch: '+case['id'])
            if 'expected_ready' in case and {g:r['ready'] for g,r in actual.items()}!=case['expected_ready']:
                raise ValueError('Fixture readiness mismatch: '+case['id'])
        validate_request(load(root/'examples/reset-request.json'))
    finally:sys.path.pop(0)
    return {'schema':1,'ok':True,
            'scope':('initial design/scaffold structure only' if initial_scaffold
                     else 'maintained design/task structure only'),
            'tasks':len(tasks),'planned_tasks':len(delivery),'retained_tasks':len(tasks)-len(delivery),
            'implementation_items':sum(not i.startswith('G') for i in tasks),
            'acceptance_gates':sum(i.startswith('G') for i in tasks),'sequences':len(sequences),
            'completed':sum(t['complete'] for t in tasks.values()),
            'graph_edges':edges,'requirements':len(requirements),
            'documents':len(list((root/'doc').glob('*.md'))),'checked_local_links':links,
            'json_files':json_count,'invalidation_cases':len(cases),
            'native_queuetie_check':'Run separately; this validator does not substitute for it.'}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--initial-scaffold',action='store_true',
                        help='Require the original pending plan and exact frozen seed definitions.')
    args=parser.parse_args()
    try:report=validate(args.root,initial_scaffold=args.initial_scaffold)
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps({'schema':1,'ok':False,'error':str(exc)}),file=sys.stderr);return 2
    print(json.dumps(report,indent=2));return 0

if __name__=='__main__':raise SystemExit(main())
