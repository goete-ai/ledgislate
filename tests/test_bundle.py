"""Initial plan integrity and checker negative controls; not runtime qualification."""
from __future__ import annotations
import importlib.util
from pathlib import Path
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('bundle_validator',ROOT/'tools/validate_bundle.py')
validator=importlib.util.module_from_spec(spec);spec.loader.exec_module(validator)

class Bundle(unittest.TestCase):
    def test_initial_bundle(self):
        report=validator.validate(ROOT)
        self.assertEqual(report['tasks'],132);self.assertEqual(report['sequences'],21)
        self.assertEqual(report['completed'],0);self.assertEqual(report['requirements'],36)
    def test_duplicate_json_rejected(self):
        with self.assertRaises(ValueError):validator.strict_json('{"x":1,"x":2}')
    def test_nonfinite_json_rejected(self):
        with self.assertRaises(ValueError):validator.strict_json('{"x":NaN}')
    def test_cycle_negative_control(self):
        tasks={'a':{'metadata':{'requires':['b'],'after':[]}},'b':{'metadata':{'requires':['a'],'after':[]}}}
        with self.assertRaisesRegex(ValueError,'Cyclic'):validator.check_graph(tasks,{'s':['a','b']})
    def test_duplicate_membership_negative_control(self):
        tasks={'a':{'metadata':{'requires':[],'after':[]}}}
        with self.assertRaises(ValueError):validator.check_graph(tasks,{'s':['a'],'t':['a']})
    def test_fenced_task_is_not_real_task(self):
        text='```md\n- [x] **99.01 — Example**\n<!-- task: {} -->\n```\n'
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'TASKS.md';path.write_text(text)
            tasks,sequences=validator.catalogue(path)
            self.assertEqual(tasks,{});self.assertEqual(sequences,{})
