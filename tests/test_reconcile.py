from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from openagentreconcile import Approval, Dispatch, Outcome, ValidationError, reconcile


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


class ReconcileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.approval = load("approval.json")
        self.dispatch = load("dispatch.json")
        self.outcome = load("outcome.json")

    def reconcile(self, outcome: dict | None = None):
        return reconcile(
            Approval.from_dict(self.approval),
            Dispatch.from_dict(self.dispatch),
            Outcome.from_dict(outcome if outcome is not None else self.outcome),
        )

    def test_verified_github_merge(self) -> None:
        evidence = self.reconcile()

        self.assertEqual("verified", evidence.verdict)
        self.assertEqual("unsigned-preview", evidence.evidence_format)
        self.assertTrue(all(check.status == "pass" for check in evidence.checks))

    def test_changed_pull_request_is_mismatch(self) -> None:
        self.dispatch["action"]["resource"]["pull_number"] = 124

        evidence = self.reconcile()

        self.assertEqual("mismatch", evidence.verdict)
        failed_paths = {check.path for check in evidence.checks if check.status == "fail"}
        self.assertIn("action.resource.pull_number", failed_paths)

    def test_expired_approval_uses_dispatch_time(self) -> None:
        self.approval["expires_at"] = "2025-01-01T00:05:00Z"
        self.dispatch["observed_at"] = "2025-01-01T00:06:00Z"

        evidence = self.reconcile()

        self.assertEqual("expired", evidence.verdict)

    def test_missing_outcome_is_insufficient_evidence(self) -> None:
        evidence = reconcile(
            Approval.from_dict(self.approval),
            Dispatch.from_dict(self.dispatch),
            None,
        )

        self.assertEqual("insufficient_evidence", evidence.verdict)

    def test_resource_owner_failure_is_execution_failed(self) -> None:
        self.outcome["status"] = "failed"
        self.outcome["details"] = {"merged": False}

        evidence = self.reconcile()

        self.assertEqual("execution_failed", evidence.verdict)

    def test_outcome_for_other_dispatch_is_mismatch(self) -> None:
        self.outcome["dispatch_id"] = "dsp_other"

        evidence = self.reconcile()

        self.assertEqual("mismatch", evidence.verdict)

    def test_missing_required_github_field_is_not_verified(self) -> None:
        del self.approval["action"]["parameters"]["target_branch"]
        del self.dispatch["action"]["parameters"]["target_branch"]

        evidence = self.reconcile()

        self.assertEqual("insufficient_evidence", evidence.verdict)
        failed_paths = {check.path for check in evidence.checks if check.status == "fail"}
        self.assertIn("action.parameters.target_branch", failed_paths)

    def test_runtime_self_report_is_not_resource_owner_confirmation(self) -> None:
        self.outcome["source"]["type"] = "demo-agent-runtime"

        evidence = self.reconcile()

        self.assertEqual("insufficient_evidence", evidence.verdict)

    def test_outcome_cannot_predate_dispatch(self) -> None:
        self.outcome["observed_at"] = "2025-01-01T00:09:00Z"

        evidence = self.reconcile()

        self.assertEqual("mismatch", evidence.verdict)

    def test_invalid_schema_version_fails_closed(self) -> None:
        invalid = copy.deepcopy(self.approval)
        invalid["schema_version"] = "unknown/v9"

        with self.assertRaises(ValidationError):
            Approval.from_dict(invalid)


if __name__ == "__main__":
    unittest.main()


