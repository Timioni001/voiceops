"""Speech orchestration: STT -> chat -> TTS. The spoken answer is always the
exact displayed answer text — TTS receives the final answer verbatim."""
from __future__ import annotations

from app.services.deepgram import DeepgramClient, DeepgramError


async def transcribe_audio(audio: bytes, content_type: str) -> str:
    client = DeepgramClient()
    return await client.transcribe(audio, content_type)


async def speak_text(text: str) -> bytes:
    client = DeepgramClient()
    return await client.speak(text)


def strip_citation_markers(text: str) -> str:
    """Spoken text: citation markers are not read aloud. The words are the
    same answer, minus the [Source N] markers."""
    import re

    return re.sub(r"\s*\[Source \d+\]", "", text).strip()
