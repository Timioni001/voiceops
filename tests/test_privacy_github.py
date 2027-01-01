"""Privacy + GitHub connector tests.

VoiceOps is a public build: a fresh workspace is empty, GitHub is a real
connector with honest status, sample data is opt-in and removable, and
the operator's own data is deletable through the app's own endpoints.
No live network calls."""
from __future__ import annotations

import httpx
import json
import pytest
from httpx import AsyncClient, MockTransport, Request, Response

from app.services import box as box_mod
from app.services import github as github_mod


def test_status_empty_workspace(client):
    body = client.get("/api/status").json()
    assert body["indexed_events"] == 0
    assert body["sample_events"] == 0
    assert body["monitored_sites"] == []
    assert body["github_connected"] is False


def test_github_integration_reports_not_configured(client):
    body = client.get("/api/integrations").json()
    assert body["github"]["status"] == "not_configured"
    assert body["github"]["status"] != "connected"


def test_integrations_response_has_no_personal_identifiers(client):
    """Regression: /api/integrations used to return the Box account as
    "Signed in as Timi (timistuffs@gmail.com)". The scrubbed response
    carries only generic status — no name, login or email anywhere."""
    body = client.get("/api/integrations").json()
    dumped = json.dumps(body)
    assert "@" not in dumped
    assert "login" not in body["github"]
    assert "login" not in body["box"]
    for key in ("box", "pinecone", "deepgram", "github"):
        assert body[key]["status"] in ("connected", "not_configured", "failed")
        assert "detail" in body[key]


def test_github_sync_requires_connector(client):
    r = client.post("/api/github/sync")
    assert r.status_code == 503
    assert "GitHub" in r.text


@pytest.mark.asyncio
async def test_github_client_status_connected_mocked(monkeypatch):
    def handler(request: Request) -> Response:
        assert request.url.path.endswith("/user")
        return Response(200, json={"login": "sample-user"})

    monkeypatch.setattr("app.config.GITHUB_GATEWAY_URL", "http://sprite.internal/v1/gateway/github/x")
    async with AsyncClient(transport=MockTransport(handler)) as http:
        gh = github_mod.GitHubClient(client=http)
        status = await gh.check_status()
    assert status["status"] == "connected"
    # The account login is never exposed: no "login" field, and the
    # detail must not name the account.
    assert "login" not in status
    assert "sample-user" not in json.dumps(status)


@pytest.mark.asyncio
async def test_box_client_status_connected_mocked(monkeypatch):
    """Regression: Box status used to return "Signed in as Timi
    (timistuffs@gmail.com)". The connected response must carry no name
    or email, even though /users/me returns both."""
    def handler(request: Request) -> Response:
        assert request.url.path.endswith("/users/me")
        return Response(200, json={"name": "Timi", "login": "timistuffs@gmail.com"})

    monkeypatch.setattr("app.config.BOX_GATEWAY_URL", "http://sprite.internal/v1/gateway/box/x")
    async with AsyncClient(transport=MockTransport(handler)) as http:
        box = box_mod.BoxClient(client=http)
        status = await box.check_status()
    assert status["status"] == "connected"
    assert "login" not in status
    assert "Timi" not in json.dumps(status)
    assert "timistuffs@gmail.com" not in json.dumps(status)
    assert "@" not in json.dumps(status)


@pytest.mark.asyncio
async def test_github_sync_ingests_connected_account_commits(tmp_db, monkeypatch):
    def handler(request: Request) -> Response:
        path = request.url.path
        if path.endswith("/user/repos"):
            return Response(200, json=[{"full_name": "sample/demo-shop"}])
        if path.endswith("/repos/sample/demo-shop/commits"):
            return Response(200, json=[{
                "sha": "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
                "html_url": "https://github.com/sample/demo-shop/commit/a1b2c3d",
                "commit": {
                    "message": "Checkout is twice as fast.",
                    "author": {"name": "Ada Lovelace", "date": "2026-12-30T22:10:31Z"},
                },
            }])
        return Response(404, json={})

    monkeypatch.setattr("app.config.GITHUB_GATEWAY_URL", "http://sprite.internal/v1/gateway/github/x")
    monkeypatch.setattr("app.config.PINECONE_GATEWAY_URL", "")
    monkeypatch.setattr("app.config.PINECONE_INDEX_NAME", "")
    transport = MockTransport(handler)
    async with AsyncClient(transport=transport) as http:
        gh = github_mod.GitHubClient(client=http)
        result = await gh.sync_recent_commits("trace-test")
    assert result["repos_synced"] == 1
    assert result["commits_found"] == 1
    assert result["stored"] == 1


