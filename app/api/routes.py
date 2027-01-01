"""API routes — all endpoints, Pydantic schemas, consistent errors,
validation, size limits, rate limiting on expensive ops.

VoiceOps is read-only: it observes production systems and never deploys,
restarts or mutates them. Ops events arrive through the /api/sync feed
from the operator's collector (which holds the Fly/GitHub credentials);
health checks run live inside this service at answer time.
"""
from __future__ import annotations

import asyncio
import base64
import hmac
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app import config
from app.core.errors import ApiError, not_configured
from app.core.logging import get_logger, new_trace_id, trace_id_var
from app.core.rate_limit import client_key, rate_limit
from app.core.security import check_password, create_session_token, is_authenticated
from app.database import repository
from app.services import audit as audit_svc
from app.services import github as github_svc
from app.services import health as health_svc
from app.services import ingestion as ingestion_svc
from app.services import samples as samples_svc
from app.services.box import BoxClient
from app.services.deepgram import DeepgramClient, DeepgramError
from app.services.github import GitHubClient, GitHubError
from app.services.grounding import generate_answer
from app.services.pinecone import PineconeClient
from app.services.retrieval import normalise_question
from app.services.speech import strip_citation_markers

log = get_logger("api")
router = APIRouter(prefix="/api")
UTC = timezone.utc

# The local TF-IDF retriever lives in app state (main.py). It is built only
# when LOCAL_INDEX=true and Pinecone is unconfigured (local development).
_local_state: dict = {"retriever": None, "events": 0}


def set_local_retriever(retriever, events: int) -> None:
    _local_state["retriever"] = retriever
    _local_state["events"] = events


def require_auth(request: Request) -> None:
    if not is_authenticated(request):
        raise ApiError(401, "unauthorized", "Login required.")


# --- Schemas ---------------------------------------------------------------------
class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=config.MAX_QUESTION_CHARS)
    conversation_id: str | None = None
    input_type: str = Field("text", pattern="^(text|voice)$")
    speak: bool = False


class LoginRequest(BaseModel):
    password: str


class SyncRequest(BaseModel):
    events: list[dict] = Field(..., min_length=1, max_length=500)


# --- Health / status ---------------------------------------------------------------
@router.get("/health")
async def health():
    return {"status": "ok", "service": "voiceops"}


@router.get("/status")
async def status():
    events = repository.list_live_events(limit=5)
    return {
        "service": "voiceops",
        "read_only": True,
        "auth_enabled": config.auth_enabled(),
        "retrieval": (
            "pinecone" if config.pinecone_configured()
            else ("local" if config.LOCAL_INDEX else "not_configured")
        ),
        "local_index": config.LOCAL_INDEX and not config.pinecone_configured(),
        "indexed_events": repository.count_live_events(),
        "sample_events": repository.count_sample_events(),
        "latest_event_time": events[0]["event_time"] if events else None,
        "monitored_sites": [s["url"] for s in config.monitored_sites()],
        "github_connected": config.github_configured(),
    }


@router.get("/integrations")
async def integrations():
    """Generic integration status only: connected / not_configured plus
    the Pinecone index name and gateway reachability. No account name,
    login, email or other personal identifier is ever returned — the
    status checks deliberately discard the identity they verify."""
    box = await BoxClient().check_status()
    pinecone = await PineconeClient().check_status()
    deepgram = await DeepgramClient().check_status()
    github = await GitHubClient().check_status()
    return {
        "box": box,
        "pinecone": pinecone,
        "deepgram": deepgram,
        "github": github,
        "gateway": bool(
            config.SPRITES_GATEWAY_URL
            or config.BOX_GATEWAY_URL
            or config.PINECONE_GATEWAY_URL
            or config.DEEPGRAM_GATEWAY_URL
            or config.GITHUB_GATEWAY_URL
        ),
    }


