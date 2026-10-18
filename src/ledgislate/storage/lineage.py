"""Recorded rewrite lineage, read back from its own publications (15.02).

Each rewrite import is one ordinary idempotent transaction whose batch receipt
carries the event (workflow `rewrite.import`) and the exact input text. The
lineage is the fold of those receipts in publication order, revalidated on
every read; nothing is kept beside the published history.
"""

from ledgislate.domain.errors import IntegrityFailure, InvalidRequest
from ledgislate.domain.lineage import Lineage, decode_event, record_rewrite

from .files import StateRoot, _OS
from .publication import read_root
from .snapshots import _chain

WORKFLOW = "rewrite.import"


HINTS = "checkout.observe"


def _receipts(root: StateRoot, workflow: str) -> list[dict]:
    """Published batch receipts of one workflow, oldest first."""
    if not isinstance(root, StateRoot):
        raise InvalidRequest("lineage belongs to an admitted state root")
    pointer = read_root(root, ops=_OS)
    if pointer is None:
        return []
    problems = []
    _, envelopes = _chain(root, pointer, _OS, problems)
    if problems:
        raise IntegrityFailure(f"cannot read lineage: {problems[0].kind} {problems[0].subject} "
                               f"{problems[0].name}")
    return [record.fields for envelope in reversed(envelopes) for record in envelope.records
            if record.kind == "batch_receipt" and record.fields.get("workflow") == workflow]


def load_lineage(root: StateRoot) -> Lineage:
    """Every published rewrite event, oldest first."""
    lineage = Lineage()
    for fields in _receipts(root, WORKFLOW):
        lineage = record_rewrite(lineage, decode_event(fields["event"]))
    return lineage


def load_checkout_hints(root: StateRoot) -> list[dict]:
    """Recorded label/tip observations (14.06): hints only, oldest first."""
    return [{k: fields[k] for k in ("repository", "old", "new", "label", "request_id")}
            for fields in _receipts(root, HINTS)]
