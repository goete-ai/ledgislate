#!/usr/bin/env python3
"""Report maintained design/specification/tooling tests, with input identities.

This helper does not implement the future runtime's execution receipt or test
runner, and is deliberately not completion evidence for an implementation task.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys
import time
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.dont_write_bytecode=True


def inventory() -> dict:
    result={}
    for path in sorted(ROOT.rglob('*')):
        relative=path.relative_to(ROOT)
        if not path.is_file() or any(part in ('verification','__pycache__') for part in relative.parts):continue
        if path.name in ('MANIFEST.json','.task-state.lock','.task-lock') or path.suffix=='.pyc':continue
        raw=path.read_bytes()
        result[relative.as_posix()]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
    return result


def flatten(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite):yield from flatten(item)
        else:yield item


class RecordingResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.outcomes=[]
    def startTest(self,test):
        self.started=time.monotonic();super().startTest(test)
    def record(self,test,outcome,detail=None):
        self.outcomes.append({'id':test.id(),'outcome':outcome,
                              'seconds':time.monotonic()-self.started,'detail':detail})
    def addSuccess(self,test):super().addSuccess(test);self.record(test,'passed')
    def addFailure(self,test,error):super().addFailure(test,error);self.record(test,'failed',self._exc_info_to_string(error,test))
    def addError(self,test,error):super().addError(test,error);self.record(test,'error',self._exc_info_to_string(error,test))
    def addSkip(self,test,reason):super().addSkip(test,reason);self.record(test,'skipped',reason)
    def addExpectedFailure(self,test,error):super().addExpectedFailure(test,error);self.record(test,'expected_failure')
    def addUnexpectedSuccess(self,test):super().addUnexpectedSuccess(test);self.record(test,'unexpected_success')
    def addSubTest(self,test,subtest,error):
        super().addSubTest(test,subtest,error)
        if error:self.record(test,'subtest_failure',self._exc_info_to_string(error,test))


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    before=inventory()
    suite=unittest.TestSuite(unittest.defaultTestLoader.discover(str(ROOT/'tests'),pattern=name)
                             for name in ('test_bundle.py','test_specification.py',
                                          'test_scripting_examples.py','test_seed_plan.py'))
    expected=[t.id() for t in flatten(suite)]
    with (args.output_dir/'scaffold-tests.log').open('w',encoding='utf-8') as log:
        result=unittest.TextTestRunner(stream=log,verbosity=2,resultclass=RecordingResult).run(suite)
    after=inventory();executed=[r['id'] for r in result.outcomes]
    good=bool(expected) and len(expected)==len(set(expected)) and sorted(executed)==sorted(expected)
    good=good and all(r['outcome']=='passed' for r in result.outcomes) and before==after and result.wasSuccessful()
    report={'schema':1,'scope':'maintained design and specification scaffold only','ok':good,
            'recorded_at':datetime.now(timezone.utc).isoformat(),
            'environment':{'python':sys.version,'executable':sys.executable,'platform':platform.platform()},
            'discovered_count':len(expected),'executed_count':result.testsRun,'case_ids':expected,
            'outcomes':result.outcomes,'inputs_unchanged':before==after,'inputs':before,
            'not_executed':['runtime bootstrap/distribution checks','Git hooks/action integration',
                            'release platform matrix']}
    (args.output_dir/'scaffold-tests.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'ok':good,'discovered':len(expected),'executed':result.testsRun,'inputs_unchanged':before==after}))
    return 0 if good else 1
if __name__=='__main__':raise SystemExit(main())