# --- Auth -----------------------------------------------------------------------------
@router.post("/auth/login")
async def login(body: LoginRequest):
    if not config.auth_enabled():
        return {"authenticated": True}
    if not check_password(body.password):
        raise ApiError(401, "invalid_password", "Incorrect password.")
    resp = JSONResponse({"authenticated": True})
    resp.set_cookie(
        config.SESSION_COOKIE_NAME, create_session_token(),
        httponly=True, samesite="lax", max_age=config.SESSION_TTL_SECONDS, path="/",
    )
    return resp


@router.post("/auth/logout")
async def logout():
    resp = JSONResponse({"authenticated": False})
    resp.delete_cookie(config.SESSION_COOKIE_NAME, path="/")
    return resp


# --- Ops event sync ------------------------------------------------------------------
@router.post("/sync")
async def sync_events(body: SyncRequest, request: Request):
    """Ingest a batch of real ops events from the operator's collector.
    Events are validated, stored in the evidence registry and indexed
    into Pinecone. Re-syncing the same event_id is idempotent."""
    rate_limit(f"sync:{client_key(request)}", config.RATE_LIMIT_SYNC_PER_MIN)
    trace_id = new_trace_id()
    trace_id_var.set(trace_id)
    try:
        result = await ingestion_svc.ingest_events(body.events, trace_id)
    except ingestion_svc.IngestionError as exc:
        raise ApiError(400, "invalid_events", str(exc))
    except Exception as exc:  # noqa: BLE001
        log.warning("sync failed: %s", exc)
        raise ApiError(502, "sync_error", f"Event sync failed: {exc}")
    _refresh_local_index()
    audit_svc.log_event(trace_id, "sync", "success", None,
                        {"stored": result["stored"], "indexed": result["indexed"],
                         "errors": len(result["errors"])})
    return {"trace_id": trace_id, **result, "events_indexed": repository.count_live_events()}


def _refresh_local_index() -> None:
    if config.LOCAL_INDEX and not config.pinecone_configured():
        built = ingestion_svc.build_local_index()
        set_local_retriever(built["retriever"], built["chunks"])


@router.get("/events")
async def list_events(request: Request, limit: int = 50, _: None = Depends(require_auth)):
    limit = max(1, min(limit, 200))
    return {"events": repository.list_live_events(limit=limit),
            "count": repository.count_live_events()}


@router.delete("/events/{event_id:path}")
async def delete_event(event_id: str, request: Request, _: None = Depends(require_auth)):
    """Delete one event (mark deleted). Deleted events can never be cited.

    The :path converter is deliberate: every GitHub event_id contains a
    slash (github:{owner}/{repo}:{sha}), and a plain {event_id} can never
    match one — Starlette decodes %2F before routing, so even the
    frontend's encodeURIComponent delete 404'd for all GitHub events."""
    removed = repository.mark_events_deleted([event_id])
    if not removed:
        raise ApiError(404, "not_found", "Event not found.")
    _refresh_local_index()
    return {"deleted": event_id, "events_indexed": repository.count_live_events()}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, request: Request, _: None = Depends(require_auth)):
    if not repository.delete_conversation(conversation_id):
        raise ApiError(404, "not_found", "Conversation not found.")
    return {"deleted": conversation_id}


# --- Sample data (opt-in, labelled, removable in one tap) -----------------------
@router.post("/samples")
async def load_samples(request: Request, _: None = Depends(require_auth)):
    """Load the fictional sample set so a visitor can try VoiceOps.
    Nothing is seeded automatically — this is an explicit opt-in."""
    rate_limit(f"samples:{client_key(request)}", 5)
    trace_id = new_trace_id()
    trace_id_var.set(trace_id)
    result = await samples_svc.load_samples(trace_id)
    _refresh_local_index()
    return result


@router.delete("/samples")
async def remove_samples(request: Request, _: None = Depends(require_auth)):
    """Remove every sample event and sample site. One tap, back to empty."""
    result = samples_svc.remove_samples()
    _refresh_local_index()
    return result


