"""Reporter controls with authored event expectations and real unittest hooks."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.checks.reporting import read_events, run_unittest, summarize


CASE = "example.Example.test_one"
OTHER = "example.Example.test_two"


def events(*rows: dict) -> list[dict]:
    result = [dict(schema=1, seq=index, **row) for index, row in enumerate(rows)]
    for row in result:
        if row["event"] == "discovery" and "origins" not in row:
            row["origins"] = {
                identifier: {"kind": "source", "module": "example", "path": "tests/example.py"}
                for identifier in row["ids"]
            }
    return result


def passing() -> list[dict]:
    return events(
        {"event": "header"},
        {"event": "discovery", "ids": [CASE]},
        {"event": "start", "id": CASE},
        {"event": "outcome", "id": CASE, "outcome": "passed"},
        {"event": "finished", "tests_run": 1, "successful": True},
    )


class ProtocolControls(unittest.TestCase):
    def test_complete_exact_inventory_passes(self) -> None:
        report = summarize(passing(), returncode=0, expected_ids=(CASE,))
        self.assertTrue(report["passed"])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["executed_ids"], [CASE])
        self.assertEqual(report["counts"], {"passed": 1})
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["protocol_errors"], [])

    def test_empty_suite_cannot_pass(self) -> None:
        rows = events(
            {"event": "header"}, {"event": "discovery", "ids": []},
            {"event": "finished", "tests_run": 0, "successful": True},
        )
        report = summarize(rows, returncode=0)
        self.assertFalse(report["passed"])
        self.assertIn("zero discovered tests", report["protocol_errors"])

    def test_missing_case_in_discovery_cannot_pass(self) -> None:
        report = summarize(passing(), returncode=0, expected_ids=(CASE, OTHER))
        self.assertFalse(report["passed"])
        self.assertEqual(report["missing_ids"], [OTHER])

    def test_unexpected_case_cannot_pass(self) -> None:
        report = summarize(passing(), returncode=0, expected_ids=(OTHER,))
        self.assertFalse(report["passed"])
        self.assertEqual(report["unexpected_ids"], [CASE])
        self.assertEqual(report["missing_ids"], [OTHER])

    def test_started_without_terminal_cannot_pass(self) -> None:
        report = summarize(passing()[:3], returncode=0)
        self.assertFalse(report["passed"])
        self.assertEqual(report["started_ids"], [CASE])
        self.assertEqual(report["missing_ids"], [CASE])

    def test_nonpassing_outcome_classes_stay_distinct(self) -> None:
        for outcome in (
            "failed", "error", "skipped", "expected_failure",
            "unexpected_success", "interrupted",
        ):
            with self.subTest(outcome=outcome):
                rows = passing()
                rows[3]["outcome"] = outcome
                report = summarize(rows, returncode=0)
                self.assertFalse(report["passed"])
                self.assertEqual(report["outcomes"], {CASE: outcome})

    def test_fixture_error_after_passing_tests_cannot_pass(self) -> None:
        rows = passing()
        rows.insert(4, {"event": "fixture", "id": "tearDownClass (example.Example)", "outcome": "error"})
        rows = events(*(dict((key, value) for key, value in row.items() if key not in {"schema", "seq"}) for row in rows))
        report = summarize(rows, returncode=0)
        self.assertFalse(report["passed"])
        self.assertEqual(report["outcomes"], {CASE: "passed"})
        self.assertEqual(len(report["fixtures"]), 1)

    def test_failed_subtest_cannot_be_hidden_by_parent_success(self) -> None:
        rows = events(
            {"event": "header"}, {"event": "discovery", "ids": [CASE]},
            {"event": "start", "id": CASE},
            {"event": "subtest", "id": CASE + " (x=1)", "parent_id": CASE, "outcome": "failed"},
            {"event": "outcome", "id": CASE, "outcome": "passed"},
            {"event": "finished", "tests_run": 1, "successful": True},
        )
        report = summarize(rows, returncode=0)
        self.assertFalse(report["passed"])
        self.assertIn("nonpassing subtest outcomes", report["rejection_reasons"])

    def test_duplicate_out_of_order_and_late_events_cannot_pass(self) -> None:
        for index in range(5):
            with self.subTest(duplicate=index):
                rows = passing()
                rows.insert(index, deepcopy(rows[index]))
                for sequence, row in enumerate(rows):
                    row["seq"] = sequence
                self.assertFalse(summarize(rows, returncode=0)["passed"])
        rows = passing()
        rows[2], rows[3] = rows[3], rows[2]
        for sequence, row in enumerate(rows):
            row["seq"] = sequence
        self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_duplicate_discovery_ids_cannot_pass(self) -> None:
        rows = passing()
        rows[1]["ids"].append(CASE)
        self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_missing_or_external_origins_cannot_pass(self) -> None:
        for origin in (
            None, {}, {CASE: {"kind": "source", "module": "example", "path": "/ambient/test.py"}},
            {CASE: {"kind": "source", "module": "example", "path": "../ambient.py"}},
            {CASE: {"kind": "source", "module": "example", "path": "tests/example.pyc"}},
        ):
            with self.subTest(origin=origin):
                rows = passing()
                rows[1]["origins"] = origin
                self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_loader_diagnostic_cannot_become_passing_test(self) -> None:
        rows = passing()
        rows[1]["origins"] = {
            CASE: {"kind": "loader_error", "module": "unittest.loader", "path": None},
        }
        self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_invalid_event_fields_cannot_pass(self) -> None:
        controls = (
            (0, "schema", True), (0, "seq", True), (0, "event", []),
            (1, "ids", [None]), (2, "id", ""), (3, "outcome", []),
            (4, "tests_run", True), (4, "successful", "yes"),
        )
        for index, field, value in controls:
            with self.subTest(field=field, value=value):
                rows = passing()
                rows[index][field] = value
                self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_process_exit_and_finish_are_independent_obligations(self) -> None:
        for code in (1, -9, None, False):
            with self.subTest(returncode=code):
                self.assertFalse(summarize(passing(), returncode=code)["passed"])
        self.assertFalse(summarize(passing()[:-1], returncode=0)["passed"])
        rows = passing()
        rows[-1]["successful"] = False
        self.assertFalse(summarize(rows, returncode=0)["passed"])

    def test_source_drift_timeout_and_unavailable_cannot_pass(self) -> None:
        for facts in (
            {"inputs_unchanged": False}, {"timed_out": True},
            {"unavailable_reason": "required interpreter is absent"},
        ):
            with self.subTest(facts=facts):
                report = summarize(passing(), returncode=0, **facts)
                self.assertFalse(report["passed"])
        self.assertEqual(
            summarize(passing(), returncode=0, unavailable_reason="absent")["status"],
            "unavailable",
        )

    def test_corrupt_journals_are_explicitly_nonpassing(self) -> None:
        bad_rows = (
            b'{"event":"header"}', b'\xff\n', b'{broken}\n', b'[]\n', b'\n',
            b'{"event":"header","event":"header"}\n',
            b'{"value":NaN}\n',
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            for raw in bad_rows:
                with self.subTest(raw=raw):
                    path.write_bytes(raw)
                    rows = read_events(path)
                    self.assertEqual(rows[0]["event"], "protocol_error")
                    self.assertFalse(summarize(rows, returncode=0)["passed"])
            path.unlink()
            self.assertFalse(summarize(read_events(path), returncode=0)["passed"])

    def test_malformed_suffix_retains_valid_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.jsonl"
            path.write_bytes(b'{"schema":1,"seq":0,"event":"header"}\n{')
            rows = read_events(path)
            self.assertEqual(rows[0]["event"], "header")
            self.assertEqual(rows[1]["event"], "protocol_error")


class ActualUnittestHooks(unittest.TestCase):
    def fixture(self, source: str, *, duplicate: bool = False) -> dict:
        name = "reporter_test_fixture"
        original_path = list(sys.path)
        sys.modules.pop(name, None)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "tests" / (name + ".py")).write_text(
                "import unittest\n" + textwrap.dedent(source), encoding="utf-8",
            )
            journal = root / "events.jsonl"
            try:
                code = run_unittest(root, [name, name] if duplicate else [name], journal)
                self.assertEqual(sys.path, original_path)
                return summarize(read_events(journal), returncode=code)
            finally:
                sys.modules.pop(name, None)
                sys.path[:] = original_path

    def test_real_success_and_failure_classes(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                def test_pass(self): pass
                def test_fail(self): self.fail("expected assertion")
                def test_error(self): raise ValueError("expected error")
                @unittest.skip("required row cannot skip")
                def test_skip(self): pass
                @unittest.expectedFailure
                def test_expected_failure(self): self.fail("known failure")
                @unittest.expectedFailure
                def test_unexpected_success(self): pass
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual(report["counts"], {
            "passed": 1, "failed": 1, "error": 1, "skipped": 1,
            "expected_failure": 1, "unexpected_success": 1,
        })
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["protocol_errors"], [])

    def test_real_pass_is_a_positive_control(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                def test_pass(self): self.assertEqual(2 + 2, 4)
        ''')
        self.assertTrue(report["passed"], report)
        origin = report["origins"]["reporter_test_fixture.Cases.test_pass"]
        self.assertEqual({key: origin[key] for key in ("kind", "module", "path")}, {
            "kind": "source", "module": "reporter_test_fixture",
            "path": "tests/reporter_test_fixture.py",
        })
        self.assertEqual(origin["callables"]["test"], ["tests/reporter_test_fixture.py"])
        self.assertEqual(origin["callables"]["run"], ["stdlib:unittest"])

    def test_real_skip_and_expected_failure_workers_exit_unsuccessfully(self) -> None:
        for decorator, body, outcome in (
            ('@unittest.skip("required check unavailable")', "pass", "skipped"),
            ("@unittest.expectedFailure", 'self.fail("known failure")', "expected_failure"),
        ):
            with self.subTest(outcome=outcome):
                report = self.fixture(f'''
                    class Cases(unittest.TestCase):
                        {decorator}
                        def test_one(self): {body}
                ''')
                self.assertFalse(report["passed"])
                self.assertEqual(report["returncode"], 1)
                self.assertFalse(report["finished"]["successful"])
                self.assertEqual(report["counts"], {outcome: 1})

    def test_incomplete_and_repeated_execution_make_worker_unsuccessful(self) -> None:
        for body in (
            "pass",
            "result.startTest(self); result.stopTest(self)",
            "super().run(result); super().run(result)",
        ):
            with self.subTest(run_body=body):
                report = self.fixture(f'''
                    class Cases(unittest.TestCase):
                        def run(self, result): {body}
                        def test_one(self): pass
                ''')
                self.assertFalse(report["passed"])
                self.assertEqual(report["returncode"], 1)
                self.assertFalse(report["finished"]["successful"])

    def test_real_missing_import_records_error_diagnostic(self) -> None:
        report = self.fixture("import deliberately_absent_fixture_requirement\n")
        self.assertFalse(report["passed"])
        self.assertEqual(report["counts"], {"error": 1})
        self.assertEqual(report["protocol_errors"], [])
        self.assertEqual([origin["kind"] for origin in report["origins"].values()], ["loader_error"])

    def test_module_without_source_filename_does_not_execute(self) -> None:
        report = self.fixture('''
            del __file__
            class Cases(unittest.TestCase):
                def test_one(self): pass
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual(report["executed_ids"], [])
        self.assertTrue(any("test origin" in error for error in report["protocol_errors"]))

    def test_nonfile_or_missing_module_origin_does_not_execute(self) -> None:
        for origin in ("str(Path(__file__).parent)", "__file__ + '.missing'"):
            with self.subTest(origin=origin):
                report = self.fixture(f'''
                    from pathlib import Path
                    __file__ = {origin}
                    class Cases(unittest.TestCase):
                        def test_one(self): pass
                ''')
                self.assertFalse(report["passed"])
                self.assertEqual(report["executed_ids"], [])

    def test_ambient_same_named_test_module_cannot_qualify(self) -> None:
        module = "ambient_reporter_fixture"
        original_path = list(sys.path)
        sys.modules.pop(module, None)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "captured"
            ambient = base / "ambient"
            root.mkdir()
            ambient.mkdir()
            (ambient / (module + ".py")).write_text(
                "import unittest\nclass Cases(unittest.TestCase):\n"
                "    def test_one(self): pass\n", encoding="utf-8",
            )
            journal = base / "events.jsonl"
            sys.path.insert(0, str(ambient))
            try:
                code = run_unittest(root, [module], journal)
                report = summarize(read_events(journal), returncode=code)
            finally:
                sys.modules.pop(module, None)
                sys.path[:] = original_path
            self.assertFalse(report["passed"])
            self.assertEqual(report["executed_ids"], [])
            self.assertEqual(len(report["discovered_ids"]), 1)
            self.assertTrue(any("test origin" in error for error in report["protocol_errors"]))

    def test_local_subclass_cannot_hide_inherited_ambient_test_or_fixture(self) -> None:
        module = "ambient_reporter_base"
        for role in ("test_one", "run", "setUp", "tearDown", "setUpClass", "tearDownClass"):
            with self.subTest(role=role), tempfile.TemporaryDirectory() as directory:
                ambient = Path(directory)
                decoration = "    @classmethod\n" if role in {"setUpClass", "tearDownClass"} else ""
                parameters = "self, result" if role == "run" else "self"
                body = "return super().run(result)" if role == "run" else "pass"
                (ambient / (module + ".py")).write_text(
                    "import unittest\nclass Ambient(unittest.TestCase):\n"
                    + decoration + f"    def {role}({parameters}): {body}\n",
                    encoding="utf-8",
                )
                original_path = list(sys.path)
                sys.path.insert(0, str(ambient))
                local_test = "pass" if role == "test_one" else "def test_one(self): pass"
                try:
                    report = self.fixture(f'''
                        import {module} as ambient
                        class Cases(ambient.Ambient):
                            {local_test}
                    ''')
                finally:
                    sys.modules.pop(module, None)
                    sys.path[:] = original_path
                self.assertFalse(report["passed"])
                self.assertEqual(report["executed_ids"], [])
                self.assertEqual(len(report["discovered_ids"]), 1)
                self.assertTrue(any("test origin" in error for error in report["protocol_errors"]))

    def test_local_test_cannot_hide_ambient_decorator_code(self) -> None:
        module = "ambient_reporter_decorator"
        with tempfile.TemporaryDirectory() as directory:
            ambient = Path(directory)
            (ambient / (module + ".py")).write_text(textwrap.dedent('''
                from functools import wraps
                def decorate(function):
                    @wraps(function)
                    def wrapper(*args, **kwargs): return function(*args, **kwargs)
                    return wrapper
            '''), encoding="utf-8")
            original_path = list(sys.path)
            sys.path.insert(0, str(ambient))
            try:
                report = self.fixture(f'''
                    import {module} as ambient
                    class Cases(unittest.TestCase):
                        @ambient.decorate
                        def test_one(self): pass
                ''')
            finally:
                sys.modules.pop(module, None)
                sys.path[:] = original_path
            self.assertFalse(report["passed"])
            self.assertEqual(report["executed_ids"], [])

    def test_captured_function_test_case_runs_with_captured_fixtures(self) -> None:
        report = self.fixture('''
            calls = []
            def set_up(): calls.append("setup")
            def test_function(): assert calls == ["setup"]
            def tear_down(): calls.append("teardown")
            def load_tests(loader, tests, pattern):
                return unittest.TestSuite([
                    unittest.FunctionTestCase(test_function, setUp=set_up, tearDown=tear_down),
                ])
        ''')
        self.assertTrue(report["passed"], report)
        origin = next(iter(report["origins"].values()))
        self.assertEqual(origin["callables"]["test"], ["tests/reporter_test_fixture.py"])
        self.assertEqual(origin["callables"]["_setUpFunc"], ["tests/reporter_test_fixture.py"])
        self.assertEqual(origin["callables"]["_tearDownFunc"], ["tests/reporter_test_fixture.py"])

    def test_function_case_and_module_fixture_cannot_import_ambient_callable(self) -> None:
        module = "ambient_reporter_operation"
        sources = (
            f'''
                import {module} as ambient
                def load_tests(loader, tests, pattern):
                    return unittest.TestSuite([unittest.FunctionTestCase(ambient.operation)])
            ''',
            f'''
                import {module} as ambient
                def test_function(): pass
                def load_tests(loader, tests, pattern):
                    return unittest.TestSuite([
                        unittest.FunctionTestCase(test_function, setUp=ambient.operation),
                    ])
            ''',
            f'''
                import {module} as ambient
                setUpModule = ambient.operation
                class Cases(unittest.TestCase):
                    def test_one(self): pass
            ''',
            f'''
                import {module} as ambient
                tearDownModule = ambient.operation
                class Cases(unittest.TestCase):
                    def test_one(self): pass
            ''',
        )
        with tempfile.TemporaryDirectory() as directory:
            ambient = Path(directory)
            (ambient / (module + ".py")).write_text("def operation(): pass\n", encoding="utf-8")
            original_path = list(sys.path)
            sys.path.insert(0, str(ambient))
            try:
                for source in sources:
                    with self.subTest(source=source):
                        report = self.fixture(source)
                        self.assertFalse(report["passed"])
                        self.assertEqual(report["executed_ids"], [])
            finally:
                sys.modules.pop(module, None)
                sys.path[:] = original_path

    def test_real_subtest_failures_and_skips_preserve_parent(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                def test_subtests(self):
                    with self.subTest(x="passed"): pass
                    with self.subTest(x="failed"): self.fail("assertion")
                    with self.subTest(x="error"): raise ValueError("error")
                    with self.subTest(x="skipped"): self.skipTest("unavailable")
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual([row["outcome"] for row in report["subtests"]], [
            "passed", "failed", "error", "skipped",
        ])
        self.assertEqual(report["counts"], {"error": 1})
        self.assertEqual(report["missing_ids"], [])
        self.assertEqual(report["protocol_errors"], [])

    def test_real_setup_class_error_leaves_discovered_cases_missing(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                @classmethod
                def setUpClass(cls): raise ValueError("setup unavailable")
                def test_one(self): pass
                def test_two(self): pass
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual(report["executed_ids"], [])
        self.assertEqual(report["missing_ids"], report["discovered_ids"])
        self.assertEqual(report["fixtures"][0]["outcome"], "error")

    def test_real_setup_module_error_and_skip_cannot_pass(self) -> None:
        for statement, outcome in (
            ('raise ValueError("module setup")', "error"),
            ('raise unittest.SkipTest("module absent")', "skipped"),
        ):
            with self.subTest(outcome=outcome):
                report = self.fixture(f'''
                    def setUpModule(): {statement}
                    class Cases(unittest.TestCase):
                        def test_one(self): pass
                ''')
                self.assertFalse(report["passed"])
                self.assertEqual(report["fixtures"][0]["outcome"], outcome)
                self.assertEqual(len(report["missing_ids"]), 1)

    def test_real_teardown_class_error_cannot_hide_behind_pass(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                @classmethod
                def tearDownClass(cls): raise ValueError("teardown error")
                def test_one(self): pass
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual(report["counts"], {"passed": 1})
        self.assertEqual(report["fixtures"][0]["outcome"], "error")
        self.assertEqual(report["missing_ids"], [])

    def test_multiple_errors_retain_details_with_one_terminal(self) -> None:
        report = self.fixture('''
            class Cases(unittest.TestCase):
                def tearDown(self): raise ValueError("teardown error")
                def test_one(self): self.fail("assertion")
        ''')
        self.assertFalse(report["passed"])
        self.assertEqual(report["counts"], {"error": 1})
        self.assertEqual([row["outcome"] for row in report["outcome_rows"][0]["details"]], ["failed", "error"])

    def test_empty_and_duplicate_real_discovery_never_execute(self) -> None:
        empty = self.fixture("CONSTANT = 1\n")
        self.assertFalse(empty["passed"])
        self.assertEqual(empty["executed_ids"], [])
        duplicated = self.fixture('''
            class Cases(unittest.TestCase):
                def test_one(self): pass
        ''', duplicate=True)
        self.assertFalse(duplicated["passed"])
        self.assertEqual(duplicated["executed_ids"], [])

    def test_existing_journal_is_not_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            journal = root / "events.jsonl"
            journal.write_text("original failed attempt\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                run_unittest(root, ["missing_fixture"], journal)
            self.assertEqual(journal.read_text(encoding="utf-8"), "original failed attempt\n")


if __name__ == "__main__":
    unittest.main()
