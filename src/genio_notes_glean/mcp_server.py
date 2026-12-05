"""MCP server for Genio Notes — same job otter-mcp does for Otter.ai.

Tools search a local Genio JSON export. Genio has no public API, so this
does not scrape app.genio.co.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from genio_notes_glean.export_client import GenioExportClient, format_transcript
from genio_notes_glean.search import event_by_id, search_events

mcp = FastMCP("genio-notes")


def _client() -> GenioExportClient:
    path = os.environ.get("GENIO_EXPORT_PATH")
    if not path:
        raise RuntimeError("Set GENIO_EXPORT_PATH to your Genio Notes JSON export.")
    return GenioExportClient(Path(path).expanduser())


@mcp.tool()
def genio_search(query: str, limit: int = 10) -> str:
    """Search lecture transcripts, notes, outlines, and action items."""
    events = _client().get_source_data()
    hits = search_events(events, query, limit=limit)
    if not hits:
        return json.dumps({"query": query, "results": []})
    return json.dumps(
        {
            "query": query,
            "results": [
                {
                    "event_id": hit.event_id,
                    "title": hit.title,
                    "field": hit.field,
                    "snippet": hit.snippet,
                    "collection": hit.collection,
                    "course": hit.course,
                }
                for hit in hits
            ],
        },
        indent=2,
    )


@mcp.tool()
def genio_list_events(limit: int = 20) -> str:
    """List recent Genio Notes events with collection and course."""
    events = list(_client().get_source_data())[:limit]
    return json.dumps(
        [
            {
                "id": event.get("id"),
                "title": event.get("title"),
                "collection": event.get("collection"),
                "course": event.get("course"),
                "professor": event.get("professor"),
                "updated_at": event.get("updated_at") or event.get("created_at"),
                "has_transcript": bool(event.get("transcript")),
                "has_notes": bool(event.get("notes")),
            }
            for event in events
        ],
        indent=2,
    )


@mcp.tool()
def genio_get_transcript(event_id: str) -> str:
    """Return the full speaker-labeled transcript for an event."""
    event = event_by_id(_client().get_source_data(), event_id)
    if event is None:
        return json.dumps({"error": f"No event {event_id}"})
    return json.dumps(
        {
            "id": event["id"],
            "title": event.get("title"),
            "transcript": format_transcript(event.get("transcript")),
        },
        indent=2,
    )


@mcp.tool()
def genio_get_notes(event_id: str) -> str:
    """Return student notes, AI outline, and study notes for an event."""
    event = event_by_id(_client().get_source_data(), event_id)
    if event is None:
        return json.dumps({"error": f"No event {event_id}"})
    return json.dumps(
        {
            "id": event["id"],
            "title": event.get("title"),
            "notes": event.get("notes") or "",
            "outline": event.get("outline") or "",
            "study_notes": event.get("study_notes") or "",
            "action_items": event.get("action_items") or [],
        },
        indent=2,
    )


@mcp.tool()
def genio_get_event(event_id: str) -> str:
    """Return the full exported event record."""
    event = event_by_id(_client().get_source_data(), event_id)
    if event is None:
        return json.dumps({"error": f"No event {event_id}"})
    return json.dumps(event, indent=2)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
