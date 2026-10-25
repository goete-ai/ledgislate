"""Task 19.05: the documentation advertises only what is delivered.

Every check here has a negative control that feeds it a deliberately wrong
input and must see it refused:

- every `ledgislate` command, subcommand and option the documentation shows
  is implemented, including multi-line commands and the command table;
- no stale "proposed"/"not delivered yet" label sits on delivered behaviour,
  reserved configuration tables are labelled reserved, and no universal
  platform guarantee is claimed;
- the rule grammar, retention operations, reset options and batch request
  fields agree with their parsers and across files; the example requests parse
  with the real request parser; local links resolve;
- every documented invariant has a maintained owner: cited tasks are
  catalogued, every test module is named by a document, every named module
  exists, and the requirement crosswalk has no missing owner.
"""

import glob
import json
import os
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]

from ledgislate.cli import _SUBCOMMANDS
from ledgislate.cli.commands import COMMANDS
from ledgislate.domain.coverage import FALLBACKS, _TOP
from ledgislate.domain.retention import OPERATIONS
from ledgislate.services.batches import _FIELDS, parse_request
from test_requirement_crosswalk import crosswalk_problems, requirements

BOOTSTRAP = {"help", "version", "capabilities"}
GUIDES = ("README.md", "examples/README.md", "tools/README.md")
# Stale labels that once sat on behaviour that has since been delivered.
STALE = ("not delivered yet", "proposed ledger operations", "Proposed core command families",
         "Proposed Python use", "Proposed operations are", "Proposed CLI",
         "Proposed production packages", "remain planned work", "nonexistent production API",
         "Proposed precedence")
OVERCLAIMS = ("on all platforms", "on every platform", "on any platform", "cross-platform",
              "Windows is supported", "works on Windows")
INTERPRETED = {"schema", "inputs", "input_sets", "coverage", "retention", "catalogue",
               "rules", "evidence"}


def documents():
    return {path: (ROOT / path).read_text(encoding="utf-8")
            for path in sorted([os.path.relpath(p, ROOT) for p in glob.glob(str(ROOT / "doc" /
                                                                                 "*.md"))]
                               + list(GUIDES))}


def cli_options():
    source = "".join(Path(p).read_text() for p in glob.glob(str(ROOT / "src/ledgislate/cli/*.py")))
    return set(re.findall(r'"(--[a-z][a-z0-9-]*)"', source))


def command_lines(text):
    """Each `ledgislate ...` invocation, with continued lines joined, before `--`."""
    joined = re.sub(r"\\\n\s*", " ", text)
    for line in joined.splitlines():
        start = line.find("ledgislate ")
        if start >= 0:
            yield line[start:].split(" -- ", 1)[0]


def command_problems(docs):
    options, problems = cli_options(), []
    for path, text in docs.items():
        for line in command_lines(text):
            words = re.findall(r"[^\s`\"')|]+", line)
            command = words[1] if len(words) > 1 else ""
            if not re.fullmatch(r"[a-z][a-z-]*", command):
                continue
            if command not in COMMANDS and command not in BOOTSTRAP:
                problems.append(f"{path}: unknown command {command!r}")
                continue
            if command in _SUBCOMMANDS and len(words) > 2 and re.fullmatch(r"[a-z][a-z-]*",
                                                                           words[2]):
                if words[2] not in _SUBCOMMANDS[command]:
                    problems.append(f"{path}: unknown subcommand {command} {words[2]}")
            for option in re.findall(r"(?<![\w-])(--[a-z][a-z0-9-]*)", line):
                if option not in options:
                    problems.append(f"{path}: unknown option {option} in {line[:60]!r}")
    return problems


def table_problems(text):
    """The command table in cli.md names only implemented commands and subcommands."""
    problems = []
    if "## Command families" in text:
        text = text.split("## Command families", 1)[1].split("\n## ", 1)[0]
    for cell in re.findall(r"^\| ((?:`[^`]+`(?: / )?)+) \|", text, re.M):
        for entry in re.findall(r"`([^`]+)`", cell):
            words = entry.split()
            if words[0] not in COMMANDS:
                problems.append(f"unknown command {words[0]!r} in the command table")
                continue
            for sub in re.split(r"[/|]", words[1]) if len(words) > 1 and words[1] != "..." else ():
                if words[0] in _SUBCOMMANDS and sub not in _SUBCOMMANDS[words[0]] and not (
                        words[0] == "action"):
                    problems.append(f"unknown subcommand {words[0]} {sub} in the command table")
    return problems


def label_problems(docs):
    problems = []
    for path, text in docs.items():
        for phrase in STALE:
            if phrase in text:
                problems.append(f"{path}: stale label {phrase!r}")
        lowered = text.lower()
        for phrase in OVERCLAIMS:
            if phrase.lower() in lowered:
                problems.append(f"{path}: universal platform claim {phrase!r}")
    return problems


