"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .model import Approval, Dispatch, Outcome, ValidationError
from .reconcile import reconcile


def _load_json(path: str) -> Any:
    try:
        if path == "-":
            return json.load(sys.stdin)
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read JSON from {path!r}: {exc}") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oar",
        description="Reconcile approved AI agent actions with dispatch and outcome facts.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    command = subparsers.add_parser("reconcile", help="reconcile three normalized facts")
    command.add_argument("--approval", required=True, help="approval JSON file")
    command.add_argument("--dispatch", required=True, help="dispatch JSON file")
    command.add_argument(
        "--outcome",
        help="resource-owner outcome JSON file; omit to report insufficient evidence",
    )
    command.add_argument("-o", "--output", help="write evidence JSON to this file")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        approval = Approval.from_dict(_load_json(args.approval))
        dispatch = Dispatch.from_dict(_load_json(args.dispatch))
        outcome = Outcome.from_dict(_load_json(args.outcome)) if args.outcome else None
        evidence = reconcile(approval, dispatch, outcome)
    except ValidationError as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(evidence.to_dict(), indent=2, sort_keys=True, ensure_ascii=False)
    if args.output:
        try:
            Path(args.output).write_text(rendered + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"output error: {exc}", file=sys.stderr)
            return 2
    else:
        print(rendered)
    return 0 if evidence.verdict == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())

