"""Candidate refresh with publication-time revalidation of the capture.

A captured candidate can go stale between capture and publication: the index
or working tree may change, or the capture may come from another worktree or
index than the case's. Refresh re-captures through the caller's function just
before publishing and refuses unless the content is identical, so a stale
observation never qualifies newly edited sources.
"""

from collections.abc import Callable

from ledgislate.domain.candidates import CapturedCandidate
from ledgislate.domain.cases import CaseBook, refresh_candidate
from ledgislate.domain.contracts import Projection
from ledgislate.domain.errors import Conflict, InvalidRequest
from ledgislate.domain.identity import TypedID


def _context_matches(case_context: str, candidate: CapturedCandidate) -> bool:
    if case_context.startswith("none:"):
        return not candidate.kind.startswith("git.")
    facts = dict(candidate.provenance.facts)
    index = case_context.split("/", 2)[2]
    return facts.get("index") == index


def refresh(book: CaseBook, case_id: TypedID, candidate: CapturedCandidate,
            projections: tuple[tuple[str, Projection], ...], *, expected_revision: int,
            recapture: Callable[[], CapturedCandidate]) -> CaseBook:
    """Refresh a case after confirming the capture is still what is on disk."""
    case = book.get(case_id)
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("refresh needs a captured candidate")
    if not _context_matches(case.context, candidate):
        raise Conflict("the candidate was captured from another worktree or index than the case")
    if not callable(recapture):
        raise InvalidRequest("refresh needs a recapture function for revalidation")
    current = recapture()
    if not isinstance(current, CapturedCandidate) or current.kind != candidate.kind:
        raise InvalidRequest("recapture must return a candidate of the same kind")
    if (current.content_id, current.context) != (candidate.content_id, candidate.context):
        raise Conflict("sources changed after capture; capture again before refreshing")
    return refresh_candidate(book, case_id, candidate, projections,
                             expected_revision=expected_revision)
