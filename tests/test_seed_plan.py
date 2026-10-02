"""External development-tool failures must not leave a partial new tracker."""
from __future__ import annotations
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('seed_plan',ROOT/'tools/seed_plan.py')
seeder=importlib.util.module_from_spec(spec);spec.loader.exec_module(seeder)


class ExternalQueuetie(unittest.TestCase):
    def assert_unavailable_leaves_no_output(self, launcher_body=None, executable=True):
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            home=base/'home'
            launcher=home/'project'/'queuetie'/'queuetie'
            if launcher_body is not None:
                launcher.parent.mkdir(parents=True)
                launcher.write_text(launcher_body,encoding='utf-8')
                launcher.chmod(0o755 if executable else 0o644)
            destination=base/'destination'/'tracker'
            transcript=base/'logs'/'creation.jsonl'
            stderr=io.StringIO()
            with patch.object(Path,'home',return_value=home), \
                 patch('sys.argv',['seed_plan.py',str(destination),'--transcript',str(transcript)]), \
                 contextlib.redirect_stderr(stderr), \
                 self.assertRaises(SystemExit) as stopped:
                seeder.main()
            self.assertEqual(stopped.exception.code,2)
            self.assertIn('External Queuetie',stderr.getvalue())
            self.assertIn(str(launcher),stderr.getvalue())
            self.assertFalse(destination.parent.exists())
            self.assertFalse(transcript.parent.exists())
            return stderr.getvalue()

    def test_missing_checkout_does_not_create_tracker_or_transcript(self):
        self.assert_unavailable_leaves_no_output()

    def test_nonexecutable_launcher_does_not_create_tracker_or_transcript(self):
        self.assert_unavailable_leaves_no_output('#!/bin/sh\nexit 0\n',executable=False)

    def test_launcher_failure_does_not_create_tracker_or_transcript(self):
        error=self.assert_unavailable_leaves_no_output(
            '#!/bin/sh\nprintf "dependency unavailable\\n" >&2\nexit 19\n')
        self.assertIn('dependency unavailable',error)
