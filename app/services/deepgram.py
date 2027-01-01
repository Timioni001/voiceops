"""Deepgram integration — real Deepgram REST API via httpx.

STT: POST /v1/listen (Nova-3). TTS: POST /v1/speak (Aura-2, MP3).
Two modes:
- Sprites gateway (preferred on the Sprite): DEEPGRAM_GATEWAY_URL is the
  per-connector Fly gateway URL; the gateway holds the API key, so no
  Authorization header is sent. The gateway only allowlists the voice
  endpoints (listen/speak) — /v1/projects and /v1/models return 403
  "endpoint is not supported by the Deepgram connector" (verified live
  2026-12-28), so the status check is a real minimal TTS call.
- Direct: DEEPGRAM_API_KEY sent as "Authorization: Token <key>".
"""
from __future__ import annotations

import httpx

from app import config
from app.core.logging import get_logger

log = get_logger("deepgram")


class DeepgramError(Exception):
    pass


class DeepgramClient:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client

    def _gateway_base(self) -> str | None:
        if config.DEEPGRAM_GATEWAY_URL:
            return config.DEEPGRAM_GATEWAY_URL
        if config.SPRITES_GATEWAY_URL:
            return f"{config.SPRITES_GATEWAY_URL}/deepgram"
        return None

    def _base(self) -> str:
        return self._gateway_base() or "https://api.deepgram.com"

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        # In gateway mode the gateway handles auth — never send a key.
        if not self._gateway_base() and config.DEEPGRAM_API_KEY:
            headers["Authorization"] = f"Token {config.DEEPGRAM_API_KEY}"
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _client_or_new(self) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient(timeout=120.0)

    async def check_status(self) -> dict:
        """Real end-to-end check: synthesise one word and require audio
        back. (The gateway does not expose /v1/projects, and a direct
        key may lack project scope while voice works fine.)"""
        if not config.deepgram_configured():
            return {"status": "not_configured", "detail": "No Deepgram gateway / API key configured."}
        try:
            audio = await self.speak("VoiceOps")
            if not audio:
                return {"status": "failed", "detail": "Deepgram TTS check returned no audio."}
            via = "Sprites gateway" if self._gateway_base() else "API key"
            return {"status": "connected",
                    "detail": f"Deepgram reachable via {via} (TTS check passed, {len(audio)} bytes)."}
        except Exception as exc:  # noqa: BLE001
            log.warning("deepgram status check failed: %s", exc)
            return {"status": "failed", "detail": "Deepgram connection check failed."}

    async def transcribe(self, audio: bytes, content_type: str = "audio/webm") -> str:
        """STT with Nova-3. Returns the transcript text (may be empty)."""
        if not config.deepgram_configured():
            raise DeepgramError("Deepgram is not configured.")
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.post(
                f"{self._base()}/v1/listen",
                params={"model": config.DEEPGRAM_STT_MODEL, "smart_format": "true",
                        "punctuate": "true", "language": "en"},
                headers=self._headers(content_type),
                content=audio,
            )
        finally:
            if own:
                await client.aclose()
        if resp.status_code >= 400:
            raise DeepgramError(f"Deepgram STT failed: {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            return data["results"]["channels"][0]["alternatives"][0]["transcript"]
        except (KeyError, IndexError):
            return ""

    async def speak(self, text: str) -> bytes:
        """TTS with Aura-2. Returns MP3 audio bytes. The spoken text must be
        exactly the displayed answer — callers pass the final answer text."""
        if not config.deepgram_configured():
            raise DeepgramError("Deepgram is not configured.")
        client = self._client_or_new()
        own = self._client is None
        try:
            resp = await client.post(
                f"{self._base()}/v1/speak",
                params={"model": config.DEEPGRAM_TTS_MODEL, "encoding": "mp3"},
                headers=self._headers("application/json"),
                json={"text": text},
            )
        finally:
            if own:
                await client.aclose()
        if resp.status_code >= 400:
            raise DeepgramError(f"Deepgram TTS failed: {resp.status_code}: {resp.text[:300]}")
        return resp.content
