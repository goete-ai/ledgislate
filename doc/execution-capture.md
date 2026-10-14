# Process and output capture (task 10.02)

The explicit `FileLedger.run_candidate` operation supervises one process bound
to its original ticket and candidate. It retains separate stdout and stderr
attachments, process observations and the limits of those observations. It
does not create or select a qualifying result. Public run commands, environment
qualification and structured test-report interpretation are later members of
the execution sequence.

## Invocation and limits

```python
from threading import Event
from ledgislate.domain.executions import CapturePolicy, Command

cancellation = Event()
run = ledger.run_candidate(
    root, case_id, ticket_id,
    Command(("/usr/bin/python3", "-B", "check.py")),
    destination="/absolute/new-private-execution",
    capture_policy=CapturePolicy(
        timeout_ms=300_000,
        max_output_bytes=16_777_216,
        terminate_grace_ms=250,
        drain_timeout_ms=250,
    ),
    cancel=cancellation,
)
```

The displayed values are the defaults. The byte quota applies independently to
each stream. Zero bytes allows an empty stream and refuses any output byte.
Exactly reaching the quota is permitted if EOF follows; additional bytes make
the stream truncated. Millisecond limits must be positive integers, at most
2,147,483,647; the byte quota is a nonnegative integer, at most 1 TiB. The timeout
uses a monotonic clock. Wall-clock millisecond timestamps are observations for
the receipt, not the basis of timeout arithmetic.

The complete policy is included in the canonical invocation request. A retry
with different limits conflicts, as does a different command, destination or
input mode. An exact terminal retry returns its retained observation without
spawning or recapturing. The mutable cancellation event is a control signal;
its identity is not part of the request. An already set event prevents launch.
An unchanged call with no explicit capture policy also replays an existing
task-10.01 receipt as `not_captured`. Requesting a new policy for that historical
ticket conflicts; it requires a new ticket, not a retroactive upgrade of evidence.

## Supported process supervision

This capture implementation supports Linux with POSIX sessions, nonblocking
pipes, `waitid(WNOWAIT)` and a readable `/proc` process table. It requires the
default SIGCHLD disposition and exclusive ownership of its child's wait status;
another component must not reap that child. The prerequisites are checked before
a run is claimed. Other platforms are explicitly unsupported
for new captures; no equivalent process-tree cleanup is inferred from them.
An ancestor-mounted `/proc` is supported by verifying namespace identities and
translating its visible PID/group identifiers to the runner's local namespace.

The child starts in a fresh session and process group, with null stdin, exact
argv and only the command's declared environment. A selector drains both output
pipes in bounded chunks. Output is never accumulated in an unbounded in-memory
buffer. The leader's exit is observed without reaping it until group cleanup is
finished, preventing reuse of its PID while that group remains a signal target.

The runner notices remaining live group members after the leader exits,
including descendants that closed stdout and stderr. On timeout, cancellation,
capture failure or remaining group members, it sends TERM to the owned group,
continues draining for a bounded grace period, and sends KILL when necessary.
The direct child is reaped with a bounded wait. Remaining inherited pipes have
a separate bounded drain deadline and are closed with incomplete-EOF facts.
Cleanup labels record actions or failures; they do not certify that every
descendant finished.

Descendants that deliberately create another session or group are outside this
cooperative cleanup profile. Such a descendant may keep a pipe open, which the
drain deadline bounds, or close its pipes and become unobservable to the owned
group. Every run therefore retains `process_completeness="parent_only"`, even
when both streams reach EOF and no remaining group member is observed. This
runner is not an operating-system security sandbox.

On the main thread, scoped SIGINT/SIGTERM handlers request cancellation and
retain a signal consumed during process supervision. Process and stream
observations are frozen after supervision ends. A signal first received during
output finalization or terminal publication does not retroactively interrupt
the completed process or its captured bytes. The handler scope includes terminal
publication; repeated signals do not interrupt cleanup. The caller's exact
original handlers are restored afterward. Runs on another thread use an explicit `threading.Event`
for cancellation without changing process signal handlers. Handled cancellation
returns the durable interrupted observation. SIGKILL, fatal interpreter failure
or a storage failure preventing terminal publication can leave only the durable
running claim. Its outcome is unresolved and its ticket is never automatically
executed again.

## Observations and partial evidence

`ExecutionRun` records the claim and terminal times, process start and observed
parent-exit times, PID/group, actual return code, terminating signal, received
cancellation signal, controlling termination reason and cleanup action. A parent
that handles TERM and exits zero remains interrupted when the controlling cause
was cancellation or timeout. A nonzero ordinary exit is a finished process
observation, without implying qualification. An observed signal exit is
interrupted. Output loss or remaining background work yields an incomplete run.

