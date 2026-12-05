import json

import httpx
import pytest

from genio_notes_glean.genio_client import (
    GenioAuthError,
    GenioSessionClient,
    session_from_env,
)


def _handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/profile"):
        return httpx.Response(200, json={"email": "user@example.com"})
    if path.endswith("/event-metadata"):
        return httpx.Response(
            200,
            json=[
                {
                    "eventId": "evt-1",
                    "eventMetadata": {"ownerUserId": "user-1", "deltaVersion": 3},
                }
            ],
        )
    if path.endswith("/collections"):
        return httpx.Response(
            200,
            json={
                "collections": [
                    {"id": "c1", "name": "Sample course", "eventIds": ["evt-1"]}
                ]
            },
        )
    if path.endswith("/retrieve-events"):
        body = json.loads(request.content)
        assert body["eventIds"] == ["evt-1"]
        return httpx.Response(
            200,
            json=[
                {
                    "id": "evt-1",
                    "event": {
                        "id": "evt-1",
                        "name": "Sample lecture",
                        "created": "2026-09-01T21:27:22.310Z",
                        "recordings": [
                            {
                                "id": "rec-1",
                                "duration": 120000,
                                "mimeType": "audio/webm",
                            }
                        ],
                    },
                }
            ],
        )
    if path.endswith("/transcription-job") and request.method == "POST":
        body = json.loads(request.content)
        assert body["eventId"] == "evt-1"
        assert body["recordingIds"] == ["rec-1"]
        return httpx.Response(
            200,
            json={"jobs": [{"jobId": "job-1", "eventId": "evt-1", "status": "SUBMITTED"}]},
        )
    if path.endswith("/transcription-job") and request.method == "GET":
        return httpx.Response(
            200,
            json=[
                {
                    "jobId": "job-1",
                    "status": "COMPLETE",
                    "transcript": {
                        "sentences": [
                            {
                                "speakerId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                                "words": [{"text": "Hello", "start": 0.0}, {"text": "class."}],
                            }
                        ]
                    },
                }
            ],
        )
    if path.endswith("/existing-blobs"):
        return httpx.Response(200, json={"blobIdsHeldInStorage": ["blob-1"]})
    return httpx.Response(404, text="missing")


def test_session_from_env_requires_cookies(monkeypatch):
    for key in (
        "GENIO_COOKIE",
        "GENIO_SESSION_ID",
        "GENIO_USER_ID",
        "GENIO_PRIMARY_TOKEN",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(GenioAuthError):
        session_from_env(chrome_loader=lambda: {})


def test_session_from_env_parses_cookie_header(monkeypatch):
    monkeypatch.setenv(
        "GENIO_COOKIE",
        "sessionId=s1; userId=u1; primaryToken=p1; secondaryToken=t2",
    )
    cookies = session_from_env()
    assert cookies["sessionId"] == "s1"
    assert cookies["primaryToken"] == "p1"


def test_client_lists_and_transcribes():
    transport = httpx.MockTransport(_handler)
    client = GenioSessionClient(
        {"sessionId": "s", "userId": "u", "primaryToken": "p"},
        transport=transport,
    )
    assert client.profile()["email"].endswith("@example.com")
    assert client.collections()["evt-1"] == "Sample course"
    events = client.retrieve_events(["evt-1"])
    assert events[0]["event"]["name"] == "Sample lecture"
    jobs = client.create_transcription_jobs("evt-1", ["rec-1"])
    assert jobs[0]["jobId"] == "job-1"
    done = client.get_transcription_jobs(["job-1"])
    assert done[0]["status"] == "COMPLETE"
    client.close()
