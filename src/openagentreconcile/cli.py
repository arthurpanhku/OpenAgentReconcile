"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from .adapters.github import (
    GitHubAPIError,
    GitHubClient,
    list_merged_pull_requests,
    observe_merge,
)
from .attestation import (
    AttestationError,
    generate_key_pair,
    sign_evidence,
    verify_envelope,
)
from .audit import (
    NO_CHANGES_OBSERVED,
    COMPLETE,
    audit,
)
from .model import (
    Approval,
    Dispatch,
    ObservedChange,
    Outcome,
    ValidationError,
)
from .reconcile import reconcile


def _load_json(path: str) -> Any:
    try:
        if path == "-":
            return json.load(sys.stdin)
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read JSON from {path!r}: {exc}") from exc


def _load_bytes(path: str, description: str) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise ValidationError(f"cannot read {description} from {path!r}: {exc}") from exc


def _github_token(args: argparse.Namespace) -> str | None:
    """Resolve a GitHub credential without ever accepting one on the command line.

    A token passed as an argument leaks into shell history, process listings
    and CI logs, so it is taken from a file or the environment only.
    """

    if getattr(args, "token_file", None):
        return _load_bytes(args.token_file, "GitHub token").decode("utf-8").strip()
    for variable in ("OAR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(variable)
        if value:
            return value.strip()
    return None


def _github_client(args: argparse.Namespace) -> GitHubClient:
    return GitHubClient(token=_github_token(args), api_root=args.api_root)


def _add_github_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--owner", required=True, help="repository owner")
    parser.add_argument("--repository", required=True, help="repository name")
    parser.add_argument(
        "--token-file",
        help=(
            "file holding a GitHub token; otherwise OAR_GITHUB_TOKEN, "
            "GITHUB_TOKEN or GH_TOKEN is used"
        ),
    )
    parser.add_argument(
        "--api-root",
        default="https://api.github.com",
        help="GitHub API root, for GitHub Enterprise",
    )


def _render_json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write_output(path: str | None, value: Any) -> None:
    rendered = _render_json(value)
    if path:
        try:
            Path(path).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            raise ValidationError(f"cannot write output to {path!r}: {exc}") from exc
    else:
        print(rendered, end="")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oar",
        description="Reconcile approved AI agent actions with dispatch and outcome facts.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    reconcile_command = subparsers.add_parser(
        "reconcile", help="reconcile three normalized facts"
    )
    reconcile_command.add_argument("--approval", required=True, help="approval JSON file")
    reconcile_command.add_argument("--dispatch", required=True, help="dispatch JSON file")
    reconcile_command.add_argument(
        "--outcome",
        help="resource-owner outcome JSON file; omit to report insufficient evidence",
    )
    reconcile_command.add_argument(
        "--signing-key",
        help="Ed25519 private PEM key; emits an in-toto DSSE envelope",
    )
    reconcile_command.add_argument("-o", "--output", help="write evidence JSON here")

    keygen_command = subparsers.add_parser(
        "keygen", help="generate an Ed25519 evidence-signing key pair"
    )
    keygen_command.add_argument("--private-key", required=True, help="private PEM output")
    keygen_command.add_argument("--public-key", required=True, help="public PEM output")

    observe_command = subparsers.add_parser(
        "observe",
        help="fetch a resource owner's own record of one action",
    )
    _add_github_arguments(observe_command)
    observe_command.add_argument(
        "--pull-number", required=True, type=int, help="pull request number"
    )
    observe_command.add_argument(
        "--dispatch-id",
        required=True,
        help="the dispatch this observation is bound to",
    )
    observe_command.add_argument("-o", "--output", help="write the outcome JSON here")

    audit_command = subparsers.add_parser(
        "audit",
        help=(
            "reconcile every change the resource owner recorded in a window "
            "against the approvals meant to authorise them"
        ),
    )
    _add_github_arguments(audit_command)
    audit_command.add_argument(
        "--since", required=True, help="window start, RFC 3339"
    )
    audit_command.add_argument("--until", help="window end, RFC 3339")
    audit_command.add_argument("--base", help="only merges into this branch")
    audit_command.add_argument(
        "--approvals",
        required=True,
        help="JSON file holding an array of Approval documents",
    )
    audit_command.add_argument(
        "--dispatches",
        required=True,
        help="JSON file holding an array of Dispatch documents",
    )
    audit_command.add_argument("-o", "--output", help="write the audit report here")

    verify_command = subparsers.add_parser(
        "verify", help="verify an in-toto DSSE evidence envelope"
    )
    verify_command.add_argument("--evidence", required=True, help="signed evidence JSON")
    verify_command.add_argument("--public-key", required=True, help="Ed25519 public PEM key")
    verify_command.add_argument(
        "--require-replay",
        action="store_true",
        help=(
            "fail unless reconciliation is replayed; evidence recording another "
            "reconciler version is otherwise reported as skipped"
        ),
    )
    verify_command.add_argument("-o", "--output", help="write verification result here")
    return parser


