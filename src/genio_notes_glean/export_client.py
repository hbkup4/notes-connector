"""Load Genio Notes events from a JSON export.

Use this until Genio publishes an API. Incremental crawls honor `since`
against each event's `updated_at`.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from glean.indexing.connectors import BaseDataClient

from genio_notes_glean.models import GenioEvent, GenioExport


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def to_epoch_seconds(value: str | None) -> int | None:
    parsed = parse_iso(value)
    if parsed is None:
        return None
    return int(parsed.timestamp())


def format_transcript(segments: Sequence[dict[str, Any]] | None) -> str:
    if not segments:
        return ""
    lines: list[str] = []
    for segment in segments:
        speaker = segment.get("speaker") or "Speaker"
        text = (segment.get("text") or "").strip()
        start_ms = segment.get("start_ms")
        stamp = ""
        if isinstance(start_ms, int):
            minutes, seconds = divmod(start_ms // 1000, 60)
            stamp = f"[{minutes:02d}:{seconds:02d}] "
        if text:
            lines.append(f"{stamp}{speaker}: {text}")
    return "\n".join(lines)


class GenioExportClient(BaseDataClient[GenioEvent]):
    """Reads a Genio Notes JSON export from disk."""

    def __init__(self, export_path: str | Path):
        self.export_path = Path(export_path)

    def load_export(self) -> GenioExport:
        if not self.export_path.exists():
            raise FileNotFoundError(
                f"Genio export not found at {self.export_path}. "
                "Copy fixtures/sample-export.json or set GENIO_EXPORT_PATH."
            )
        with self.export_path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        if not isinstance(payload, dict) or "events" not in payload:
            raise ValueError("Export JSON must be an object with an 'events' array.")
        return payload

    def get_source_data(self, since: Optional[str] = None, **kwargs: Any) -> Sequence[GenioEvent]:
        export = self.load_export()
        owner = export.get("owner_email") or ""
        events: list[GenioEvent] = []
        since_dt = parse_iso(since)
        for event in export.get("events") or []:
            if not event.get("id"):
                continue
            if owner and not event.get("owner_email"):
                event = {**event, "owner_email": owner}
            updated = parse_iso(event.get("updated_at") or event.get("created_at"))
            if since_dt and updated and updated < since_dt:
                continue
            events.append(event)
        return events
