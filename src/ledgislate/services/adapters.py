"""An explicit registry of trusted adapters and checked calls through it.

Adapters are objects handed in by the caller. Nothing is located by name,
imported, or loaded from a project, and registering an adapter calls none of its
methods. A kind with no adapter is unsupported; it is never handled by another
kind's adapter. Whatever an adapter returns is validated before it is used.
"""

from dataclasses import dataclass

from ledgislate.domain.actions import (ActionDescriptor, OutcomeClaim, OutcomeVerification,
                                       PreparedAction)
from ledgislate.domain.candidates import (CANDIDATE_KINDS, CapturedCandidate, Facts, Inventory,
                                          Provenance)
from ledgislate.domain.errors import (IntegrityFailure, InvalidRequest, LedgislateError,
                                      UnsupportedCapability)
from ledgislate.domain.identity import TypedID
from ledgislate.ports.candidates import CAPABILITIES, CONTRACT_VERSION

_METHODS = CAPABILITIES


@dataclass(frozen=True, slots=True)
class AdapterInfo:
    """Declared facts about a registered adapter; reading them runs nothing."""

    name: str
    version: str
    kinds: tuple[str, ...]
    capabilities: tuple[str, ...]


def _declared(adapter: object) -> AdapterInfo:
    if isinstance(adapter, (str, bytes, type)) or adapter is None:
        raise InvalidRequest(
            "an adapter is a supplied object; names, paths and classes are not loaded")
    values = {}
    for field in ("contract", "name", "version", "kinds", "capabilities"):
        # Read from the instance dictionary or class without invoking descriptors
        # that could execute adapter code during registration.
        found = [vars(owner)[field] for owner in (adapter, *type(adapter).__mro__)
                 if field in getattr(owner, "__dict__", {})]
        if not found or isinstance(found[0], property) or callable(found[0]):
            raise InvalidRequest(f"adapter must declare a plain {field} attribute")
        values[field] = found[0]
    if values["contract"] != CONTRACT_VERSION or type(values["contract"]) is not int:
        raise UnsupportedCapability(
            f"adapter contract version {values['contract']!r} is not supported")
    Provenance(values["name"], values["version"], "immutable")  # Validates name and version.
    for field, allowed in (("kinds", CANDIDATE_KINDS), ("capabilities", CAPABILITIES)):
        declared = values[field]
        if (not isinstance(declared, tuple) or not declared
                or len(set(declared)) != len(declared)
                or any(item not in allowed for item in declared)):
            raise InvalidRequest(f"adapter {field} must be distinct known values")
    for capability in values["capabilities"]:
        if not callable(getattr(type(adapter), capability, None)):
            raise InvalidRequest(f"adapter declares {capability} without implementing it")
    return AdapterInfo(values["name"], values["version"], values["kinds"],
                       values["capabilities"])


class AdapterRegistry:
    """Explicitly supplied adapters, at most one per candidate kind."""

    __slots__ = ("_adapters", "_by_kind")

    def __init__(self, adapters: tuple = ()) -> None:
        if not isinstance(adapters, tuple):
            raise InvalidRequest("adapters must be an explicit tuple of adapter objects")
        self._adapters = tuple((_declared(adapter), adapter) for adapter in adapters)
        self._by_kind: dict[str, tuple[AdapterInfo, object]] = {}
        names = set()
        for info, adapter in self._adapters:
            if info.name in names:
                raise InvalidRequest(f"duplicate adapter name: {info.name}")
            names.add(info.name)
            for kind in info.kinds:
                if kind in self._by_kind:
                    raise InvalidRequest(f"two adapters claim candidate kind {kind}")
                self._by_kind[kind] = (info, adapter)

    def describe(self) -> tuple[AdapterInfo, ...]:
        return tuple(info for info, _ in self._adapters)

    def select(self, kind: str, capability: str) -> tuple[AdapterInfo, object]:
        """Return the adapter for exactly this kind, or raise as unsupported."""
        if kind not in CANDIDATE_KINDS:
            raise InvalidRequest(f"unknown candidate kind: {kind!r}")
        if capability not in CAPABILITIES:
            raise InvalidRequest(f"unknown adapter capability: {capability!r}")
        if kind not in self._by_kind:
            raise UnsupportedCapability(f"no adapter is registered for candidate kind {kind}")
        info, adapter = self._by_kind[kind]
        if capability not in info.capabilities:
            raise UnsupportedCapability(
                f"adapter {info.name} does not support {capability} for {kind}")
        return info, adapter


