# OpenAgentReconcile JSON Schemas

The `v1alpha1` directory contains JSON Schema Draft 2020-12 definitions for
normalized Approval, Dispatch, Outcome, unsigned Evidence, and signed DSSE
envelopes.

The input schemas reference definitions in `common.schema.json`. Keep the files
together when using a validator that resolves relative references.

Schema validation establishes document shape only. A `verified` verdict still
requires semantic reconciliation, and signed evidence still requires
`oar verify` with a trusted Ed25519 public key.
