from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from openagentreconcile import Approval, Dispatch, ObservedChange, audit
from openagentreconcile.audit import (
    COMPLETE,
    NO_CHANGES_OBSERVED,
    RECONCILED,
    UNAPPROVED,
    UNAPPROVED_CHANGE_DETECTED,
    UNRECONCILED,
    UNRECONCILED_CHANGE_DETECTED,
)


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def change(pull_number: int = 123, occurred_at: str = "2025-01-01T00:11:00Z") -> dict:
    return {
        "schema_version": "oar.dev/v1alpha1",
        "change_id": f"github:acme/payments#{pull_number}",
        "source": {
            "type": "github-api",
            "reference": f"https://api.github.com/repos/acme/payments/pulls/{pull_number}",
        },
        "observed_at": "2025-01-02T00:00:00Z",
        "occurred_at": occurred_at,
        "provider": "github",
        "operation": "merge_pull_request",
        "status": "succeeded",
        "resource": {"owner": "acme", "repository": "payments", "pull_number": pull_number},
        "details": {
            "merged": True,
            "merged_basis": "reported",
            "merge_commit_sha": "0123456789abcdef0123456789abcdef01234567",
        },
    }


class AuditTests(unittest.TestCase):
    """The resource-owner direction: which changes can nothing account for?

    A runtime can enumerate the calls it made. It cannot enumerate the changes
    it did not make, and an unapproved change is by definition absent from
    whatever was supposed to have approved it.
    """

    def setUp(self) -> None:
        self.approval = load("approval.json")
        self.dispatch = load("dispatch.json")

    def run_audit(self, changes, approvals=None, dispatches=None):
        return audit(
            [ObservedChange.from_dict(c) for c in changes],
            [Approval.from_dict(a) for a in (approvals if approvals is not None else [self.approval])],
            [Dispatch.from_dict(d) for d in (dispatches if dispatches is not None else [self.dispatch])],
        )

    def test_an_approved_and_executed_change_is_complete(self) -> None:
        report = self.run_audit([change()])

        self.assertEqual(COMPLETE, report.verdict)
        self.assertEqual(RECONCILED, report.findings[0].disposition)
        self.assertEqual("apr_github_merge_123", report.findings[0].approval_id)
        self.assertEqual((), report.approvals_without_change)

    def test_a_change_no_dispatch_claims_is_unapproved(self) -> None:
        report = self.run_audit([change(999)])

        self.assertEqual(UNAPPROVED_CHANGE_DETECTED, report.verdict)
        self.assertEqual(UNAPPROVED, report.findings[0].disposition)
        self.assertIsNone(report.findings[0].dispatch_id)
        self.assertEqual(1, report.to_dict()["summary"]["unapproved"])

    def test_an_unapproved_change_is_found_beside_an_approved_one(self) -> None:
        report = self.run_audit([change(123), change(999, "2025-01-01T02:00:00Z")])

        self.assertEqual(UNAPPROVED_CHANGE_DETECTED, report.verdict)
        dispositions = {f.change.change_id: f.disposition for f in report.findings}
        self.assertEqual(RECONCILED, dispositions["github:acme/payments#123"])
        self.assertEqual(UNAPPROVED, dispositions["github:acme/payments#999"])

    def test_a_dispatch_violating_its_approval_is_unreconciled_not_unapproved(self) -> None:
        violating = copy.deepcopy(self.dispatch)
        violating["action"]["parameters"]["merge_method"] = "rebase"

        report = self.run_audit([change()], dispatches=[violating])

        self.assertEqual(UNRECONCILED_CHANGE_DETECTED, report.verdict)
        finding = report.findings[0]
        self.assertEqual(UNRECONCILED, finding.disposition)
        self.assertIsNotNone(finding.evidence)
        self.assertEqual("mismatch", finding.evidence.verdict)

    def test_a_dispatch_citing_an_unsupplied_approval_is_unapproved(self) -> None:
        orphan_dispatch = copy.deepcopy(self.dispatch)
        orphan_dispatch["approval_id"] = "apr_not_supplied"

        report = self.run_audit([change()], approvals=[], dispatches=[orphan_dispatch])

        self.assertEqual(UNAPPROVED_CHANGE_DETECTED, report.verdict)
        self.assertEqual("apr_not_supplied", report.findings[0].approval_id)

    def test_a_sound_dispatch_wins_over_a_failed_retry(self) -> None:
        failed_retry = copy.deepcopy(self.dispatch)
        failed_retry["dispatch_id"] = "dsp_retry"
        failed_retry["action"]["parameters"]["merge_method"] = "rebase"

        report = self.run_audit(
            [change()], dispatches=[failed_retry, self.dispatch]
        )

        self.assertEqual(COMPLETE, report.verdict)
        self.assertEqual("dsp_github_merge_123", report.findings[0].dispatch_id)

    def test_an_approval_never_executed_is_listed_separately(self) -> None:
        unused = copy.deepcopy(self.approval)
        unused["approval_id"] = "apr_never_used"
        unused["action"]["resource"]["pull_number"] = 777

        report = self.run_audit([change()], approvals=[self.approval, unused])

        self.assertEqual(COMPLETE, report.verdict)
        self.assertEqual(("apr_never_used",), report.approvals_without_change)

    def test_an_out_of_bounds_execution_is_not_also_an_unused_approval(self) -> None:
        """A change happened under this approval; it just broke its bounds.

        Reporting it as approvals_without_change as well would contradict the
        finding, which already says a change was attributed to this approval.
        """

        violating = copy.deepcopy(self.dispatch)
        violating["action"]["parameters"]["merge_method"] = "rebase"

        report = self.run_audit([change()], dispatches=[violating])

        self.assertEqual(UNRECONCILED, report.findings[0].disposition)
        self.assertEqual("apr_github_merge_123", report.findings[0].approval_id)
        self.assertEqual((), report.approvals_without_change)

    def test_no_observed_change_is_not_a_finding(self) -> None:
        report = self.run_audit([])

        self.assertEqual(NO_CHANGES_OBSERVED, report.verdict)
        self.assertEqual(0, report.to_dict()["summary"]["changes_observed"])

    def test_findings_are_ordered_by_when_the_change_occurred(self) -> None:
        report = self.run_audit(
            [
                change(3, "2025-01-03T00:00:00Z"),
                change(1, "2025-01-01T00:11:00Z"),
                change(2, "2025-01-02T00:00:00Z"),
            ],
            approvals=[],
            dispatches=[],
        )

        self.assertEqual(
            [
                "github:acme/payments#1",
                "github:acme/payments#2",
                "github:acme/payments#3",
            ],
            [finding.change.change_id for finding in report.findings],
        )

    def test_resource_identity_ignores_key_order(self) -> None:
        reordered = change()
        reordered["resource"] = {
            "pull_number": 123,
            "owner": "acme",
            "repository": "payments",
        }

        report = self.run_audit([reordered])

        self.assertEqual(COMPLETE, report.verdict)


if __name__ == "__main__":
    unittest.main()
