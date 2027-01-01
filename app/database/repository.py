"""Repository: all SQLite access. Plain SQL, transactions, no ORM."""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from app.database.migrations import get_conn, transaction

UTC = timezone.utc


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex


# --- Events (evidence registry) -------------------------------------------------
def upsert_events(events: list[dict]) -> int:
    """Insert or replace events. Returns the number of rows written."""
    n = 0
    with transaction() as conn:
        for e in events:
            conn.execute(
                """INSERT OR REPLACE INTO events
                   (event_id, source, kind, repo, service, title, event_text,
                    url, event_time, trace_id, synced_at, status, is_sample)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'live', ?)""",
                (
                    e["event_id"],
                    e["source"],
                    e["kind"],
                    e.get("repo"),
                    e.get("service"),
                    e["title"],
                    e["event_text"],
                    e.get("url"),
                    e["event_time"],
                    e["trace_id"],
                    now_iso(),
                    1 if e.get("is_sample") else 0,
                ),
            )
            n += 1
    return n


def get_event(event_id: str) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM events WHERE event_id = ?", (event_id,)
    ).fetchone()
    return dict(row) if row else None


def event_is_live(event_id: str) -> bool:
    row = get_conn().execute(
        "SELECT status FROM events WHERE event_id = ?", (event_id,)
    ).fetchone()
    return bool(row and row["status"] == "live")


def list_live_events(limit: int = 200, since: str | None = None) -> list[dict]:
    conn = get_conn()
    if since:
        rows = conn.execute(
            "SELECT * FROM events WHERE status = 'live' AND event_time >= ? ORDER BY event_time DESC LIMIT ?",
            (since, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM events WHERE status = 'live' ORDER BY event_time DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def count_live_events() -> int:
    row = get_conn().execute("SELECT COUNT(*) AS n FROM events WHERE status = 'live'").fetchone()
    return int(row["n"])


def mark_events_deleted(event_ids: list[str]) -> int:
    total = 0
    with transaction() as conn:
        for eid in event_ids:
            cur = conn.execute(
                "UPDATE events SET status = 'deleted' WHERE event_id = ? AND status = 'live'",
                (eid,),
            )
            total += cur.rowcount
    return total


def count_sample_events() -> int:
    row = get_conn().execute(
        "SELECT COUNT(*) AS n FROM events WHERE status = 'live' AND is_sample = 1"
    ).fetchone()
    return int(row["n"])


def delete_sample_events() -> int:
    """Mark every live sample event deleted. Returns rows changed."""
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE events SET status = 'deleted' WHERE status = 'live' AND is_sample = 1"
        )
        return cur.rowcount


def delete_health_events_for_url(url: str) -> int:
    """Mark health-check events for one site deleted. Health checks are
    stored as live events (event_id "health:<slug>:<minute>"), so removing
    a site — sample data, for example — must remove its checks too, or the
    workspace can never return to empty."""
    slug = url.split("://", 1)[-1].replace("/", "-").rstrip("-")
    with transaction() as conn:
        cur = conn.execute(
            "UPDATE events SET status = 'deleted' WHERE status = 'live' AND event_id LIKE ?",
            (f"health:{slug}:%",),
        )
        return cur.rowcount


# --- Monitored sites (DB-backed; nothing hardcoded) ---------------------------
def list_monitored_sites() -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM monitored_sites ORDER BY created_at"
    ).fetchall()
    return [dict(r) for r in rows]


