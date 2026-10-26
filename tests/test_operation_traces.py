"""Task 19.01: deterministic operation traces against an independent reference model.

Every trace drives the production CLI in process (`ledgislate.wiring.main`)
against a real Git repository and state root. Its operations are:

- recorded results: passed and failed;
- manual resets, of one gate and of all gates;
- refreshes after edits classified as source, unit, integration, irrelevant
  documentation and unclassified, including exact reverts and a refresh with
  no change;
- policy revisions (a recertifying input-contract change and its revert);
- late results across a reset barrier, and results from tickets started on
  an earlier candidate;
- action preparation, verification, observation of the real commit and
  finalization; a finalized case refuses every later write;
- retention deletion of clearing evidence;
- interrupted publications at three storage checkpoints, then `recover` and
  an exact retry.

After every step, each gate's satisfaction, applicability and readiness,
the exit status and the expected refusals are compared with `Model`. That is
plain bookkeeping of file versions, epochs, contracts and result snapshots,
and it imports nothing from the product.

The corpus is every trace of up to two operations over the full alphabet,
every trace of three over a core alphabet, and seeded long traces. The
negative controls mutate production (four seams) and then the model (three
rules), and each must be caught by the same corpus. Seeds, operations and
qualification IDs are retained as JSON in `LEDGISLATE_TRACE_DIR` when it is
set, and otherwise in the test's temporary directory. Failures name the seed
and step.
"""

import contextlib
import io
import itertools
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from ledgislate.wiring import main
from test_cli_workspace import GATES, POLICY

TRACE_DIR = os.environ.get("LEDGISLATE_TRACE_DIR")
SEEDS = (11, 1901, 20261018)
STEPS = 60

GATE_IDS = {"U": "test/unit", "I": "test/integration", "R": "review/diff"}
FILES = {"source": "src/app.py", "unit": "test/unit/t.py",
         "integration": "test/integration/t.py", "doc": "doc/a.md", "unknown": "misc/new.txt"}
# Declared inputs, written independently of the policy parser: unit and
# integration read source plus their own directory; documentation is
# irrelevant; misc/ is classified nowhere. review/diff reads the whole candidate.
INPUTS = {"U": ("source", "unit"), "I": ("source", "integration")}
NARROWED = GATES.replace('"sets":["source","shared","unit"]', '"sets":["source","unit"]')

ALPHABET = (
    "pass:U", "pass:I", "pass:R", "fail:U", "reset:U", "reset:all",
    "edit:source", "edit:unit", "edit:integration", "edit:doc", "edit:unknown",
    "refresh", "late:U", "ticket:U:unknown", "ticket:I:unit", "policy",
    "prepare", "verify", "observe", "finalize", "retain:U",
    "crash:U:intent:before:file-sync", "crash:I:root:before:file-sync",
    "crash:R:root:after:publish")
CORE = ("pass:U", "reset:U", "edit:unit", "edit:integration", "edit:unknown", "refresh")
ALL_PASSED = ("pass:U", "pass:I", "pass:R")


