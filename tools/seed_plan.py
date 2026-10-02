#!/usr/bin/env python3
"""Reproduce FIRST tracker creation in a new empty destination using native CLI.

Never run over an evolving tracker. The frozen seed is not ongoing authority.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def ordered_tasks(seed: dict) -> list[dict]:
    tasks = {t['id']: t for t in seed['tasks']}
    deps = {ident: set(t['requires']) | set(t['after']) for ident,t in tasks.items()}
    for sequence in seed['sequences']:
        for a,b in zip(sequence['items'], sequence['items'][1:]):
            deps[b].add(a)
        for ident in sequence['items']:
            if ident.startswith('G'):
                deps[ident].update(i for i in sequence['items'] if not i.startswith('G'))
    result=[]
    while deps:
        ready=[i for i,d in deps.items() if not d]
        if not ready:
            raise ValueError(f'Cyclic/missing prerequisites: {deps}')
        for ident in ready:
            result.append(tasks[ident]); del deps[ident]
        for d in deps.values():
            d.difference_update(ready)
    return result


def description(task: dict) -> str:
    refs='; '.join(f'[{Path(p).stem}](doc/{p})' for p in task['docs'])
    return (f"**Implementation scope:** {task['scope']}\n\n"
            f"**Acceptance criteria:** {task['acceptance']}\n\n"
            f"**Verification and completion evidence:** {task['verification']}\n\n"
            f"**Dependencies and boundaries:** {task['boundary']}\n\n"
            f"**Design references:** {refs}.\n")


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--transcript',type=Path,required=True)
    args=parser.parse_args()
    root=args.destination.resolve()
    managed=['TASKS.md','TODO.md','DONE.md','queuetie.toml','task-state.json','task-policy.json']
    if any((root/p).exists() for p in managed):
        parser.error('Destination already contains tracker data; refusing to reseed it')
    launcher=Path.home()/'project'/'queuetie'/'queuetie'
    if not launcher.is_file() or not os.access(launcher,os.X_OK):
        parser.error(f'External Queuetie launcher must exist and be executable: {launcher}')
    try:
        preflight=subprocess.run([str(launcher),'--help'],text=True,encoding='utf-8',
                                 capture_output=True)
    except OSError as exc:
        parser.error(f'Cannot run external Queuetie launcher {launcher}: {exc}')
    if preflight.returncode:
        parser.error(f'External Queuetie is unavailable: {launcher}\n'
                     f'{preflight.stderr.strip() or preflight.stdout.strip()}')
    root.mkdir(parents=True,exist_ok=True)
    here=Path(__file__).resolve().parent
    seed=json.loads((here/'plan-seed.json').read_text(encoding='utf-8'))
    args.transcript.parent.mkdir(parents=True,exist_ok=True)
    count=0
    with args.transcript.open('x',encoding='utf-8') as log:
        def call(*argv: str, text: str|None=None) -> None:
            nonlocal count
            cmd=[str(launcher),'--root',str(root),'--json',*argv]
            start=time.monotonic()
            cp=subprocess.run(cmd,input=text,text=True,encoding='utf-8',capture_output=True)
            log.write(json.dumps({'argv':argv,'stdin':text,'returncode':cp.returncode,
                                  'stdout':cp.stdout,'stderr':cp.stderr,'elapsed_seconds':time.monotonic()-start},ensure_ascii=False)+'\n')
            log.flush()
            if cp.returncode:
                raise RuntimeError(f'Native Queuetie failed: {argv!r}\n{cp.stderr}')
            count+=1
            if count % 20 == 0: print(f'{count} native operations complete',flush=True)
        call('init')
        for t in ordered_tasks(seed):
            argv=['add',t['id'],'--title',t['title'],'--priority',str(t['priority']),
                  '--description-file','-']
            if t['requires']: argv.extend(['--requires',*t['requires']])
            if t['after']: argv.extend(['--after',*t['after']])
            call(*argv,text=description(t))
        for s in seed['sequences']:
            call('add','--sequence',s['name'],'--title',s['title'],'--description-file','-',
                 '--items',*s['items'],text=s['description'])
        call('sync')
        call('check','--strict-evidence','--generated')
    print(json.dumps({'native_operations':count,'root':str(root),'tasks':len(seed['tasks']),
                      'sequences':len(seed['sequences']),'completed':0}))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
