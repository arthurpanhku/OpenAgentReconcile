# OpenAgentReconcile JSON Schemas

The `v1alpha1` directory contains JSON Schema Draft 2020-12 definitions for
normalized Approval, Dispatch, Outcome, unsigned Evidence, and signed DSSE
envelopes.

The input schemas reference definitions in `common.schema.json`. Keep the files
together when using a validator that resolves relative references.

These files ship as package data inside `openagentreconcile`, so an installed
copy can reach them without a source checkout:

```python
import openagentreconcile as oar

oar.load_schema("evidence")      # one schema, as a dict
oar.load_schemas()               # every schema, keyed by file name
oar.schema_resource("evidence.schema.json")  # the packaged file itself
```

The `$id` values are the canonical identity URLs for each schema and stay the
same wherever the files are served from or stored on disk.

Schema validation establishes document shape only. A `verified` verdict still
requires semantic reconciliation, and signed evidence still requires
`oar verify` with a trusted Ed25519 public key.