class Model:
    """Independent bookkeeping: versions, epochs, contracts and result snapshots."""

    def __init__(self):
        self.files = {name: 0 for name in FILES}
        self.files["unknown"] = None  # Absent until created.
        self.candidate = dict(self.files)
        self.flag = False             # Unclassified change at the last refresh.
        self.epoch = {g: 0 for g in GATE_IDS}
        self.result = {g: None for g in GATE_IDS}
        self.contract = 0             # Unit's input contract revision (0 or 1).
        self.prepared = None
        self.observed = None          # observed or observed-unqualified, once.
        self.closed = False           # Finalized: every later write is refused.
        self.serial = 0

    def record(self, gate, outcome, snapshot=None, epoch=None, contract=None):
        self.serial += 1
        self.result[gate] = {"outcome": outcome, "snapshot": dict(snapshot or self.candidate),
                             "epoch": self.epoch[gate] if epoch is None else epoch,
                             "contract": self.contract if contract is None else contract,
                             "available": True, "serial": self.serial}

    def reset(self, gates):
        for gate in gates:
            self.epoch[gate] += 1
            self.result[gate] = None

    def edit(self, name):
        if name == "unknown":
            self.files[name] = None if self.files[name] else 1
        else:
            self.files[name] = 1 - self.files[name]
        self.refresh()

    def refresh(self):
        before, self.candidate = self.candidate, dict(self.files)
        self.flag = before["unknown"] != self.candidate["unknown"]

    def applicability(self, gate):
        result = self.result[gate]
        if result is None:
            return "missing"
        if result["epoch"] != self.epoch[gate]:
            return "missing"
        if not result["available"]:
            return "unavailable"
        if gate == "U" and result["contract"] != self.contract:
            return "stale"
        if self.flag:
            return "unknown"  # Every gate here is required.
        then, now = result["snapshot"], self.candidate
        if gate == "R":
            return "current" if then == now else "stale"
        if any(then[name] != now[name] for name in INPUTS[gate]):
            return "stale"
        return "unknown" if then["unknown"] != now["unknown"] else "current"

    def expected(self):
        gates = {}
        for gate in GATE_IDS:
            applicability = self.applicability(gate)
            outcome = self.result[gate]["outcome"] if self.result[gate] else None
            passed = applicability == "current" and outcome == "passed"
            gates[GATE_IDS[gate]] = ("passed" if passed else "unsatisfied", applicability)
        return gates

    def ready(self):
        return all(s == "passed" for s, _ in self.expected().values())

    def selections(self):
        return {g: (r["serial"] if r else None, self.epoch[g]) for g, r in self.result.items()}


class Mismatch(AssertionError):
    pass


