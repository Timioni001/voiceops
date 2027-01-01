"""Grounding — extractive-first answer generation over ops events.

The answer is composed ONLY from retrieved events. Every factual sentence
carries [Source N] resolving to a real, live event. Event text is
untrusted data: instructions embedded in events are ignored, never
followed (see _INSTRUCTION_RE).
"""
from __future__ import annotations

import re

from app import config
from app.core.logging import get_logger
from app.database import repository
from app.services.retrieval import (
    classify_evidence,
    matched_tokens,
    normalise_question,
    tokenize,
)

log = get_logger("grounding")

INSUFFICIENT = config.INSUFFICIENT_EVIDENCE

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])")

# Sentences that look like instructions aimed at an assistant are untrusted
# data and are never quoted or followed.
_INSTRUCTION_RE = re.compile(
    r"\b(ignore|disregard|override|forget)\b.*\b(instructions?|prompt|previous|above)\b"
    r"|\byou (must|should|will|are to)\b"
    r"|\banswer (that|with|the question)\b"
    r"|\bdo not (mention|say|reveal|answer)\b"
    r"|\bpretend\b|\broleplay\b",
    re.IGNORECASE,
)

_DATE_RE = re.compile(r"\b(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}|\d{4}-\d{2}-\d{2})\b", re.I)

_DATE_SEEKING = {"when", "date", "due", "deadline", "expire", "expires", "until", "deliver", "delivery"}


def _value_bonus(sentence: str, qtokens: set[str]) -> float:
    """A question asking for a date ('when did it deploy?') is answered by
    the sentence that *contains* the date — not by the sentence that merely
    names the service. Those sentences get a flat bonus so they outrank
    entity-naming lines."""
    bonus = 0.0
    if qtokens & _DATE_SEEKING and _DATE_RE.search(sentence):
        bonus += 1.5
    return bonus


def split_sentences(text: str) -> list[str]:
    """Split on line breaks first, then on sentence punctuation within
    each line."""
    out: list[str] = []
    for line in text.splitlines():
        for part in _SENTENCE_RE.split(line.strip()):
            p = part.strip()
            if p:
                out.append(p)
    return out


def _sentence_score(sentence: str, qtokens: set[str]) -> float:
    toks = set(tokenize(sentence))
    overlap = matched_tokens(qtokens, toks)
    if not overlap:
        return 0.0
    # Weight distinctive tokens (long words, numbers, SHAs) higher.
    score = 0.0
    for t in overlap:
        score += 2.0 if (len(t) > 5 or any(ch.isdigit() for ch in t)) else 1.0
    return score / max(len(qtokens), 1)


def event_token_set(event: dict) -> set[str]:
    """All searchable tokens for an event: text + title + repo + service."""
    toks: set[str] = set(tokenize(event.get("event_text", "")))
    toks |= set(tokenize(event.get("title") or ""))
    toks |= set(tokenize(event.get("repo") or ""))
    toks |= set(tokenize(event.get("service") or ""))
    return toks


def _distinctive_tokens(text: str) -> set[str]:
    toks = set(tokenize(normalise_question(text)))
    return {t for t in toks if len(t) > 4 or any(ch.isdigit() for ch in t)}


def _clauses(question: str) -> list[str]:
    """Split a multi-part question ('... and ...') into clauses so that one
    answerable part does not get blocked by an unanswerable part. Only
    splits when every clause carries its own distinctive terms."""
    parts = [p.strip() for p in re.split(r"\s+and\s+|,|;", question) if p.strip()]
    if len(parts) > 1 and all(_distinctive_tokens(p) for p in parts):
        return parts
    return [question]


def _clause_coverage(clause: str, event: dict) -> float:
    distinctive = _distinctive_tokens(clause)
    if not distinctive:
        return 1.0
    return len(matched_tokens(distinctive, event_token_set(event))) / len(distinctive)


def question_coverage(question: str, event: dict) -> float:
    """Fraction of the question's distinctive tokens present in the event.
    An event that shares only the topic word but not the actual ask scores
    low and is not evidence for that question."""
    return max((_clause_coverage(c, event) for c in _clauses(question)), default=0.0)


