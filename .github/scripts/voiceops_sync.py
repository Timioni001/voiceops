#!/usr/bin/env python3
"""Send the current push to VoiceOps so every commit becomes a citable event.

Called by .github/workflows/voiceops-sync.yml. Standard library only.

Reads the GitHub event payload from GITHUB_EVENT_PATH, builds a trimmed
push payload (repository, ref, head_commit, commits), and POSTs it to
$VOICEOPS_URL/api/github/webhook with
`Authorization: Bearer $VOICEOPS_INGEST_TOKEN`.

Exits non-zero (failing the workflow run loudly) when the secrets are
missing, the event has no commits, or the webhook answers non-2xx.
Prints the stored/indexed counts on success. The token is never printed.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

REQUIRED_COMMIT_FIELDS = ("id", "message", "timestamp")


def fail(message: str) -> "NoReturn":
    print(f"voiceops_sync: ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def build_push_payload(event: dict) -> dict:
    """Trim the GitHub event down to what the webhook needs."""
    repo = event.get("repository") or {}
    full_name = (repo.get("full_name") or "").strip()
    if not full_name:
        fail("event payload has no repository.full_name (not a push event?)")
    commits = event.get("commits")
    if not isinstance(commits, list) or not commits:
        fail("event payload has no commits — nothing to sync "
             "(workflow_dispatch runs have no commits; push only)")
    trimmed = []
    for c in commits:
        if not isinstance(c, dict):
            fail("a commit in the event payload is not an object")
        missing = [f for f in REQUIRED_COMMIT_FIELDS if not c.get(f)]
        if missing:
            fail(f"commit {c.get('id') or '?'} is missing: {', '.join(missing)}")
        trimmed.append({
            "id": c["id"],
            "message": c["message"],
            "timestamp": c["timestamp"],
            "author": c.get("author") or {},
            "url": c.get("url") or "",
        })
    head = event.get("head_commit") or {}
    return {
        "ref": event.get("ref", ""),
        "before": event.get("before", ""),
        "after": event.get("after", ""),
        "repository": {"full_name": full_name},
        "head_commit": head,
        "commits": trimmed,
    }


def main() -> int:
    base_url = (os.environ.get("VOICEOPS_URL") or "").strip().rstrip("/")
    token = os.environ.get("VOICEOPS_INGEST_TOKEN") or ""
    if not base_url:
        fail("VOICEOPS_URL is not set (repo secret VOICEOPS_URL)")
    if not token:
        fail("VOICEOPS_INGEST_TOKEN is not set (repo secret VOICEOPS_INGEST_TOKEN)")
    event_path = os.environ.get("GITHUB_EVENT_PATH") or ""
    if not event_path:
        fail("GITHUB_EVENT_PATH is not set (run inside GitHub Actions)")
    try:
        with open(event_path, "r", encoding="utf-8") as f:
            event = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"could not read event payload at {event_path}: {exc}")
    payload = build_push_payload(event)
    url = f"{base_url}/api/github/webhook"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "voiceops-sync-action/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        fail(f"webhook returned HTTP {exc.code}: {detail}")
    except urllib.error.URLError as exc:
        fail(f"could not reach {base_url}: {exc}")
    print(
        f"voiceops_sync: synced {result.get('commits')} commit(s) from "
        f"{result.get('repository')} — stored={result.get('stored')}, "
        f"indexed={result.get('indexed')}, "
        f"events_indexed={result.get('events_indexed')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