# --- GitHub sync -----------------------------------------------------------------
@router.post("/github/sync")
async def sync_github(request: Request, _: None = Depends(require_auth)):
    """Sync recent commits from the CONNECTED GitHub account's own repos.
    The sync source is the connected account — never a hardcoded list.
    Honest 503 while GitHub is not connected."""
    rate_limit(f"ghsync:{client_key(request)}", 5)
    if not config.github_configured():
        raise not_configured("GitHub")
    trace_id = new_trace_id()
    trace_id_var.set(trace_id)
    try:
        result = await GitHubClient().sync_recent_commits(trace_id)
    except GitHubError as exc:
        raise ApiError(502, "github_sync_error", str(exc))
    _refresh_local_index()
    audit_svc.log_event(trace_id, "github_sync", "success", None,
                        {"repos": result["repos_synced"], "commits": result["commits_found"]})
    return {"trace_id": trace_id, **result}


# --- GitHub webhook (Action ingest) ------------------------------------------------
@router.post("/github/webhook")
async def github_webhook(request: Request):
    """Ingest a GitHub push payload, sent by the VoiceOps GitHub Action
    (.github/workflows/voiceops-sync.yml) on every push.

    Auth: `Authorization: Bearer <VOICEOPS_INGEST_TOKEN>`, compared in
    constant time. Missing/wrong token -> 401; token unset on the server
    -> 503 (the endpoint refuses to run unauthenticated). The token and
    the Authorization header are never logged.

    Each commit becomes one event in the exact format the gateway sync
    uses (app/services/github.py): event_id `github:{full_name}:{sha}`,
    title `Commit {sha[:7]} in {full_name}` — so an Action-ingested
    commit and a gateway-synced commit are the same event, and re-posting
    a payload is idempotent. Events go through ingestion_svc.ingest_events,
    the same path /api/sync uses. Non-push payloads and payloads with no
    usable commits -> 400, nothing stored."""
    rate_limit(f"ghwebhook:{client_key(request)}", config.RATE_LIMIT_SYNC_PER_MIN)
    if not config.VOICEOPS_INGEST_TOKEN:
        raise ApiError(503, "webhook_not_configured",
                       "GitHub webhook ingest is not configured on this server.")
    auth = request.headers.get("authorization") or ""
    expected = f"Bearer {config.VOICEOPS_INGEST_TOKEN}"
    if not hmac.compare_digest(auth, expected):
        raise ApiError(401, "unauthorized", "Invalid or missing ingest token.")
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 - any unparseable body is a bad request
        raise ApiError(400, "invalid_payload", "Request body is not valid JSON.")
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_payload", "Push payload must be a JSON object.")
    repo = payload.get("repository") or {}
    full_name = str(repo.get("full_name") or "").strip()
    commits = payload.get("commits")
    if not full_name:
        raise ApiError(400, "invalid_payload",
                       "Push payload is missing repository.full_name.")
    if not isinstance(commits, list) or not commits:
        raise ApiError(400, "invalid_payload",
                       "Not a push payload: no commits to ingest.")
    events: list[dict] = []
    for c in commits:
        if not isinstance(c, dict):
            raise ApiError(400, "invalid_payload", "Each commit must be an object.")
        sha = str(c.get("id") or c.get("sha") or "").strip()
        message = str(c.get("message") or "").strip()
        timestamp = str(c.get("timestamp") or "").strip()
        if not sha or not message or not timestamp:
            raise ApiError(400, "invalid_payload",
                           "Each commit needs an id/sha, a message and a timestamp.")
        author = ((c.get("author") or {}).get("name") if isinstance(c.get("author"), dict) else None) or "unknown author"
        events.append({
            "event_id": f"github:{full_name}:{sha}",
            "source": "github",
            "kind": "commit",
            "repo": full_name,
            "title": f"Commit {sha[:7]} in {full_name}",
            "event_text": (
                f"Commit {sha[:7]} by {author} on {timestamp} in {full_name}: {message}"
            ),
            "url": str(c.get("url") or "").strip() or None,
            "event_time": timestamp,
        })
    trace_id = new_trace_id()
    trace_id_var.set(trace_id)
    try:
        result = await ingestion_svc.ingest_events(events, trace_id)
    except ingestion_svc.IngestionError as exc:
        raise ApiError(400, "invalid_events", str(exc))
    except Exception as exc:  # noqa: BLE001
        log.warning("github webhook ingest failed: %s", exc)
        raise ApiError(502, "webhook_error", f"Webhook ingest failed: {exc}")
    _refresh_local_index()
    audit_svc.log_event(trace_id, "github_webhook", "success", None,
                        {"repository": full_name, "commits": len(events),
                         "stored": result["stored"], "indexed": result["indexed"],
                         "errors": len(result["errors"])})
    return {"trace_id": trace_id, "repository": full_name,
            "commits": len(events), **result,
            "events_indexed": repository.count_live_events()}