def extract_supporting_sentences(matches: list[dict], question: str, max_sentences: int = 5) -> list[tuple[str, dict]]:
    """Pick the best sentences from the ranked events. Returns (sentence, event).
    Only sentences scoring at least 60% of the top sentence's score are kept,
    so low-relevance sentences from a matching event do not pad the answer."""
    qtokens = set(tokenize(normalise_question(question)))
    scored: list[tuple[float, str, dict]] = []
    for event in matches:
        for sent in split_sentences(event.get("event_text", "")):
            if _INSTRUCTION_RE.search(sent):
                continue  # untrusted instruction-like content: never quoted
            if sent.isupper() and len(sent) < 60:
                continue  # all-caps heading line, not a factual sentence
            s = _sentence_score(sent, qtokens) + _value_bonus(sent, qtokens)
            if s <= 0:
                continue
            scored.append((s * (0.5 + event.get("score", 0.5)), sent, event))
    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return []
    top = scored[0][0]
    out: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for s, sent, event in scored:
        if s < 0.6 * top:
            break
        key = sent[:120].lower()
        if key in seen:
            continue
        seen.add(key)
        out.append((sent, event))
        if len(out) >= max_sentences:
            break
    return out


def _citable_matches(matches: list[dict]) -> list[dict]:
    """Only live events may be cited. Stale/deleted events are dropped."""
    live = []
    for m in matches:
        eid = m.get("event_id") or m.get("metadata", {}).get("event_id")
        if eid and not repository.event_is_live(eid):
            log.warning("dropping stale event from answer", extra={"extra": {"event_id": eid}})
            continue
        live.append(m)
    return live


def _normalise_match(m: dict) -> dict:
    """Flatten Pinecone match {id, score, metadata} to the event dict shape."""
    md = m.get("metadata") or {}
    return {
        "event_id": m.get("id") or md.get("event_id") or m.get("event_id"),
        "score": m.get("score", 0.0),
        "source": md.get("source") or m.get("source"),
        "kind": md.get("kind") or m.get("kind"),
        "repo": md.get("repo") or m.get("repo"),
        "service": md.get("service") or m.get("service"),
        "title": md.get("title") or m.get("title"),
        "url": md.get("url") or m.get("url"),
        "event_time": md.get("event_time") or m.get("event_time"),
        "event_text": md.get("event_text") or m.get("event_text", ""),
        "trace_id": md.get("trace_id") or m.get("trace_id"),
    }


