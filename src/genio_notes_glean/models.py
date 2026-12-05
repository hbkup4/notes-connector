"""Canonical Genio Notes export records.

Genio does not publish a public REST API. Events are ingested from this
JSON shape (export from the Genio Notes app, or a campus feed).
"""

from __future__ import annotations

from typing import Literal, TypedDict

ObjectType = Literal["Event", "Transcript", "Notes", "Outline", "StudyNotes", "ActionItem"]


class TranscriptSegment(TypedDict, total=False):
    speaker: str
    start_ms: int
    text: str


class ActionItem(TypedDict, total=False):
    id: str
    text: str
    assignee: str
    due: str
    timestamp_ms: int


class Label(TypedDict, total=False):
    type: str
    timestamp_ms: int
    note: str


class GenioEvent(TypedDict, total=False):
    id: str
    title: str
    collection: str
    professor: str
    course: str
    owner_email: str
    created_at: str
    updated_at: str
    view_url: str
    duration_seconds: int
    notes: str
    outline: str
    study_notes: str
    transcript: list[TranscriptSegment]
    labels: list[Label]
    action_items: list[ActionItem]
    tags: list[str]


class GenioExport(TypedDict, total=False):
    exported_at: str
    owner_email: str
    owner_name: str
    events: list[GenioEvent]
