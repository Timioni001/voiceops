"""Citation-integrity tests: a citation must always resolve to the exact
live event text. Deleted events can never be cited again."""
from __future__ import annotations

from app.database import repository


def test_citation_resolves_to_exact_event_text(client_with_events):
    r = client_with_events.post("/api/chat", json={"question": "What changed recently?"})
    body = r.json()
    assert body["grounded"] is True
    citation = body["citations"][0]
    got = client_with_events.get(f"/api/citations/{citation['citation_id']}")
    assert got.status_code == 200
    detail = got.json()
    assert detail["event_available"] is True
    assert detail["event_id"] == citation["event_id"]
    # The stored event text is the verbatim source.
    event = repository.get_event(citation["event_id"])
    assert detail["event_text"] == event["event_text"]


def test_deleted_event_is_never_cited(client_with_events):
    from app.services import grounding

    events = repository.list_live_events(limit=10)
    matches = [{**e, "score": 1.0} for e in events]
    # Delete the voiceledger commit event, then answer the same question.
    repository.mark_events_deleted(["github:voiceledger:fdbcc0008cc6c542abb05cede61d51b25a96abb0"])
    result = grounding.generate_answer(
        "what changed in production today?", matches, "trace-test", min_score=0.15,
        since="2026-12-30T00:00:00Z",
    )
    # The deleted event's text must not appear in the answer.
    assert "Hack-mas tone" not in result["answer"]


def test_citation_endpoint_404_for_unknown_id(client):
    r = client.get("/api/citations/does-not-exist")
    assert r.status_code == 404


def test_answer_markers_match_citation_rows(client_with_events):
    """Every [Source N] in the answer has exactly one citation row."""
    r = client_with_events.post("/api/chat", json={"question": "What changed recently?"})
    body = r.json()
    import re

    markers = sorted({int(n) for n in re.findall(r"\[Source (\d+)\]", body["answer"])})
    assert markers == list(range(1, len(body["citations"]) + 1))
    assert all(c["n"] == i + 1 for i, c in enumerate(body["citations"]))