# --- Live system health ---------------------------------------------------------------
@router.get("/systems")
async def systems(request: Request):
    """Fresh health checks for every monitored site. Every status shown
    comes from a check run for this request — never from a cache."""
    results = await health_svc.check_all_sites()
    return {"systems": results, "checked_at": datetime.now(UTC).isoformat()}


@router.get("/systems/{site_name}")
async def system_status(site_name: str, request: Request):
    site = next((s for s in config.MONITORED_SITES
                 if s["name"].lower().replace(" ", "-") == site_name.lower()
                 or s["name"].lower() == site_name.lower()), None)
    if site is None:
        raise ApiError(404, "not_found", f"No monitored site named {site_name!r}.")
    return await health_svc.check_site(site)


# --- Chat --------------------------------------------------------------------------------
@router.post("/chat")
async def chat(body: ChatRequest, request: Request, _: None = Depends(require_auth)):
    rate_limit(f"chat:{client_key(request)}", config.RATE_LIMIT_CHAT_PER_MIN)
    trace_id = new_trace_id()
    trace_id_var.set(trace_id)
    question = normalise_question(body.question)
    if not question:
        raise ApiError(400, "invalid_question", "Question is empty.")

    # Health questions are answered from a FRESH live check, never from
    # the event index — a site's status is only true at check time.
    site = health_svc.is_health_question(question)
    if site is not None:
        result = await health_svc.check_site(site)
        if result["ok"]:
            answer = (
                f"Yes, {result['name']} is up. It returned HTTP {result['status_code']} "
                f"in {result['latency_ms']} ms, checked at {result['checked_at']}."
            )
        elif result["status_code"] is not None:
            answer = (
                f"No, {result['name']} is not healthy right now. It returned "
                f"HTTP {result['status_code']} in {result['latency_ms']} ms, "
                f"checked at {result['checked_at']}."
            )
        else:
            answer = (
                f"No, {result['name']} did not respond to the check at "
                f"{result['checked_at']} ({result['error'] or 'request failed'})."
            )
        event = repository.get_event(result["event_id"])
        answer_data = {
            "answer": answer + " [Source 1]",
            "citations": [{
                "n": 1,
                "event_id": result["event_id"],
                "source": "health",
                "kind": "health",
                "title": event["title"] if event else f"Health check: {result['name']}",
                "url": result["url"],
                "event_time": result["checked_at"],
                "trace_id": trace_id,
            }],
            "evidence": "strong",
            "grounded": True,
        }
        return await _finish_chat(body, question, trace_id, answer_data,
                                  events_indexed=repository.count_live_events())

    # Retrieval path — Pinecone when configured, local TF-IDF only behind
    # LOCAL_INDEX (development), honest 503 otherwise. Never fabricated.
    # An empty workspace refuses cleanly instead of searching an empty index.
    events_indexed = repository.count_live_events()
    if events_indexed == 0:
        answer_data = {
            "answer": config.INSUFFICIENT_EVIDENCE,
            "citations": [],
            "evidence": "missing",
            "grounded": False,
        }
        return await _finish_chat(body, question, trace_id, answer_data,
                                  events_indexed=0)

    # Recency window for change questions: "today" means since midnight
    # UTC; other change questions cover the last 7 days.
    since = None
    lowered = question.lower()
    if "today" in lowered:
        since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    elif any(w in lowered for w in ("changed", "change", "latest", "last deploy", "last deployment", "broke", "recent")):
        since = (datetime.now(UTC) - timedelta(days=7)).isoformat()

    matches: list[dict] = []
    min_score = config.RETRIEVAL_MIN_SCORE
    if since is not None:
        # A change question is a recency question, not a similarity
        # question: answer from the newest change events in the registry,
        # ranked by time. Vector similarity would surface old events.
        recent = repository.list_live_events(limit=config.RETRIEVAL_TOP_K * 2, since=since)
        matches = [
            {**e, "score": 1.0}
            for e in recent
            if e.get("kind") in ("commit", "deploy", "status")
        ][: config.RETRIEVAL_TOP_K]
    elif config.pinecone_configured():
        try:
            pc = PineconeClient()
            vectors = await pc.embed([question])
            raw = await pc.query(vectors[0], config.RETRIEVAL_TOP_K)
            matches = raw
        except Exception as exc:  # noqa: BLE001
            log.warning("pinecone retrieval failed: %s", exc)
            raise ApiError(502, "retrieval_error", f"Pinecone retrieval failed: {exc}")
    elif config.LOCAL_INDEX:
        retriever = _local_state.get("retriever")
        if retriever is None:
            _refresh_local_index()
            retriever = _local_state.get("retriever")
        if retriever is None:
            raise not_configured("Retrieval")
        matches = retriever.search(question)
        # TF-IDF cosine scores run lower than Pinecone cosine; the
        # question-coverage check in grounding is the real evidence gate.
        min_score = 0.15
    else:
        raise not_configured("Retrieval (Pinecone)")

    answer_data = generate_answer(question, matches, trace_id, min_score=min_score, since=since)
    return await _finish_chat(body, question, trace_id, answer_data,
                              events_indexed=events_indexed)