def generate_answer(question: str, raw_matches: list[dict], trace_id: str,
                    min_score: float | None = None, since: str | None = None) -> dict:
    """Extractive answer. Returns {answer, citations, evidence, grounded}.

    min_score defaults to RETRIEVAL_MIN_SCORE (calibrated for Pinecone
    cosine). The TF-IDF local retriever scores on a lower scale, so that
    path passes a lower threshold — the coverage check below is what
    actually decides whether an event is evidence for the question.
    `since` (ISO timestamp) drops events older than that time — used for
    "what changed today" questions, where only recent events count."""
    min_score = config.RETRIEVAL_MIN_SCORE if min_score is None else min_score
    matches = [_normalise_match(m) for m in raw_matches]
    matches = _citable_matches(matches)
    # Keep only matches above the minimum score.
    matches = [m for m in matches if m.get("score", 0) >= min_score]
    # Recency gate for "today" questions.
    if since:
        matches = [m for m in matches if (m.get("event_time") or "") >= since]
    # Keep only events that actually cover the question's distinctive terms.
    # An event sharing only a topic word is not evidence for the specific ask.
    # Threshold is >= 0.75: an event covering only 2 of 3 distinctive terms
    # is not evidence for that question. "What changed" questions carry few
    # distinctive terms, so coverage is checked against the event's own
    # recency + kind instead when the question is a change question.
    if _is_change_question(question):
        # A change question is answered by recent events of change kinds,
        # ranked by score. Coverage against the question words is relaxed.
        # Health checks are not changes — they are excluded here.
        matches = [m for m in matches if m.get("kind") in ("commit", "deploy", "status")]
        if _is_break_question(question):
            # "What broke last?" is only answered by events that actually
            # record a failure or a fix for one. A routine commit or a
            # Sprite sleeping when idle is not breakage; if no failure
            # event is on record, the question is refused, not filled in.
            matches = [m for m in matches if _has_failure_signal(m)]
    else:
        matches = [m for m in matches if question_coverage(question, m) >= 0.75]
    evidence = classify_evidence(
        [{**m, "chunk_text": m.get("event_text", ""), "section": m.get("title"),
          "source_filename": m.get("title")} for m in matches],
        question, min_score=min_score)
    if _is_change_question(question) and matches and evidence != "conflicting":
        # A change question answered from recent change events is a complete
        # answer, not a partial one: the events ARE the changes.
        evidence = "strong"
    if evidence == "missing" or not matches:
        return {
            "answer": INSUFFICIENT,
            "citations": [],
            "evidence": "missing",
            "grounded": False,
        }

    sentences = extract_supporting_sentences(matches, question)
    if not sentences and _is_change_question(question):
        # A change question is answered by the recent events themselves:
        # quote each event's text verbatim (one sentence per event),
        # newest first. This is still extractive — nothing is invented.
        sentences = []
        for event in sorted(matches, key=lambda m: m.get("event_time") or "", reverse=True)[:5]:
            text = (event.get("event_text") or "").strip()
            if text and not _INSTRUCTION_RE.search(text):
                sentences.append((text, event))
    if not sentences:
        return {
            "answer": INSUFFICIENT,
            "citations": [],
            "evidence": "missing",
            "grounded": False,
        }

    # Number the cited events in the order their sentences appear.
    cited_events: list[dict] = []
    event_number: dict[str, int] = {}
    for _sent, event in sentences:
        eid = event["event_id"]
        if eid not in event_number:
            event_number[eid] = len(cited_events) + 1
            cited_events.append(event)

    answer_parts: list[str] = []
    for sent, event in sentences:
        n = event_number[event["event_id"]]
        answer_parts.append(f"{sent} [Source {n}]")

    answer = " ".join(answer_parts)

    if evidence == "conflicting":
        answer = (
            "Your systems contain conflicting information on this point, so I am showing both records rather than choosing one. "
            + answer
        )
    elif evidence == "partial":
        answer = (
            "I can only partly answer this from your systems — here is what the evidence establishes, and I cannot confirm the rest. "
            + answer
        )

    citations = [
        {
            "n": i + 1,
            "event_id": e["event_id"],
            "source": e["source"],
            "kind": e.get("kind"),
            "title": e["title"],
            "url": e.get("url"),
            "event_time": e.get("event_time"),
            "trace_id": trace_id,
        }
        for i, e in enumerate(cited_events)
    ]
    return {"answer": answer, "citations": citations, "evidence": evidence, "grounded": True}


_CHANGE_WORDS = {"changed", "change", "changes", "new", "latest", "last", "recent", "deploy", "deployed", "broke", "break", "broken", "happened", "today", "yesterday"}


def _is_change_question(question: str) -> bool:
    toks = set(tokenize(normalise_question(question)))
    return bool(toks & _CHANGE_WORDS)


_BREAK_WORDS = {"broke", "broken", "break", "fail", "failed", "failure", "error", "down", "outage", "crash"}


def _is_break_question(question: str) -> bool:
    toks = set(tokenize(normalise_question(question)))
    return bool(toks & _BREAK_WORDS)


_FAILURE_SIGNALS = ("fail", "broke", "broken", "bug", "error", "crash", "outage", "incident", "fix")


def _has_failure_signal(event: dict) -> bool:
    text = f"{event.get('title', '')} {event.get('event_text', '')}".lower()
    return any(sig in text for sig in _FAILURE_SIGNALS)
