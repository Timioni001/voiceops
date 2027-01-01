"""VoiceOps configuration — all secrets come from environment variables.

VoiceOps is read-only: it observes production systems and never deploys,
restarts or mutates them. No secret is ever given a default value.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Storage -----------------------------------------------------------------
DATABASE_PATH = os.environ.get("DATABASE_PATH", str(BASE_DIR / "data" / "voiceops.db"))

# --- Access control ----------------------------------------------------------
APP_ACCESS_PASSWORD = os.environ.get("APP_ACCESS_PASSWORD", "")  # if set, login gate on
SESSION_SECRET = os.environ.get("SESSION_SECRET", "")  # HMAC key for session cookie
SESSION_COOKIE_NAME = "voiceops_session"
SESSION_TTL_SECONDS = 7 * 24 * 3600

# --- Sprites gateway ---------------------------------------------------------
# When set, Box / Pinecone / Deepgram calls go through the Sprites gateway,
# which holds the keys off the Sprite. Keys are never written to disk.
SPRITES_GATEWAY_URL = os.environ.get("SPRITES_GATEWAY_URL", "").rstrip("/")

# Per-connector gateway URLs. Fly issues one URL per connector, and it
# already contains the connector path (e.g. .../box/<id>), so each service
# appends only its own API suffix.
#   Box:      {BOX_GATEWAY_URL}/2.0/...        uploads {BOX_GATEWAY_URL}/upload/...
#   Pinecone: {PINECONE_GATEWAY_URL}/indexes/{index}/query|vectors/upsert|...
#             embeddings {PINECONE_GATEWAY_URL}/embed
#   Deepgram: {DEEPGRAM_GATEWAY_URL}/v1/listen, {DEEPGRAM_GATEWAY_URL}/v1/speak
# No API keys are sent in gateway mode; the gateway holds them.
BOX_GATEWAY_URL = os.environ.get("BOX_GATEWAY_URL", "").rstrip("/")
PINECONE_GATEWAY_URL = os.environ.get("PINECONE_GATEWAY_URL", "").rstrip("/")
DEEPGRAM_GATEWAY_URL = os.environ.get("DEEPGRAM_GATEWAY_URL", "").rstrip("/")

# --- GitHub ------------------------------------------------------------------
# GitHub Sprites connector gateway URL (per-connector, issued by Fly.io
# when the operator connects GitHub in the Fly dashboard). Same pattern
# as Box / Pinecone / Deepgram: the gateway holds the credentials, so no
# GitHub token ever reaches this service.
GITHUB_GATEWAY_URL = os.environ.get("GITHUB_GATEWAY_URL", "").rstrip("/")

# --- GitHub webhook ingest token -------------------------------------------
# Bearer token the GitHub Action presents to POST /api/github/webhook.
# No default value: when unset the webhook endpoint refuses to run at
# all (503) rather than accepting unauthenticated event injection.
# Set the same value as a Sprite secret and as the VOICEOPS_INGEST_TOKEN
# repo secret in Timioni001/voiceops. Never log this value.
VOICEOPS_INGEST_TOKEN = os.environ.get("VOICEOPS_INGEST_TOKEN", "")

# --- Box ---------------------------------------------------------------------
BOX_ACCESS_TOKEN = os.environ.get("BOX_ACCESS_TOKEN", "")
BOX_REFRESH_TOKEN = os.environ.get("BOX_REFRESH_TOKEN", "")
BOX_CLIENT_ID = os.environ.get("BOX_CLIENT_ID", "")
BOX_CLIENT_SECRET = os.environ.get("BOX_CLIENT_SECRET", "")
BOX_API_BASE = os.environ.get("BOX_API_BASE", "https://api.box.com/2.0")
BOX_UPLOAD_BASE = os.environ.get("BOX_UPLOAD_BASE", "https://upload.box.com/api/2.0")
BOX_FOLDER_ID = os.environ.get("BOX_FOLDER_ID", "0")  # "0" = All Files root
BOX_TRANSCRIPT_FOLDER = os.environ.get("BOX_TRANSCRIPT_FOLDER", "VoiceOps")

# --- Pinecone ----------------------------------------------------------------
PINECONE_API_KEY = os.environ.get("PINECONE_API_KEY", "")
PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "")
PINECONE_NAMESPACE = os.environ.get("PINECONE_NAMESPACE", "voiceops")
PINECONE_HOST = os.environ.get("PINECONE_HOST", "")
PINECONE_CLOUD = os.environ.get("PINECONE_CLOUD", "aws")
PINECONE_REGION = os.environ.get("PINECONE_REGION", "us-east-1")

# --- Embeddings ---------------------------------------------------------------
# Pinecone hosted inference is tried first when Pinecone is configured
# (gateway or API key). The hosted model multilingual-e5-large produces
# 1024-dimension vectors, so the Pinecone index MUST be created at 1024.
PINECONE_EMBED_MODEL = os.environ.get("PINECONE_EMBED_MODEL", "multilingual-e5-large")
EMBEDDING_API_KEY = os.environ.get("EMBEDDING_API_KEY", "")
EMBEDDING_BASE_URL = os.environ.get("EMBEDDING_BASE_URL", "https://api.openai.com/v1")
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL", "text-embedding-3-small")
EMBEDDING_DIMENSION = int(os.environ.get("EMBEDDING_DIMENSION", "1024"))

# --- Deepgram -----------------------------------------------------------------
DEEPGRAM_API_KEY = os.environ.get("DEEPGRAM_API_KEY", "")
DEEPGRAM_STT_MODEL = os.environ.get("DEEPGRAM_STT_MODEL", "nova-3")
DEEPGRAM_TTS_MODEL = os.environ.get("DEEPGRAM_TTS_MODEL", "aura-2-thalia-en")

# --- Retrieval ----------------------------------------------------------------
RETRIEVAL_MIN_SCORE = float(os.environ.get("RETRIEVAL_MIN_SCORE", "0.35"))
RETRIEVAL_TOP_K = int(os.environ.get("RETRIEVAL_TOP_K", "8"))

# --- Local index fallback ------------------------------------------------------
# Optional in-memory TF-IDF index over the event registry, for local
# development without Pinecone. ONLY when Pinecone is unconfigured; when
# Pinecone is configured this flag is ignored entirely.
LOCAL_INDEX = os.environ.get(
    "LOCAL_INDEX", os.environ.get("DEMO_LOCAL_INDEX", "false")).lower() == "true"

# --- Limits --------------------------------------------------------------------
MAX_QUESTION_CHARS = int(os.environ.get("MAX_QUESTION_CHARS", "2000"))
MAX_AUDIO_MB = int(os.environ.get("MAX_AUDIO_MB", "25"))
RATE_LIMIT_CHAT_PER_MIN = int(os.environ.get("RATE_LIMIT_CHAT_PER_MIN", "20"))
RATE_LIMIT_VOICE_PER_MIN = int(os.environ.get("RATE_LIMIT_VOICE_PER_MIN", "10"))
RATE_LIMIT_SYNC_PER_MIN = int(os.environ.get("RATE_LIMIT_SYNC_PER_MIN", "10"))

# --- Monitored systems ---------------------------------------------------------
# Live HTTP health checks run against these URLs at answer time. A site is
# never reported "up" from a cached result — every status shown comes from
# a fresh check with its status code, response time and timestamp.
#
# The operator configures their own sites with MONITORED_SITES_JSON, e.g.
#   [{"name": "My API", "url": "https://api.example.com", "kind": "site"}]
# The default is empty: a fresh workspace shows no systems until the
# operator connects GitHub or adds sites. Nothing is hardcoded here —
# VoiceOps is a public build, not one person's dashboard.
def _monitored_sites_from_env() -> list[dict]:
    raw = os.environ.get("MONITORED_SITES_JSON", "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    sites: list[dict] = []
    if isinstance(data, list):
        for s in data:
            if isinstance(s, dict) and s.get("name") and s.get("url"):
                sites.append({
                    "name": str(s["name"]),
                    "url": str(s["url"]),
                    "kind": str(s.get("kind") or "site"),
                })
    return sites


MONITORED_SITES = _monitored_sites_from_env()


def monitored_sites() -> list[dict]:
    """Operator-configured sites plus any sample sites in the database
    (opt-in sample data, clearly labelled)."""
    sites = list(MONITORED_SITES)
    try:
        from app.database import repository

        for s in repository.list_monitored_sites():
            sites.append({
                "name": s["name"],
                "url": s["url"],
                "kind": s["kind"],
                "is_sample": bool(s["is_sample"]),
            })
    except Exception:
        pass
    return sites


HEALTH_CHECK_TIMEOUT_SECONDS = float(os.environ.get("HEALTH_CHECK_TIMEOUT_SECONDS", "15"))

INSUFFICIENT_EVIDENCE = (
    "I couldn't find sufficient evidence in your connected systems to answer that question."
)


def pinecone_configured() -> bool:
    return bool(
        (PINECONE_GATEWAY_URL or PINECONE_API_KEY or SPRITES_GATEWAY_URL)
        and PINECONE_INDEX_NAME
    )


def box_configured() -> bool:
    return bool(
        BOX_ACCESS_TOKEN
        or (BOX_CLIENT_ID and BOX_REFRESH_TOKEN)
        or BOX_GATEWAY_URL
        or SPRITES_GATEWAY_URL
    )


def deepgram_configured() -> bool:
    return bool(DEEPGRAM_GATEWAY_URL or DEEPGRAM_API_KEY or SPRITES_GATEWAY_URL)


def github_configured() -> bool:
    return bool(GITHUB_GATEWAY_URL)


def auth_enabled() -> bool:
    return bool(APP_ACCESS_PASSWORD)
