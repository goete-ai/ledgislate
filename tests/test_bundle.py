"""Maintained plan integrity and archival controls; not runtime qualification."""
from __future__ import annotations
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('bundle_validator',ROOT/'tools/validate_bundle.py')
validator=importlib.util.module_from_spec(spec);spec.loader.exec_module(validator)


@contextmanager
def bundle_fixture(*, initial=False):
    """Make isolated checker inputs without invoking the seeder or touching the tracker."""
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory)/'bundle'
        shutil.copytree(ROOT,root,ignore=shutil.ignore_patterns(
            '.git','.venv','__pycache__','build','dist','*.egg-info'))
        if initial:
            # Synthetic archival input keeps these regressions independent of future
            # edits and completions in the maintained source-root catalogue.
            seed=validator.load(root/'tools/plan-seed.json')
            blocks=['# Archival checker fixture']
            fields=(('scope','Implementation scope'),('acceptance','Acceptance criteria'),
                    ('verification','Verification and completion evidence'),
                    ('boundary','Dependencies and boundaries'))
            for task in seed['tasks']:
                metadata={key:task[key] for key in ('requires','after','priority','unit')}
                blocks.append(f"- [ ] **{task['id']} — {task['title']}**")
                blocks.append('<!-- task: '+json.dumps(metadata)+' -->')
                blocks.extend(f'**{label}:** {task[field]}' for field,label in fields)
            for sequence in seed['sequences']:
                blocks.append(f"## Sequence {sequence['name']} — {sequence['title']}")
                blocks.append('<!-- sequence: '+json.dumps({'items':sequence['items']})+' -->')
            (root/'TASKS.md').write_text('\n\n'.join(blocks)+'\n',encoding='utf-8')
        yield root


def replace_catalogue(root, old, new):
    path=root/'TASKS.md'
    text=path.read_text(encoding='utf-8')
    if old not in text:
        raise AssertionError('Fixture text not found: '+old)
    path.write_text(text.replace(old,new,1),encoding='utf-8')


