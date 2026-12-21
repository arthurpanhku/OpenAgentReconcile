from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from openagentreconcile import Approval, Dispatch, Outcome, reconcile
from openagentreconcile.attestation import generate_key_pair, sign_evidence
from openagentreconcile.resources import (
    SCHEMA_NAMES,
    SchemaNotFound,
    load_schema,
    load_schemas,
    schema_directory,
    schema_resource,
)


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples" / "github"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class SchemaTests(unittest.TestCase):
    """Validate against the schemas the package actually publishes.

    These resolve through importlib.resources rather than a source path, so a
    schema missing from package-data fails here instead of shipping broken.
    """

    @classmethod
    def setUpClass(cls) -> None:
        common = load_schema("common")
        cls.registry = Registry().with_resource(
            common["$id"], Resource.from_contents(common)
        )

    def validate(self, schema_name: str, document: dict) -> None:
        schema = load_schema(schema_name)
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


class PackagedSchemaTests(unittest.TestCase):
    """Guard the packaging itself.

    The schemas were previously declared through a setuptools data-files
    table, which installs them under sys.prefix/share rather than inside the
    package: unreachable through importlib.resources, and absent entirely from
    an editable install, while the README advertised them as published.
    """

    def test_every_published_schema_is_reachable_from_the_package(self) -> None:
        for name in SCHEMA_NAMES:
            with self.subTest(schema=name):
                self.assertTrue(schema_resource(name).is_file())
                self.assertEqual(
                    "https://json-schema.org/draft/2020-12/schema",
                    load_schema(name)["$schema"],
                )

    def test_schema_names_match_the_packaged_directory(self) -> None:
        packaged = sorted(
            entry.name
            for entry in schema_directory().iterdir()
            if entry.name.endswith(".schema.json")
        )
        self.assertEqual(sorted(SCHEMA_NAMES), packaged)

    def test_load_schema_accepts_a_bare_name(self) -> None:
        self.assertEqual(load_schema("approval"), load_schema("approval.schema.json"))

    def test_load_schemas_returns_every_published_schema(self) -> None:
        self.assertEqual(sorted(SCHEMA_NAMES), sorted(load_schemas()))

    def test_unknown_schema_raises(self) -> None:
        with self.assertRaises(SchemaNotFound):
            load_schema("nonexistent")

    def test_published_schema_ids_are_versioned_urls(self) -> None:
        for name in SCHEMA_NAMES:
            with self.subTest(schema=name):
                self.assertEqual(
                    f"https://openagentreconcile.dev/schemas/v1alpha1/{name}",
                    load_schema(name)["$id"],
                )


if __name__ == "__main__":
    unittest.main()
