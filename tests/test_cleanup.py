from genio_notes_glean.cleanup import (
    clean_text,
    format_cleaned_transcript,
    merge_speaker_turns,
    render_document,
    sentences_to_segments,
)


def test_sentences_to_segments_maps_uuid_speakers_and_words():
    segments = sentences_to_segments(
        [
            {
                "speakerId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                "words": [
                    {"text": "Hello", "start": 0.0},
                    {"text": "class.", "start": 0.4},
                ],
            },
            {
                "speakerId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
                "words": [{"word": "Question?", "start_ms": 4000}],
            },
            {"speakerId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "text": "Yes."},
        ]
    )
    assert segments[0]["speaker"] == "Speaker 1"
    assert segments[0]["text"] == "Hello class."
    assert segments[0]["start_ms"] == 0
    assert segments[1]["speaker"] == "Speaker 2"
    assert segments[1]["start_ms"] == 4000
    assert segments[2]["speaker"] == "Speaker 1"


def test_clean_text_strips_fillers_and_spacing():
    assert clean_text("Um, so  uh the  rate , is 0.03.") == "so the rate, is 0.03."


def test_merge_and_format_turns():
    text = format_cleaned_transcript(
        [
            {"speaker": "A", "start_ms": 0, "text": "Um hello."},
            {"speaker": "A", "start_ms": 2000, "text": "Keep going."},
            {"speaker": "B", "start_ms": 88000, "text": "Got it."},
        ]
    )
    assert "00:00 A: hello. Keep going." in text
    assert "01:28 B: Got it." in text


def test_render_document_includes_source_link():
    body = render_document(
        title="Sample lecture",
        collection="Sample course",
        created_at="2026-09-01T21:27:22Z",
        view_url="https://app.genio.co/notes/event/abc",
        transcript="Speaker 1: Hello.",
    )
    assert body.startswith("# Sample lecture")
    assert "Collection: Sample course" in body
    assert "https://app.genio.co/notes/event/abc" in body
    assert "Speaker 1: Hello." in body
