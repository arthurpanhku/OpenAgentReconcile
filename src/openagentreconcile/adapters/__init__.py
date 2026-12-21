"""Adapters that turn vendor records into normalized facts.

Adapters are the only layer that performs network access or reads the system
clock. Everything they produce is an ordinary normalized document, so the
reconcilers stay offline, deterministic and testable without a network.
"""

from __future__ import annotations

from .github import (
    GitHubAPIError,
    GitHubClient,
    list_merged_pull_requests,
    observe_merge,
)

__all__ = [
    "GitHubAPIError",
    "GitHubClient",
    "list_merged_pull_requests",
    "observe_merge",
]
