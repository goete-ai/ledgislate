"""Prepare immutable authored-catalogue edits before any file publication.

These operations share the domain validator with readers. They do not activate
policy, resolve profiles, or publish a ledger generation.
"""

from dataclasses import dataclass

from ledgislate.domain.catalogue import Catalogue, parse_catalogue, replace_definition


@dataclass(frozen=True, slots=True)
class CatalogueEdit:
    """A fully validated replacement and the exact source it was based on."""

    before: Catalogue
    after: Catalogue


def propose_edit(source: bytes, kind: str, identity: str, *, title: str | None = None,
                 description: str | None = None, metadata: dict | None = None) -> CatalogueEdit:
    """Validate the entire input and output, leaving publication to an adapter."""
    before = parse_catalogue(source)
    after = replace_definition(before, kind, identity, title=title,
                               description=description, metadata=metadata)
    return CatalogueEdit(before, after)
