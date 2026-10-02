"""Tests of the delivered independent specification subset, not the future runtime."""
from __future__ import annotations
import copy
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from spec.reference_model import evaluate, matches, reset, set_matches

CASES=json.loads((ROOT/'spec/invalidation-cases.json').read_text())['cases']

class InvalidationCases(unittest.TestCase):
    pass

for _case in CASES:
    def test(self, case=_case):
        before=copy.deepcopy(case)
        actual=evaluate(case)
        self.assertEqual({i:r['state'] for i,r in actual.items()},case['expected_states'],case['summary'])
        if 'expected_ready' in case:
            self.assertEqual({i:r['ready'] for i,r in actual.items()},case['expected_ready'])
        self.assertEqual(case,before,'Evaluation mutated the fixture')
    test.__doc__=_case['summary']
    setattr(InvalidationCases,'test_'+_case['id'],test)

class PathRules(unittest.TestCase):
    def test_double_star_zero_segments(self):
        self.assertTrue(matches('**/a.py','a.py'))
    def test_double_star_many_segments(self):
        self.assertTrue(matches('src/**/a.py','src/x/y/a.py'))
    def test_star_does_not_cross_directory(self):
        self.assertFalse(matches('src/*.py','src/x/a.py'))
    def test_dotfiles_are_ordinary(self):
        self.assertTrue(matches('src/**','src/.hidden/a'))
    def test_prefix_not_similar_sibling(self):
        self.assertTrue(matches({'prefix':'test/unit/'},'test/unit/a.py'))
        self.assertFalse(matches({'prefix':'test/unit/'},'test/unit-extra/a.py'))
    def test_literal_metacharacters(self):
        self.assertTrue(matches({'literal':'a[1]**.py'},'a[1]**.py'))
    def test_backslash_is_literal(self):
        self.assertTrue(matches(r'src/a\b.py',r'src/a\b.py'))
        self.assertFalse(matches(r'src/a\b.py','src/a/b.py'))
    def test_case_sensitive(self):
        self.assertFalse(matches('src/**','Src/a.py'))
    def test_no_unicode_normalization(self):
        self.assertFalse(matches({'literal':'caf\u00e9.py'},'cafe\u0301.py'))
    def test_question_is_one_byte(self):
        self.assertFalse(matches('?.py','\u00e9.py'))
        self.assertTrue(matches('??.py','\u00e9.py'))
    def test_exclusion_only_affects_local_set(self):
        self.assertFalse(set_matches({'include':['src/**'],'exclude':['src/generated/**']},'src/generated/x'))
        self.assertTrue(set_matches({'include':['src/generated/**']},'src/generated/x'))
    def test_invalid_paths(self):
        for path in ('','/root','./a','a/../b','a//b','a/','a\x00b'):
            with self.subTest(path=path),self.assertRaises(ValueError):matches('**',path)
    def test_invalid_globs(self):
        for selector in ('a**b','[a]','{a,b}',{'prefix':'src'}, {'literal':'a','glob':'b'}, {'unknown':'a'}):
            with self.subTest(selector=selector),self.assertRaises(ValueError):matches(selector,'a')
    def test_deep_path_without_recursion(self):
        self.assertTrue(matches('**/file','/'.join(['dir']*3000+['file'])))
    def test_multiple_double_stars(self):
        self.assertTrue(matches('**/x/**/file','a/x/b/c/file'))
        self.assertFalse(matches('**/x/**/file','a/y/b/c/file'))

