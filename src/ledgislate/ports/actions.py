"""The public, trusted action-adapter protocol.

An adapter knows one kind of external action. The ledger never performs the
action: the caller does, and the adapter only describes the expected external
state at preparation and inspects what actually exists afterwards. Adapters
are selected explicitly by kind, imported only once selected, and called
outside any ledger lock. Their verdicts are trusted, so an adapter must
inspect real external facts and never echo a caller's claim.
"""

from typing import Protocol

from ledgislate.domain.action_states import ActionIntent
from ledgislate.domain.candidates import CapturedCandidate
from ledgislate.domain.observations import Verification

Facts = tuple[tuple[str, str], ...]


class ActionAdapter(Protocol):
    kind: str

    def expected_state(self, candidate: CapturedCandidate, options: dict) -> Facts:
        """The external state the action expects, captured at preparation."""

    def current_state(self, intent: ActionIntent, candidate: CapturedCandidate,
                      options: dict) -> Facts:
        """The same facts as `expected_state`, as they are now."""

    def verify(self, intent: ActionIntent, prepared: CapturedCandidate | None, options: dict,
               claim: str | None, *, explicit: bool) -> Verification:
        """Inspect a claimed outcome, or with `claim` None the destination as it is now.

        `explicit` marks a claim a person named on purpose during reconciliation,
        which may justify proofs (such as ancestry) not accepted from a hook.
        """
