"""Integration tests: the full HTTP surface with mocked transports.
No live network calls to Box, Pinecone or Deepgram."""
from __future__ import annotations

import json

import httpx
import pytest
from httpx import AsyncClient, MockTransport, Request, Response

from app.services import deepgram as deepgram_mod
from app.services import health as health_mod
from app.services import pinecone as pinecone_mod


# --- helpers -----------------------------------------------------------------
def _mock_pinecone_transport():
    def handler(request: Request) -> Response:
        path = request.url.path
        if path.endswith("/embed"):
            body = json.loads(request.content)
            n = len(body.get("inputs", []))
            return Response(200, json={"data": [{"values": [0.1] * 1024} for _ in range(n)]})
        if path.endswith("/vectors/upsert"):
            return Response(200, json={})
        if path.endswith("/query"):
            return Response(200, json={"matches": []})
        if path.endswith("/describe_index_stats"):
            return Response(200, json={"totalVectorCount": 0})
        return Response(200, json={"dimension": 1024})
    return MockTransport(handler)


# --- health / status ----------------------------------------------------------
def test_health_endpoint(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "voiceops"}


def test_status_reports_read_only_and_zero_events(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert body["read_only"] is True
    assert body["indexed_events"] == 0
    # A fresh workspace is empty: no monitored sites until the operator
    # configures their own (nothing is hardcoded).
    assert body["monitored_sites"] == []
    assert body["github_connected"] is False


def test_index_page_loads_with_hero(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Talk to your" in r.text
    assert "Read-only. VoiceOps observes" in r.text
    # The "Built for Fly.io Hack-mas" eyebrow chip was removed
    # (commit 4027d46); it must not come back in the served shell.
    assert "Built for Fly.io Hack-mas" not in r.text


def test_first_load_is_small(client):
    # React build: HTML shell + the JS/CSS bundles FastAPI serves.
    html = client.get("/").content
    total = len(html)
    import re

    for m in re.findall(rb"/assets/[A-Za-z0-9_.-]+", html):
        total += len(client.get(m.decode()).content)
    assert total <= 800 * 1024, f"first load is {total} bytes, over the 800 KB budget"


def test_self_hosted_font_is_served(client):
    """Regression: the Inter woff2 lives under /fonts/ (public/), and
    FastAPI only mounted /assets/ — the font 404'd in the browser, so the
    page silently fell back to the system font. /fonts must be mounted."""
    r = client.get("/fonts/inter-latin-wght-normal.woff2")
    assert r.status_code == 200, r.text
    assert len(r.content) > 10_000
    assert "font/woff2" in r.headers.get("content-type", "")


# --- sync ----------------------------------------------------------------------
def test_sync_stores_events_and_is_idempotent(client):
    from tests.conftest import SAMPLE_EVENTS

    r = client.post("/api/sync", json={"events": SAMPLE_EVENTS})
    assert r.status_code == 200
    assert r.json()["stored"] == 4
    r2 = client.post("/api/sync", json={"events": SAMPLE_EVENTS})
    assert r2.status_code == 200
    assert r2.json()["stored"] == 4
    status = client.get("/api/status").json()
    assert status["indexed_events"] == 4  # no duplicates


def test_sync_rejects_invalid_event(client):
    bad = {
        "event_id": "x:1",
        "source": "github",
        "kind": "commit",
        "title": "t",
        "event_text": "",
        "event_time": "2026-12-30T00:00:00Z",
    }
    r = client.post("/api/sync", json={"events": [bad]})
    assert r.status_code == 200  # batch accepted, bad event reported
    assert r.json()["stored"] == 0
    assert len(r.json()["errors"]) == 1


def test_sync_rejects_empty_batch(client):
    r = client.post("/api/sync", json={"events": []})
    assert r.status_code == 422


# --- chat ----------------------------------------------------------------------
def test_chat_empty_workspace_refuses_with_exact_sentence(client):
    r = client.post("/api/chat", json={"question": "What changed in production today?"})
    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is False
    assert body["answer"] == (
        "I couldn't find sufficient evidence in your connected systems to answer that question."
    )
    assert body["citations"] == []


def test_chat_change_question_answered_with_citations(client_with_events):
    r = client_with_events.post("/api/chat", json={"question": "What changed recently?"})
    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is True, body
    assert body["citations"], "answer must cite events"
    assert "Checkout is twice as fast" in body["answer"]
    # Every [Source N] resolves to a real citation row.
    for n in range(1, len(body["citations"]) + 1):
        assert f"[Source {n}]" in body["answer"]


def test_chat_unrelated_question_refused(client_with_events):
    r = client_with_events.post("/api/chat", json={"question": "What is the capital of France?"})
    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is False
    assert body["answer"].startswith("I couldn't find sufficient evidence")


def test_chat_health_question_uses_fresh_check(client_with_events, monkeypatch):
    """The health path calls the live checker and cites the fresh check."""
    async def fake_check(site, client=None):
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        from app.database import repository

        event = {
            "event_id": "health:test:20261230T2300",
            "source": "health",
            "kind": "health",
            "repo": None,
            "service": site["name"],
            "title": f"Health check: {site['name']}",
            "event_text": f"{site['name']} returned HTTP 200 in 123 ms. Checked at {now.isoformat()} against {site['url']}.",
            "url": site["url"],
            "event_time": now.isoformat(),
            "trace_id": "health-check",
        }
        repository.upsert_events([event])
        return {
            "name": site["name"], "url": site["url"], "status_code": 200, "ok": True,
            "latency_ms": 123, "checked_at": now.isoformat(), "error": None,
            "event_id": event["event_id"], "summary": "ok",
        }

    monkeypatch.setattr(health_mod, "check_site", fake_check)
    client_with_events.post("/api/samples")
    r = client_with_events.post("/api/chat", json={"question": "Is the Sample Site up right now?"})
    assert r.status_code == 200
    body = r.json()
    assert body["grounded"] is True
    assert "HTTP 200" in body["answer"]
    assert "123 ms" in body["answer"]
    assert len(body["citations"]) == 1
    assert body["citations"][0]["source"] == "health"


def test_chat_persists_conversation_and_citations(client_with_events):
    r = client_with_events.post("/api/chat", json={"question": "What changed recently?"})
    body = r.json()
    conv = client_with_events.get(f"/api/conversations/{body['conversation_id']}")
    assert conv.status_code == 200
    messages = conv.json()["messages"]
    assert len(messages) == 2
    assert messages[1]["citations"], "assistant message must carry citations"


# --- systems -------------------------------------------------------------------
def test_systems_endpoint_runs_fresh_checks(client, monkeypatch):
    async def fake_all():
        return [
            {"name": "Sample Site", "url": "https://example.com",
             "status_code": 200, "ok": True, "latency_ms": 100,
             "checked_at": "2026-12-30T23:00:00+00:00", "error": None,
             "event_id": "health:sample:1", "summary": "ok"},
        ]

    monkeypatch.setattr(health_mod, "check_all_sites", fake_all)
    r = client.get("/api/systems")
    assert r.status_code == 200
    assert r.json()["systems"][0]["ok"] is True


# --- voice (mocked Deepgram) ----------------------------------------------------
def test_voice_transcribe_mocked(client, monkeypatch):
    async def fake_transcribe(self, audio, content_type="audio/webm"):
        return "Is the Sample Site up right now?"

    monkeypatch.setattr(deepgram_mod.DeepgramClient, "transcribe", fake_transcribe)
    monkeypatch.setattr("app.config.DEEPGRAM_GATEWAY_URL", "http://sprite.internal/v1/gateway/deepgram/x")
    r = client.post("/api/voice/transcribe", content=b"fake-audio",
                    headers={"Content-Type": "audio/webm"})
    assert r.status_code == 200
    assert r.json()["transcript"] == "Is the Sample Site up right now?"


def test_voice_speak_mocked(client, monkeypatch):
    async def fake_speak(self, text):
        return b"ID3fake-mp3"

    monkeypatch.setattr(deepgram_mod.DeepgramClient, "speak", fake_speak)
    monkeypatch.setattr("app.config.DEEPGRAM_GATEWAY_URL", "http://sprite.internal/v1/gateway/deepgram/x")
    r = client.post("/api/voice/speak", json={"text": "VoiceOps is up."})
    assert r.status_code == 200
    assert r.content == b"ID3fake-mp3"


# --- pinecone client (mocked transport) ------------------------------------------
@pytest.mark.asyncio
async def test_pinecone_client_embed_and_upsert_mocked(monkeypatch):
    monkeypatch.setattr("app.config.PINECONE_GATEWAY_URL", "http://sprite.internal/v1/gateway/pinecone/x")
    monkeypatch.setattr("app.config.PINECONE_INDEX_NAME", "voiceledger-1024")
    monkeypatch.setattr("app.config.PINECONE_NAMESPACE", "voiceops")
    transport = _mock_pinecone_transport()
    async with AsyncClient(transport=transport) as http:
        pc = pinecone_mod.PineconeClient(client=http)
        vectors = await pc.embed(["hello"], input_type="query")
        assert len(vectors) == 1 and len(vectors[0]) == 1024
        await pc.upsert([{"id": "e1", "values": vectors[0],
                          "metadata": {"event_id": "e1", "source": "github"}}])
        status = await pc.check_status()
        assert status["status"] == "connected"
