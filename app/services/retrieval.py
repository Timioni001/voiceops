"""Retrieval: Pinecone similarity search + the explicitly-labelled TF-IDF
local TF-IDF retriever. Evidence is classified strong / partial / conflicting /
missing. Conflicts are surfaced, never silently resolved.
"""
from __future__ import annotations

import math
import re
from collections import Counter

from app import config
from app.core.logging import get_logger

log = get_logger("retrieval")

_STOPWORDS = set(
    "a an the and or of to in on for is are was were what when where which who "
    "how much many does do did i my your his her its this that it be by with from "
    "at as not no yes please tell me about".split()
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)?")


def normalise_question(question: str) -> str:
    q = question.strip().lower()
    q = re.sub(r"\s+", " ", q)
    return q


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _norm_token(t: str) -> str:
    """Light normalisation: singularise so 'expires' matches 'expire'."""
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def tokens_match(a: str, b: str) -> bool:
    """Two tokens match if equal after normalisation, or one is a prefix of
    the other (min 4 chars) — e.g. 'refund' matches 'refundable'."""
    a, b = _norm_token(a), _norm_token(b)
    if a == b:
        return True
    if len(a) >= 4 and b.startswith(a):
        return True
    if len(b) >= 4 and a.startswith(b):
        return True
    return False


def matched_tokens(query_tokens: set[str] | list[str], doc_tokens: set[str] | list[str]) -> set[str]:
    """The query tokens that have a match anywhere in the doc token set."""
    doc = list(doc_tokens)
    return {q for q in query_tokens if any(tokens_match(q, d) for d in doc)}


class LocalRetriever:
    """TF-IDF retriever over the live chunk registry, for local development
    without Pinecone. Used solely when LOCAL_INDEX=true and Pinecone is
    unconfigured; the production path is Pinecone."""

    def __init__(self, chunks: list[dict]):
        self.chunks = chunks
        self._doc_freq: Counter[str] = Counter()
        self._tf: list[Counter[str]] = []
        for c in chunks:
            # Index the chunk's full identity — filename + section + body —
            # so a question about "the refund policy" finds the chunk whose
            # section and filename say so, not just its body text.
            index_text = " ".join(
                str(c.get(k) or "") for k in ("source_filename", "section", "chunk_text")
            )
            tokens = tokenize(index_text)
            tf = Counter(tokens)
            self._tf.append(tf)
            for tok in set(tokens):
                self._doc_freq[tok] += 1
        self._n = max(len(chunks), 1)

    def _idf(self, tok: str) -> float:
        return math.log((self._n + 1) / (self._doc_freq.get(tok, 0) + 0.5)) + 1.0

    def search(self, question: str, top_k: int | None = None) -> list[dict]:
        top_k = top_k or config.RETRIEVAL_TOP_K
        qtokens = tokenize(normalise_question(question))
        if not qtokens:
            return []
        qtf = Counter(qtokens)
        qnorm = math.sqrt(sum((self._idf(t) * n) ** 2 for t, n in qtf.items())) or 1.0
        scored = []
        for i, chunk in enumerate(self.chunks):
            tf = self._tf[i]
            dot = sum(self._idf(t) * qtf[t] * self._idf(t) * tf.get(t, 0) for t in qtf)
            dnorm = math.sqrt(sum((self._idf(t) * n) ** 2 for t, n in tf.items())) or 1.0
            score = dot / (qnorm * dnorm)
            # Small boost for exact phrase / number overlap (dates, amounts).
            raw = chunk["chunk_text"].lower()
            for t in set(qtokens):
                if re.search(rf"\b{re.escape(t)}\b", raw):
                    score += 0.02
            scored.append((score, chunk))
        scored.sort(key=lambda s: s[0], reverse=True)
        out = []
        seen_texts: set[str] = set()
        for score, chunk in scored[: top_k * 2]:
            if score <= 0:
                continue
            key = chunk["chunk_text"][:200]
            if key in seen_texts:
                continue
            seen_texts.add(key)
            out.append({**chunk, "score": round(score, 4)})
            if len(out) >= top_k:
                break
        return out


def dedupe_rank(matches: list[dict], top_k: int | None = None) -> list[dict]:
    """Rank by score, dedupe near-identical chunk text, cap at top_k."""
    top_k = top_k or config.RETRIEVAL_TOP_K
    ordered = sorted(matches, key=lambda m: m.get("score", 0), reverse=True)
    out: list[dict] = []
    seen: set[str] = set()
    for m in ordered:
        text = (m.get("chunk_text") or m.get("metadata", {}).get("chunk_text") or "")[:200]
        if text in seen:
            continue
        seen.add(text)
        out.append(m)
        if len(out) >= top_k:
            break
    return out


def classify_evidence(matches: list[dict], question: str, min_score: float | None = None) -> str:
    """strong / partial / conflicting / missing.

    - missing: nothing above the minimum score.
    - conflicting: two high-scoring chunks disagree on a key figure/date.
    - partial: some evidence but the question's core terms are uncovered.
    - strong: otherwise.
    """
    min_score = config.RETRIEVAL_MIN_SCORE if min_score is None else min_score
    strong = [m for m in matches if m.get("score", 0) >= min_score]
    if not strong:
        return "missing"
    if _has_conflict(strong):
        return "conflicting"
    qtokens = set(tokenize(normalise_question(question)))
    covered = set()
    for m in strong:
        # A chunk's evidence covers the question if its text, section or
        # filename contains the question's terms (prefix-aware, so
        # 'refund' matches 'refundable' and 'non-refundable').
        text = " ".join(str(m.get(k) or "") for k in ("chunk_text", "section", "source_filename"))
        covered |= matched_tokens(qtokens, set(tokenize(text)))
    # Core terms = question tokens that are numbers/dates or long words.
    core = {t for t in qtokens if len(t) > 4 or t.isdigit() or re.match(r"\d", t)}
    if core and len(core - covered) / len(core) > 0.5:
        return "partial"
    return "strong"


_AMOUNT_RE = re.compile(r"(\$|£|€|₦|ngn|usd|gbp)\s?(\d[\d,]*\.?\d*)")
_DATE_RE = re.compile(r"\b(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}|\d{4}-\d{2}-\d{2})\b", re.I)


def _has_conflict(matches: list[dict]) -> bool:
    """Conflict signal: the SAME topic token carries DIFFERENT money amounts
    or dates in DIFFERENT chunks. Within one chunk, different dates/amounts
    are usually different facts (purchase date vs expiry date), not a
    conflict — so only cross-chunk disagreement counts."""
    per_token_amounts: dict[str, dict[str, set[str]]] = {}
    per_token_dates: dict[str, dict[str, set[str]]] = {}
    for m in matches:
        cid = m.get("chunk_id", "")
        text = m.get("chunk_text", "")
        key_tokens = {t for t in tokenize(text) if len(t) > 5}
        for tok in key_tokens:
            for amt in _AMOUNT_RE.findall(text):
                per_token_amounts.setdefault(tok, {}).setdefault(cid, set()).add("".join(amt).strip())
            for d in _DATE_RE.findall(text):
                per_token_dates.setdefault(tok, {}).setdefault(cid, set()).add(d.lower())
    for table in (per_token_amounts, per_token_dates):
        for _tok, by_chunk in table.items():
            if len(by_chunk) > 1:
                all_vals: set[str] = set()
                for vals in by_chunk.values():
                    all_vals |= vals
                if len(all_vals) > 1:
                    return True
    return False
