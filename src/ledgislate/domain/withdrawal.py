"""Withdrawal of evidence: current consumers stop qualifying, history is annotated.

Withdrawing evidence marks the results that rest on it as withdrawn in each
current qualification, which the shared evaluator reports as `withdrawn`.
Results themselves are never edited or removed. A finalized action keeps its
receipt exactly; a later withdrawal is reported beside it as an annotation.
"""

from dataclasses import dataclass, replace

from .actions import FinalizedAction
from .contracts import Qualification, _writable
from .errors import InvalidRequest


@dataclass(frozen=True, slots=True)
class Annotation:
    """A later fact about evidence a historical action relied on."""

    attachment: str
    result_id: str
    reason: str


def withdraw_results(qualification: Qualification, result_ids: tuple[str, ...], *,
                     expected_revision: int) -> Qualification:
    """Propose the successor in which these results no longer qualify anything.

    Only results this qualification holds can be withdrawn; IDs it does not
    hold are ignored so one withdrawal can be applied to every qualification
    that shares the evidence. Re-withdrawing is a no-op.
    """
    _writable(qualification, expected_revision)
    if (not isinstance(result_ids, tuple) or not result_ids
            or any(not isinstance(item, str) or not item for item in result_ids)):
        raise InvalidRequest("withdrawal names at least one result ID")
    held = {result.id for result in qualification.results}
    new = sorted((set(result_ids) & held) - set(qualification.withdrawn))
    if not new:
        return qualification
    return replace(qualification, withdrawn=qualification.withdrawn + tuple(new),
                   revision=qualification.revision + 1)


def annotate(action: FinalizedAction, withdrawn: dict[str, tuple[str, str]]) -> tuple[Annotation, ...]:
    """Report withdrawals affecting a finalized action without changing it.

    `withdrawn` maps a result ID to (attachment, reason).
    """
    if not isinstance(action, FinalizedAction):
        raise InvalidRequest("annotation applies to a finalized action")
    used = action.observation.prepared.qualification.results
    return tuple(Annotation(withdrawn[result.id][0], result.id, withdrawn[result.id][1])
                 for result in used if result.id in withdrawn)
