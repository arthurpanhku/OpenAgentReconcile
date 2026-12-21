"""Access to the JSON Schemas published with this package.

The schema files ship as package data, so they are reachable from an
installed wheel, an editable install, and a zip import alike, without
assuming a source checkout or a particular ``sys.prefix`` layout.
"""

from __future__ import annotations

import json
from importlib.abc import Traversable
from importlib.resources import files
from typing import Any


SCHEMA_DIRECTORY = "schemas"

#: The published schema version directory.
SCHEMA_SET = "v1alpha1"

#: Schema file names published under :data:`SCHEMA_SET`.
SCHEMA_NAMES: tuple[str, ...] = (
    "approval.schema.json",
    "attestation-envelope.schema.json",
    "audit-report.schema.json",
    "common.schema.json",
    "dispatch.schema.json",
    "evidence.schema.json",
    "observed-change.schema.json",
    "outcome.schema.json",
)


class SchemaNotFound(LookupError):
    """Raised when a requested schema is not published with this package."""


def schema_directory(schema_set: str = SCHEMA_SET) -> Traversable:
    """Return the packaged directory holding a published schema set."""

    return files(__package__).joinpath(SCHEMA_DIRECTORY, schema_set)


def schema_resource(name: str, schema_set: str = SCHEMA_SET) -> Traversable:
    """Return the packaged resource for one published schema."""

    resource = schema_directory(schema_set).joinpath(name)
    if not resource.is_file():
        raise SchemaNotFound(
            f"{schema_set}/{name} is not published with this package"
        )
    return resource


def load_schema(name: str, schema_set: str = SCHEMA_SET) -> dict[str, Any]:
    """Load one published JSON Schema.

    ``name`` may be given with or without the ``.schema.json`` suffix, so
    both ``"approval"`` and ``"approval.schema.json"`` resolve.
    """

    filename = name if name.endswith(".schema.json") else f"{name}.schema.json"
    text = schema_resource(filename, schema_set).read_text(encoding="utf-8")
    return json.loads(text)


def load_schemas(schema_set: str = SCHEMA_SET) -> dict[str, dict[str, Any]]:
    """Load every published JSON Schema, keyed by file name."""

    return {name: load_schema(name, schema_set) for name in SCHEMA_NAMES}