Each `OutputCapture` identifies stdout or stderr and records:

- A capture ID and object digest when the retained prefix was durably published.
- The retained byte count and the number of bytes actually read from the pipe.
- Observed EOF, complete, truncated and interrupted flags, and an error detail.

Observed bytes do not estimate output that was never read or never produced.
Complete output requires EOF, exact retained bytes, and no loss, interruption
or storage error. Incomplete runs can preserve useful partial bytes. If quota
or write failure occurs, the sink tries to publish the exact prefix it wrote.
If syncing or publishing that prefix fails, it records no owned identity and
zero retained bytes, with the storage failure; it never fabricates evidence.
Separate attachments may share the same content-addressed blob when their bytes
are identical. Arbitrary binary output is preserved without UTF-8 decoding.

Capture metadata identifies the original request, ticket, candidate and epoch.
It stores completeness alongside those facts, so an incomplete prefix is not
presented as a complete output stream. New domain values reject contradictory
flags, missing identities, invented launch exit codes and signal/return-code
mismatches. Historical uncaptured records keep their original weaker claims.

## Measured duration (task 22.01)

`ExecutionRun.duration_ms` stores the monotonic elapsed wall time of a captured
process, from immediately before `Popen` through the first observed parent exit.
The difference of `time.monotonic_ns()` samples is rounded down to whole
milliseconds. It includes launch and parent-exit observation overhead; it excludes
source preparation, output finalization, later descendant cleanup and ledger
publication. The existing wall-clock timestamps remain separate observations and
are never subtracted to invent an elapsed duration.

Every launched run with an observed parent exit keeps its duration, including a
nonzero exit, signal, timeout, interruption or incomplete output. A failed launch,
prelaunch cancellation or unobserved parent completion has `duration_ms=None`.
A known submillisecond observation is `0`, which is distinct from unknown.
The receipt repeats the exact duration and `duration_method="monotonic_ns_v1"`;
the domain rejects a non-null duration that contradicts its runner receipt.
Historical records with no duration field decode as unknown. Exact retries return
the existing observation without adding timing facts or sampling a new clock.

For trusted tests and instrumentation, `FileLedger.run_candidate` and `execute`
accept `duration_clock`, a callable returning nonnegative integer nanoseconds.
It is sampled twice for a launched process with observed completion; a failed
launch has only its start sample, and prelaunch cancellation samples neither.
Timeouts still use the real supervisor monotonic clock, so the injected clock
cannot disable a timeout. This callable is outside the command request and is
not an asserted elapsed duration or an import field. Invalid or backwards clock
observations leave timing unknown with an explicit incomplete-run diagnostic.

[Gate weights](gate-weights.md) uses only eligible captured observations under
its documented selection rule. Recording a duration does not claim that the gate
passed, change a result selection, or qualify an imported report as measured.

## Publication and retention

Materialization, source observations, process execution, stream writes and
output finalization all occur outside the ledger writer lock. The shared domain
operations and ordinary case transactions publish the start before launch and
the terminal observation afterward. A command can acquire the writer lock and
publish another transaction while it runs. Stream temporary files use the
object staging area, which concurrent publication does not sweep.

The terminal transaction references each retained stdout/stderr object through
the standard object-reference protocol. Reclamation therefore retains these
objects as published evidence, including valid incomplete prefixes. Payload
bytes are not embedded in permanent receipt or transaction JSON. If final
publication fails, an exact retry refuses to repeat the command; the durable
claim remains the evidence of an unresolved run.

## Focused verification

From the project root, run:

```sh
python3 -B -m unittest discover -s tests -p 'test_execution*.py' -v
python3 -B -m unittest discover -s tests -p 'test_evidence*.py' -v
python3 -B -m unittest discover -s tests -p 'test_storage*.py' -v
python3 -B tools/check_architecture.py
```

The execution fixtures exercise simultaneous binary floods, exact quotas,
empty and nonzero-exit controls, hanging children, TERM/KILL cleanup, parent and
runner signals, descendants with closed or inherited pipes, escaped sessions,
closed output pipes and disk-full errors. They also check concurrent ledger
publication, exact retries, unchanged gate selections, and retained output
objects after reclamation. The original candidate runner tests retain their
source-binding, input-drift, reset and publication checks.
`test_execution_timing.py` additionally runs real sleeping, failed and timed-out
children using exact injected nanosecond samples, checks unknown and zero
durations, historical decode and terminal retries, and rejects contradictory
receipt timing or faulty clocks.

See [execution](execution.md), [evidence](evidence.md),
[candidate runner](execution-runner.md) and [testing](testing.md).
