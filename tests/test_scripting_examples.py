"""Real request producers plus strict subset validation; no ledger is applied."""
from __future__ import annotations
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from spec.request_validation import validate

def module(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'examples'/f'{name}.py')
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result
RESET=module('make_reset_batch');IMPORT=module('import_results')
SNAPSHOT=json.loads((ROOT/'examples/snapshot.json').read_text())
REPORT=json.loads((ROOT/'examples/report.json').read_text())

class RequestValidation(unittest.TestCase):
    def setUp(self):self.request=json.loads((ROOT/'examples/reset-request.json').read_text())
    def test_delivered_request(self):validate(self.request)
    def test_schema_boolean_rejected(self):
        self.request['schema']=True
        with self.assertRaises(ValueError):validate(self.request)
    def test_unknown_root_field(self):
        self.request['force']=True
        with self.assertRaises(ValueError):validate(self.request)
    def test_empty_operation_list(self):
        self.request['operations']=[]
        with self.assertRaises(ValueError):validate(self.request)
    def test_unbound_qualification(self):
        self.request['operations'][0]['qualification_id']='other'
        with self.assertRaises(ValueError):validate(self.request)
    def test_nonstring_qualification(self):
        self.request['operations'][0]['qualification_id']=[]
        with self.assertRaises(ValueError):validate(self.request)
    def test_blank_request_id(self):
        self.request['request_id']=' '
        with self.assertRaises(ValueError):validate(self.request)
    def test_epoch_target_mismatch(self):
        self.request['operations'][0]['expected_epochs']['test/unit']=1
        with self.assertRaises(ValueError):validate(self.request)
    def test_epoch_boolean_rejected(self):
        self.request['operations'][0]['expected_epochs']['test/integration']=True
        with self.assertRaises(ValueError):validate(self.request)
    def test_duplicate_target_rejected(self):
        self.request['operations'][0]['gate_ids']*=2
        with self.assertRaises(ValueError):validate(self.request)
    def test_unknown_operation_rejected(self):
        self.request['operations'][0]['op']='invented'
        with self.assertRaises(ValueError):validate(self.request)
    def test_provenance_upgrade_rejected(self):
        req=IMPORT.make_request(SNAPSHOT,REPORT,'R',ROOT/'examples')
        req['operations'][0]['provenance']='captured_execution'
        with self.assertRaises(ValueError):validate(req)
    def test_report_relabel_rejected(self):
        req=IMPORT.make_request(SNAPSHOT,REPORT,'R',ROOT/'examples')
        req['operations'][0]['original_candidate_id']='C-old'
        with self.assertRaises(ValueError):validate(req)
    def test_empty_evidence_rejected(self):
        req=IMPORT.make_request(SNAPSHOT,REPORT,'R',ROOT/'examples')
        req['operations'][0]['evidence']=[]
        with self.assertRaises(ValueError):validate(req)

class Producers(unittest.TestCase):
    def test_all_resolves_snapshot(self):
        req=RESET.make_request(SNAPSHOT,None,'Fresh checks','R')
        validate(req)
        self.assertEqual(req['operations'][0]['gate_ids'],[g['id'] for g in SNAPSHOT['gates']])
        self.assertEqual(req['expected']['Q42']['population_revision'],1)
    def test_subset_detached(self):
        ids=['test/unit'];req=RESET.make_request(SNAPSHOT,ids,'Fresh checks','R');ids.append('bogus')
        self.assertEqual(req['operations'][0]['gate_ids'],['test/unit'])
    def test_unknown_subset(self):
        with self.assertRaises(ValueError):RESET.make_request(SNAPSHOT,['unknown'],'why','R')
    def test_reset_input_not_mutated(self):
        snap=copy.deepcopy(SNAPSHOT);RESET.make_request(snap,None,'why','R');self.assertEqual(snap,SNAPSHOT)
    def test_import_original_identity(self):
        req=IMPORT.make_request(SNAPSHOT,REPORT,'R',ROOT/'examples');validate(req)
        self.assertEqual(len(req['operations']),2)
        self.assertTrue(all(op['original_candidate_id']=='C3' for op in req['operations']))
        self.assertTrue(all(op['provenance']=='imported_report' for op in req['operations']))
    def test_import_paths_report_relative(self):
        req=IMPORT.make_request(SNAPSHOT,REPORT,'R',ROOT/'examples')
        for op in req['operations']:
            for ev in op['evidence']:self.assertTrue(Path(ev['path']).exists())
    def test_wrong_candidate_no_output(self):
        report=copy.deepcopy(REPORT);report['candidate_id']='old'
        with self.assertRaisesRegex(ValueError,'candidate'):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_pre_reset_result_rejected(self):
        snap=copy.deepcopy(SNAPSHOT);snap['gates'][0]['epoch']+=1
        with self.assertRaisesRegex(ValueError,'epoch'):IMPORT.make_request(snap,REPORT,'R',ROOT)
    def test_duplicate_report_row(self):
        report=copy.deepcopy(REPORT);report['results'].append(report['results'][0])
        with self.assertRaisesRegex(ValueError,'Duplicate'):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_boolean_epoch_rejected(self):
        report=copy.deepcopy(REPORT);report['results'][0]['epoch']=True
        with self.assertRaises(ValueError):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_no_report_rows(self):
        report=copy.deepcopy(REPORT);report['results']=[]
        with self.assertRaises(ValueError):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_no_ticket(self):
        report=copy.deepcopy(REPORT);report['results'][0]['ticket_id']=' '
        with self.assertRaises(ValueError):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_no_evidence(self):
        report=copy.deepcopy(REPORT);report['results'][0]['evidence']=[]
        with self.assertRaises(ValueError):IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
    def test_input_report_not_mutated(self):
        report=copy.deepcopy(REPORT);IMPORT.make_request(SNAPSHOT,report,'R',ROOT)
        self.assertEqual(report,REPORT)

class PublicProducerCommands(unittest.TestCase):
    def run_example(self,script,*args):
        with tempfile.TemporaryDirectory(prefix='ledgislate example ') as directory:
            result=subprocess.run([sys.executable,str(ROOT/'examples'/script),*map(str,args)],
                                  cwd=directory,capture_output=True,text=True,timeout=10)
            self.assertEqual(list(Path(directory).iterdir()),[],'Producer wrote into caller directory')
            return result
    def test_real_all_reset_cli(self):
        result=self.run_example('make_reset_batch.py','--snapshot',ROOT/'examples/snapshot.json',
                                '--all','--reason','Runner repair','--request-id','cli-R')
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stderr,'')
        validate(json.loads(result.stdout))
    def test_real_import_cli(self):
        result=self.run_example('import_results.py','--snapshot',ROOT/'examples/snapshot.json',
                                '--report',ROOT/'examples/report.json','--request-id','cli-I')
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(result.stderr,'')
        validate(json.loads(result.stdout))
    def test_real_unknown_target_cli(self):
        result=self.run_example('make_reset_batch.py','--snapshot',ROOT/'examples/snapshot.json',
                                '--gate','missing','--reason','why','--request-id','cli-R')
        self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,'')
        self.assertNotIn('Traceback',result.stderr)
    def test_real_missing_report_cli(self):
        result=self.run_example('import_results.py','--snapshot',ROOT/'examples/snapshot.json',
                                '--report',ROOT/'examples/does-not-exist.json','--request-id','cli-I')
        self.assertEqual(result.returncode,2);self.assertEqual(result.stdout,'')
        self.assertNotIn('Traceback',result.stderr)