def ownership_problems(docs, tests, tasks):
    text = "\n".join(docs.values())
    problems = [f"test module {m} is named by no document" for m in sorted(tests) if m not in text]
    named = set(re.findall(r"(?<![/\w])(test_[a-z0-9_]+)\.py\b", text))
    problems += [f"a document names missing module {m}" for m in sorted(named - set(tests))]
    cited = set(re.findall(r"\((\d\d\.\d\d|G\d\d\.\d)\)", text))
    problems += [f"a document cites uncatalogued task {t}" for t in sorted(cited - set(tasks))]
    return problems


def snapshot_problems(example):
    """Fields of a snapshot example that the real snapshot types do not have."""
    import dataclasses
    from ledgislate.api import v1
    names = lambda kind: {f.name for f in dataclasses.fields(kind)}  # noqa: E731
    problems = [f"snapshot.{k}" for k in example if k not in names(v1.Snapshot)]
    problems += [f"snapshot.candidate.{k}" for k in example.get("candidate", {})
                 if k not in names(v1.CandidateHandle)]
    problems += [f"snapshot.gates[].{k}" for gate in example.get("gates", []) for k in gate
                 if k not in names(v1.GateSnapshot)]
    return problems


def real_codes():
    source = "".join(Path(p).read_text() for p in glob.glob(str(ROOT / "src/ledgislate/**/*.py"),
                                                          recursive=True))
    return set(re.findall(r'^\s+code = "([a-z_]+)"', source, re.M))


def python_problems(docs):
    """Documented Python that does not parse or imports a name the package lacks."""
    import ast
    import importlib
    problems = []
    for path, text in docs.items():
        for block in re.findall(r"```python\n(.*?)```", text, re.S):
            try:
                tree = ast.parse(block)
            except SyntaxError as error:
                problems.append(f"{path}: {error}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
                        "ledgislate"):
                    try:
                        module = importlib.import_module(node.module)
                    except ImportError:
                        problems.append(f"{path}: no module {node.module}")
                        continue
                    problems += [f"{path}: {node.module} has no {a.name}"
                                 for a in node.names if not hasattr(module, a.name)]
    return problems


def catalogued():
    from tools.validate_bundle import catalogue
    return set(catalogue(ROOT / "TASKS.md")[0])


def test_modules():
    return {Path(p).stem for p in glob.glob(str(ROOT / "tests" / "test_*.py"))}


class Commands(unittest.TestCase):
    def test_every_documented_command_subcommand_and_option_exists(self):
        self.assertEqual(command_problems(documents()), [])
        self.assertEqual(table_problems(documents()["doc/cli.md"]), [])

    def test_negative_controls(self):
        wrong = {"doc/x.md": "```sh\nledgislate capture --file X\nledgislate hooks remove\n"
                             "ledgislate reset --gate g \\\n  --dry-rnu\n```"}
        found = command_problems(wrong)
        self.assertEqual(len(found), 3, found)
        self.assertTrue(table_problems("| `capture` | x |\n| `hooks install/remove` | y |"))


class Labels(unittest.TestCase):
    def test_no_stale_labels_or_platform_overclaims(self):
        self.assertEqual(label_problems(documents()), [])

    def test_reserved_configuration_tables_are_labelled_reserved(self):
        text = documents()["doc/configuration.md"]
        paragraph = next(p for p in text.split("\n\n") if "**reserved**" in p)
        for table in sorted(_TOP - INTERPRETED):
            self.assertIn(f"`[{table}]`", paragraph, table)

    def test_negative_controls(self):
        self.assertEqual(len(label_problems({"doc/x.md": "# Proposed CLI\nRuns on all platforms."})),
                         2)