def test_samples_load_and_remove(client):
    r = client.post("/api/samples")
    assert r.status_code == 200, r.text
    assert r.json()["stored"] == 4
    assert r.json()["sample_events"] == 4
    status = client.get("/api/status").json()
    assert status["indexed_events"] == 4
    assert "https://example.com" in status["monitored_sites"]
    events = client.get("/api/events?limit=50").json()["events"]
    assert events and all(e["is_sample"] == 1 for e in events)
    # Loading again is idempotent — still 4.
    assert client.post("/api/samples").json()["stored"] == 4
    # One tap removes everything; the workspace is empty again.
    removed = client.delete("/api/samples").json()
    assert removed["events_removed"] == 4
    assert removed["sites_removed"] == 1
    status = client.get("/api/status").json()
    assert status["indexed_events"] == 0
    assert status["monitored_sites"] == []


def test_removing_samples_also_removes_their_health_checks(client):
    """Regression: health checks are stored as live events, so a check run
    against the sample site used to survive DELETE /api/samples — the
    workspace could never return to empty and the empty-state alert hid."""
    from app.database import repository

    client.post("/api/samples")
    repository.upsert_events(
        [
            {
                "event_id": "health:example.com:20261231T0000",
                "source": "health",
                "kind": "health",
                "repo": None,
                "service": "Sample Site",
                "title": "Health check: Sample Site",
                "event_text": "Sample Site returned HTTP 200 in 20 ms.",
                "url": "https://example.com",
                "event_time": "2026-12-31T00:00:00Z",
                "trace_id": "health-check",
            }
        ]
    )
    assert client.get("/api/status").json()["indexed_events"] == 5
    removed = client.delete("/api/samples").json()
    assert removed["health_events_removed"] == 1
    assert client.get("/api/status").json()["indexed_events"] == 0


def test_samples_are_citable_while_loaded(client):
    client.post("/api/samples")
    # "recently" (7-day window), not "today": the sample set is dated
    # relative to load time, and "today" breaks across midnight UTC.
    r = client.post("/api/chat", json={"question": "What changed recently?"})
    assert r.status_code == 200
    assert r.json()["grounded"] is True
    assert r.json()["citations"]
    client.delete("/api/samples")
    r2 = client.post("/api/chat", json={"question": "What changed recently?"})
    assert r2.json()["grounded"] is False


def test_samples_refresh_the_local_index(client):
    """Regression: loading samples must refresh the in-memory TF-IDF index,
    not just the database — otherwise similarity questions refuse even
    though the events are stored (POST /api/samples used to skip the
    refresh that /api/sync and /api/github/sync do)."""
    client.post("/api/samples")
    r = client.post("/api/chat", json={"question": "What made checkout twice as fast?"})
    assert r.status_code == 200, r.text
    assert r.json()["grounded"] is True, r.json()
    assert r.json()["citations"]
    assert "Checkout is twice as fast" in r.json()["answer"]
    client.delete("/api/samples")
    r2 = client.post("/api/chat", json={"question": "What made checkout twice as fast?"})
    assert r2.json()["grounded"] is False


def test_delete_event_and_conversation(client_with_events):
    events = client_with_events.get("/api/events?limit=50").json()["events"]
    assert len(events) == 4
    eid = events[0]["event_id"]
    r = client_with_events.delete(f"/api/events/{eid}")
    assert r.status_code == 200
    assert client_with_events.get("/api/status").json()["indexed_events"] == 3
    assert client_with_events.delete(f"/api/events/{eid}").status_code == 404

    chat = client_with_events.post("/api/chat", json={"question": "What changed in production today?"})
    conv_id = chat.json()["conversation_id"]
    assert client_with_events.get(f"/api/conversations/{conv_id}").status_code == 200
    assert client_with_events.delete(f"/api/conversations/{conv_id}").status_code == 200
    assert client_with_events.get(f"/api/conversations/{conv_id}").status_code == 404
    assert client_with_events.delete(f"/api/conversations/{conv_id}").status_code == 404


def test_deleted_event_is_never_cited_after_delete(client_with_events):
    events = client_with_events.get("/api/events?limit=50").json()["events"]
    for e in events:
        client_with_events.delete(f"/api/events/{e['event_id']}")
    r = client_with_events.post("/api/chat", json={"question": "What changed in production today?"})
    assert r.json()["grounded"] is False
