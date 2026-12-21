<div align="center">

<img src="assets/brand/logo.svg" alt="OpenAgentReconcile logo" width="144">

# OpenAgentReconcile

### Approval-to-outcome reconciliation for high-risk AI agent actions

Connect approval systems, agent runtimes, and resource owners to verify that the
action that was approved matches what was dispatched and what actually happened.

<p>
  <a href="https://github.com/arthurpanhku/OpenAgentReconcile/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/arthurpanhku/OpenAgentReconcile/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
  <img alt="Project status: alpha" src="https://img.shields.io/badge/status-alpha-f59e0b">
  <img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="Cryptography: Ed25519" src="https://img.shields.io/badge/crypto-Ed25519-2ea44f">
  <img alt="Evidence format: in-toto DSSE" src="https://img.shields.io/badge/evidence-in--toto%20DSSE-7c3aed">
</p>

[Why](#why-openagentreconcile) ·
[How it works](#how-it-works) ·
[Quick start](#quick-start) ·
[Capabilities](#capabilities) ·
[Security](#security-and-trust-model) ·
[Roadmap](#roadmap) ·
[License](#license)

</div>

> [!IMPORTANT]
> OpenAgentReconcile is an early alpha. Plain `oar reconcile` output is marked
> `unsigned-preview`. Use an Ed25519 signing key to produce an in-toto DSSE
> attestation, and distribute the trusted public key through a separate channel.

## Why OpenAgentReconcile?

Agent platforms already provide approvals, traces, policies, and tool gateways.
Those systems usually know only one part of the story:

- an **approval system** knows what a reviewer allowed;
- an **agent runtime** knows what tool call it dispatched;
- a **resource owner** such as GitHub knows the final external state.

A runtime trace saying “the merge tool succeeded” is not the same as GitHub
confirming that the approved pull request was merged. OpenAgentReconcile joins
these independent facts and produces a field-level, machine-readable verdict.

It is deliberately **not** an agent runtime, approval UI, policy engine, or
general-purpose MCP gateway.

## How it works

```text
Approval System       Agent Runtime       Resource Owner
      │                     │                   │
      │ Approval            │ Dispatch          │ Outcome
      └──────────────┬──────┴─────────────┬─────┘
                     ▼                    ▼
                    OpenAgentReconcile
                             │
                   Verdict + Evidence
```

For the first supported profile—GitHub pull-request merges—the reconciler checks:

1. the dispatch references the supplied approval;
2. the dispatch occurred inside the approval window;
3. repository, pull request, target branch, and merge method match exactly;
4. the outcome refers to the same dispatch and resource;
5. GitHub confirms the pull request is merged and supplies a merge commit SHA.

If the approved PR is `123` but the runtime dispatches PR `124`, the result is:

```text
verdict: mismatch
path: action.resource.pull_number
expected: 123
actual: 124
```

## Quick start

### Requirements

- Python 3.11 or newer
- `cryptography` (installed automatically)

### Install from source

```sh
git clone https://github.com/arthurpanhku/OpenAgentReconcile.git
cd OpenAgentReconcile

python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

### Reconcile a verified GitHub merge

```sh
oar reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json \
  --outcome examples/github/outcome.json
```

The command exits with code `0` and emits an evidence document:

```json
{
  "evidence_format": "unsigned-preview",
  "reconciler_version": "1",
  "checks": [
    {
      "name": "approval_binding",
      "status": "pass"
    },
    {
      "name": "semantic_match",
      "status": "pass"
    },
    {
      "name": "github_merged",
      "status": "pass"
    }
  ],
  "verdict": "verified"
}
```

The real output includes the normalized Approval, Dispatch, Outcome, and every
check used to reach the verdict.

### Detect a changed pull request

```sh
oar reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch-mismatch.json \
  --outcome examples/github/outcome.json
```

This exits with code `1` and identifies
`action.resource.pull_number` as the mismatched field.

### Distinguish dispatch from confirmed outcome

Omit `--outcome` when no resource-owner observation is available:

```sh
oar reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json
```

The result is `insufficient_evidence`, not `verified`. A tool response or
runtime trace alone does not prove the external side effect.

### Sign and independently verify evidence

Generate a local Ed25519 key pair. Existing key files are never overwritten:

```sh
oar keygen --private-key oar-signing.pem --public-key oar-signing.pub.pem
```

The private key is unencrypted and created with mode `0600`; treat this command
as a local/MVP workflow, keep the key out of version control, and distribute
only the public key. Production deployments should use a dedicated secret or
KMS integration when one becomes available.

Create a signed in-toto DSSE envelope:

```sh
oar reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json \
  --outcome examples/github/outcome.json \
  --signing-key oar-signing.pem \
  --output evidence.dsse.json
```

Verify it offline with the trusted public key:

```sh
oar verify \
  --evidence evidence.dsse.json \
  --public-key oar-signing.pub.pem
```

The verifier checks the DSSE signature, in-toto Statement type, OAR predicate,
key ID, and the SHA-256 binding between the statement subject and Evidence. It
also reruns deterministic reconciliation and rejects a signed but inconsistent
Verdict or check list. Signed payload bytes use RFC 8785 JCS canonicalization.

Replay comparison covers the verdict, the check order, and each check's `name`,
`status`, `path`, `expected`, and `actual`. It deliberately excludes the
human-readable `message`: a message asserts nothing, and the signature already
covers it byte for byte, so including it would make every previously signed
envelope unverifiable as soon as a release rewords one sentence.

Evidence therefore records a `reconciler_version` — the version of the
reconciliation *semantics*, bumped when what the reconciler asserts changes and
not when a message is reworded. A verifier replays reconciliation only when that
version matches its own implementation:

```json
{
  "signature_status": "verified",
  "reconciler_version": "1",
  "verifier_reconciler_version": "1",
  "replay_status": "verified",
  "verdict": "verified"
}
```

When the versions differ, the signature and digest are still verified but
`replay_status` becomes `skipped-version-mismatch` and a warning goes to stderr,
because a build cannot reproduce semantics it does not implement. Auditors who
must not accept a signature alone can reject that case:

```sh
oar verify \
  --evidence evidence.dsse.json \
  --public-key oar-signing.pub.pem \
  --require-replay
```

## Capabilities

| Capability | Status |
| --- | --- |
| Versioned Approval, Dispatch, and Outcome models | Available |
| Deterministic, field-level semantic comparison | Available |
| GitHub `merge_pull_request` profile | Available |
| Resource-owner source and event-order validation | Available |
| JSON CLI input and evidence output | Available |
| Published JSON Schemas, shipped as package data | Available |
| in-toto DSSE Evidence with Ed25519 | Available |
| Offline signature verifier | Available |
| Versioned replay semantics for signed evidence | Available |
| OpenAI Agents SDK adapter | Planned |
| Google ADK adapter | Planned |
| Microsoft Agent Framework adapter | Planned |
| MCP dispatch adapter | Planned |
| Live GitHub outcome adapter | Planned |
| Stateful replay protection | Planned |

## Verdicts and exit codes

| Verdict | Meaning | Exit code |
| --- | --- | ---: |
| `verified` | Approval, Dispatch, and Outcome agree | 0 |
| `mismatch` | An identity, binding, resource, or parameter differs | 1 |
| `expired` | Dispatch occurred after approval expiration | 1 |
| `unapproved` | The approval source did not explicitly approve the action | 1 |
| `execution_failed` | The resource owner confirms the operation failed | 1 |
| `insufficient_evidence` | Outcome is missing or cannot prove the side effect | 1 |
| Input error | JSON or schema validation failed | 2 |

These exit codes apply to `oar reconcile`. `oar verify` returns `0` when the
signature, structure, digest, and deterministic replay are valid—even when the
signed Verdict is non-`verified`; it returns `1` for an integrity failure and
`2` for an unreadable input or key.

## Architecture

The current implementation has four intentionally small layers:

- **Core models** parse and validate normalized facts.
- **Semantic reconciler** performs deterministic checks without network,
  database, or system-clock access.
- **CLI** loads JSON inputs and emits a complete evidence document.
- **Attestation layer** wraps Evidence in an in-toto Statement and DSSE envelope
  without changing reconciliation semantics.

Vendor-specific data belongs in adapters. GitHub-specific outcome rules stay in
the GitHub profile instead of leaking into the generic data model.

The published JSON Schemas ship as package data, so an installed
OpenAgentReconcile can validate documents against the exact schemas it was
built with, without assuming a source checkout:

```python
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

import openagentreconcile as oar

common = oar.load_schema("common")
registry = Registry().with_resource(common["$id"], Resource.from_contents(common))
Draft202012Validator(oar.load_schema("evidence"), registry=registry).validate(document)
```

`oar.load_schemas()` returns every published schema, and
`oar.schema_resource(name)` returns the packaged file itself for callers that
need a path or raw bytes.

See the [requirements](docs/requirements.md) for the complete model and
acceptance criteria.

## Security and trust model

OpenAgentReconcile verifies **semantic consistency** and can cryptographically
seal the resulting Evidence. These are separate guarantees: a valid signature
does not make an untrusted input source truthful.

### What it can detect

- an approval ID bound to the wrong dispatch;
- repository, PR number, target branch, or merge method substitution;
- dispatch outside the approval validity window;
- an outcome bound to another dispatch or resource;
- a runtime self-report presented as GitHub confirmation;
- missing, failed, or incomplete external outcome evidence.

### What it does not yet prove

- that an adapter did not falsify its source record before normalization;
- that three compromised source systems did not coordinate consistent false data;
- that GitHub or another resource owner was not itself compromised.

Unsigned output can still be replaced after generation. Signed DSSE output
detects modification, but only when the verifier already trusts the supplied
public key.

The project does not invent a signature or Merkle-log protocol. See the
[in-toto/DSSE decision](docs/adr/0003-in-toto-dsse-attestations.md) for the exact
format and trust boundary.

## Roadmap

- [x] Define the cross-system reconciliation boundary
- [x] Implement versioned core models
- [x] Implement GitHub PR merge reconciliation
- [x] Add deterministic CLI output and exit codes
- [x] Cover success, mismatch, expiration, missing outcome, and failed execution
- [x] Publish v1alpha1 JSON Schemas
- [x] Add in-toto DSSE signing and offline Ed25519 verification
- [ ] Publish an adapter contract and SDK
- [ ] Add an MCP Dispatch adapter
- [ ] Add a live GitHub Outcome adapter
- [ ] Add source-record digests and secret filtering
- [ ] Add stateful approval consumption and replay detection

## Development

Install development dependencies and run the complete test suite:

```sh
python -m pip install -e '.[dev]'
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Run the CLI directly without installing:

```sh
PYTHONPATH=src python3 -m openagentreconcile reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json \
  --outcome examples/github/outcome.json
```

After dependencies are installed, the test suite runs without network access.

Continuous integration runs the same suite on Python 3.11, 3.12, and 3.13, checks
the installed `oar` console script and its exit codes, and builds the sdist and
wheel. See [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

## Documentation

- [Project requirements](docs/requirements.md)
- [ADR 0001: Cross-system reconciliation scope](docs/adr/0001-cross-system-reconciliation-scope.md)
- [ADR 0002: Evidence format compatibility](docs/adr/0002-evidence-format-compatibility.md)
- [ADR 0003: in-toto DSSE attestations](docs/adr/0003-in-toto-dsse-attestations.md)
- [ADR 0004: Replay semantics and reconciler versioning](docs/adr/0004-replay-semantics-versioning.md)
- [Published JSON Schemas](src/openagentreconcile/schemas/README.md)
- [Logo and brand assets](assets/brand/README.md)

## Contributing

The project is at an early design stage, and focused feedback is especially
valuable. Open an issue before a large change so adapters, evidence formats, and
trust assumptions can be discussed before implementation.

Bug reports and pull requests should include a minimal reproducible input set:
Approval, Dispatch, Outcome, expected Verdict, and the security assumption being
tested.

By contributing, you agree that your contributions are licensed under the
Apache License 2.0.

## License

Licensed under the [Apache License, Version 2.0](LICENSE).

```text
Copyright The OpenAgentReconcile contributors

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    https://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```
