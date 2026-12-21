"""Versioned core models for cross-system reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


SCHEMA_VERSION = "oar.dev/v1alpha1"
EVIDENCE_SCHEMA_VERSION = "oar.dev/evidence/v1alpha1"

#: Version of the *reconciliation semantics*, independent of the package
#: version and of the evidence schema version. A verifier replays
#: reconciliation only when the evidence records this same value.
#:
#: Bump this when a release changes what the reconciler asserts: check
#: ``name``, ``status``, ``path``, ``expected`` or ``actual`` values, the
#: order in which checks are emitted, the verdict mapping, or the derivation
#: of ``generated_at``.
#:
#: Do NOT bump it when only a human-readable check ``message`` is reworded.
#: Messages carry no assertion and are already covered by the DSSE signature,
#: so they are excluded from replay comparison.
RECONCILER_VERSION = "1"

#: Evidence signed before ``reconciler_version`` existed carries no such
#: field. Those envelopes were produced by the semantics now labelled "1".
LEGACY_RECONCILER_VERSION = "1"


class ValidationError(ValueError):
    """Raised when an input document does not satisfy the core schema."""


def parse_timestamp(value: str, path: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValidationError(f"{path} must be a non-empty RFC 3339 timestamp")

    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationError(f"{path} must be a valid RFC 3339 timestamp") from exc

    if parsed.tzinfo is None:
        raise ValidationError(f"{path} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _mapping(value: Any, path: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValidationError(f"{path} must be an object")
    return value


def _string(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{path} must be a non-empty string")
    return value


def _version(document: Mapping[str, Any], path: str) -> str:
    version = _string(document.get("schema_version"), f"{path}.schema_version")
    if version != SCHEMA_VERSION:
        raise ValidationError(
            f"{path}.schema_version must be {SCHEMA_VERSION!r}, got {version!r}"
        )
    return version


@dataclass(frozen=True)
class Source:
    type: str
    reference: str

    @classmethod
    def from_dict(cls, value: Any, path: str) -> Source:
        source = _mapping(value, path)
        return cls(
            type=_string(source.get("type"), f"{path}.type"),
            reference=_string(source.get("reference"), f"{path}.reference"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "reference": self.reference}


@dataclass(frozen=True)
class Action:
    provider: str
    operation: str
    resource: dict[str, Any]
    parameters: dict[str, Any]

    @classmethod
    def from_dict(cls, value: Any, path: str) -> Action:
        action = _mapping(value, path)
        resource = dict(_mapping(action.get("resource"), f"{path}.resource"))
        parameters = dict(_mapping(action.get("parameters", {}), f"{path}.parameters"))
        if not resource:
            raise ValidationError(f"{path}.resource must not be empty")
        return cls(
            provider=_string(action.get("provider"), f"{path}.provider"),
            operation=_string(action.get("operation"), f"{path}.operation"),
            resource=resource,
            parameters=parameters,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "operation": self.operation,
            "resource": self.resource,
            "parameters": self.parameters,
        }


@dataclass(frozen=True)
class Approval:
    schema_version: str
    approval_id: str
    source: Source
    decision: str
    issued_at: str
    expires_at: str
    action: Action

    @classmethod
    def from_dict(cls, value: Any) -> Approval:
        document = _mapping(value, "approval")
        issued_at = _string(document.get("issued_at"), "approval.issued_at")
        expires_at = _string(document.get("expires_at"), "approval.expires_at")
        issued = parse_timestamp(issued_at, "approval.issued_at")
        expires = parse_timestamp(expires_at, "approval.expires_at")
        if expires <= issued:
            raise ValidationError("approval.expires_at must be after approval.issued_at")
        return cls(
            schema_version=_version(document, "approval"),
            approval_id=_string(document.get("approval_id"), "approval.approval_id"),
            source=Source.from_dict(document.get("source"), "approval.source"),
            decision=_string(document.get("decision"), "approval.decision"),
            issued_at=issued_at,
            expires_at=expires_at,
            action=Action.from_dict(document.get("action"), "approval.action"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "approval_id": self.approval_id,
            "source": self.source.to_dict(),
            "decision": self.decision,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "action": self.action.to_dict(),
        }


@dataclass(frozen=True)
class Dispatch:
    schema_version: str
    dispatch_id: str
    runtime: Source
    approval_id: str
    observed_at: str
    action: Action

    @classmethod
    def from_dict(cls, value: Any) -> Dispatch:
        document = _mapping(value, "dispatch")
        observed_at = _string(document.get("observed_at"), "dispatch.observed_at")
        parse_timestamp(observed_at, "dispatch.observed_at")
        return cls(
            schema_version=_version(document, "dispatch"),
            dispatch_id=_string(document.get("dispatch_id"), "dispatch.dispatch_id"),
            runtime=Source.from_dict(document.get("runtime"), "dispatch.runtime"),
            approval_id=_string(document.get("approval_id"), "dispatch.approval_id"),
            observed_at=observed_at,
            action=Action.from_dict(document.get("action"), "dispatch.action"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "dispatch_id": self.dispatch_id,
            "runtime": self.runtime.to_dict(),
            "approval_id": self.approval_id,
            "observed_at": self.observed_at,
            "action": self.action.to_dict(),
        }


@dataclass(frozen=True)
class Outcome:
    schema_version: str
    outcome_id: str
    source: Source
    dispatch_id: str
    observed_at: str
    status: str
    resource: dict[str, Any]
    details: dict[str, Any]

    @classmethod
    def from_dict(cls, value: Any) -> Outcome:
        document = _mapping(value, "outcome")
        observed_at = _string(document.get("observed_at"), "outcome.observed_at")
        parse_timestamp(observed_at, "outcome.observed_at")
        resource = dict(_mapping(document.get("resource"), "outcome.resource"))
        details = dict(_mapping(document.get("details", {}), "outcome.details"))
        if not resource:
            raise ValidationError("outcome.resource must not be empty")
        return cls(
            schema_version=_version(document, "outcome"),
            outcome_id=_string(document.get("outcome_id"), "outcome.outcome_id"),
            source=Source.from_dict(document.get("source"), "outcome.source"),
            dispatch_id=_string(document.get("dispatch_id"), "outcome.dispatch_id"),
            observed_at=observed_at,
            status=_string(document.get("status"), "outcome.status"),
            resource=resource,
            details=details,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "outcome_id": self.outcome_id,
            "source": self.source.to_dict(),
            "dispatch_id": self.dispatch_id,
            "observed_at": self.observed_at,
            "status": self.status,
            "resource": self.resource,
            "details": self.details,
        }


@dataclass(frozen=True)
class ObservedChange:
    """A change to a protected resource, as the resource owner reports it.

    This is the resource-owner side of reconciliation, enumerated from the
    owner's own record rather than from any runtime's dispatch log.

    It deliberately carries no ``dispatch_id``. An :class:`Outcome` presupposes
    that the dispatch responsible is already known, which is true only when
    reconciliation starts from an approval. Starting from the resource instead
    is what makes an unapproved change visible at all: which dispatch caused a
    change, or whether any did, is the question, not the input.
    """

    schema_version: str
    change_id: str
    source: Source
    observed_at: str
    occurred_at: str
    provider: str
    operation: str
    status: str
    resource: dict[str, Any]
    details: dict[str, Any]

    @classmethod
    def from_dict(cls, value: Any) -> ObservedChange:
        document = _mapping(value, "change")
        observed_at = _string(document.get("observed_at"), "change.observed_at")
        occurred_at = _string(document.get("occurred_at"), "change.occurred_at")
        parse_timestamp(observed_at, "change.observed_at")
        parse_timestamp(occurred_at, "change.occurred_at")
        resource = dict(_mapping(document.get("resource"), "change.resource"))
        details = dict(_mapping(document.get("details", {}), "change.details"))
        if not resource:
            raise ValidationError("change.resource must not be empty")
        return cls(
            schema_version=_version(document, "change"),
            change_id=_string(document.get("change_id"), "change.change_id"),
            source=Source.from_dict(document.get("source"), "change.source"),
            observed_at=observed_at,
            occurred_at=occurred_at,
            provider=_string(document.get("provider"), "change.provider"),
            operation=_string(document.get("operation"), "change.operation"),
            status=_string(document.get("status"), "change.status"),
            resource=resource,
            details=details,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "change_id": self.change_id,
            "source": self.source.to_dict(),
            "observed_at": self.observed_at,
            "occurred_at": self.occurred_at,
            "provider": self.provider,
            "operation": self.operation,
            "status": self.status,
            "resource": self.resource,
            "details": self.details,
        }

    def as_outcome(self, dispatch_id: str) -> Outcome:
        """Bind this change to a dispatch so the core reconciler can judge it.

        Only call this once a dispatch has been identified as responsible. The
        binding is an assertion, and reconciliation re-checks it.
        """

        return Outcome(
            schema_version=SCHEMA_VERSION,
            outcome_id=self.change_id,
            source=self.source,
            dispatch_id=dispatch_id,
            observed_at=self.observed_at,
            status=self.status,
            resource=self.resource,
            details=self.details,
        )


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    message: str
    path: str | None = None
    expected: Any = None
    actual: Any = None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "name": self.name,
            "status": self.status,
            "message": self.message,
        }
        if self.path is not None:
            result["path"] = self.path
            result["expected"] = self.expected
            result["actual"] = self.actual
        return result


@dataclass(frozen=True)
class Evidence:
    schema_version: str
    evidence_format: str
    reconciler_version: str
    generated_at: str
    approval: Approval
    dispatch: Dispatch
    outcome: Outcome | None
    checks: tuple[Check, ...]
    verdict: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "evidence_format": self.evidence_format,
            "reconciler_version": self.reconciler_version,
            "generated_at": self.generated_at,
            "approval": self.approval.to_dict(),
            "dispatch": self.dispatch.to_dict(),
            "outcome": self.outcome.to_dict() if self.outcome else None,
            "checks": [check.to_dict() for check in self.checks],
            "verdict": self.verdict,
        }