def _call(info: AdapterInfo, method, *arguments):
    try:
        return method(*arguments)
    except LedgislateError:
        raise
    except Exception as error:  # Adapter bugs must not look like successful captures.
        raise IntegrityFailure(
            f"adapter {info.name} failed: {type(error).__name__}: {error}") from error


def _registry(registry: object) -> AdapterRegistry:
    if not isinstance(registry, AdapterRegistry):
        raise InvalidRequest("an explicit AdapterRegistry is required")
    return registry


def capture_candidate(registry: AdapterRegistry, candidate_id: TypedID, kind: str,
                      request: Facts = ()) -> CapturedCandidate:
    """Capture through the adapter registered for exactly this kind."""
    info, adapter = _registry(registry).select(kind, "capture")
    if not isinstance(candidate_id, TypedID) or candidate_id.kind != "candidate":
        raise InvalidRequest("capture needs a candidate ID")
    captured = _call(info, adapter.capture, candidate_id, kind, request)
    if not isinstance(captured, CapturedCandidate):
        raise IntegrityFailure(f"adapter {info.name} did not return a captured candidate")
    captured.__post_init__()
    if captured.kind != kind or captured.id != candidate_id:
        raise IntegrityFailure(
            f"adapter {info.name} returned a different candidate than was requested")
    if (captured.provenance.adapter, captured.provenance.adapter_version) != (
            info.name, info.version):
        raise IntegrityFailure(f"adapter {info.name} misreported its capture provenance")
    return captured


def enumerate_inputs(registry: AdapterRegistry, candidate: CapturedCandidate,
                     selection: Facts = ()) -> Inventory:
    """Enumerate selected inputs; the result must stay within the captured inventory."""
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("input enumeration needs a captured candidate")
    candidate.__post_init__()
    info, adapter = _registry(registry).select(candidate.kind, "enumerate_inputs")
    inventory = _call(info, adapter.enumerate_inputs, candidate, selection)
    if not isinstance(inventory, Inventory):
        raise IntegrityFailure(f"adapter {info.name} did not return an inventory")
    inventory.__post_init__()
    captured = {entry.path: entry for entry in candidate.inventory.entries}
    if any(captured.get(entry.path) != entry for entry in inventory.entries):
        raise IntegrityFailure(
            f"adapter {info.name} enumerated an input that was not captured")
    if inventory.complete and not candidate.inventory.complete:
        raise IntegrityFailure(
            f"adapter {info.name} reported complete inputs from an incomplete capture")
    return inventory


def describe_action(registry: AdapterRegistry, candidate: CapturedCandidate, action: str,
                    parameters: Facts = ()) -> ActionDescriptor:
    """Describe a proposed action for a candidate without performing it."""
    if not isinstance(candidate, CapturedCandidate):
        raise InvalidRequest("action description needs a captured candidate")
    candidate.__post_init__()
    info, adapter = _registry(registry).select(candidate.kind, "describe_action")
    descriptor = _call(info, adapter.describe_action, candidate, action, parameters)
    if not isinstance(descriptor, ActionDescriptor):
        raise IntegrityFailure(f"adapter {info.name} did not return an action descriptor")
    descriptor.__post_init__()
    if descriptor.kind != action or descriptor.candidate_id != str(candidate.id):
        raise IntegrityFailure(
            f"adapter {info.name} described a different action or candidate")
    return descriptor


def verify_result(registry: AdapterRegistry, kind: str, prepared: PreparedAction,
                  claim: OutcomeClaim) -> OutcomeVerification:
    """Have the kind's adapter inspect an outcome; claims alone prove nothing."""
    info, adapter = _registry(registry).select(kind, "verify_result")
    if not isinstance(prepared, PreparedAction) or not isinstance(claim, OutcomeClaim):
        raise InvalidRequest("verification needs a prepared action and an outcome claim")
    verification = _call(info, adapter.verify_result, prepared, claim)
    if not isinstance(verification, OutcomeVerification):
        raise IntegrityFailure(f"adapter {info.name} did not return a verification")
    verification.__post_init__()
    if (verification.action_id, verification.descriptor, verification.outcome_id) != (
            prepared.id, prepared.descriptor, claim.outcome_id):
        raise IntegrityFailure(
            f"adapter {info.name} verified a different action than was prepared")
    return verification