class Bundle(unittest.TestCase):
    def test_maintained_bundle(self):
        report=validator.validate(ROOT)
        tasks,sequences=validator.catalogue(ROOT/'TASKS.md')
        self.assertEqual(report['tasks'],len(tasks))
        self.assertEqual(report['sequences'],len(sequences))
        self.assertEqual(report['completed'],sum(task['complete'] for task in tasks.values()))
        self.assertEqual(report['requirements'],36)
        self.assertEqual(report['scope'],'maintained design/task structure only')
    def test_archival_contract_and_cli(self):
        with bundle_fixture(initial=True) as root:
            report=validator.validate(root,initial_scaffold=True)
            self.assertEqual(report['tasks'],132);self.assertEqual(report['sequences'],21)
            self.assertEqual(report['completed'],0)
            result=subprocess.run([sys.executable,str(ROOT/'tools/validate_bundle.py'),
                                   '--root',str(root),'--initial-scaffold'],
                                  capture_output=True,text=True,check=False)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(json.loads(result.stdout)['scope'],
                             'initial design/scaffold structure only')
    def test_completed_task_is_accepted_only_in_maintained_mode(self):
        with bundle_fixture(initial=True) as root:
            replace_catalogue(root,'- [ ] **00.01','- [x] **00.01')
            self.assertEqual(validator.validate(root)['completed'],1)
            with self.assertRaisesRegex(ValueError,'must remain pending'):
                validator.validate(root,initial_scaffold=True)
    def test_maintained_definition_overrides_frozen_seed(self):
        with bundle_fixture(initial=True) as root:
            replace_catalogue(root,'00.01 — Establish the package, supported interfaces and import-safe entry points',
                              '00.01 — Maintained task title')
            self.assertTrue(validator.validate(root)['ok'])
            with self.assertRaisesRegex(ValueError,'Initial seed definition mismatch: 00.01'):
                validator.validate(root,initial_scaffold=True)
    def test_maintained_contract_overrides_frozen_seed(self):
        with bundle_fixture(initial=True) as root:
            original=validator.load(root/'tools/plan-seed.json')['tasks'][0]['scope']
            replace_catalogue(root,original,'An updated implementation contract.')
            self.assertTrue(validator.validate(root)['ok'])
            with self.assertRaisesRegex(ValueError,'Missing task contract: 00.01/scope'):
                validator.validate(root,initial_scaffold=True)
    def test_maintained_plan_can_add_tasks_and_sequences(self):
        with bundle_fixture(initial=True) as root:
            with (root/'TASKS.md').open('a',encoding='utf-8') as stream:
                stream.write('\n- [ ] **99.01 — Additional task**\n\n'
                             '<!-- task: {"requires": [], "after": [], "priority": 1, "unit": null} -->\n\n'
                             '**Implementation scope:** Additional work.\n\n'
                             '**Acceptance criteria:** The additional work operates.\n\n'
                             '**Verification and completion evidence:** Focused checks.\n\n'
                             '**Dependencies and boundaries:** Independent work.\n\n'
                             '## Sequence additional — Additional work\n\n'
                             '<!-- sequence: {"items": ["99.01"]} -->\n')
            report=validator.validate(root)
            self.assertEqual(report['tasks'],133);self.assertEqual(report['sequences'],22)
            with self.assertRaisesRegex(ValueError,'Unexpected initial plan counts'):
                validator.validate(root,initial_scaffold=True)
    def test_archival_sequence_membership_is_preserved(self):
        with bundle_fixture(initial=True) as root:
            replace_catalogue(root,'## Sequence foundations —','## Sequence foundation-revised —')
            self.assertTrue(validator.validate(root)['ok'])
            with self.assertRaisesRegex(ValueError,'Seed sequence mismatch'):
                validator.validate(root,initial_scaffold=True)
    def test_retained_review_items_need_no_delivery_contract_or_sequence(self):
        with bundle_fixture(initial=True) as root:
            with (root/'TASKS.md').open('a',encoding='utf-8') as stream:
                for ident,disposition in (('99.01','unplanned'),('99.02','rejected')):
                    metadata={'requires':['01.04'],'after':[], 'priority':25,
                              'unit':None,'disposition':disposition}
                    stream.write(f'\n- [ ] **{ident} — Retained review item**\n\n'
                                 '<!-- task: '+json.dumps(metadata)+' -->\n\n'
                                 'Proposal retained for its planning decision.\n')
            report=validator.validate(root)
            self.assertEqual((report['tasks'],report['planned_tasks'],report['retained_tasks']),
                             (134,132,2))
            # A planned item must have a complete contract; retaining it does
            # not let a later planning decision bypass that obligation.
            replace_catalogue(root,'"disposition": "unplanned"','"disposition": "planned"')
            with self.assertRaisesRegex(ValueError,'Missing task contract: 99.01/'):
                validator.validate(root)
    def test_review_items_do_not_weaken_planned_graph_checks(self):
        tasks={'a':{'metadata':{'requires':['review'],'after':[]}},
               'review':{'metadata':{'requires':[],'after':[],'disposition':'unplanned'}}}
        self.assertEqual(validator.check_graph(tasks,{'s':['a']}),0)
        with self.assertRaisesRegex(ValueError,'Some tasks have no sequence'):
            validator.check_graph(tasks,{})
        with self.assertRaisesRegex(ValueError,'Unknown or duplicate sequence member'):
            validator.check_graph(tasks,{'s':['a','missing']})
        with self.assertRaisesRegex(ValueError,'Unknown or duplicate sequence member'):
            validator.check_graph(tasks,{'s':['a','review'],'t':['review']})
        tasks['review']['metadata']['requires']=['missing']
        with self.assertRaisesRegex(ValueError,'Unknown graph dependency'):
            validator.check_graph(tasks,{'s':['a']})
    def test_unknown_planning_disposition_is_refused(self):
        tasks={'review':{'metadata':{'requires':[],'after':[],'disposition':'later'}}}
        with self.assertRaisesRegex(ValueError,'Unknown planning disposition: review'):
            validator.check_graph(tasks,{})
    def test_retained_sequence_member_is_not_a_delivery_gate_member(self):
        tasks={i:{'metadata':{'requires':[],'after':[]}}
               for i in ('99.01','99.02','G99.1')}
        tasks['99.02']['metadata']['disposition']='unplanned'
        sequences={'s':['99.01','99.02','G99.1']}
        self.assertEqual(validator.check_graph(tasks,sequences),1)
        tasks['99.01']['metadata']['requires']=['G99.1']
        with self.assertRaisesRegex(ValueError,'Cyclic implementation graph'):
            validator.check_graph(tasks,sequences)
    def test_missing_contract_is_rejected(self):
        with bundle_fixture(initial=True) as root:
            replace_catalogue(root,'**Acceptance criteria:**','**Removed acceptance criteria:**')
            with self.assertRaisesRegex(ValueError,'Missing task contract: 00.01/Acceptance criteria'):
                validator.validate(root)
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
    def test_unknown_dependency_negative_control(self):
        tasks={'a':{'metadata':{'requires':['missing'],'after':[]}}}
        with self.assertRaisesRegex(ValueError,'Unknown graph dependency'):
            validator.check_graph(tasks,{'s':['a']})
    def test_missing_membership_negative_control(self):
        tasks={'a':{'metadata':{'requires':[],'after':[]}}}
        with self.assertRaisesRegex(ValueError,'Some tasks have no sequence'):
            validator.check_graph(tasks,{})
    def test_fenced_task_is_not_real_task(self):
        text='```md\n- [x] **99.01 — Example**\n<!-- task: {} -->\n```\n'
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'TASKS.md';path.write_text(text)
            tasks,sequences=validator.catalogue(path)
            self.assertEqual(tasks,{});self.assertEqual(sequences,{})
