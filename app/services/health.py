"""Live HTTP health checks.

Every check is fresh: the app issues a real HTTP request at answer time
and records the status code, response time and timestamp. A site is never
reported "up" from a cached result.

A check result is stored as an ops event (source "health", kind "health")
so a health answer cites the exact check that produced it.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx

from app import config
from app.core.logging import get_logger
from app.database import repository

log = get_logger("health")

UTC = timezone.utc


def _site_by_name_or_url(text: str) -> dict | None:
    """Match a monitored site by name tokens or by a substring of its URL.
    When several sites share a name token, a distinguishing word
    (boxd / cloudflare / workers / sprite) wins."""
    lowered = text.lower()
    best: dict | None = None
    best_score = 0
    for site in config.monitored_sites():
        score = 0
        host = site["url"].split("://", 1)[-1].split("/", 1)[0].lower()
        if host in lowered:
            score += 3
        for token in site["name"].lower().replace("(", " ").replace(")", " ").split():
            if len(token) >= 4 and token in lowered:
                score += 1
        # Distinguishing words for sites that share a name token.
        if "boxd" in lowered and "boxd" in site["url"]:
            score += 3
        if "cloudflare" in lowered and "workers.dev" in site["url"]:
            score += 3
        if "workers" in lowered and "workers.dev" in site["url"]:
            score += 2
        if "sprite" in lowered and "sprites.app" in site["url"]:
            score += 2
        if score > best_score:
            best_score = score
            best = site
    return best if best_score > 0 else None


def _event_id(site: dict, checked_at: datetime) -> str:
    minute = checked_at.strftime("%Y%m%dT%H%M")
    slug = site["url"].split("://", 1)[-1].replace("/", "-").rstrip("-")
    return f"health:{slug}:{minute}"


async def check_site(site: dict, client: httpx.AsyncClient | None = None) -> dict:
    """One fresh check. Returns {site, url, status_code, ok, latency_ms,
    checked_at, event_id} and stores the result as a live ops event."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=config.HEALTH_CHECK_TIMEOUT_SECONDS, follow_redirects=True)
    checked_at = datetime.now(UTC)
    started = time.monotonic()
    status_code: int | None = None
    error: str | None = None
    try:
        resp = await client.get(site["url"])
        status_code = resp.status_code
    except Exception as exc:  # noqa: BLE001 - a failed check is a result, not a crash
        error = str(exc)[:200]
    latency_ms = int((time.monotonic() - started) * 1000)
    if own:
        await client.aclose()

    ok = status_code is not None and status_code < 500
    # Any HTTP response proves the service is up and responding — including
    # 4xx (a webhook worker, for example, may return 405 on a plain GET
    # because its root path does not accept one). Only a 5xx, a timeout
    # or a connection failure counts as down.
    if ok:
        summary = f"{site['name']} returned HTTP {status_code} in {latency_ms} ms."
    elif status_code is not None:
        summary = f"{site['name']} returned HTTP {status_code} in {latency_ms} ms."
    else:
        summary = f"{site['name']} did not respond: {error or 'request failed'}."

    event = {
        "event_id": _event_id(site, checked_at),
        "source": "health",
        "kind": "health",
        "repo": None,
        "service": site["name"],
        "title": f"Health check: {site['name']}",
        "event_text": (
            f"{summary} Checked at {checked_at.isoformat()} "
            f"against {site['url']}."
        ),
        "url": site["url"],
        "event_time": checked_at.isoformat(),
        "trace_id": "health-check",
    }
    repository.upsert_events([event])
    return {
        "name": site["name"],
        "url": site["url"],
        "status_code": status_code,
        "ok": ok,
        "latency_ms": latency_ms,
        "checked_at": checked_at.isoformat(),
        "error": error,
        "event_id": event["event_id"],
        "summary": summary,
        "is_sample": bool(site.get("is_sample")),
    }


async def check_all_sites() -> list[dict]:
    """Fresh checks for every monitored site, run concurrently."""
    sites = config.monitored_sites()
    async with httpx.AsyncClient(
        timeout=config.HEALTH_CHECK_TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        import asyncio

        results = await asyncio.gather(
            *(check_site(site, client) for site in sites)
        )
    return list(results)


def is_health_question(question: str) -> dict | None:
    """If the question asks whether a monitored site is up/down/running,
    return that site. Otherwise return None."""
    lowered = question.lower()
    health_words = ("up", "down", "running", "online", "offline", "reachable",
                    "status", "healthy", "alive", "working", "responding")
    if not any(w in lowered for w in health_words):
        return None
    site = _site_by_name_or_url(question)
    if site is None:
        # "Is the site up?" with no site named — check the primary site,
        # if any site is configured at all. Never guess.
        if ("site" in lowered or "website" in lowered):
            sites = config.monitored_sites()
            return sites[0] if sites else None
        return None
    return site
