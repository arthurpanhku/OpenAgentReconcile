"""Deterministic semantic reconciliation."""

from __future__ import annotations

from typing import Any

from .model import (
    EVIDENCE_SCHEMA_VERSION,
    RECONCILER_VERSION,
    Action,
    Approval,
    Check,
    Dispatch,
    Evidence,
    Outcome,
    parse_timestamp,
)


def _value_checks(
    expected: Any,
    actual: Any,
    path: str,
    *,
    allow_extra_actual_keys: bool = False,
) -> list[Check]:
    checks: list[Check] = []
    if isinstance(expected, dict) and isinstance(actual, dict):
        keys = set(expected)
        if not allow_extra_actual_keys:
            keys.update(actual)
        for key in sorted(keys):
            child_path = f"{path}.{key}"
            if key not in expected:
                checks.append(
                    Check(
                        name="semantic_match",
                        status="fail",
                        message="unexpected field in actual value",
                        path=child_path,
                        expected=None,
                        actual=actual[key],
                    )
                )
            elif key not in actual:
                checks.append(
                    Check(
                        name="semantic_match",
                        status="fail",
                        message="required field missing from actual value",
                        path=child_path,
                        expected=expected[key],
                        actual=None,
                    )
                )
            else:
                checks.extend(
                    _value_checks(
                        expected[key],
                        actual[key],
                        child_path,
                        allow_extra_actual_keys=allow_extra_actual_keys,
                    )
                )
        return checks

    if expected != actual:
        checks.append(
            Check(
                name="semantic_match",
                status="fail",
                message="approved and observed values differ",
                path=path,
                expected=expected,
                actual=actual,
            )
        )
    return checks


def _action_checks(approved: Action, dispatched: Action) -> list[Check]:
    expected = approved.to_dict()
    actual = dispatched.to_dict()
    differences = _value_checks(expected, actual, "action")
    if differences:
        return differences
    return [
        Check(
            name="semantic_match",
            status="pass",
            message="dispatch action exactly matches the approved action",
        )
    ]


def _github_action_profile_checks(action: Action) -> list[Check]:
    if action.provider != "github" or action.operation != "merge_pull_request":
        return []

    checks: list[Check] = []
    required_strings = {
        "action.resource.owner": action.resource.get("owner"),
        "action.resource.repository": action.resource.get("repository"),
        "action.parameters.target_branch": action.parameters.get("target_branch"),
    }
    for path, value in required_strings.items():
        if not isinstance(value, str) or not value.strip():
            checks.append(
                Check(
                    name="github_action_profile",
                    status="fail",
                    message="required GitHub action field is missing or invalid",
                    path=path,
                    expected="non-empty string",
                    actual=value,
                )
            )

    pull_number = action.resource.get("pull_number")
    if not isinstance(pull_number, int) or isinstance(pull_number, bool) or pull_number <= 0:
        checks.append(
            Check(
                name="github_action_profile",
                status="fail",
                message="GitHub pull request number must be a positive integer",
                path="action.resource.pull_number",
                expected="positive integer",
                actual=pull_number,
            )
        )

    merge_method = action.parameters.get("merge_method")
    allowed_methods = ["merge", "rebase", "squash"]
    if merge_method not in allowed_methods:
        checks.append(
            Check(
                name="github_action_profile",
                status="fail",
                message="GitHub merge method is not supported",
                path="action.parameters.merge_method",
                expected=allowed_methods,
                actual=merge_method,
            )
        )

    if checks:
        return checks
    return [
        Check(
            name="github_action_profile",
            status="pass",
            message="GitHub merge action contains all required normalized fields",
        )
    ]


def _github_outcome_checks(dispatch: Dispatch, outcome: Outcome) -> tuple[list[Check], str]:
    action = dispatch.action
    if action.provider != "github" or action.operation != "merge_pull_request":
        return (
            [
                Check(
                    name="outcome_verifier",
                    status="unknown",
                    message=(
                        "no outcome verifier is registered for "
                        f"{action.provider}/{action.operation}"
                    ),
                )
            ],
            "insufficient_evidence",
        )

    if outcome.source.type != "github-api":
        return (
            [
                Check(
                    name="outcome_source",
                    status="unknown",
                    message="outcome is not identified as a GitHub API observation",
                    path="outcome.source.type",
                    expected="github-api",
                    actual=outcome.source.type,
                )
            ],
            "insufficient_evidence",
        )

    if parse_timestamp(outcome.observed_at, "outcome.observed_at") < parse_timestamp(
        dispatch.observed_at, "dispatch.observed_at"
    ):
        return (
            [
                Check(
                    name="outcome_time",
                    status="fail",
                    message="outcome observation predates the dispatch",
                    path="outcome.observed_at",
                    expected=f">= {dispatch.observed_at}",
                    actual=outcome.observed_at,
                )
            ],
            "mismatch",
        )

    resource_differences = _value_checks(
        action.resource,
        outcome.resource,
        "outcome.resource",
        allow_extra_actual_keys=True,
    )
    if resource_differences:
        return resource_differences, "mismatch"

    checks = [
        Check(
            name="outcome_source",
            status="pass",
            message="outcome is identified as a GitHub API observation",
        ),
        Check(
            name="outcome_time",
            status="pass",
            message="outcome was observed after the dispatch",
        ),
        Check(
            name="outcome_resource",
            status="pass",
            message="GitHub outcome identifies the dispatched pull request",
        )
    ]

    if outcome.status != "succeeded":
        checks.append(
            Check(
                name="outcome_status",
                status="fail",
                message="resource owner reports that execution did not succeed",
                path="outcome.status",
                expected="succeeded",
                actual=outcome.status,
            )
        )
        return checks, "execution_failed"

    merged = outcome.details.get("merged")
    if merged is not True:
        checks.append(
            Check(
                name="github_merged",
                status="fail" if merged is False else "unknown",
                message=(
                    "GitHub reports the pull request was not merged"
                    if merged is False
                    else "GitHub merge confirmation is missing"
                ),
                path="outcome.details.merged",
                expected=True,
                actual=merged,
            )
        )
        return checks, "execution_failed" if merged is False else "insufficient_evidence"

    merge_commit_sha = outcome.details.get("merge_commit_sha")
    if not isinstance(merge_commit_sha, str) or not merge_commit_sha.strip():
        checks.append(
            Check(
                name="github_merge_commit",
                status="unknown",
                message="GitHub merge commit SHA is missing",
                path="outcome.details.merge_commit_sha",
                expected="non-empty string",
                actual=merge_commit_sha,
            )
        )
        return checks, "insufficient_evidence"

    checks.extend(
        [
            Check(
                name="outcome_status",
                status="pass",
                message="resource owner reports successful execution",
            ),
            Check(
                name="github_merged",
                status="pass",
                message="GitHub confirms the pull request is merged",
            ),
            Check(
                name="github_merge_commit",
                status="pass",
                message="GitHub supplied a merge commit SHA",
            ),
        ]
    )
    return checks, "verified"


