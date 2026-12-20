<div align="center">

<img src="assets/brand/logo.svg" alt="OpenAgentReconcile logo" width="144">

# OpenAgentReconcile

### Approval-to-outcome reconciliation for high-risk AI agent actions

Connect approval systems, agent runtimes, and resource owners to verify that the
action that was approved matches what was dispatched and what actually happened.

<p>
  <img alt="Project status: alpha" src="https://img.shields.io/badge/status-alpha-f59e0b">
  <img alt="Python 3.11 or newer" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="Zero runtime dependencies" src="https://img.shields.io/badge/runtime_dependencies-0-2ea44f">
  <img alt="Evidence format: unsigned preview" src="https://img.shields.io/badge/evidence-unsigned--preview-7c3aed">
</p>

[Why](#why-openagentreconcile) ·
[How it works](#how-it-works) ·
[Quick start](#quick-start) ·
[Capabilities](#capabilities) ·
[Security](#security-and-trust-model) ·
[Roadmap](#roadmap)

</div>

> [!IMPORTANT]
> OpenAgentReconcile is an early alpha. Evidence is currently marked
> `unsigned-preview`: it is a deterministic reconciliation record, not yet a
> tamper-proof attestation.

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
- No runtime dependencies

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

## Capabilities

| Capability | Status |
| --- | --- |
| Versioned Approval, Dispatch, and Outcome models | Available |
| Deterministic, field-level semantic comparison | Available |
| GitHub `merge_pull_request` profile | Available |
| Resource-owner source and event-order validation | Available |
| JSON CLI input and evidence output | Available |
| OpenAI Agents SDK adapter | Planned |
| Google ADK adapter | Planned |
| Microsoft Agent Framework adapter | Planned |
| MCP dispatch adapter | Planned |
| Live GitHub outcome adapter | Planned |
| Stateful replay protection | Planned |
| Signed Provetrail/in-toto-compatible evidence | Researching |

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

## Architecture

The current implementation has three intentionally small layers:

- **Core models** parse and validate normalized facts.
- **Semantic reconciler** performs deterministic checks without network,
  database, or system-clock access.
- **CLI** loads JSON inputs and emits a complete evidence document.

Vendor-specific data belongs in adapters. GitHub-specific outcome rules stay in
the GitHub profile instead of leaking into the generic data model.

See the [requirements](docs/requirements.md) for the complete model and
acceptance criteria.

## Security and trust model

OpenAgentReconcile currently verifies **semantic consistency**, not
cryptographic provenance.

### What it can detect

- an approval ID bound to the wrong dispatch;
- repository, PR number, target branch, or merge method substitution;
- dispatch outside the approval validity window;
- an outcome bound to another dispatch or resource;
- a runtime self-report presented as GitHub confirmation;
- missing, failed, or incomplete external outcome evidence.

### What it does not yet prove

- that an `unsigned-preview` evidence file was not replaced after generation;
- that an adapter did not falsify its source record before normalization;
- that three compromised source systems did not coordinate consistent false data;
- that GitHub or another resource owner was not itself compromised.

The project will not invent a new signature or Merkle-log protocol. Signed
evidence will be added only after the
[Provetrail/in-toto compatibility decision](docs/adr/0002-evidence-format-compatibility.md).

## Roadmap

- [x] Define the cross-system reconciliation boundary
- [x] Implement versioned core models
- [x] Implement GitHub PR merge reconciliation
- [x] Add deterministic CLI output and exit codes
- [x] Cover success, mismatch, expiration, missing outcome, and failed execution
- [ ] Publish an adapter contract and SDK
- [ ] Add an MCP Dispatch adapter
- [ ] Add a live GitHub Outcome adapter
- [ ] Add source-record digests and secret filtering
- [ ] Select a Provetrail/in-toto evidence profile
- [ ] Add stateful approval consumption and replay detection

## Development

Run the complete test suite:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Run the CLI directly without installing:

```sh
PYTHONPATH=src python3 -m openagentreconcile reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json \
  --outcome examples/github/outcome.json
```

The core package has no third-party runtime dependencies, so tests run offline.

## Documentation

- [Project requirements](docs/requirements.md)
- [ADR 0001: Cross-system reconciliation scope](docs/adr/0001-cross-system-reconciliation-scope.md)
- [ADR 0002: Evidence format compatibility](docs/adr/0002-evidence-format-compatibility.md)
- [Logo and brand assets](assets/brand/README.md)

## Contributing

The project is at an early design stage, and focused feedback is especially
valuable. Open an issue before a large change so adapters, evidence formats, and
trust assumptions can be discussed before implementation.

Bug reports and pull requests should include a minimal reproducible input set:
Approval, Dispatch, Outcome, expected Verdict, and the security assumption being
tested.
