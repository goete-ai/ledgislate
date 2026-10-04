# Qualification sequence gate

G05.1 accepts the integration of tasks 05.01–05.06 through
`tests/test_qualification_gate.py`: one complete qualification with four gates
(build and unit requiring captured executions, unit consuming build, a
waivable docs gate, and review requiring unit), stored in a real state root.

The build gate has an interrupted attempt, a failure and a pass that must be
selected explicitly. A manual message is refused for the execution-only unit
gate. A later build result replaces the consumed one, so unit goes stale and
review — current itself — is blocked by its prerequisite, and preparing an
action is refused. Unit is re-run, docs is waived explicitly, and the case
becomes ready with each gate reported as passed or waived; withdrawing the
build evidence makes it not ready again. The case is closed for an action,
stored across generations, reloaded identically, audited without
disagreements, and its history still lists all three build results, the
interruption and the exact results the action used. A closed case refuses new
tickets.