def reconcile(
    approval: Approval,
    dispatch: Dispatch,
    outcome: Outcome | None,
) -> Evidence:
    """Reconcile three normalized facts without network or stateful dependencies."""

    checks: list[Check] = []

    if approval.decision != "approved":
        checks.append(
            Check(
                name="approval_decision",
                status="fail",
                message="approval source did not explicitly approve the action",
                path="approval.decision",
                expected="approved",
                actual=approval.decision,
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "unapproved")
    checks.append(
        Check(
            name="approval_decision",
            status="pass",
            message="approval source explicitly approved the action",
        )
    )

    if dispatch.approval_id != approval.approval_id:
        checks.append(
            Check(
                name="approval_binding",
                status="fail",
                message="dispatch references a different approval",
                path="dispatch.approval_id",
                expected=approval.approval_id,
                actual=dispatch.approval_id,
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "mismatch")
    checks.append(
        Check(
            name="approval_binding",
            status="pass",
            message="dispatch references the supplied approval",
        )
    )

    dispatched_at = parse_timestamp(dispatch.observed_at, "dispatch.observed_at")
    issued_at = parse_timestamp(approval.issued_at, "approval.issued_at")
    expires_at = parse_timestamp(approval.expires_at, "approval.expires_at")
    if dispatched_at < issued_at:
        checks.append(
            Check(
                name="approval_window",
                status="fail",
                message="dispatch predates approval issuance",
                path="dispatch.observed_at",
                expected=f">= {approval.issued_at}",
                actual=dispatch.observed_at,
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "mismatch")
    if dispatched_at > expires_at:
        checks.append(
            Check(
                name="approval_window",
                status="fail",
                message="dispatch occurred after approval expiration",
                path="dispatch.observed_at",
                expected=f"<= {approval.expires_at}",
                actual=dispatch.observed_at,
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "expired")
    checks.append(
        Check(
            name="approval_window",
            status="pass",
            message="dispatch occurred within the approval validity window",
        )
    )

    action_checks = _action_checks(approval.action, dispatch.action)
    checks.extend(action_checks)
    if any(check.status == "fail" for check in action_checks):
        return _evidence(approval, dispatch, outcome, checks, "mismatch")

    profile_checks = _github_action_profile_checks(dispatch.action)
    checks.extend(profile_checks)
    if any(check.status == "fail" for check in profile_checks):
        return _evidence(
            approval,
            dispatch,
            outcome,
            checks,
            "insufficient_evidence",
        )

    if outcome is None:
        checks.append(
            Check(
                name="outcome_presence",
                status="unknown",
                message="no resource-owner outcome was supplied",
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "insufficient_evidence")

    if outcome.dispatch_id != dispatch.dispatch_id:
        checks.append(
            Check(
                name="outcome_binding",
                status="fail",
                message="outcome references a different dispatch",
                path="outcome.dispatch_id",
                expected=dispatch.dispatch_id,
                actual=outcome.dispatch_id,
            )
        )
        return _evidence(approval, dispatch, outcome, checks, "mismatch")
    checks.append(
        Check(
            name="outcome_binding",
            status="pass",
            message="outcome references the supplied dispatch",
        )
    )

    outcome_checks, verdict = _github_outcome_checks(dispatch, outcome)
    checks.extend(outcome_checks)
    return _evidence(approval, dispatch, outcome, checks, verdict)


def _evidence(
    approval: Approval,
    dispatch: Dispatch,
    outcome: Outcome | None,
    checks: list[Check],
    verdict: str,
) -> Evidence:
    generated_at = outcome.observed_at if outcome else dispatch.observed_at
    return Evidence(
        schema_version=EVIDENCE_SCHEMA_VERSION,
        evidence_format="unsigned-preview",
        reconciler_version=RECONCILER_VERSION,
        generated_at=generated_at,
        approval=approval,
        dispatch=dispatch,
        outcome=outcome,
        checks=tuple(checks),
        verdict=verdict,
    )