def _reconcile_command(args: argparse.Namespace) -> int:
    approval = Approval.from_dict(_load_json(args.approval))
    dispatch = Dispatch.from_dict(_load_json(args.dispatch))
    outcome = Outcome.from_dict(_load_json(args.outcome)) if args.outcome else None
    evidence = reconcile(approval, dispatch, outcome)
    document: Any = evidence.to_dict()
    if args.signing_key:
        private_key = _load_bytes(args.signing_key, "signing key")
        document = sign_evidence(evidence, private_key)
    _write_output(args.output, document)
    return 0 if evidence.verdict == "verified" else 1


def _load_documents(path: str, label: str) -> list[Any]:
    value = _load_json(path)
    if not isinstance(value, list):
        raise ValidationError(f"{label} must be a JSON array of documents")
    return value


def _observe_command(args: argparse.Namespace) -> int:
    outcome = observe_merge(
        _github_client(args),
        args.owner,
        args.repository,
        args.pull_number,
        args.dispatch_id,
    )
    _write_output(args.output, outcome.to_dict())
    return 0 if outcome.status == "succeeded" else 1


def _audit_command(args: argparse.Namespace) -> int:
    approvals = [
        Approval.from_dict(document)
        for document in _load_documents(args.approvals, "approvals")
    ]
    dispatches = [
        Dispatch.from_dict(document)
        for document in _load_documents(args.dispatches, "dispatches")
    ]
    changes = list_merged_pull_requests(
        _github_client(args),
        args.owner,
        args.repository,
        since=args.since,
        until=args.until,
        base=args.base,
    )
    report = audit(
        changes,
        approvals,
        dispatches,
        scope={
            "provider": "github",
            "operation": "merge_pull_request",
            "owner": args.owner,
            "repository": args.repository,
            "base": args.base,
            "since": args.since,
            "until": args.until,
        },
    )
    _write_output(args.output, report.to_dict())
    return 0 if report.verdict in (COMPLETE, NO_CHANGES_OBSERVED) else 1


def _write_new_file(path: str, content: bytes, mode: int) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        descriptor = os.open(path, flags, mode)
    except FileExistsError as exc:
        raise ValidationError(f"refusing to overwrite existing key file {path!r}") from exc
    except OSError as exc:
        raise ValidationError(f"cannot create key file {path!r}: {exc}") from exc
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
    except Exception:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _keygen_command(args: argparse.Namespace) -> int:
    private_path = Path(args.private_key)
    public_path = Path(args.public_key)
    if private_path == public_path:
        raise ValidationError("private and public key paths must be different")
    if private_path.exists() or public_path.exists():
        existing = private_path if private_path.exists() else public_path
        raise ValidationError(f"refusing to overwrite existing key file {str(existing)!r}")

    private_pem, public_pem = generate_key_pair()
    _write_new_file(str(private_path), private_pem, 0o600)
    try:
        _write_new_file(str(public_path), public_pem, 0o644)
    except Exception:
        try:
            private_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    print(f"generated Ed25519 key pair: {private_path} {public_path}")
    return 0


def _verify_command(args: argparse.Namespace) -> int:
    envelope = _load_json(args.evidence)
    public_key = _load_bytes(args.public_key, "verification key")
    try:
        result = verify_envelope(
            envelope, public_key, require_replay=args.require_replay
        )
    except AttestationError as exc:
        print(f"verification failed: {exc}", file=sys.stderr)
        return 1
    if not result.replayed:
        print(
            f"warning: reconciliation was not replayed ({result.replay_status}); "
            "the signature and evidence digest are valid, but this build did not "
            "reproduce the signed verdict",
            file=sys.stderr,
        )
    _write_output(args.output, result.to_dict())
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "reconcile":
            return _reconcile_command(args)
        if args.command == "observe":
            return _observe_command(args)
        if args.command == "audit":
            return _audit_command(args)
        if args.command == "keygen":
            return _keygen_command(args)
        if args.command == "verify":
            return _verify_command(args)
        raise AssertionError(f"unsupported command: {args.command}")
    except GitHubAPIError as exc:
        print(f"resource owner error: {exc}", file=sys.stderr)
        return 3
    except (ValidationError, AttestationError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