async def _finish_chat(body: ChatRequest, question: str, trace_id: str,
                       answer_data: dict, events_indexed: int) -> dict:
    """Persist one interaction and build the chat response. Shared by the
    normal retrieval path, the health-check path and the empty-workspace refusal."""
    # Persist conversation + messages + citations, one trace_id per interaction.
    conversation_id = body.conversation_id or repository.create_conversation()
    if not repository.get_conversation(conversation_id):
        conversation_id = repository.create_conversation()
    user_message_id = repository.add_message(conversation_id, "user", body.question, body.input_type)
    assistant_message_id = repository.add_message(conversation_id, "assistant", answer_data["answer"], body.input_type)
    citation_rows = []
    for c in answer_data.get("citations", []):
        cid = repository.add_citation(assistant_message_id, c, trace_id)
        citation_rows.append({**c, "citation_id": cid})
    answer_data["citations"] = citation_rows

    audit_svc.log_event(trace_id, "chat", "success" if answer_data["grounded"] else "insufficient_evidence",
                        None, {"evidence": answer_data["evidence"], "citations": len(citation_rows)})

    # Transcript export to Box (async, pending on failure — never blocks chat).
    export_id = repository.create_transcript_export(conversation_id, user_message_id, trace_id)
    if config.box_configured():
        asyncio.create_task(audit_svc.export_transcript_to_box(export_id))

    response: dict = {
        "trace_id": trace_id,
        "conversation_id": conversation_id,
        "message_id": assistant_message_id,
        "answer": answer_data["answer"],
        "citations": citation_rows,
        "evidence": answer_data["evidence"],
        "grounded": answer_data["grounded"],
        "events_indexed": events_indexed,
        "transcript_export_id": export_id,
    }
    if events_indexed == 0:
        response["guidance"] = (
            "No ops events have been synced yet. Connect GitHub to sync "
            "your systems, or load the sample data to try VoiceOps."
        )
    if body.speak and answer_data["grounded"]:
        try:
            audio = await DeepgramClient().speak(strip_citation_markers(answer_data["answer"]))
            response["audio_base64"] = base64.b64encode(audio).decode()
            response["audio_mime"] = "audio/mpeg"
        except DeepgramError as exc:
            response["audio_error"] = str(exc)[:200]
    return response


