from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path

from openagentreconcile.cli import main


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"


class CLITests(unittest.TestCase):
    def invoke(self, *arguments: str) -> tuple[int, dict]:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            exit_code = main(arguments)
        return exit_code, json.loads(stdout.getvalue())

    def test_verified_exit_code(self) -> None:
        exit_code, evidence = self.invoke(
            "reconcile",
            "--approval",
            str(EXAMPLES / "approval.json"),
            "--dispatch",
            str(EXAMPLES / "dispatch.json"),
            "--outcome",
            str(EXAMPLES / "outcome.json"),
        )

        self.assertEqual(0, exit_code)
        self.assertEqual("verified", evidence["verdict"])

    def test_non_verified_exit_code(self) -> None:
        exit_code, evidence = self.invoke(
            "reconcile",
            "--approval",
            str(EXAMPLES / "approval.json"),
            "--dispatch",
            str(EXAMPLES / "dispatch-mismatch.json"),
            "--outcome",
            str(EXAMPLES / "outcome.json"),
        )

        self.assertEqual(1, exit_code)
        self.assertEqual("mismatch", evidence["verdict"])

    def test_missing_outcome_exit_code(self) -> None:
        exit_code, evidence = self.invoke(
            "reconcile",
            "--approval",
            str(EXAMPLES / "approval.json"),
            "--dispatch",
            str(EXAMPLES / "dispatch.json"),
        )

        self.assertEqual(1, exit_code)
        self.assertEqual("insufficient_evidence", evidence["verdict"])


if __name__ == "__main__":
    unittest.main()
