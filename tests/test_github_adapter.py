from __future__ import annotations

import io
import json
import unittest
import urllib.error
from typing import Any
from urllib.parse import parse_qs, urlparse

from openagentreconcile.adapters.github import (
    GitHubAPIError,
    GitHubClient,
    list_merged_pull_requests,
    observe_merge,
)


def _merged_pull(number: int, merged_at: str, *, simple: bool) -> dict[str, Any]:
    """Build a GitHub pull request payload.

    ``simple`` mirrors the list endpoint's "pull request simple" object, which
    carries no ``merged`` or ``merged_by`` field at all. Reading a missing
    field as False would report every merge in a sweep as unmerged.
    """

    payload: dict[str, Any] = {
        "number": number,
        "state": "closed",
        "merged_at": merged_at,
        "merge_commit_sha": f"{number:040x}",
        "html_url": f"https://github.com/acme/payments/pull/{number}",
        "base": {"ref": "main", "sha": "b" * 40},
        "head": {"ref": "feature", "sha": "h" * 40},
    }
    if not simple:
        payload["merged"] = True
        payload["merged_by"] = {"login": "release-bot"}
    return payload


class FakeTransport:
    """Stands in for urlopen so the suite needs no network."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.requests: list[str] = []

    def __call__(self, request: Any, timeout: float | None = None) -> Any:
        url = request.full_url
        self.requests.append(url)
        parsed = urlparse(url)
        key = parsed.path
        query = parse_qs(parsed.query)
        if key in self.routes:
            value = self.routes[key]
            if callable(value):
                value = value(query)
            if isinstance(value, Exception):
                raise value
            body = json.dumps(value).encode("utf-8")
            return _FakeResponse(body)
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b"{}"))


class _FakeResponse(io.BytesIO):
    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


class ObserveMergeTests(unittest.TestCase):
    def client(self, routes: dict[str, Any]) -> tuple[GitHubClient, FakeTransport]:
        transport = FakeTransport(routes)
        return GitHubClient(token="t", _opener=transport), transport

    def test_merged_pull_request_becomes_a_succeeded_outcome(self) -> None:
        client, _ = self.client(
            {
                "/repos/acme/payments/pulls/123": _merged_pull(
                    123, "2025-01-01T00:11:00Z", simple=False
                )
            }
        )

        outcome = observe_merge(client, "acme", "payments", 123, "dsp_1")

        self.assertEqual("succeeded", outcome.status)
        self.assertEqual("github-api", outcome.source.type)
        self.assertEqual("dsp_1", outcome.dispatch_id)
        self.assertEqual(
            {"owner": "acme", "repository": "payments", "pull_number": 123},
            outcome.resource,
        )
        self.assertTrue(outcome.details["merged"])
        self.assertEqual("reported", outcome.details["merged_basis"])
        self.assertEqual("main", outcome.details["target_branch"])
        self.assertTrue(
            outcome.details["source_record_sha256"].startswith("sha256:")
        )

    def test_unmerged_pull_request_is_reported_faithfully(self) -> None:
        payload = _merged_pull(123, "2025-01-01T00:11:00Z", simple=False)
        payload.update({"merged": False, "merged_at": None, "state": "open"})
        client, _ = self.client({"/repos/acme/payments/pulls/123": payload})

        outcome = observe_merge(client, "acme", "payments", 123, "dsp_1")

        self.assertEqual("failed", outcome.status)
        self.assertFalse(outcome.details["merged"])

    def test_the_adapter_sends_an_authorization_header(self) -> None:
        captured: list[Any] = []

        def opener(request: Any, timeout: float | None = None) -> Any:
            captured.append(dict(request.headers))
            return _FakeResponse(
                json.dumps(
                    _merged_pull(1, "2025-01-01T00:11:00Z", simple=False)
                ).encode()
            )

        client = GitHubClient(token="secret-token", _opener=opener)
        observe_merge(client, "acme", "payments", 1, "dsp_1")

        self.assertEqual("Bearer secret-token", captured[0]["Authorization"])
        self.assertEqual("openagentreconcile", captured[0]["User-agent"])

    def test_missing_repository_is_a_resource_owner_error(self) -> None:
        client, _ = self.client({})

        with self.assertRaisesRegex(GitHubAPIError, "no such resource"):
            observe_merge(client, "acme", "missing", 1, "dsp_1")

    def test_rejected_credential_is_reported_as_such(self) -> None:
        def opener(request: Any, timeout: float | None = None) -> Any:
            raise urllib.error.HTTPError(
                request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"bad creds")
            )

        client = GitHubClient(token="t", _opener=opener, max_retries=1)

        with self.assertRaisesRegex(GitHubAPIError, "rejected the credential"):
            observe_merge(client, "acme", "payments", 1, "dsp_1")


class SweepTests(unittest.TestCase):
    def _routes(self) -> dict[str, Any]:
        listed = [
            _merged_pull(123, "2025-01-01T00:11:00Z", simple=True),
            _merged_pull(124, "2025-02-01T00:00:00Z", simple=True),
            {**_merged_pull(125, "2025-01-15T00:00:00Z", simple=True), "merged_at": None},
        ]
        routes: dict[str, Any] = {"/repos/acme/payments/pulls": lambda q: listed}
        for number, merged_at in ((123, "2025-01-01T00:11:00Z"), (124, "2025-02-01T00:00:00Z")):
            routes[f"/repos/acme/payments/pulls/{number}"] = _merged_pull(
                number, merged_at, simple=False
            )
        return routes

    def test_sweep_returns_only_merges_inside_the_window(self) -> None:
        transport = FakeTransport(self._routes())
        client = GitHubClient(token="t", _opener=transport)

        changes = list_merged_pull_requests(
            client,
            "acme",
            "payments",
            since="2025-01-01T00:00:00Z",
            until="2025-01-31T00:00:00Z",
        )

        self.assertEqual(
            ["github:acme/payments#123"], [change.change_id for change in changes]
        )
        self.assertEqual("merge_pull_request", changes[0].operation)
        self.assertEqual("2025-01-01T00:11:00Z", changes[0].occurred_at)

    def test_an_unmerged_pull_request_is_not_a_change(self) -> None:
        transport = FakeTransport(self._routes())
        client = GitHubClient(token="t", _opener=transport)

        changes = list_merged_pull_requests(
            client, "acme", "payments", since="2025-01-01T00:00:00Z"
        )

        self.assertNotIn("github:acme/payments#125", [c.change_id for c in changes])

    def test_confirmation_reads_githubs_own_merged_field(self) -> None:
        transport = FakeTransport(self._routes())
        client = GitHubClient(token="t", _opener=transport)

        changes = list_merged_pull_requests(
            client, "acme", "payments", since="2025-01-01T00:00:00Z", confirm=True
        )

        self.assertTrue(changes)
        for change in changes:
            with self.subTest(change=change.change_id):
                self.assertTrue(change.details["merged"])
                self.assertEqual("reported", change.details["merged_basis"])
                self.assertEqual("release-bot", change.details["merged_by"])

    def test_without_confirmation_merged_is_derived_and_says_so(self) -> None:
        transport = FakeTransport(self._routes())
        client = GitHubClient(token="t", _opener=transport)

        changes = list_merged_pull_requests(
            client, "acme", "payments", since="2025-01-01T00:00:00Z", confirm=False
        )

        self.assertTrue(changes)
        for change in changes:
            with self.subTest(change=change.change_id):
                self.assertTrue(change.details["merged"])
                self.assertEqual(
                    "derived_from_merged_at", change.details["merged_basis"]
                )
        self.assertEqual(
            1, len(transport.requests), "confirm=False must not re-read each merge"
        )

    def test_an_inverted_window_is_refused(self) -> None:
        client = GitHubClient(token="t", _opener=FakeTransport({}))

        with self.assertRaisesRegex(GitHubAPIError, "until must not precede since"):
            list_merged_pull_requests(
                client,
                "acme",
                "payments",
                since="2025-02-01T00:00:00Z",
                until="2025-01-01T00:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
