"""SQLite schema. SQLite stores ops events, conversations, messages,
citations, audit records and transcript exports ONLY. It is NOT a second
search engine — retrieval goes through Pinecone, or the optional TF-IDF
local index in memory.

An ops event is the citable unit: one commit, one Sprite/service status
observation, or one live health check. A citation resolves to exactly one
event row, shown verbatim.
"""
from __future__ import annotations

SCHEMA_VERSION = 2

MIGRATIONS: list[tuple[int, list[str]]] = [
    (
        1,
        [
            # Ops events: the evidence registry. event_id is stable and
            # idempotent (e.g. "github:voiceledger:<sha>" or
            # "health:<site>:<iso-minute>"), so re-syncing never duplicates.
            """
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                source TEXT NOT NULL CHECK (source IN ('github', 'fly', 'health')),
                kind TEXT NOT NULL CHECK (kind IN ('commit', 'deploy', 'status', 'health')),
                repo TEXT,
                service TEXT,
                title TEXT NOT NULL,
                event_text TEXT NOT NULL,
                url TEXT,
                event_time TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                synced_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'live' CHECK (status IN ('live', 'deleted'))
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_events_time ON events(event_time)",
            "CREATE INDEX IF NOT EXISTS idx_events_source ON events(source, kind)",
            "CREATE INDEX IF NOT EXISTS idx_events_live ON events(status)",
            """
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active'
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS messages (
                message_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                input_type TEXT NOT NULL DEFAULT 'text' CHECK (input_type IN ('text', 'voice')),
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS citations (
                citation_id TEXT PRIMARY KEY,
                message_id TEXT NOT NULL REFERENCES messages(message_id),
                event_id TEXT NOT NULL,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT,
                trace_id TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                trace_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                operation_status TEXT NOT NULL,
                source_id TEXT,
                timestamp TEXT NOT NULL,
                safe_metadata TEXT
            )
            """,
            # Transcript export tracking: one row per interaction export attempt.
            """
            CREATE TABLE IF NOT EXISTS transcript_exports (
                export_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                trace_id TEXT NOT NULL,
                box_file_id TEXT,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'uploaded', 'failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_citations_msg ON citations(message_id)",
            "CREATE INDEX IF NOT EXISTS idx_citations_event ON citations(event_id)",
            "CREATE INDEX IF NOT EXISTS idx_audit_trace ON audit_events(trace_id)",
            "CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(timestamp)",
            "CREATE INDEX IF NOT EXISTS idx_exports_status ON transcript_exports(status, created_at)",
        ],
    ),
    (
        2,
        [
            # Sample-data flag on events: opt-in demo events are labelled
            # Sample and removable in one tap. Real synced events are 0.
            "ALTER TABLE events ADD COLUMN is_sample INTEGER NOT NULL DEFAULT 0",
            "CREATE INDEX IF NOT EXISTS idx_events_sample ON events(is_sample)",
            # Monitored sites stored in the DB: the sample site (opt-in)
            # and any sites the operator adds. Nothing is hardcoded here.
            """
            CREATE TABLE IF NOT EXISTS monitored_sites (
                name TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'site',
                is_sample INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
        ],
    ),
]
