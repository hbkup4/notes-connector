"""Plug a public voice-transcription API into this Genio Notes connector.

Genio has no public REST API. Context.dev pulls a live API contract from a
transcription vendor's docs; we map their transcript JSON onto GenioEvent
so Glean can index it the same way as a Genio export.

Default vendor docs: AssemblyAI (Otter-class speech-to-text with a public API).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from genio_notes_glean.context_client import web_extract
from genio_notes_glean.models import GenioEvent, TranscriptSegment

ASSEMBLYAI_DOCS = "https://www.assemblyai.com/docs/getting-started/transcribe-an-audio-file"

TRANSCRIPTION_API_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "service_name": {
            "type": "string",
            "description": "Product name of the transcription API",
        },
        "docs_url": {"type": "string", "description": "Canonical docs URL"},
        "auth_type": {
            "type": "string",
            "description": "How clients authenticate, e.g. Authorization header",
        },
        "submit_method": {"type": "string", "description": "HTTP method to start a job"},
        "submit_url": {
            "type": "string",
            "description": "URL or path to submit audio for transcription",
        },
        "poll_url": {
            "type": "string",
            "description": "URL or path to fetch a finished transcript",
        },
        "audio_url_field": {
            "type": "string",
            "description": "JSON field that holds the audio URL on submit",
        },
        "transcript_text_field": {
            "type": "string",
            "description": "JSON field for full transcript text",
        },
        "utterances_field": {
            "type": "string",
            "description": "JSON field for speaker-separated utterances",
        },
        "speaker_field": {
            "type": "string",
            "description": "Field name for speaker label on an utterance",
        },
        "start_ms_field": {
            "type": "string",
            "description": "Field name for utterance start time in milliseconds",
        },
        "notes": {
            "type": "string",
            "description": "Short integration note from the docs",
        },
    },
}


def discover_transcription_api(docs_url: str = ASSEMBLYAI_DOCS) -> dict[str, Any]:
    """One Context.dev extract against official transcription docs."""
    result = web_extract(
        docs_url,
        TRANSCRIPTION_API_SCHEMA,
        instructions=(
            "Extract only facts stated on this page about how to submit audio "
            "and retrieve a transcript. Prefer exact URL paths, header names, "
            "and JSON field names. Leave unknown fields null."
        ),
        max_pages=1,
        max_depth=0,
        fact_check=True,
    )
    payload = result.model_dump() if hasattr(result, "model_dump") else result
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        data = {"raw": str(payload)}
    data.setdefault("docs_url", docs_url)
    return data


def utterances_to_segments(utterances: list[dict[str, Any]]) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    for item in utterances:
        text = str(item.get("text") or item.get("transcript") or "").strip()
        if not text:
            continue
        start = item.get("start")
        if start is None:
            start = item.get("start_ms")
        segment: TranscriptSegment = {"text": text}
        speaker = item.get("speaker") or item.get("speaker_label")
        if speaker:
            segment["speaker"] = str(speaker)
        if isinstance(start, (int, float)):
            segment["start_ms"] = int(start)
        segments.append(segment)
    return segments


def assemblyai_transcript_to_event(
    payload: dict[str, Any],
    *,
    title: str,
    owner_email: str,
    view_url: str | None = None,
) -> GenioEvent:
    """Map an AssemblyAI-style transcript JSON object onto a Genio Event."""
    utterances = payload.get("utterances") or []
    segments = utterances_to_segments(utterances) if isinstance(utterances, list) else []
    text = (payload.get("text") or "").strip()
    if not segments and text:
        segments = [{"speaker": "Speaker", "start_ms": 0, "text": text}]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    event_id = str(payload.get("id") or title).replace(" ", "-")[:80]
    event: GenioEvent = {
        "id": event_id,
        "title": title,
        "owner_email": owner_email,
        "created_at": now,
        "updated_at": now,
        "transcript": segments,
        "notes": text,
        "tags": ["transcription", "assemblyai"],
    }
    if view_url:
        event["view_url"] = view_url
    audio_duration = payload.get("audio_duration")
    if isinstance(audio_duration, (int, float)):
        event["duration_seconds"] = int(audio_duration)
    return event