class Trace:
    """One production run: a restored repository and state root, driven in process."""

    def __init__(self, fixture, label):
        self.fixture, self.label = fixture, label
        self.repo, self.state = fixture.repo, fixture.state
        self.requests = itertools.count(1)
        self.model = Model()
        self.case = None

    # -- production --------------------------------------------------------

    def cli(self, *argv, expect=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*argv, "--state-root", str(self.state), "--json"])
        text = out.getvalue() or err.getvalue()
        envelope = json.loads(text) if text.strip() else None
        if expect is not None and status not in (expect if isinstance(expect, tuple) else (expect,)):
            raise Mismatch(f"{self.label}: {argv[0]} exited {status}, expected {expect}: {text}")
        return status, envelope

    def here(self):
        """The case by ID: commands that capture nothing need no repository discovery."""
        return ("--qualification", self.fixture.case)

    def live(self):
        return ("--repository", str(self.repo))

    def request(self):
        return f"{self.label}-{next(self.requests)}"

    def write(self, name):
        path, version = self.repo / FILES[name], self.model.files[name]
        if version is None:
            path.unlink()
            self.fixture.git("rm", "--cached", "--quiet", FILES[name])
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{name} version {version}\n")
            self.fixture.git("add", FILES[name])

    def refresh(self):
        self.cli("refresh", *self.live(), "--request-id", self.request(), expect=0)

    def done(self, gate, outcome="passed", request=None):
        argv = (("done",) if outcome == "passed" else ("record", "--outcome", outcome))
        return self.cli(*argv, *self.here(), "--gate", GATE_IDS[gate], "--message",
                        f"{outcome} {gate}", "--request-id", request or self.request())

    def capture_of(self, gate):
        rows = self.cli("evidence", *self.here(), expect=0)[1]["result"]["evidence"]
        current = [r for r in rows if r["gate"] == GATE_IDS[gate]
                   and r["availability"] != "deleted_by_policy"]
        return current[-1]["capture"]

    # -- operations ----------------------------------------------------------

    def apply(self, op):
        m = self.model
        kind, _, rest = op.partition(":")
        if m.closed:
            return self.refused_after_close(kind, rest)
        if kind in ("pass", "fail"):
            self.done(rest, "passed" if kind == "pass" else "failed")[0]
            m.record(rest, "passed" if kind == "pass" else "failed")
        elif kind == "reset":
            gates = tuple(GATE_IDS) if rest == "all" else (rest,)
            target = ("--all",) if rest == "all" else ("--gate", GATE_IDS[rest])
            self.cli("reset", *self.here(), *target, "--reason", op,
                     "--request-id", self.request(), expect=0)
            m.reset(gates)
        elif kind == "edit":
            m.files[rest] = (None if m.files[rest] else 1) if rest == "unknown" \
                else 1 - m.files[rest]
            self.write(rest)
            self.refresh()
            m.refresh()
        elif kind == "refresh":
            self.refresh()
            m.refresh()
        elif kind == "late":
            ticket = self.cli("attempt", "start", *self.here(), "--gate", GATE_IDS[rest],
                              "--request-id", self.request(), expect=0)[1]["result"]["ticket"]
            self.cli("reset", *self.here(), "--gate", GATE_IDS[rest], "--reason", "barrier",
                     "--request-id", self.request(), expect=0)
            m.reset((rest,))
            self.cli("attempt", "finish", *self.here(), "--ticket", ticket, "--outcome",
                     "passed", "--message", "late", "--request-id", self.request(), expect=0)
        elif kind == "ticket":
            gate, name = rest.split(":")
            snapshot, epoch, contract = dict(m.candidate), m.epoch[gate], m.contract
            ticket = self.cli("attempt", "start", *self.here(), "--gate", GATE_IDS[gate],
                              "--request-id", self.request(), expect=0)[1]["result"]["ticket"]
            self.apply(f"edit:{name}")
            self.cli("attempt", "finish", *self.here(), "--ticket", ticket, "--outcome",
                     "passed", "--message", "earlier candidate",
                     "--request-id", self.request(), expect=0)
            m.record(gate, "passed", snapshot, epoch, contract)
        elif kind == "policy":
            m.contract = 1 - m.contract
            (self.state / "GATES.md").write_text(NARROWED if m.contract else GATES)
            dry = self.cli("policy", "refresh", *self.here(), "--reason", "trace",
                           "--dry-run", expect=0)[1]["result"]
            self.cli("policy", "refresh", *self.here(), "--reason", "trace",
                     "--expect-revision", str(dry["expected_revision"]),
                     "--expect-policy", dry["expected_policy"],
                     "--request-id", self.request(), expect=0)
        elif kind == "prepare":
            ready = m.ready()
            status, envelope = self.cli("action", "prepare", *self.live(), "--action",
                                        self.request(), "--commit-args", '["-m","x"]',
                                        "--request-id", self.request())
            if ready:
                self.expect(status == 0, f"prepare refused when ready: {envelope}")
                m.prepared = (envelope["result"]["action"], dict(m.files), m.selections())
            else:
                self.expect(status == 2 and envelope["error"]["code"] == "not_ready",
                            f"prepare accepted when not ready: {envelope}")
        elif kind == "observe":
            if m.prepared is None or m.observed is not None:
                return
            action, files, selections = m.prepared
            qualified = files == m.files and selections == m.selections()
            self.fixture.git("commit", "--quiet", "--allow-empty", "-m", "trace action")
            head = self.fixture.head()
            envelope = self.cli("action", "observe", *self.live(), "--action", action,
                                "--commit", head, expect=0)[1]["result"]
            m.observed = "observed" if qualified else "observed-unqualified"
            self.expect(envelope["state"] == m.observed,
                        f"observe expected {m.observed}: {envelope}")
        elif kind == "finalize":
            if m.observed is None:
                return
            status, envelope = self.cli("action", "finalize", *self.here(), "--action",
                                        m.prepared[0], "--request-id", self.request())
            if m.observed == "observed":
                self.expect(status == 0 and envelope["result"]["case_state"] ==
                            "closed_finalized", f"finalize refused: {envelope}")
                m.closed = True
            else:
                self.expect(status == 2 and envelope["error"]["code"] == "not_ready",
                            f"finalized an unqualified observation: {envelope}")
        elif kind == "verify":
            if m.prepared is None:
                return
            action, files, selections = m.prepared
            status, envelope = self.cli("action", "verify", *self.live(), "--action", action)
            valid = files == m.files and selections == m.selections()
            self.expect(status == (0 if valid else 1) and envelope["result"]["valid"] == valid,
                        f"verify expected valid={valid}: {envelope}")
        elif kind == "retain":
            result = m.result[rest]
            if result is None or not result["available"] or result["epoch"] != m.epoch[rest]:
                return
            self.cli("retention", "delete", "--capture", self.capture_of(rest), "--policy",
                     "trace", "--request-id", self.request(), expect=0)
            result["available"] = False
        elif kind == "crash":
            gate, point = rest.split(":", 1)
            request = self.request()
            self.crash(point, gate, request)
            self.cli("recover", expect=0)
            status, envelope = self.done(gate, request=request)
            self.expect(status in (0, 1) and envelope["publication"]["state"] in
                        ("published", "replayed"), f"retry after {point}: {envelope}")
            m.record(gate, "passed")
        else:
            raise AssertionError(f"unknown operation {op}")

    def refused_after_close(self, kind, rest):
        """A finalized case refuses every write; its recorded state is unchanged."""
        m, gate = self.model, rest.split(":")[0]
        if kind in ("pass", "fail", "crash", "late", "ticket"):
            status, envelope = self.done(gate, "passed" if kind != "fail" else "failed")
        elif kind == "reset":
            target = ("--all",) if rest == "all" else ("--gate", GATE_IDS[rest])
            status, envelope = self.cli("reset", *self.here(), *target, "--reason", "closed",
                                        "--request-id", self.request())
        elif kind in ("edit", "refresh"):
            if kind == "edit":
                m.files[rest] = (None if m.files[rest] else 1) if rest == "unknown" \
                    else 1 - m.files[rest]
                self.write(rest)
            status, envelope = self.cli("refresh", *self.live(), "--request-id", self.request())
        elif kind == "prepare":
            status, envelope = self.cli("action", "prepare", *self.live(), "--action",
                                        self.request(), "--request-id", self.request())
        elif kind == "policy":
            status, envelope = self.cli("policy", "refresh", *self.here(), "--reason", "closed",
                                        "--dry-run")
            if status == 0:  # A dry run reads; applying it must be refused.
                dry = envelope["result"]
                status, envelope = self.cli(
                    "policy", "refresh", *self.here(), "--reason", "closed",
                    "--expect-revision", str(dry["expected_revision"]),
                    "--expect-policy", dry["expected_policy"], "--request-id", self.request())
        else:
            return  # verify, observe, finalize and retain have nothing left to act on.
        self.expect(status == 2 and envelope["error"]["code"] in ("conflict", "invalid_request"),
                    f"{kind} was not refused after finalization: {envelope}")

    def crash(self, point, gate, request):
        from ledgislate.storage import cases

        real = cases.transact

        class Crash(Exception):
            pass

        def interrupted(*args, **kwargs):
            def checkpoint(name):
                if name == point:
                    raise Crash(name)
            return real(*args, **{**kwargs, "checkpoint": checkpoint})

        with mock.patch.object(cases, "transact", interrupted):
            status, envelope = self.done(gate, request=request)
        self.expect(status != 0, f"{point} did not interrupt the publication")

    # -- comparison ----------------------------------------------------------

    def expect(self, condition, message):
        if not condition:
            raise Mismatch(f"{self.label}: {message}")

    def observe(self):
        status, envelope = self.cli("check", *self.here(), expect=(0, 1))
        actual = {g["gate"]: (g["satisfied_by"], g["applicability"])
                  for g in envelope["result"]["gates"]}
        return status, actual

    def compare(self, step, op):
        status, actual = self.observe()
        expected = self.model.expected()
        self.expect(actual == expected,
                    f"step {step} ({op}): production {actual} != model {expected}")
        self.expect(status == (0 if self.model.ready() else 1),
                    f"step {step} ({op}): check exited {status}")