class Agreement(unittest.TestCase):
    def test_rule_grammar_and_retention_operations_match_their_parsers(self):
        docs = documents()
        rules = docs["doc/rule-language.md"] + docs["doc/configuration.md"]
        for form in ("literal", "prefix", "glob", "literal_base64"):
            self.assertIn(f"`{form}`", rules, form)
        allowed = "\n".join(docs.values())
        for value in FALLBACKS:
            self.assertIn(value, allowed, value)
        for value in re.findall(r'unknown_changes = "([a-z-]+)"', allowed):
            self.assertIn(value, FALLBACKS)
        retention = docs["doc/retention.md"]
        for operation in OPERATIONS:
            self.assertIn(operation, retention, operation)
        for value in re.findall(r'operation = "([a-z-]+)"', allowed):
            self.assertIn(value, OPERATIONS)

    def test_reset_options_agree_across_files(self):
        source = (ROOT / "src/ledgislate/cli/commands.py").read_text()
        block = source[source.index("    # reset\n"):]
        block = block[:block.index("args = parser.parse_args(argv)")]
        options = set(re.findall(r'"(--[a-z-]+)"', block)) | {"--qualification", "--repository"}
        docs = documents()
        for option in options:
            self.assertIn(option, docs["doc/reset.md"] + docs["doc/cli.md"], option)
        for field in sorted((_FIELDS["reset"][0] | _FIELDS["reset"][1]) - {"op"}):
            self.assertIn(f"`{field}`", docs["doc/scripting.md"], field)

    def test_batch_request_fields_agree_with_the_parser(self):
        scripting = documents()["doc/scripting.md"]
        for kind in ("request", "reset", "record", "finish"):
            required, optional = _FIELDS[kind]
            for field in sorted((required | optional) - {"op"}):
                self.assertIn(f"`{field}`", scripting, f"{kind}.{field}")
        for field in ("candidate_id", "candidate_epoch", "policy_revision", "policy_epoch",
                      "population_revision", "gates"):
            self.assertIn(f"`{field}`", scripting, field)

    def test_example_requests_parse_with_the_real_parser(self):
        request = (ROOT / "examples" / "reset-request.json").read_bytes()
        parsed = parse_request(request)
        self.assertEqual(parsed.request_id, json.loads(request)["request_id"])

    def test_documented_requests_parse_with_the_real_parser(self):
        blocks = [b for text in documents().values()
                  for b in re.findall(r"```json\n(.*?)```", text, re.S) if '"operations"' in b]
        self.assertTrue(blocks)
        for block in blocks:
            parse_request(block.encode("utf-8"))

    def test_the_snapshot_example_names_only_real_snapshot_fields(self):
        self.assertEqual(snapshot_problems(json.loads(
            (ROOT / "examples" / "snapshot.json").read_text())), [])
        self.assertTrue(snapshot_problems({"qualification_id": "q", "gates": [{"gate_id": "g"}]}))

    def test_documented_error_codes_are_exactly_the_real_codes(self):
        text = documents()["doc/api.md"]
        section = text.split("## Errors and results", 1)[1].split("\n## ", 1)[0]
        listing = section.split("one typed code:", 1)[1].split(". The", 1)[0]
        documented = set(re.findall(r"`([a-z_]+)`", listing))
        self.assertEqual(documented, real_codes())
        self.assertNotIn("stale_revision", real_codes())  # Negative control: never a code.

    def test_documented_python_parses_and_imports_real_names(self):
        self.assertEqual(python_problems(documents()), [])
        wrong = {"doc/x.md": "```python\nfrom ledgislate.api.v1 import Ledger, Session\n"
                             "from ledgislate.api.v2 import Ledger\n```"}
        self.assertEqual(len(python_problems(wrong)), 2)

    def test_local_links_resolve(self):
        from tools.architecture.links import check_links
        self.assertTrue(check_links(ROOT)["ok"])

    def test_negative_controls(self):
        self.assertNotIn("silently-ignore", FALLBACKS)
        with self.assertRaises(Exception):
            parse_request(json.dumps({"schema": 1, "request_id": "r", "expected": {},
                                      "operations": [{"op": "reset", "gate": "x"}]}).encode())


class Owners(unittest.TestCase):
    def test_every_documented_invariant_has_a_maintained_owner(self):
        self.assertEqual(ownership_problems(documents(), test_modules(), catalogued()), [])
        self.assertEqual(crosswalk_problems(requirements()), [])

    def test_missing_owner_negative_controls(self):
        docs, tests, tasks = documents(), test_modules(), catalogued()
        self.assertTrue(ownership_problems(docs, tests | {"test_unowned_module"}, tasks))
        self.assertTrue(ownership_problems({**docs, "doc/x.md": "See test_missing_thing.py."},
                                           tests, tasks))
        self.assertTrue(ownership_problems({**docs, "doc/x.md": "Done in task (99.99)."},
                                           tests, tasks))
        rows = requirements()
        rows["R10"] = {**rows["R10"], "test_references": [
            r for r in rows["R10"]["test_references"] if not r["scope"].startswith("Integrated:")]}
        self.assertIn("R10 has no integrated witness", crosswalk_problems(rows))
        rows = requirements()
        rows["R02"] = {**rows["R02"], "verification_tasks": []}
        self.assertIn("R02 has no implementation or verification owner", crosswalk_problems(rows))
        # The requirement checker refuses an unresolved test and a drifted document row.
        from tools.architecture import requirements as checker
        with self.assertRaises(ValueError):
            checker._test_reference(ROOT, {"id": "tests/test_bundle.py::Nope.test_missing",
                                           "scope": "x"}, "R01")
        data = json.loads((ROOT / "spec/requirements.json").read_text())["requirements"]
        data[0] = {**data[0], "planned_verification": "drifted"}
        with self.assertRaises(ValueError):
            checker._check_document(ROOT, data)


if __name__ == "__main__":
    unittest.main()
