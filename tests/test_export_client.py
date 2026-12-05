from pathlib import Path

import pytest

from genio_notes_glean.export_client import GenioExportClient, format_transcript


def test_loads_sample_events(export_path: Path):
    events = GenioExportClient(export_path).get_source_data()
    assert len(events) == 2
    assert events[0]["id"] == "evt-sample-03"
    assert events[0]["owner_email"] == "student@university.edu"


def test_incremental_since_filters(export_path: Path):
    client = GenioExportClient(export_path)
    recent = client.get_source_data(since="2026-09-01T00:00:00Z")
    assert [event["id"] for event in recent] == ["evt-office-hours-01"]


def test_format_transcript_includes_speakers_and_timestamps():
    text = format_transcript(
        [{"speaker": "Professor", "start_ms": 88000, "text": "Net income flows to RE."}]
    )
    assert "Professor:" in text
    assert "[01:28]" in text
    assert "Net income flows to RE." in text


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        GenioExportClient(tmp_path / "missing.json").get_source_data()
