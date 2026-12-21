"""Live GitHub Outcome adapter.

This is the layer that makes a ``verified`` verdict mean something. Without
it, ``outcome.source.type`` is a string the caller writes, so a runtime can
label its own self-report ``github-api`` and reconcile against itself. Here
the record is fetched from GitHub with the operator's own credential, and the
raw response is digested so the evidence binds to the bytes GitHub returned.

The adapter only observes. It never merges, closes or writes anything.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator, Mapping

from ..model import SCHEMA_VERSION, ObservedChange, Outcome, Source, parse_timestamp


GITHUB_API_ROOT = "https://api.github.com"
GITHUB_SOURCE_TYPE = "github-api"
USER_AGENT = "openagentreconcile"

PROVIDER = "github"
MERGE_OPERATION = "merge_pull_request"

#: GitHub's merge_method is not recoverable from a merged pull request: the
#: API reports the resulting commit, not which button produced it. Callers that
#: need it must supply what the approval specified; the reconciler then checks
#: the dispatch against the approval, not against GitHub.
UNOBSERVABLE_FIELDS = ("merge_method",)


class GitHubAPIError(RuntimeError):
    """Raised when GitHub cannot be reached or refuses a request."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class GitHubClient:
    """A minimal, read-only GitHub REST client built on the standard library.

    Deliberately not a dependency on requests or PyGithub: an audit tool that
    runs in someone else's CI should add as little to their dependency tree as
    possible.
    """

    token: str | None = None
    api_root: str = GITHUB_API_ROOT
    timeout: float = 30.0
    max_retries: int = 3
    _opener: Any = field(default=None, repr=False)

    def _request(self, path: str, parameters: Mapping[str, Any] | None = None) -> Any:
        url = f"{self.api_root.rstrip('/')}/{path.lstrip('/')}"
        if parameters:
            url = f"{url}?{urllib.parse.urlencode(parameters)}"
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = urllib.request.Request(url, headers=headers, method="GET")
        opener = self._opener or urllib.request.urlopen

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                with opener(request, timeout=self.timeout) as response:
                    payload = response.read()
                return json.loads(payload)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:200]
                if exc.code in (403, 429) and attempt + 1 < self.max_retries:
                    last_error = exc
                    time.sleep(2**attempt)
                    continue
                if exc.code == 401:
                    raise GitHubAPIError(
                        f"GitHub rejected the credential for {url}: {detail}"
                    ) from exc
                if exc.code == 404:
                    raise GitHubAPIError(
                        f"GitHub has no such resource, or the credential cannot "
                        f"see it: {url}"
                    ) from exc
                raise GitHubAPIError(f"GitHub returned {exc.code} for {url}: {detail}") from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt + 1 < self.max_retries:
                    last_error = exc
                    time.sleep(2**attempt)
                    continue
                raise GitHubAPIError(f"cannot reach GitHub at {url}: {exc}") from exc
        raise GitHubAPIError(f"cannot reach GitHub at {url}: {last_error}")

    def pull_request(self, owner: str, repository: str, pull_number: int) -> Any:
        return self._request(f"repos/{owner}/{repository}/pulls/{pull_number}")

    def pull_requests(
        self,
        owner: str,
        repository: str,
        *,
        base: str | None = None,
        per_page: int = 100,
        max_pages: int = 20,
    ) -> Iterator[Any]:
        """Yield closed pull requests, most recently updated first."""

        for page in range(1, max_pages + 1):
            parameters: dict[str, Any] = {
                "state": "closed",
                "sort": "updated",
                "direction": "desc",
                "per_page": per_page,
                "page": page,
            }
            if base:
                parameters["base"] = base
            batch = self._request(f"repos/{owner}/{repository}/pulls", parameters)
            if not isinstance(batch, list):
                raise GitHubAPIError("GitHub returned an unexpected pull request list")
            yield from batch
            if len(batch) < per_page:
                return


def _source(owner: str, repository: str, pull_number: int) -> Source:
    return Source(
        type=GITHUB_SOURCE_TYPE,
        reference=f"{GITHUB_API_ROOT}/repos/{owner}/{repository}/pulls/{pull_number}",
    )


def _source_record_digest(payload: Mapping[str, Any]) -> str:
    """Digest the fields this adapter read, so evidence binds to them.

    Digesting the whole response would bind the evidence to volatile counters
    such as comment totals, which change long after the merge and would make a
    re-observation of the same merge look like a different fact.
    """

    observed = {
        key: payload.get(key)
        for key in (
            "number",
            "state",
            "merged",
            "merged_at",
            "merge_commit_sha",
            "html_url",
        )
    }
    observed["base_ref"] = _nested(payload, "base", "ref")
    observed["head_sha"] = _nested(payload, "head", "sha")
    observed["merged_by"] = _nested(payload, "merged_by", "login")
    serialized = json.dumps(observed, sort_keys=True, separators=(",", ":"))
    return f"sha256:{hashlib.sha256(serialized.encode('utf-8')).hexdigest()}"


def _nested(payload: Mapping[str, Any], *keys: str) -> Any:
    value: Any = payload
    for key in keys:
        if not isinstance(value, Mapping):
            return None
        value = value.get(key)
    return value


