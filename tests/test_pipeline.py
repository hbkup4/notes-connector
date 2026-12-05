import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from genio_notes_glean.pipeline import inventory_existing, run_once
from genio_notes_glean.genio_client import GenioSessionClient


def _client_with(responses: dict[str, httpx.Response]) -> GenioSessionClient:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        for suffix, response in responses.items():
            if path.endswith(suffix):
                if callable(response):
                    return response(request)
                return response
        return httpx.Response(404, text=path)

    return GenioSessionClient(
        {"sessionId": "s", "userId": "u", "primaryToken": "p"},
        transport=httpx.MockTransport(handler),
    )


def test_inventory_marks_existing_without_transcribing(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GENIO_STATE_PATH", str(tmp_path / "state.json"))
    responses = {
        "/profile": httpx.Response(200, json={"email": "student@university.edu"}),
        "/event-metadata": httpx.Response(
            200,
            json=[
                {"eventId": "old-1", "eventMetadata": {"deltaVersion": 9}},
                {"eventId": "today-1", "eventMetadata": {"deltaVersion": 2}},
            ],
        ),
        "/retrieve-events": httpx.Response(
            200,
            json=[
                {
                    "event": {
                        "id": "old-1",
                        "name": "Last week",
                        "created": "2026-08-20T14:00:00Z",
                        "recordings": [{"id": "r1", "duration": 60000}],
                    }
                },
                {
                    "event": {
                        "id": "today-1",
                        "name": "Class 4 9/2",
                        "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "recordings": [{"id": "r2", "duration": 60000}],
                    }
                },
            ],
        ),
    }
    with _client_with(responses) as client:
        reports = run_once(client)
    assert reports[0]["status"] == "inventory"
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["events"]["old-1"]["status"] == "inventory"
    assert "today-1" not in state["events"]


def test_new_event_waits_until_audio_settles(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GENIO_STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setenv("GENIO_DOC_DIR", str(tmp_path / "docs"))
    (tmp_path / "state.json").write_text(
        json.dumps({"inventoried_at": "2026-09-01T00:00:00Z", "events": {}})
    )
    created_jobs = {"n": 0}

    def transcribe(request: httpx.Request) -> httpx.Response:
        created_jobs["n"] += 1
        return httpx.Response(200, json={"jobs": []})

    responses = {
        "/profile": httpx.Response(200, json={"email": "student@university.edu"}),
        "/event-metadata": httpx.Response(
            200,
            json=[{"eventId": "new-1", "eventMetadata": {"deltaVersion": 4}}],
        ),
        "/collections": httpx.Response(200, json={"collections": []}),
        "/retrieve-events": httpx.Response(
            200,
            json=[
                {
                    "event": {
                        "id": "new-1",
                        "name": "Office Hours",
                        "created": "2026-09-02T15:00:00Z",
                        "recordings": [{"id": "rec-1", "duration": 60000}],
                    }
                }
            ],
        ),
        "/transcription-job": transcribe,
    }
    with _client_with(responses) as client:
        reports = run_once(client, settle_seconds=600)
    assert reports[0]["status"] == "settling"
    assert created_jobs["n"] == 0


def test_settled_event_writes_markdown(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GENIO_STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setenv("GENIO_DOC_DIR", str(tmp_path / "docs"))
    monkeypatch.setenv("GENIO_EXPORT_PATH", str(tmp_path / "export.json"))
    settled = (datetime.now(timezone.utc) - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "state.json").write_text(
        json.dumps(
            {
                "inventoried_at": "2026-09-01T00:00:00Z",
                "events": {
                    "new-1": {
                        "status": "settling",
                        "delta_version": 4,
                        "settled_since": settled,
                    }
                },
            }
        )
    )
    responses = {
        "/profile": httpx.Response(200, json={"email": "student@university.edu"}),
        "/event-metadata": httpx.Response(
            200,
            json=[{"eventId": "new-1", "eventMetadata": {"deltaVersion": 4}}],
        ),
        "/collections": httpx.Response(
            200,
            json={
                "collections": [
                    {"name": "Sample course", "eventIds": ["new-1"]}
                ]
            },
        ),
        "/retrieve-events": httpx.Response(
            200,
            json=[
                {
                    "event": {
                        "id": "new-1",
                        "name": "Office Hours",
                        "created": "2026-09-02T15:00:00Z",
                        "recordings": [
                            {
                                "id": "rec-1",
                                "duration": 60000,
                                "transcript": {
                                    "sentences": [
                                        {
                                            "speaker": "Professor",
                                            "words": [{"text": "Let's", "start_ms": 0}, {"text": "begin."}],
                                        }
                                    ]
                                },
                            }
                        ],
                    }
                }
            ],
        ),
    }
    with _client_with(responses) as client:
        reports = run_once(client, settle_seconds=60)
    assert reports[0]["status"] == "complete"
    markdown = Path(reports[0]["markdown"])
    assert markdown.exists()
    text = markdown.read_text(encoding="utf-8")
    assert "Office Hours" in text
    assert "Professor: Let's begin." in text
    export = json.loads((tmp_path / "export.json").read_text())
    assert export["events"][0]["id"] == "new-1"


def test_inventory_helper_does_not_overwrite():
    state = {"events": {"a": {"status": "complete"}}}
    added = inventory_existing(state, ["a", "b"])
    assert added == 1
    assert state["events"]["a"]["status"] == "complete"
    assert state["events"]["b"]["status"] == "inventory"