# --- Conversations ---------------------------------------------------------------------------
@router.get("/conversations")
async def list_conversations(request: Request, search: str | None = None, limit: int = 50, _: None = Depends(require_auth)):
    return {"conversations": repository.list_conversations(limit=limit, search=search)}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str, request: Request, _: None = Depends(require_auth)):
    conv = repository.get_conversation(conversation_id)
    if not conv:
        raise ApiError(404, "not_found", "Conversation not found.")
    return {**conv, "messages": repository.get_messages(conversation_id)}


# --- Citations (Why?) ----------------------------------------------------------------------------
@router.get("/citations/{citation_id}")
async def get_citation(citation_id: str, request: Request, _: None = Depends(require_auth)):
    citation = repository.get_citation(citation_id)
    if not citation:
        raise ApiError(404, "not_found", "Citation not found.")
    if not citation.get("event_available"):
        return {**citation, "warning": "Source event is no longer available (event was deleted)."}
    return citation


# --- Voice -------------------------------------------------------------------------------------------------
@router.post("/voice/transcribe")
async def transcribe(request: Request, _: None = Depends(require_auth)):
    rate_limit(f"voice:{client_key(request)}", config.RATE_LIMIT_VOICE_PER_MIN)
    if not config.deepgram_configured():
        raise not_configured("Deepgram")
    body = await request.body()
    if len(body) > config.MAX_AUDIO_MB * 1024 * 1024:
        raise ApiError(413, "audio_too_large", f"Audio exceeds {config.MAX_AUDIO_MB} MB.")
    content_type = request.headers.get("content-type", "audio/webm")
    try:
        text = await DeepgramClient().transcribe(body, content_type)
    except DeepgramError as exc:
        raise ApiError(502, "transcription_error", str(exc))
    return {"transcript": text}


@router.post("/voice/speak")
async def speak(body: dict, request: Request, _: None = Depends(require_auth)):
    rate_limit(f"voice:{client_key(request)}", config.RATE_LIMIT_VOICE_PER_MIN)
    if not config.deepgram_configured():
        raise not_configured("Deepgram")
    text = (body.get("text") or "").strip()
    if not text:
        raise ApiError(400, "invalid_text", "Text is empty.")
    if len(text) > 5000:
        raise ApiError(400, "text_too_long", "Text exceeds 5000 characters.")
    try:
        audio = await DeepgramClient().speak(text)
    except DeepgramError as exc:
        raise ApiError(502, "tts_error", str(exc))
    return Response(content=audio, media_type="audio/mpeg")


# --- Activity / transcripts -------------------------------------------------------------------------------
@router.get("/activity")
async def activity(request: Request, limit: int = 100, _: None = Depends(require_auth)):
    return {"events": repository.list_audit_events(limit=limit)}


@router.get("/transcripts")
async def transcripts(request: Request, limit: int = 50, _: None = Depends(require_auth)):
    return {"exports": repository.list_transcript_exports(limit=limit)}


@router.post("/transcripts/sync")
async def sync_transcripts(request: Request, _: None = Depends(require_auth)):
    rate_limit(f"tsync:{client_key(request)}", 5)
    if not config.box_configured():
        raise not_configured("Box")
    results = await audit_svc.retry_pending_exports()
    return {"results": results}