def _merged(payload: Mapping[str, Any]) -> tuple[bool, str]:
    """Decide whether GitHub says this pull request merged, and on what basis.

    The list endpoint returns GitHub's "pull request simple" object, which has
    no ``merged`` field at all; only the single-pull-request endpoint does.
    Reading a missing field as False would report every merge in a sweep as
    unmerged, so it is derived from ``merged_at``, which GitHub sets only on a
    merge.

    The basis is recorded rather than smoothed over: a derived value and a
    value GitHub stated outright are different grades of evidence, and an
    auditor reading the evidence is entitled to tell them apart.
    """

    if "merged" in payload:
        return bool(payload.get("merged")), "reported"
    return payload.get("merged_at") is not None, "derived_from_merged_at"


def _details(payload: Mapping[str, Any]) -> dict[str, Any]:
    merged, basis = _merged(payload)
    details: dict[str, Any] = {
        "merged": merged,
        "merged_basis": basis,
        "state": payload.get("state"),
        "source_record_sha256": _source_record_digest(payload),
    }
    for key, value in (
        ("merge_commit_sha", payload.get("merge_commit_sha")),
        ("merged_at", payload.get("merged_at")),
        ("target_branch", _nested(payload, "base", "ref")),
        ("head_sha", _nested(payload, "head", "sha")),
        ("merged_by", _nested(payload, "merged_by", "login")),
        ("html_url", payload.get("html_url")),
    ):
        if value is not None:
            details[key] = value
    return details


def _resource(owner: str, repository: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    number = payload.get("number")
    if not isinstance(number, int) or isinstance(number, bool):
        raise GitHubAPIError("GitHub response has no usable pull request number")
    return {"owner": owner, "repository": repository, "pull_number": number}


def observe_merge(
    client: GitHubClient,
    owner: str,
    repository: str,
    pull_number: int,
    dispatch_id: str,
    *,
    observed_at: str | None = None,
) -> Outcome:
    """Fetch GitHub's record of one pull request as a normalized Outcome.

    The Outcome reports what GitHub says, including that a pull request is not
    merged. Turning that into a verdict is the reconciler's job, so an
    unmerged pull request is a faithful observation here and an
    ``execution_failed`` or ``insufficient_evidence`` verdict there.
    """

    payload = client.pull_request(owner, repository, pull_number)
    if not isinstance(payload, Mapping):
        raise GitHubAPIError("GitHub returned an unexpected pull request document")

    merged, _ = _merged(payload)
    return Outcome(
        schema_version=SCHEMA_VERSION,
        outcome_id=f"github:{owner}/{repository}#{pull_number}",
        source=_source(owner, repository, pull_number),
        dispatch_id=dispatch_id,
        observed_at=observed_at or _utc_now(),
        status="succeeded" if merged else "failed",
        resource=_resource(owner, repository, payload),
        details=_details(payload),
    )


def list_merged_pull_requests(
    client: GitHubClient,
    owner: str,
    repository: str,
    *,
    since: str,
    until: str | None = None,
    base: str | None = None,
    observed_at: str | None = None,
    confirm: bool = True,
) -> list[ObservedChange]:
    """Enumerate merges the resource owner recorded in a window.

    This is the completeness side of reconciliation, and the reason this
    adapter exists: the list comes from GitHub, so it includes merges that no
    agent runtime, approval system or dispatch log knows about.

    With ``confirm`` each candidate is re-read from the single-pull-request
    endpoint, so ``merged`` is GitHub's own field rather than one derived from
    ``merged_at``. That costs one request per merge, which an audit sweep can
    afford and should prefer; pass ``confirm=False`` for a very wide window
    where the derived basis is good enough.
    """

    window_start = parse_timestamp(since, "since")
    window_end = parse_timestamp(until, "until") if until else None
    if window_end is not None and window_end < window_start:
        raise GitHubAPIError("until must not precede since")

    seen_at = observed_at or _utc_now()
    changes: list[ObservedChange] = []
    for payload in client.pull_requests(owner, repository, base=base):
        if not isinstance(payload, Mapping) or not payload.get("merged_at"):
            continue
        merged_at = str(payload["merged_at"])
        merged_time = parse_timestamp(merged_at, "merged_at")
        if merged_time < window_start:
            # Sorted by update time, not merge time, so an older merge may
            # still be followed by a newer one. Skip rather than stop.
            continue
        if window_end is not None and merged_time > window_end:
            continue
        resource = _resource(owner, repository, payload)
        if confirm:
            payload = client.pull_request(owner, repository, resource["pull_number"])
            if not isinstance(payload, Mapping):
                raise GitHubAPIError(
                    "GitHub returned an unexpected pull request document while "
                    f"confirming {owner}/{repository}#{resource['pull_number']}"
                )
        changes.append(
            ObservedChange(
                schema_version=SCHEMA_VERSION,
                change_id=f"github:{owner}/{repository}#{resource['pull_number']}",
                source=_source(owner, repository, resource["pull_number"]),
                observed_at=seen_at,
                occurred_at=merged_at,
                provider=PROVIDER,
                operation=MERGE_OPERATION,
                status="succeeded",
                resource=resource,
                details=_details(payload),
            )
        )
    changes.sort(key=lambda change: (change.occurred_at, change.change_id))
    return changes
