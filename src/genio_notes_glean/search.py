"""Local full-text search over a Genio Notes export (Otter MCP analog)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from genio_notes_glean.export_client import format_transcript
from genio_notes_glean.models import GenioEvent


@dataclass
class SearchHit:
    event_id: str
    title: str
    field: str
    snippet: str
    collection: str | None = None
    course: str | None = None


def _fields(event: GenioEvent) -> dict[str, str]:
    return {
        "title": event.get("title") or "",
        "notes": event.get("notes") or "",
        "outline": event.get("outline") or "",
        "study_notes": event.get("study_notes") or "",
        "transcript": format_transcript(event.get("transcript")),
        "action_items": "\n".join(
            item.get("text") or "" for item in (event.get("action_items") or [])
        ),
        "collection": event.get("collection") or "",
        "course": event.get("course") or "",
        "professor": event.get("professor") or "",
    }


def _snippet(text: str, query: str, radius: int = 90) -> str:
    lowered = text.lower()
    needle = query.lower()
    index = lowered.find(needle)
    if index < 0:
        return text[: radius * 2].strip()
    start = max(0, index - radius)
    end = min(len(text), index + len(query) + radius)
    prefix = "…" if start else ""
    suffix = "…" if end < len(text) else ""
    return prefix + text[start:end].strip() + suffix


def search_events(events: Sequence[GenioEvent], query: str, limit: int = 10) -> list[SearchHit]:
    query = query.strip()
    if not query:
        return []
    tokens = [token for token in re.split(r"\s+", query.lower()) if token]
    hits: list[SearchHit] = []
    for event in events:
        for field, text in _fields(event).items():
            lowered = text.lower()
            if text and all(token in lowered for token in tokens):
                hits.append(
                    SearchHit(
                        event_id=event["id"],
                        title=event.get("title") or event["id"],
                        field=field,
                        snippet=_snippet(text, query),
                        collection=event.get("collection"),
                        course=event.get("course"),
                    )
                )
                break
        if len(hits) >= limit:
            break
    return hits


def event_by_id(events: Sequence[GenioEvent], event_id: str) -> GenioEvent | None:
    for event in events:
        if event.get("id") == event_id:
            return event
    return None
