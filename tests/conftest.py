"""Test fixtures. All tests run against a temp SQLite DB; external services
(Box / Pinecone / Deepgram) are mocked with httpx MockTransport or AsyncMock.

Clearly separated: NOTHING in this suite makes a live network call to
Box, Pinecone or Deepgram. Live verification is done separately by hand.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Env must be set BEFORE the app modules are imported (config reads env at import).
os.environ.setdefault("LOCAL_INDEX", "true")
os.environ.setdefault("DATABASE_PATH", str(ROOT / "data" / "test.db"))


@pytest.fixture()
def tmp_db(tmp_path, monkeypatch):
    """Point the app at a fresh temp DB and re-run migrations."""
    from app import config
    from app.database import migrations

    db_path = str(tmp_path / "voiceops-test.db")
    monkeypatch.setattr(config, "DATABASE_PATH", db_path)
    migrations._local.__dict__.pop("conn", None)
    migrations.reset_for_tests(db_path)
    yield db_path
    migrations._local.__dict__.pop("conn", None)


@pytest.fixture()
def client(tmp_db, monkeypatch):
    """FastAPI TestClient, local index on, CLEAN workspace.

    Nothing is auto-synced: the workspace opens with zero events,
    exactly like production. Tests that need events sync them explicitly
    via the client_with_events fixture."""
    from app import config
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setattr(config, "LOCAL_INDEX", True)
    monkeypatch.setattr(config, "PINECONE_API_KEY", "")
    monkeypatch.setattr(config, "PINECONE_INDEX_NAME", "")
    monkeypatch.setattr(config, "PINECONE_GATEWAY_URL", "")
    monkeypatch.setattr(config, "DEEPGRAM_API_KEY", "")
    monkeypatch.setattr(config, "DEEPGRAM_GATEWAY_URL", "")
    monkeypatch.setattr(config, "BOX_GATEWAY_URL", "")
    monkeypatch.setattr(config, "GITHUB_GATEWAY_URL", "")
    monkeypatch.setattr(config, "SPRITES_GATEWAY_URL", "")
    with TestClient(app) as c:
        yield c


def _sample_events() -> list[dict]:
    """Fictional sample events, dated relative to now so recency tests
    ("what changed today?") stay valid whenever they run. No real
    person's repos, commits or systems appear anywhere in this suite."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    recent = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    two_days = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {
            "event_id": "github:demo-shop:a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-shop",
            "title": "Commit a1b2c3d in sample/demo-shop",
            "event_text": (
                f"Commit a1b2c3d by Ada Lovelace on {recent} in sample/demo-shop: "
                "Checkout is twice as fast after the cart is rebuilt."
            ),
            "url": "https://github.com/sample/demo-shop/commit/a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
            "event_time": recent,
        },
        {
            "event_id": "github:demo-shop:e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-shop",
            "title": "Commit e4f5a6b in sample/demo-shop",
            "event_text": (
                f"Commit e4f5a6b by Ada Lovelace on {two_days} in sample/demo-shop: "
                "Fix the checkout bug that double-charged customers; 214 tests green after the bug-hunt fix."
            ),
            "url": "https://github.com/sample/demo-shop/commit/e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3",
            "event_time": two_days,
        },
        {
            "event_id": "github:demo-api:9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-api",
            "title": "Commit 9a8b7c6 in sample/demo-api",
            "event_text": (
                f"Commit 9a8b7c6 by Grace Hopper on {yesterday} in sample/demo-api: "
                "Add the new search endpoint and its tests."
            ),
            "url": "https://github.com/sample/demo-api/commit/9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9",
            "event_time": yesterday,
        },
        {
            "event_id": "fly:demo-sprite:20261230T2200",
            "source": "fly",
            "kind": "status",
            "service": "demo-sprite",
            "title": "Sprite demo-sprite is running",
            "event_text": (
                "Sprite demo-sprite is running "
                "at https://demo-sprite.example.com, observed "
                f"{recent}."
            ),
            "url": "https://demo-sprite.example.com",
            "event_time": recent,
        },
    ]


SAMPLE_EVENTS = _sample_events()


@pytest.fixture()
def client_with_events(client):
    """Client after syncing the real-shape sample events."""
    r = client.post("/api/sync", json={"events": SAMPLE_EVENTS})
    assert r.status_code == 200, r.text
    assert r.json()["stored"] == len(SAMPLE_EVENTS)
    return client


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    """Rate-limit windows are process-global; isolate tests from each other."""
    from app.core import rate_limit as _rl

    _rl._windows.clear()
    yield
    _rl._windows.clear()
