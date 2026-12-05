"""Offline tests for the transcription plug-in. Do not hit Context.dev here."""

from genio_notes_glean.transcription import (
    assemblyai_transcript_to_event,
    utterances_to_segments,
)


def test_utterances_to_segments():
    segments = utterances_to_segments(
        [
            {"speaker": "A", "start": 12000, "text": "Hello class."},
            {"speaker": "B", "start_ms": 15000, "text": "Question."},
            {"text": "   "},
        ]
    )
    assert segments == [
        {"text": "Hello class.", "speaker": "A", "start_ms": 12000},
        {"text": "Question.", "speaker": "B", "start_ms": 15000},
    ]


def test_assemblyai_payload_becomes_genio_event():
    event = assemblyai_transcript_to_event(
        {
            "id": "abc123",
            "text": "Hello class. Question.",
            "audio_duration": 90.4,
            "utterances": [
                {"speaker": "A", "start": 0, "text": "Hello class."},
                {"speaker": "B", "start": 4000, "text": "Question."},
            ],
        },
        title="Lecture 1",
        owner_email="student@university.edu",
        view_url="https://app.genio.co/events/abc123",
    )
    assert event["id"] == "abc123"
    assert event["duration_seconds"] == 90
    assert event["transcript"][1]["speaker"] == "B"
    assert event["owner_email"] == "student@university.edu"
