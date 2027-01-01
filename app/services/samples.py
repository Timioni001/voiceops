"""Opt-in sample data.

A fresh VoiceOps workspace is empty. A visitor can load a small set of
clearly fictional sample events to try the product — every one is
labelled Sample (is_sample=1, event_id prefix "sample:") and the set
includes one sample site (https://example.com) so health checks can be
tried too. Sample data is removable in one tap (DELETE /api/samples)
and is never seeded automatically.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app import config
from app.core.logging import get_logger
from app.database import repository
from app.services import ingestion as ingestion_svc

log = get_logger("samples")

SAMPLE_SITE = {"name": "Sample Site", "url": "https://example.com", "kind": "site"}

UTC = timezone.utc


def _sample_events() -> list[dict]:
    """Fictional events, dated relative to load time so recency questions
    ("what changed today?") behave the same whenever they are tried."""
    now = datetime.now(UTC)
    recent = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    two_days = (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {
            "event_id": "sample:demo-shop:a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-shop",
            "title": "Sample: commit a1b2c3d in sample/demo-shop",
            "event_text": (
                f"Commit a1b2c3d by Ada Lovelace on {recent} in sample/demo-shop: "
                "Checkout is twice as fast after the cart is rebuilt."
            ),
            "url": "https://github.com/sample/demo-shop/commit/a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0",
            "event_time": recent,
        },
        {
            "event_id": "sample:demo-shop:e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-shop",
            "title": "Sample: commit e4f5a6b in sample/demo-shop",
            "event_text": (
                f"Commit e4f5a6b by Ada Lovelace on {two_days} in sample/demo-shop: "
                "Fix the checkout bug that double-charged customers; 214 tests green after the bug-hunt fix."
            ),
            "url": "https://github.com/sample/demo-shop/commit/e4f5a6b7c8d9e0f1a2b3c4d5e6f7a8b9c0d1e2f3",
            "event_time": two_days,
        },
        {
            "event_id": "sample:demo-api:9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9",
            "source": "github",
            "kind": "commit",
            "repo": "sample/demo-api",
            "title": "Sample: commit 9a8b7c6 in sample/demo-api",
            "event_text": (
                f"Commit 9a8b7c6 by Grace Hopper on {yesterday} in sample/demo-api: "
                "Add the new search endpoint and its tests."
            ),
            "url": "https://github.com/sample/demo-api/commit/9a8b7c6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9",
            "event_time": yesterday,
        },
        {
            "event_id": "sample:demo-sprite:20261230T2200",
            "source": "fly",
            "kind": "status",
            "service": "demo-sprite",
            "title": "Sample: Sprite demo-sprite is running",
            "event_text": (
                "Sprite demo-sprite is running at https://demo-sprite.example.com, "
                f"observed {recent}."
            ),
            "url": "https://demo-sprite.example.com",
            "event_time": recent,
        },
    ]


SAMPLE_EVENTS: list[dict] = _sample_events()  # reference copy; load_samples() re-dates fresh


async def load_samples(trace_id: str) -> dict:
    """Load the sample set (idempotent). Returns counts."""
    events = [{**e, "is_sample": True, "trace_id": trace_id} for e in _sample_events()]
    result = await ingestion_svc.ingest_events(events, trace_id)
    repository.add_monitored_site(
        SAMPLE_SITE["name"], SAMPLE_SITE["url"], SAMPLE_SITE["kind"], is_sample=True
    )
    log.info("sample data loaded", extra={"extra": {"stored": result["stored"]}})
    return {
        "stored": result["stored"],
        "indexed": result["indexed"],
        "errors": result["errors"],
        "sample_site": SAMPLE_SITE,
        "events_indexed": repository.count_live_events(),
        "sample_events": repository.count_sample_events(),
    }


def remove_samples() -> dict:
    """Remove all sample events and sample sites. Returns counts."""
    sample_sites = [
        s for s in repository.list_monitored_sites() if s.get("is_sample")
    ]
    events_removed = repository.delete_sample_events()
    health_removed = sum(
        repository.delete_health_events_for_url(s["url"]) for s in sample_sites
    )
    sites_removed = repository.delete_sample_sites()
    log.info(
        "sample data removed",
        extra={"extra": {"events": events_removed, "health": health_removed}},
    )
    return {
        "events_removed": events_removed,
        "health_events_removed": health_removed,
        "sites_removed": sites_removed,
        "events_indexed": repository.count_live_events(),
        "sample_events": repository.count_sample_events(),
    }
