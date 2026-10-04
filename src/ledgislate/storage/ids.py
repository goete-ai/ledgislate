"""Operating-system entropy for typed identities; the domain stays deterministic."""

import secrets

from ledgislate.domain.identity import TypedID, new_id


def random_id(kind: str) -> TypedID:
    return new_id(kind, secrets.token_bytes(16))
