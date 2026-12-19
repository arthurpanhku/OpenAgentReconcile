# OpenAgentReconcile

OpenAgentReconcile reconciles three facts about a high-risk AI agent action:

1. what an external approval system approved;
2. what an agent runtime actually dispatched;
3. what the resource owner independently reports as the outcome.

The first vertical slice supports GitHub pull-request merges. It is deliberately not an agent runtime, approval UI, policy engine, or general MCP gateway.

## Status

This repository is an early MVP. Evidence is currently marked `unsigned-preview`: it is reproducible input and a verdict, not a tamper-proof attestation.

## Run the example

Python 3.11 or newer is required. There are no runtime dependencies.

```sh
PYTHONPATH=src python3 -m openagentreconcile reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch.json \
  --outcome examples/github/outcome.json
```

The command returns exit code `0` and a `verified` verdict.

To see a changed pull-request number detected:

```sh
PYTHONPATH=src python3 -m openagentreconcile reconcile \
  --approval examples/github/approval.json \
  --dispatch examples/github/dispatch-mismatch.json \
  --outcome examples/github/outcome.json
```

The command returns exit code `1`; the evidence identifies `action.resource.pull_number` as the mismatch.

Omit `--outcome` to distinguish a dispatched operation from an externally confirmed result. The verdict will be `insufficient_evidence`.

## Run tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Documentation

- [Requirements](docs/requirements.md)
- [ADR 0001: cross-system reconciliation scope](docs/adr/0001-cross-system-reconciliation-scope.md)
- [ADR 0002: evidence format compatibility](docs/adr/0002-evidence-format-compatibility.md)

