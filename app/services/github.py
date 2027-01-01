"""GitHub integration — real GitHub REST API through the Fly Sprites
gateway connector.

The connector holds the operator's GitHub authorization; this service
never sees a token. When GITHUB_GATEWAY_URL is unset, every method
reports honestly that GitHub is not configured — nothing is faked.

Gateway layout (same per-connector pattern as Box / Pinecone / Deepgram):
the gateway URL already contains /github/<connector-id>, and the GitHub
API paths (/user, /user/repos, /repos/{owner}/{repo}/commits) are
appended directly.
"""
from __future__ import annotations

import httpx

from app import config
from app.core.logging import get_logger
from app.database import repository
from app.services import ingestion as ingestion_svc

log = get_logger("github")


class GitHubError(Exception):
    pass


class GitHubClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client

    def _base(self) -> str:
        return config.GITHUB_GATEWAY_URL

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _client_or_new(self) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=60.0)

    async def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.request(
                method, f"{self._base()}{path}", headers=self._headers(), **kwargs
            )
            if resp.status_code >= 400:
                raise GitHubError(
                    f"GitHub API {method} {path} -> {resp.status_code}: {resp.text[:300]}"
                )
            return resp
        finally:
            if own:
                await client.aclose()

    async def check_status(self) -> dict:
        """Connection status check. Returns a status dict, never raises.

        Only generic status is returned: the connected account's login
        is never exposed — the public site must not show whose GitHub
        account is connected."""
        if not config.github_configured():
            return {"status": "not_configured", "detail": "GitHub is not connected yet."}
        try:
            resp = await self._request("GET", "/user")
            resp.json()  # proves the credentials work; the identity is discarded
            return {
                "status": "connected",
                "detail": "GitHub is connected.",
            }
        except Exception as exc:  # noqa: BLE001 - surfaced honestly to UI
            log.warning("github status check failed: %s", exc)
            return {"status": "failed", "detail": "GitHub connection check failed."}

    async def sync_recent_commits(self, trace_id: str, max_repos: int = 5,
                                  per_repo: int = 5) -> dict:
        """Pull recent commits from the connected account's own repos and
        ingest them as citable events. Read-only against GitHub; the
        operator's repos are the sync source, never a hardcoded list."""
        if not config.github_configured():
            raise GitHubError("GitHub is not connected.")
        repos_resp = await self._request(
            "GET", "/user/repos", params={"per_page": 20, "sort": "updated", "type": "owner"}
        )
        repos = repos_resp.json()
        if not isinstance(repos, list):
            raise GitHubError("Unexpected response listing repositories.")
        events: list[dict] = []
        repos_synced = 0
        for repo in repos[:max_repos]:
            full_name = repo.get("full_name")
            if not full_name:
                continue
            try:
                commits_resp = await self._request(
                    "GET", f"/repos/{full_name}/commits", params={"per_page": per_repo}
                )
            except GitHubError as exc:
                log.warning("github commits failed for %s: %s", full_name, exc)
                continue
            commits = commits_resp.json()
            if not isinstance(commits, list):
                continue
            repos_synced += 1
            for c in commits:
                sha = str(c.get("sha") or "")
                if not sha:
                    continue
                commit = c.get("commit") or {}
                author = (commit.get("author") or {}).get("name") or "unknown author"
                date = (commit.get("author") or {}).get("date") or ""
                message = str(commit.get("message") or "").strip()
                if not message or not date:
                    continue
                first_line = message.splitlines()[0][:300]
                events.append({
                    "event_id": f"github:{full_name}:{sha}",
                    "source": "github",
                    "kind": "commit",
                    "repo": full_name,
                    "title": f"Commit {sha[:7]} in {full_name}",
                    "event_text": (
                        f"Commit {sha[:7]} by {author} on {date} in {full_name}: {message}"
                    ),
                    "url": c.get("html_url"),
                    "event_time": date,
                    "trace_id": trace_id,
                })
        result = await ingestion_svc.ingest_events(events, trace_id) if events else {
            "stored": 0, "indexed": 0, "errors": [],
        }
        return {
            "repos_synced": repos_synced,
            "commits_found": len(events),
            **result,
            "events_indexed": repository.count_live_events(),
        }
