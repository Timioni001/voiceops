"""Event ingestion — the sync feed.

Ops events arrive from outside the Sprite (the collector on the operator's
machine, which holds the Fly and GitHub credentials — those tokens never
reach this service). This module validates each event, stores it in the
SQLite evidence registry, and indexes it into Pinecone so it can be
retrieved and cited. Ingestion is idempotent: re-syncing the same
event_id updates the row and re-indexes the same vector id.

Only real events are accepted. An event must carry a source, a kind, a
title, the exact event text, and an event time. Nothing is invented here.
"""
from __future__ import annotations

from app import config
from app.core.logging import get_logger
from app.database import repository
from app.services.pinecone import PineconeClient

log = get_logger("ingestion")

VALID_SOURCES = {"github", "fly", "health"}
VALID_KINDS = {"commit", "deploy", "status", "health"}

# Pinecone metadata values must be strings, numbers or booleans, and the
# indexed text must stay small enough to embed reliably.
MAX_EVENT_TEXT_CHARS = 2000


class IngestionError(ValueError):
    pass


def validate_event(raw: dict) -> dict:
    """Validate one event dict and return the normalised event row."""
    if not isinstance(raw, dict):
        raise IngestionError("Event must be an object.")
    event_id = str(raw.get("event_id") or "").strip()
    if not event_id or len(event_id) > 200:
        raise IngestionError("Event is missing a valid event_id.")
    source = str(raw.get("source") or "").strip()
    if source not in VALID_SOURCES:
        raise IngestionError(f"Event {event_id} has an invalid source: {source!r}.")
    kind = str(raw.get("kind") or "").strip()
    if kind not in VALID_KINDS:
        raise IngestionError(f"Event {event_id} has an invalid kind: {kind!r}.")
    title = str(raw.get("title") or "").strip()
    if not title:
        raise IngestionError(f"Event {event_id} is missing a title.")
    event_text = str(raw.get("event_text") or "").strip()
    if not event_text:
        raise IngestionError(f"Event {event_id} is missing event_text.")
    event_time = str(raw.get("event_time") or "").strip()
    if not event_time:
        raise IngestionError(f"Event {event_id} is missing event_time.")
    return {
        "event_id": event_id,
        "source": source,
        "kind": kind,
        "repo": (str(raw.get("repo") or "").strip() or None),
        "service": (str(raw.get("service") or "").strip() or None),
        "title": title[:300],
        "event_text": event_text[:MAX_EVENT_TEXT_CHARS],
        "url": (str(raw.get("url") or "").strip() or None),
        "event_time": event_time,
        "trace_id": str(raw.get("trace_id") or "sync").strip() or "sync",
        "is_sample": bool(raw.get("is_sample")),
    }


def _index_text(event: dict) -> str:
    """The text embedded for retrieval: title + repo/service + body."""
    parts = [event["title"]]
    if event.get("repo"):
        parts.append(f"Repository {event['repo']}.")
    if event.get("service"):
        parts.append(f"Service {event['service']}.")
    parts.append(event["event_text"])
    return " ".join(parts)


async def ingest_events(events: list[dict], trace_id: str,
                        pinecone_client: PineconeClient | None = None) -> dict:
    """Validate, store and index a batch of events. Returns a summary.
    Invalid events are reported, not silently dropped or invented."""
    if len(events) > 500:
        raise IngestionError("Sync batch exceeds 500 events.")
    validated: list[dict] = []
    errors: list[dict] = []
    for raw in events:
        try:
            validated.append(validate_event(raw))
        except IngestionError as exc:
            errors.append({"event_id": str(raw.get("event_id") or "?"), "error": str(exc)})
    stored = 0
    indexed = 0
    if validated:
        for event in validated:
            event["trace_id"] = trace_id
        stored = repository.upsert_events(validated)
        if config.pinecone_configured():
            pc = pinecone_client or PineconeClient()
            texts = [_index_text(e) for e in validated]
            vectors = await pc.embed(texts, input_type="passage")
            payload = []
            for event, values in zip(validated, vectors):
                payload.append({
                    "id": event["event_id"],
                    "values": values,
                    "metadata": {
                        "event_id": event["event_id"],
                        "source": event["source"],
                        "kind": event["kind"],
                        "repo": event.get("repo"),
                        "service": event.get("service"),
                        "title": event["title"],
                        "url": event.get("url"),
                        "event_time": event["event_time"],
                        "event_text": event["event_text"],
                    },
                })
            await pc.upsert(payload)
            indexed = len(payload)
    log.info("events ingested", extra={"extra": {"stored": stored, "indexed": indexed, "errors": len(errors)}})
    return {"stored": stored, "indexed": indexed, "errors": errors}


def build_local_index() -> dict:
    """Build the in-memory TF-IDF retriever over live events (local
    development only, when Pinecone is unconfigured)."""
    from app.services.retrieval import LocalRetriever

    events = repository.list_live_events(limit=1000)
    chunks = [
        {**e, "chunk_id": e["event_id"], "chunk_text": _index_text(e),
         "source_filename": e["title"], "section": e.get("repo") or e.get("service")}
        for e in events
    ]
    return {"retriever": LocalRetriever(chunks), "chunks": len(chunks)}
