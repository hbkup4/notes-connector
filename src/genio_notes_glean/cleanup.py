"""Turn a raw lecture transcript into readable notes.

Deterministic: no extra API. Strips filler, merges speaker turns, and
keeps timestamps only at turn starts.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from genio_notes_glean.models import TranscriptSegment

_FILLER = re.compile(
    r"\b(?:um+|uh+|erm+|hmm+|mhm+|mm+|ah+|uh-huh)\b[,.]?\s*",
    flags=re.IGNORECASE,
)
_MULTISPACE = re.compile(r"[ \t]{2,}")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
_SPEAKER_ID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def _word_text(word: Any) -> str:
    if isinstance(word, str):
        return word.strip()
    if isinstance(word, dict):
        return str(word.get("text") or word.get("word") or word.get("punctuated_word") or "").strip()
    return ""


def _word_start_ms(word: Any) -> int | None:
    if not isinstance(word, dict):
        return None
    raw = word.get("start_ms")
    if raw is None:
        raw = word.get("start")
    if raw is None:
        raw = word.get("startTime")
    if isinstance(raw, float):
        return int(raw * 1000)
    if isinstance(raw, int):
        return raw
    return None


def sentences_to_segments(sentences: Iterable[dict[str, Any]]) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    speakers: dict[str, str] = {}
    next_label = 0
    for sentence in sentences:
        words = sentence.get("words") or []
        parts = [_word_text(word) for word in words]
        text = " ".join(part for part in parts if part).strip()
        if not text and sentence.get("text"):
            text = str(sentence.get("text")).strip()
        if not text:
            continue
        raw_speaker = str(
            sentence.get("speaker")
            or sentence.get("speakerId")
            or sentence.get("speaker_id")
            or "Speaker"
        )
        if _SPEAKER_ID.match(raw_speaker):
            if raw_speaker not in speakers:
                next_label += 1
                speakers[raw_speaker] = f"Speaker {next_label}"
            speaker = speakers[raw_speaker]
        else:
            speaker = raw_speaker
        start_ms: int | None = None
        if words:
            start_ms = _word_start_ms(words[0])
        if start_ms is None:
            raw_start = sentence.get("start_ms", sentence.get("start"))
            if isinstance(raw_start, (int, float)):
                start_ms = int(raw_start)
        segment: TranscriptSegment = {"speaker": speaker, "text": text}
        if start_ms is not None:
            segment["start_ms"] = start_ms
        segments.append(segment)
    return segments


def clean_text(text: str) -> str:
    cleaned = _FILLER.sub("", text)
    cleaned = _SPACE_BEFORE_PUNCT.sub(r"\1", cleaned)
    cleaned = _MULTISPACE.sub(" ", cleaned)
    cleaned = cleaned.replace(" ,", ",").replace(" .", ".")
    return cleaned.strip()


def merge_speaker_turns(segments: Iterable[TranscriptSegment]) -> list[TranscriptSegment]:
    merged: list[TranscriptSegment] = []
    for segment in segments:
        text = clean_text(segment.get("text") or "")
        if not text:
            continue
        speaker = segment.get("speaker") or "Speaker"
        if merged and merged[-1].get("speaker") == speaker:
            merged[-1]["text"] = f"{merged[-1]['text']} {text}".strip()
            continue
        item: TranscriptSegment = {"speaker": speaker, "text": text}
        if "start_ms" in segment:
            item["start_ms"] = segment["start_ms"]
        merged.append(item)
    return merged


def format_cleaned_transcript(segments: Iterable[TranscriptSegment]) -> str:
    lines: list[str] = []
    for segment in merge_speaker_turns(segments):
        speaker = segment.get("speaker") or "Speaker"
        text = segment.get("text") or ""
        start_ms = segment.get("start_ms")
        stamp = ""
        if isinstance(start_ms, int):
            minutes, seconds = divmod(max(start_ms, 0) // 1000, 60)
            hours, minutes = divmod(minutes, 60)
            if hours:
                stamp = f"{hours}:{minutes:02d}:{seconds:02d} "
            else:
                stamp = f"{minutes:02d}:{seconds:02d} "
        lines.append(f"{stamp}{speaker}: {text}")
    return "\n\n".join(lines)


def render_document(
    *,
    title: str,
    collection: str | None,
    created_at: str | None,
    view_url: str | None,
    transcript: str,
) -> str:
    header = [f"# {title}", ""]
    meta: list[str] = []
    if collection:
        meta.append(f"Collection: {collection}")
    if created_at:
        meta.append(f"Recorded: {created_at}")
    if view_url:
        meta.append(f"Genio: {view_url}")
    if meta:
        header.extend(meta)
        header.append("")
    header.append("## Transcript")
    header.append("")
    header.append(transcript.strip() or "_No transcript yet._")
    header.append("")
    return "\n".join(header)
