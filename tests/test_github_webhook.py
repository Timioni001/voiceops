"""Tests for POST /api/github/webhook — the GitHub Action ingest endpoint.

The webhook is the Action's only way in: it must refuse unauthenticated
calls outright (401), refuse to run at all when the server has no token
(503), accept a real GitHub push payload, and be idempotent with the
gateway sync (same event_id format, app/services/github.py).
No live network calls."""
from __future__ import annotations

import pytest

TOKEN = "test-ingest-token-0123456789abcdef"

SHA1 = "4027d46a3336e1d5d08c7ac0e2ee88f612ebc273"
SHA2 = "54519ef384b4c7f823a5f030cdea6970891bd0ab"


def _push_payload(commits=None, full_name="Timioni001/voiceops"):
    return {
        "ref": "refs/heads/main",
        "before": "0000000000000000000000000000000000000000",
        "after": SHA1,
        "repository": {"full_name": full_name, "name": "voiceops"},
        "head_commit": {
            "id": SHA1,
            "message": "Remove 'Built for Fly.io Hack-mas' eyebrow chip from hero and static shell",
            "timestamp": "2026-12-31T00:54:47+00:00",
            "author": {"name": "Muse"},
            "url": f"https://github.com/{full_name}/commit/{SHA1}",
        },
        "commits": commits if commits is not None else [
            {
                "id": SHA1,
                "message": "Remove 'Built for Fly.io Hack-mas' eyebrow chip from hero and static shell",
                "timestamp": "2026-12-31T00:54:47+00:00",
                "author": {"name": "Muse"},
                "url": f"https://github.com/{full_name}/commit/{SHA1}",
            },
            {
                "id": SHA2,
                "message": "Frontend: InferAI design system — Inter, near-black, white CTA, golden globe",
                "timestamp": "2026-12-31T00:48:37+00:00",
                "author": {"name": "Muse"},
                "url": f"https://github.com/{full_name}/commit/{SHA2}",
            },
        ],
    }


@pytest.fixture()
def webhook_client(client, monkeypatch):
    """Client with the ingest token configured on the server."""
    from app import config

    monkeypatch.setattr(config, "VOICEOPS_INGEST_TOKEN", TOKEN)
    return client


def _auth_headers(token=TOKEN):
    return {"Authorization": f"Bearer {token}"}


def test_webhook_no_token_returns_401(webhook_client):
    r = webhook_client.post("/api/github/webhook", json=_push_payload())
    assert r.status_code == 401, r.text
    assert webhook_client.get("/api/status").json()["indexed_events"] == 0


def test_webhook_wrong_token_returns_401(webhook_client):
    r = webhook_client.post("/api/github/webhook", json=_push_payload(),
                            headers=_auth_headers("wrong-token"))
    assert r.status_code == 401, r.text
    assert webhook_client.get("/api/status").json()["indexed_events"] == 0


def test_webhook_unset_server_token_returns_503(client, monkeypatch):
    from app import config

    monkeypatch.setattr(config, "VOICEOPS_INGEST_TOKEN", "")
    r = client.post("/api/github/webhook", json=_push_payload(),
                    headers=_auth_headers())
    assert r.status_code == 503, r.text
    assert client.get("/api/status").json()["indexed_events"] == 0


def test_webhook_valid_token_stores_commits(webhook_client):
    r = webhook_client.post("/api/github/webhook", json=_push_payload(),
                            headers=_auth_headers())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stored"] == 2
    assert body["commits"] == 2
    assert body["repository"] == "Timioni001/voiceops"
    assert body["events_indexed"] == 2
    # Same event_id format as the gateway sync (github.py): the two
    # ingestion paths produce the same event.
    events = webhook_client.get("/api/events").json()["events"]
    ids = {e["event_id"] for e in events}
    assert ids == {f"github:Timioni001/voiceops:{SHA1}",
                   f"github:Timioni001/voiceops:{SHA2}"}
    titles = {e["title"] for e in events}
    assert "Commit 4027d46 in Timioni001/voiceops" in titles
    assert "Commit 54519ef in Timioni001/voiceops" in titles


def test_webhook_commits_are_retrievable_and_citable(webhook_client):
    webhook_client.post("/api/github/webhook", json=_push_payload(),
                        headers=_auth_headers())
    r = webhook_client.post("/api/chat",
                            json={"question": "What changed recently?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["grounded"] is True, body
    assert "4027d46" in body["answer"]


def test_webhook_repost_is_idempotent(webhook_client):
    payload = _push_payload()
    r1 = webhook_client.post("/api/github/webhook", json=payload,
                             headers=_auth_headers())
    assert r1.status_code == 200
    r2 = webhook_client.post("/api/github/webhook", json=payload,
                             headers=_auth_headers())
    assert r2.status_code == 200, r2.text
    assert r2.json()["stored"] == 2
    status = webhook_client.get("/api/status").json()
    assert status["indexed_events"] == 2  # no duplicates


def test_webhook_event_can_be_deleted_via_api(webhook_client):
    """Regression: DELETE /api/events/{event_id} must work for GitHub
    events. Their event_ids contain a slash (github:owner/repo:sha);
    a plain {event_id} route never matched one, so even the frontend's
    encodeURIComponent delete 404'd for every GitHub event."""
    import urllib.parse

    webhook_client.post("/api/github/webhook", json=_push_payload(),
                        headers=_auth_headers())
    assert webhook_client.get("/api/status").json()["indexed_events"] == 2
    eid = f"github:Timioni001/voiceops:{SHA1}"
    r = webhook_client.delete("/api/events/" + urllib.parse.quote(eid, safe=""))
    assert r.status_code == 200, r.text
    assert r.json()["deleted"] == eid
    assert webhook_client.get("/api/status").json()["indexed_events"] == 1


def test_webhook_malformed_payload_returns_400(webhook_client):
    # Ping-style payload: no repository, no commits.
    r = webhook_client.post("/api/github/webhook",
                            json={"zen": "Keep it logically awesome."},
                            headers=_auth_headers())
    assert r.status_code == 400, r.text
    # Push with an empty commits list.
    r = webhook_client.post("/api/github/webhook",
                            json=_push_payload(commits=[]),
                            headers=_auth_headers())
    assert r.status_code == 400, r.text
    # Push with a commit missing its message.
    bad = _push_payload(commits=[{
        "id": SHA1, "timestamp": "2026-12-31T00:54:47+00:00",
        "author": {"name": "Muse"},
    }])
    r = webhook_client.post("/api/github/webhook", json=bad,
                            headers=_auth_headers())
    assert r.status_code == 400, r.text
    # Nothing was stored by any of the bad payloads.
    assert webhook_client.get("/api/status").json()["indexed_events"] == 0
