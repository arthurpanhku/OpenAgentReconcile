"""Completeness reconciliation: start from the resource, not from the approval.

:func:`~openagentreconcile.reconcile.reconcile` answers "the action that was
approved, was it carried out faithfully?". It can only answer that for an
action somebody already knows about, because an approval and a dispatch are
both inputs.

This module answers the other direction: "this change happened to the
resource. Does anything account for it?". The finding is the set of changes
that nothing does.

That direction cannot be computed from a runtime's own records. A runtime can
enumerate the calls it made; it cannot enumerate the changes it did not make,
and an unapproved change is by definition absent from the log of whatever was
supposed to have approved it. Only the resource owner holds the complete list.

Like the core reconciler this module performs no network, database or
system-clock access. Observations are supplied by an adapter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

from .model import (
    EVIDENCE_SCHEMA_VERSION,
    RECONCILER_VERSION,
    Approval,
    Dispatch,
    Evidence,
    ObservedChange,
)
from .reconcile import reconcile


#: Every observed change is accounted for by an approved, reconciled dispatch.
COMPLETE = "complete"
#: At least one observed change has no approval chain at all. This is the
#: finding the resource-owner side exists to surface.
UNAPPROVED_CHANGE_DETECTED = "unapproved_change_detected"
#: Every change is claimed by a dispatch, but at least one does not reconcile.
UNRECONCILED_CHANGE_DETECTED = "unreconciled_change_detected"
#: The resource owner reported no change in the window.
NO_CHANGES_OBSERVED = "no_changes_observed"

#: A change traced to a dispatch whose reconciliation verdict is "verified".
RECONCILED = "reconciled"
#: A change traced to a dispatch that does not reconcile.
UNRECONCILED = "unreconciled"
#: A change that no supplied dispatch claims. An orphan.
UNAPPROVED = "unapproved"


@dataclass(frozen=True)
class ChangeFinding:
    change: ObservedChange
    disposition: str
    dispatch_id: str | None
    approval_id: str | None
    evidence: Evidence | None
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "change_id": self.change.change_id,
            "disposition": self.disposition,
            "occurred_at": self.change.occurred_at,
            "resource": self.change.resource,
            "dispatch_id": self.dispatch_id,
            "approval_id": self.approval_id,
            "message": self.message,
            "evidence": self.evidence.to_dict() if self.evidence else None,
        }


@dataclass(frozen=True)
class AuditReport:
    schema_version: str
    reconciler_version: str
    scope: dict[str, Any]
    findings: tuple[ChangeFinding, ...]
    approvals_without_change: tuple[str, ...]
    verdict: str

    @property
    def unapproved(self) -> tuple[ChangeFinding, ...]:
        return tuple(f for f in self.findings if f.disposition == UNAPPROVED)

    @property
    def unreconciled(self) -> tuple[ChangeFinding, ...]:
        return tuple(f for f in self.findings if f.disposition == UNRECONCILED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "reconciler_version": self.reconciler_version,
            "scope": self.scope,
            "summary": {
                "changes_observed": len(self.findings),
                "reconciled": len(self.findings)
                - len(self.unapproved)
                - len(self.unreconciled),
                "unapproved": len(self.unapproved),
                "unreconciled": len(self.unreconciled),
                "approvals_without_change": len(self.approvals_without_change),
            },
            "findings": [finding.to_dict() for finding in self.findings],
            "approvals_without_change": list(self.approvals_without_change),
            "verdict": self.verdict,
        }


def _resource_key(resource: Mapping[str, Any]) -> str:
    """A stable identity for a resource, independent of key order."""

    return "\u0000".join(f"{key}={resource[key]!r}" for key in sorted(resource))


def _claimants(
    change: ObservedChange,
    dispatches: Sequence[Dispatch],
) -> list[Dispatch]:
    """Dispatches that claim to have acted on this change's resource.

    Matching is on provider, operation and resource identity only. Whether the
    claim holds up is the core reconciler's judgement, not this function's:
    a dispatch that claims the right resource but violates its approval must
    reach reconciliation and be reported as unreconciled, never silently
    dropped back into the unapproved bucket, where it would read as a
    different kind of failure.
    """

    key = _resource_key(change.resource)
    return [
        dispatch
        for dispatch in dispatches
        if dispatch.action.provider == change.provider
        and dispatch.action.operation == change.operation
        and _resource_key(dispatch.action.resource) == key
    ]


def audit(
    changes: Iterable[ObservedChange],
    approvals: Iterable[Approval],
    dispatches: Iterable[Dispatch],
    *,
    scope: Mapping[str, Any] | None = None,
) -> AuditReport:
    """Reconcile observed changes against the approvals meant to authorise them."""

    observed = sorted(changes, key=lambda change: (change.occurred_at, change.change_id))
    dispatch_list = list(dispatches)
    approvals_by_id = {approval.approval_id: approval for approval in approvals}

    findings: list[ChangeFinding] = []
    matched_approvals: set[str] = set()

    for change in observed:
        claimants = _claimants(change, dispatch_list)
        if not claimants:
            findings.append(
                ChangeFinding(
                    change=change,
                    disposition=UNAPPROVED,
                    dispatch_id=None,
                    approval_id=None,
                    evidence=None,
                    message=(
                        "the resource owner reports this change and no supplied "
                        "dispatch claims it"
                    ),
                )
            )
            continue

        best: ChangeFinding | None = None
        for dispatch in claimants:
            approval = approvals_by_id.get(dispatch.approval_id)
            if approval is None:
                candidate = ChangeFinding(
                    change=change,
                    disposition=UNAPPROVED,
                    dispatch_id=dispatch.dispatch_id,
                    approval_id=dispatch.approval_id,
                    evidence=None,
                    message=(
                        "a dispatch claims this change but references an approval "
                        "that was not supplied"
                    ),
                )
            else:
                evidence = reconcile(
                    approval, dispatch, change.as_outcome(dispatch.dispatch_id)
                )
                reconciled = evidence.verdict == "verified"
                candidate = ChangeFinding(
                    change=change,
                    disposition=RECONCILED if reconciled else UNRECONCILED,
                    dispatch_id=dispatch.dispatch_id,
                    approval_id=approval.approval_id,
                    evidence=evidence,
                    message=(
                        "change reconciles with its approval"
                        if reconciled
                        else f"change does not reconcile with its approval: "
                        f"{evidence.verdict}"
                    ),
                )
            # A change needs only one sound explanation; prefer it over a
            # failing one so that a retried dispatch does not read as a finding.
            if best is None or (
                best.disposition != RECONCILED and candidate.disposition == RECONCILED
            ):
                best = candidate

        assert best is not None
        findings.append(best)
        # An approval counts as having a change whenever one is attributed to
        # it, reconciled or not. "approvals_without_change" means nothing
        # happened under this approval; an out-of-bounds execution is a change
        # that happened, and is already reported as the finding's disposition.
        # Listing it here too would contradict that finding.
        if best.approval_id:
            matched_approvals.add(best.approval_id)

    approvals_without_change = tuple(
        sorted(set(approvals_by_id) - matched_approvals)
    )

    if not findings:
        verdict = NO_CHANGES_OBSERVED
    elif any(finding.disposition == UNAPPROVED for finding in findings):
        verdict = UNAPPROVED_CHANGE_DETECTED
    elif any(finding.disposition == UNRECONCILED for finding in findings):
        verdict = UNRECONCILED_CHANGE_DETECTED
    else:
        verdict = COMPLETE

    return AuditReport(
        schema_version=EVIDENCE_SCHEMA_VERSION,
        reconciler_version=RECONCILER_VERSION,
        scope=dict(scope or {}),
        findings=tuple(findings),
        approvals_without_change=approvals_without_change,
        verdict=verdict,
    )
