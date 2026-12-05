"""Offline tests for the Context.dev wrapper. Live calls cost credits."""

from types import SimpleNamespace

import pytest

from genio_notes_glean import context_client


class FakeError(Exception):
    def __init__(self, status_code: int, retry_after: str | None = None):
        self.status_code = status_code
        self.response = SimpleNamespace(headers={"Retry-After": retry_after} if retry_after else {})


def test_retry_after_parses_header():
    error = FakeError(429, retry_after="1.5")
    assert context_client._retry_after_seconds(error, 0) == 1.5  # noqa: SLF001


def test_web_extract_does_not_retry_validation(monkeypatch):
    calls = {"n": 0}

    class Boom(context_client.APIStatusError):
        def __init__(self):
            Exception.__init__(self, "bad request")
            self.status_code = 400

    def explode(**kwargs):
        calls["n"] += 1
        raise Boom()

    monkeypatch.setattr(context_client, "_client", lambda: SimpleNamespace(web=SimpleNamespace(extract=explode)))
    with pytest.raises(Boom):
        context_client.web_extract("https://example.com", {"type": "object"})
    assert calls["n"] == 1
