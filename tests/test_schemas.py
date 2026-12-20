from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from openagentreconcile import Approval, Dispatch, Outcome, reconcile
from openagentreconcile.attestation import generate_key_pair, sign_evidence


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"
SCHEMAS = ROOT / "schemas" / "v1alpha1"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class SchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        common = load_json(SCHEMAS / "common.schema.json")
        cls.registry = Registry().with_resource(
            common["$id"], Resource.from_contents(common)
        )

    def validate(self, schema_name: str, document: dict) -> None:
        schema = load_json(SCHEMAS / schema_name)
        Draft202012Validator(
            schema,
            registry=self.registry,
            format_checker=FormatChecker(),
        ).validate(document)

    def test_normalized_examples_match_published_schemas(self) -> None:
        self.validate("approval.schema.json", load_json(EXAMPLES / "approval.json"))
        self.validate("dispatch.schema.json", load_json(EXAMPLES / "dispatch.json"))
        self.validate("outcome.schema.json", load_json(EXAMPLES / "outcome.json"))

    def test_unsigned_and_signed_evidence_match_published_schemas(self) -> None:
        evidence = reconcile(
            Approval.from_dict(load_json(EXAMPLES / "approval.json")),
            Dispatch.from_dict(load_json(EXAMPLES / "dispatch.json")),
            Outcome.from_dict(load_json(EXAMPLES / "outcome.json")),
        )
        self.validate("evidence.schema.json", evidence.to_dict())

        private_key, _ = generate_key_pair()
        envelope = sign_evidence(evidence, private_key)
        self.validate("attestation-envelope.schema.json", envelope)


if __name__ == "__main__":
    unittest.main()