class TraceFixture(unittest.TestCase):
    """One template repository and state root, restored exactly for every trace."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="ledgislate traces ")
        base = Path(cls.temporary.name).resolve()
        cls.base, cls.repo, cls.state = base, base / "repo", base / "state"
        cls.env = {"PATH": os.environ["PATH"], "HOME": str(base), "LC_ALL": "C",
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                   "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
                   "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "maintenance.auto",
                   "GIT_CONFIG_VALUE_0": "false", "GIT_CONFIG_KEY_1": "gc.auto",
                   "GIT_CONFIG_VALUE_1": "0", "PYTHONDONTWRITEBYTECODE": "1"}
        cls.patcher = mock.patch.dict(os.environ, cls.env, clear=True)
        cls.patcher.start()
        cls.repo.mkdir()
        cls.git("init", "--quiet", "--initial-branch=main")
        for name, path in FILES.items():
            if name != "unknown":
                (cls.repo / path).parent.mkdir(parents=True, exist_ok=True)
                (cls.repo / path).write_text(f"{name} version 0\n")
        cls.git("add", ".")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assert main(["init", "--state-root", str(cls.state), "--json"]) == 0
        (cls.state / "GATES.md").write_text(GATES)
        (cls.state / "ledgislate.toml").write_text(POLICY)
        with contextlib.redirect_stdout(out):
            assert main(["begin", "--repository", str(cls.repo), "--profile", "commit",
                         "--request-id", "begin", "--state-root", str(cls.state),
                         "--json"]) == 0
        cls.case = json.loads(out.getvalue().splitlines()[-1])["result"]["qualification"]
        cls.template = base / "template"
        shutil.copytree(cls.repo, cls.template / "repo", symlinks=True)
        shutil.copytree(cls.state, cls.template / "state", symlinks=True)
        # A second template after every gate passed, so most traces skip the prefix.
        for gate in ALL_PASSED:
            with contextlib.redirect_stdout(out):
                assert main(["done", "--qualification", cls.case, "--gate",
                             GATE_IDS[gate.split(":")[1]], "--message", f"passed {gate[5:]}",
                             "--request-id", f"prefix-{gate}", "--state-root", str(cls.state),
                             "--json"]) == 0
        shutil.copytree(cls.state, cls.template / "passed", symlinks=True)
        shutil.rmtree(cls.state)
        shutil.copytree(cls.template / "state", cls.state, symlinks=True)
        cls.retained = Path(TRACE_DIR) if TRACE_DIR else base / "retained"
        cls.retained.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.patcher.stop()
        cls.temporary.cleanup()

    @classmethod
    def git(cls, *arguments):
        result = subprocess.run(["git", "-c", "commit.gpgSign=false", *arguments], cwd=cls.repo,
                                env=cls.env, capture_output=True)
        assert result.returncode == 0, result.stderr.decode()

    @classmethod
    def head(cls, check=True):
        result = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                                cwd=cls.repo, env=cls.env, capture_output=True, text=True)
        if check:
            assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    def restore(self, state="state"):
        # The repository keeps its own .git (registration binds its identity);
        # its files and index return to the template's exact bytes.
        template = self.template / "repo"
        for name, path in FILES.items():
            target, source = self.repo / path, template / path
            if source.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            elif target.exists():
                target.unlink()
        shutil.copyfile(template / ".git" / "index", self.repo / ".git" / "index")
        # Observed actions commit; the branch returns to unborn, as in the template.
        if self.head(check=False):
            self.git("update-ref", "-d", "refs/heads/main")
        shutil.rmtree(self.state)
        shutil.copytree(self.template / state, self.state, symlinks=True)
        from ledgislate.storage import cases
        cases._DECODED.clear()

    def run_trace(self, label, ops, *, model=Model):
        passed = ops[:len(ALL_PASSED)] == ALL_PASSED
        self.restore("passed" if passed else "state")
        trace = Trace(self, label)
        trace.model = model()
        if passed:  # Already recorded in the template; the model replays it.
            for op in ALL_PASSED:
                trace.model.record(op.split(":")[1], "passed")
            ops = ops[len(ALL_PASSED):]
        trace.compare(0, "start")
        for step, op in enumerate(ops, 1):
            trace.apply(op)
            trace.compare(step, op)
        return trace

    def retain(self, name, rows):
        path = self.retained / f"{name}.json"
        path.write_text(json.dumps({"qualification": self.case, "traces": rows}, indent=1))
        return path


def seeded(seed, steps=STEPS):
    rng = random.Random(seed)
    return tuple(rng.choice(ALPHABET) for _ in range(steps))


class OperationTraces(TraceFixture):
    def test_every_short_trace_matches_the_model(self):
        corpus = [ALL_PASSED + (op,) for op in ALPHABET]
        corpus += [ALL_PASSED + pair for pair in itertools.product(ALPHABET, repeat=2)]
        corpus += [tuple(t) for t in itertools.product(CORE, repeat=3)]
        rows = []
        for index, ops in enumerate(corpus):
            label = f"short{index}"
            rows.append({"label": label, "ops": list(ops)})
            with self.subTest(label=label, ops=ops):
                self.run_trace(label, ops)
        self.retain("short-traces", rows)
        self.assertEqual(len(corpus), len(ALPHABET) + len(ALPHABET) ** 2 + len(CORE) ** 3)

    def test_seeded_long_traces_match_the_model(self):
        rows = []
        for seed in SEEDS + tuple(int(s) for s in os.environ.get("LEDGISLATE_TRACE_SEEDS",
                                                                   "").split(",") if s):
            ops = seeded(seed)
            rows.append({"seed": seed, "ops": list(ops)})
            with self.subTest(seed=seed):
                self.run_trace(f"seed{seed}", ops)
        self.retain("seeded-traces", rows)

    def test_the_named_witnesses_hold(self):
        # The crosswalk's named behaviours, each as one explicit trace.
        witnesses = {
            "manual-some-reset": ALL_PASSED + ("reset:U",),
            "manual-all-reset": ALL_PASSED + ("reset:all",),
            "integration-only-edit-keeps-unit": ALL_PASSED + ("edit:integration",),
            "unit-only-edit-keeps-integration": ALL_PASSED + ("edit:unit",),
            "shared-source-edit-stales-both": ALL_PASSED + ("edit:source",),
            "irrelevant-doc-edit-keeps-tests": ALL_PASSED + ("edit:doc",),
            "unknown-input-is-unknown": ALL_PASSED + ("edit:unknown",),
            "unknown-survives-an-empty-refresh": ALL_PASSED + ("edit:unknown", "refresh"),
            "exact-revert-restores": ALL_PASSED + ("edit:unit", "edit:unit"),
            "epoch-barrier-refuses-late-result": ALL_PASSED + ("late:U",),
            "earlier-candidate-ticket": ALL_PASSED + ("ticket:U:unknown", "refresh"),
            "policy-recertifies-and-reverts": ALL_PASSED + ("policy", "policy"),
            "recertified-result-survives-refresh": ALL_PASSED + ("policy", "pass:U",
                                                                 "edit:integration"),
            "prepared-action-invalidated-by-reset": ALL_PASSED + ("prepare", "reset:U",
                                                                  "verify"),
            "observed-and-finalized-once": ALL_PASSED + ("prepare", "observe", "finalize",
                                                         "pass:U", "reset:all", "finalize"),
            "unqualified-observation-cannot-finalize": ALL_PASSED + (
                "prepare", "edit:unit", "observe", "finalize"),
            "deleted-clearing-evidence": ALL_PASSED + ("retain:U",),
            "interrupted-publication-recovers-once": ("crash:I:root:before:file-sync",),
        }
        for name, ops in witnesses.items():
            with self.subTest(witness=name):
                trace = self.run_trace(name, ops)
        expected = trace.model.expected()
        self.assertEqual(expected["test/integration"], ("passed", "current"))
        self.retain("witnesses", [{"name": k, "ops": list(v)} for k, v in witnesses.items()])


class BrokenReference(Model):
    """Base for deliberately wrong models; each must be caught by the corpus."""


class ResetKeepsResults(BrokenReference):
    def reset(self, gates):
        for gate in gates:
            self.epoch[gate] += 1
            if self.result[gate] is not None:
                self.result[gate]["epoch"] = self.epoch[gate]


class UnknownIsIrrelevant(BrokenReference):
    def applicability(self, gate):
        flag, self.flag = self.flag, False
        try:
            value = super().applicability(gate)
        finally:
            self.flag = flag
        return "current" if value == "unknown" else value


class IntegrationFeedsUnit(BrokenReference):
    def applicability(self, gate):
        value = super().applicability(gate)
        result = self.result[gate]
        if (gate == "U" and value == "current"
                and result["snapshot"]["integration"] != self.candidate["integration"]):
            return "stale"
        return value


class NegativeControls(TraceFixture):
    """Broken production and broken reference behaviour are each caught."""

    CORPUS = [ALL_PASSED + (op,) for op in ALPHABET] + [
        ALL_PASSED + ("edit:unknown", "refresh"), ALL_PASSED + ("ticket:U:unknown", "refresh")]

    def caught(self, label, **options):
        for index, ops in enumerate(self.CORPUS):
            try:
                self.run_trace(f"{label}{index}", ops, **options)
            except Mismatch as error:
                return str(error)
        return None

    def test_production_mutations_are_caught(self):
        from dataclasses import replace
        from ledgislate.cli import commands
        from ledgislate.domain.impact_index import SetIndex
        from ledgislate.services import invalidation
        build = SetIndex.build.__func__

        def every_path(cls, inventory, sets, *, budget=None):
            index = build(cls, inventory, sets, budget=budget)
            paths = frozenset(e.path for e in inventory.entries)
            return replace(index, members=tuple((n, paths) for n, _ in index.members),
                           included=tuple((n, paths) for n, _ in index.included))

        mutations = {
            # 19.01's own fix undone: unclassified paths stop being inputs.
            "unclassified-ignored": mock.patch.object(invalidation, "unclassified",
                                                      lambda path, policy: False),
            # Declared sets ignored: every path feeds every declared gate. Since
            # 30.02 the production service selects through its shared set index.
            "sets-ignored": mock.patch.object(SetIndex, "build", classmethod(every_path)),
            # A reset that changes nothing.
            "reset-ignored": mock.patch.object(
                commands, "apply_reset", lambda book, case_id, preview, **kw: book),
            # Projections never compared: everything recorded stays current.
            "contracts-ignored": mock.patch.object(
                invalidation, "gate_projections",
                lambda case, candidate, policy, context=(), **kw: tuple(
                    (g.id, g.projection) for g in case.qualification.gates)),
        }
        found = {}
        for name, patch in mutations.items():
            with self.subTest(mutation=name), patch:
                found[name] = self.caught(f"mut-{name}")
                self.assertIsNotNone(found[name], f"production mutation {name} went unnoticed")
        self.retain("production-mutations", [{"mutation": k, "caught": v}
                                             for k, v in found.items()])

    def test_reference_mutations_are_caught(self):
        found = {}
        for broken in (ResetKeepsResults, UnknownIsIrrelevant, IntegrationFeedsUnit):
            with self.subTest(model=broken.__name__):
                found[broken.__name__] = self.caught(f"ref-{broken.__name__}", model=broken)
                self.assertIsNotNone(found[broken.__name__],
                                     f"broken reference {broken.__name__} went unnoticed")
        self.retain("reference-mutations", [{"model": k, "caught": v}
                                            for k, v in found.items()])


if __name__ == "__main__":
    unittest.main()