class ResetContract(unittest.TestCase):
    def setUp(self):
        self.snapshot={'revision':7,'gates':{
            'test/unit':{'epoch':1,'selected':{'id':'U','outcome':'passed'}},
            'test/integration':{'epoch':2,'selected':{'id':'I','outcome':'passed'}},
            'review/diff':{'epoch':0,'selected':None}},'requests':{}}
    def apply(self, **kwargs):
        args=dict(gates=['test/integration'],reason='Runner repair',expected_revision=7,request_id='R1')
        args.update(kwargs);return reset(self.snapshot,**args)
    def test_subset_preserves_other_gate(self):
        actual,receipt=self.apply()
        self.assertEqual(actual['gates']['test/unit'],self.snapshot['gates']['test/unit'])
        self.assertEqual(actual['gates']['test/integration'],{'epoch':3,'selected':None})
        self.assertEqual(receipt['effects'][0]['gate'],'test/integration')
    def test_all_exact_population(self):
        actual,receipt=self.apply(gates=list(self.snapshot['gates']))
        self.assertEqual(len(receipt['effects']),3)
        self.assertTrue(all(g['selected'] is None for g in actual['gates'].values()))
    def test_pending_reset_advances_epoch(self):
        actual,_=self.apply(gates=['review/diff'])
        self.assertEqual(actual['gates']['review/diff']['epoch'],1)
    def test_exact_retry_once(self):
        actual,_=self.apply()
        again,receipt=reset(actual,gates=['test/integration'],reason='Runner repair',expected_revision=7,request_id='R1')
        self.assertEqual(again,actual);self.assertTrue(receipt['already_applied'])
    def test_new_request_new_epoch(self):
        actual,_=self.apply()
        again,_=reset(actual,gates=['test/integration'],reason='Runner repair',expected_revision=8,request_id='R2')
        self.assertEqual(again['gates']['test/integration']['epoch'],4)
    def test_changed_retry_refused(self):
        actual,_=self.apply()
        with self.assertRaisesRegex(ValueError,'Request conflict'):
            reset(actual,gates=['test/unit'],reason='Runner repair',expected_revision=7,request_id='R1')
    def test_stale_revision_no_change(self):
        before=copy.deepcopy(self.snapshot)
        with self.assertRaises(ValueError):self.apply(expected_revision=6)
        self.assertEqual(before,self.snapshot)
    def test_unknown_target_whole_request_refusal(self):
        before=copy.deepcopy(self.snapshot)
        with self.assertRaises(ValueError):self.apply(gates=['test/unit','missing'])
        self.assertEqual(before,self.snapshot)
    def test_duplicate_refused(self):
        with self.assertRaises(ValueError):self.apply(gates=['test/unit','test/unit'])
    def test_reason_required(self):
        with self.assertRaises(ValueError):self.apply(reason=' \n')
    def test_request_identity_required(self):
        with self.assertRaises(ValueError):self.apply(request_id='')
    def test_empty_set_explicit_no_op(self):
        actual,receipt=self.apply(gates=[])
        self.assertEqual(actual['revision'],7);self.assertEqual(receipt['effects'],[])
        self.assertIn('R1',actual['requests'])
    def test_inputs_and_receipts_detached(self):
        before=copy.deepcopy(self.snapshot)
        actual,receipt=self.apply();receipt['effects'].clear()
        self.assertTrue(actual['requests']['R1']['effects'])
        self.assertEqual(self.snapshot,before)
    def test_retry_receipt_detached(self):
        actual,_=self.apply()
        _,receipt=reset(actual,gates=['test/integration'],reason='Runner repair',expected_revision=7,request_id='R1')
        receipt['effects'].clear()
        self.assertTrue(actual['requests']['R1']['effects'])
    def test_boolean_revision_rejected(self):
        with self.assertRaises(ValueError):self.apply(expected_revision=True)

class DependencyModel(unittest.TestCase):
    def test_consumes_cycle_refused(self):
        case=copy.deepcopy(CASES[0]);a,b=list(case['gates'])
        case['gates'][a]['consumes']=[{'gate':b,'result_id':'x','epoch':1}]
        case['gates'][b]['consumes']=[{'gate':a,'result_id':'x','epoch':1}]
        with self.assertRaisesRegex(ValueError,'Cyclic'):evaluate(case)
    def test_unknown_prerequisite_refused(self):
        case=copy.deepcopy(CASES[0]);case['gates']['test/unit']['requires']=['missing']
        with self.assertRaises(ValueError):evaluate(case)
    def test_unknown_input_set_refused(self):
        case=copy.deepcopy(CASES[0]);case['gates']['test/unit']['sets']=['missing']
        with self.assertRaises(ValueError):evaluate(case)