def add_monitored_site(name: str, url: str, kind: str = "site", is_sample: bool = False) -> None:
    with transaction() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO monitored_sites
               (name, url, kind, is_sample, created_at) VALUES (?, ?, ?, ?, ?)""",
            (name, url, kind, 1 if is_sample else 0, now_iso()),
        )


def delete_sample_sites() -> int:
    with transaction() as conn:
        cur = conn.execute("DELETE FROM monitored_sites WHERE is_sample = 1")
        return cur.rowcount


def delete_conversation(conversation_id: str) -> bool:
    """Delete a conversation and its messages/citations. Returns True if one existed."""
    with transaction() as conn:
        row = conn.execute(
            "SELECT 1 FROM conversations WHERE conversation_id = ?", (conversation_id,)
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "DELETE FROM citations WHERE message_id IN "
            "(SELECT message_id FROM messages WHERE conversation_id = ?)",
            (conversation_id,),
        )
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
        return True


# --- Conversations -------------------------------------------------------------
def create_conversation() -> str:
    cid = new_id()
    ts = now_iso()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO conversations (conversation_id, created_at, updated_at, status) VALUES (?, ?, ?, 'active')",
            (cid, ts, ts),
        )
    return cid


def get_conversation(conversation_id: str) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,)
    ).fetchone()
    return dict(row) if row else None


def list_conversations(limit: int = 50, search: str | None = None) -> list[dict]:
    conn = get_conn()
    if search:
        rows = conn.execute(
            """SELECT c.* FROM conversations c
               WHERE EXISTS (SELECT 1 FROM messages m
                             WHERE m.conversation_id = c.conversation_id
                             AND m.content LIKE ?)
               ORDER BY c.updated_at DESC LIMIT ?""",
            (f"%{search}%", limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        first = conn.execute(
            "SELECT content FROM messages WHERE conversation_id = ? ORDER BY created_at LIMIT 1",
            (d["conversation_id"],),
        ).fetchone()
        d["title"] = (first["content"][:80] if first else "New conversation")
        d["message_count"] = conn.execute(
            "SELECT COUNT(*) AS n FROM messages WHERE conversation_id = ?",
            (d["conversation_id"],),
        ).fetchone()["n"]
        out.append(d)
    return out


# --- Messages ------------------------------------------------------------------
def add_message(conversation_id: str, role: str, content: str, input_type: str = "text") -> str:
    mid = new_id()
    with transaction() as conn:
        conn.execute(
            "INSERT INTO messages (message_id, conversation_id, role, content, input_type, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (mid, conversation_id, role, content, input_type, now_iso()),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE conversation_id = ?",
            (now_iso(), conversation_id),
        )
    return mid


def get_messages(conversation_id: str) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at",
        (conversation_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["citations"] = get_citations_for_message(d["message_id"])
        out.append(d)
    return out


# --- Citations -----------------------------------------------------------------
def add_citation(message_id: str, event: dict, trace_id: str) -> str:
    cid = new_id()
    with transaction() as conn:
        conn.execute(
            """INSERT INTO citations (citation_id, message_id, event_id,
                 source, title, url, trace_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                cid,
                message_id,
                event["event_id"],
                event["source"],
                event["title"],
                event.get("url"),
                trace_id,
            ),
        )
    return cid


def get_citations_for_message(message_id: str) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM citations WHERE message_id = ?", (message_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_citation(citation_id: str) -> dict | None:
    """Citation + the exact stored event text (verbatim for the Why? view)."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM citations WHERE citation_id = ?", (citation_id,)
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    event = conn.execute(
        "SELECT event_text, event_time, status FROM events WHERE event_id = ?", (d["event_id"],)
    ).fetchone()
    if event is None:
        d["event_text"] = None
        d["event_available"] = False
    else:
        d["event_text"] = event["event_text"]
        d["event_time"] = event["event_time"]
        d["event_available"] = event["status"] == "live"
    return d


# --- Audit ----------------------------------------------------------------------
def log_audit(trace_id: str, event_type: str, operation_status: str, source_id: str | None = None, safe_metadata: dict | None = None) -> str:
    eid = new_id()
    with transaction() as conn:
        conn.execute(
            """INSERT INTO audit_events (event_id, trace_id, event_type, operation_status,
                 source_id, timestamp, safe_metadata) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                eid,
                trace_id,
                event_type,
                operation_status,
                source_id,
                now_iso(),
                json.dumps(safe_metadata or {}),
            ),
        )
    return eid


def list_audit_events(limit: int = 100) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM audit_events ORDER BY timestamp DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["safe_metadata"] = json.loads(d["safe_metadata"] or "{}")
        except json.JSONDecodeError:
            d["safe_metadata"] = {}
        out.append(d)
    return out


# --- Transcript exports ------------------------------------------------------------
def create_transcript_export(conversation_id: str, message_id: str, trace_id: str) -> str:
    eid = new_id()
    ts = now_iso()
    with transaction() as conn:
        conn.execute(
            """INSERT INTO transcript_exports
               (export_id, conversation_id, message_id, trace_id, status, attempts, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'pending', 0, ?, ?)""",
            (eid, conversation_id, message_id, trace_id, ts, ts),
        )
    return eid


def update_transcript_export(export_id: str, status: str, box_file_id: str | None = None, error: str | None = None) -> None:
    with transaction() as conn:
        conn.execute(
            """UPDATE transcript_exports SET status = ?, box_file_id = COALESCE(?, box_file_id),
               last_error = ?, attempts = attempts + 1, updated_at = ? WHERE export_id = ?""",
            (status, box_file_id, error, now_iso(), export_id),
        )


def get_transcript_export(export_id: str) -> dict | None:
    row = get_conn().execute(
        "SELECT * FROM transcript_exports WHERE export_id = ?", (export_id,)
    ).fetchone()
    return dict(row) if row else None


def list_transcript_exports(limit: int = 50) -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM transcript_exports ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def list_pending_exports() -> list[dict]:
    rows = get_conn().execute(
        "SELECT * FROM transcript_exports WHERE status IN ('pending', 'failed') ORDER BY created_at"
    ).fetchall()
    return [dict(r) for r in rows]
