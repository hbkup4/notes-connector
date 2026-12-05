"""Talk to Genio Notes using the same session the web app already has.

Genio does not publish a public API. This client sends the cookies from a
logged-in browser session and calls the notes endpoints the app uses for
event lists, audio, and transcription jobs. It is for your own account only.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from typing import Any

import httpx

NOTES_API = "https://app.genio.co/notes/api"
ACCOUNT_API = "https://app.genio.co/account/api"
DEFAULT_CLIENT_VERSION = "2.2.4988.3433"


class GenioAuthError(RuntimeError):
    pass


class GenioAPIError(RuntimeError):
    def __init__(self, status: int, path: str, body: str):
        super().__init__(f"Genio {status} on {path}: {body[:240]}")
        self.status = status
        self.path = path


def session_from_env(
    chrome_loader: Callable[[], dict[str, str]] | None = None,
) -> dict[str, str]:
    cookies: dict[str, str] = {}
    raw = os.environ.get("GENIO_COOKIE", "").strip()
    if raw:
        for part in raw.split(";"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            cookies[key.strip()] = value.strip()
    mapping = {
        "sessionId": "GENIO_SESSION_ID",
        "userId": "GENIO_USER_ID",
        "primaryToken": "GENIO_PRIMARY_TOKEN",
        "secondaryToken": "GENIO_SECONDARY_TOKEN",
        "organisationId": "GENIO_ORGANISATION_ID",
    }
    for cookie_name, env_name in mapping.items():
        value = os.environ.get(env_name, "").strip()
        if value:
            cookies[cookie_name] = value
    missing = [name for name in ("sessionId", "userId", "primaryToken") if not cookies.get(name)]
    if missing:
        if chrome_loader is None:
            from genio_notes_glean.chrome_cookies import refresh_session_cookies

            chrome_loader = refresh_session_cookies
        extra = chrome_loader() or {}
        for name, value in extra.items():
            if value:
                cookies[name] = value
        missing = [name for name in ("sessionId", "userId", "primaryToken") if not cookies.get(name)]
    if missing:
        raise GenioAuthError(
            "Missing Genio session cookies: "
            + ", ".join(missing)
            + ". Stay logged in to app.genio.co in Chrome, or copy the cookies into .env."
        )
    return cookies


class GenioSessionClient:
    def __init__(
        self,
        cookies: dict[str, str],
        *,
        client_id: str | None = None,
        client_version: str = DEFAULT_CLIENT_VERSION,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.cookies = cookies
        self.client_id = client_id or os.environ.get("GENIO_CLIENT_ID") or str(uuid.uuid4())
        self.client_version = client_version
        self._http = httpx.Client(
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
            cookies=cookies,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "GenioSessionClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        headers = {
            "accept": "application/json, text/plain, */*",
            "content-type": "application/json",
            "client-type": "web",
            "client-version": self.client_version,
            "client-id": self.client_id,
            "x-csrf-prevention": "true",
        }
        user_id = self.cookies.get("userId")
        if user_id:
            headers["application-user-id"] = user_id
        return headers

    def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        response = self._http.request(
            method,
            url,
            headers=self._headers(),
            **kwargs,
        )
        if response.status_code in {401, 403}:
            raise GenioAuthError(
                f"Genio session expired ({response.status_code}). Refresh cookies in .env."
            )
        if response.status_code >= 400:
            raise GenioAPIError(response.status_code, url, response.text)
        if not response.content:
            return None
        content_type = response.headers.get("content-type", "")
        if "json" in content_type:
            return response.json()
        return response.text

    def profile(self) -> dict[str, Any]:
        payload = self._request("GET", f"{ACCOUNT_API}/profile")
        if not isinstance(payload, dict):
            raise GenioAPIError(200, "/profile", "expected object")
        return payload

    def event_metadata(self) -> list[dict[str, Any]]:
        payload = self._request("GET", f"{NOTES_API}/event-metadata")
        if not isinstance(payload, list):
            raise GenioAPIError(200, "/event-metadata", "expected list")
        return payload

    def collections(self) -> dict[str, str]:
        payload = self._request("GET", f"{NOTES_API}/collections")
        mapping: dict[str, str] = {}
        if not isinstance(payload, dict):
            return mapping
        for collection in payload.get("collections") or []:
            if not isinstance(collection, dict):
                continue
            name = str(collection.get("name") or "").strip()
            for event_id in collection.get("eventIds") or []:
                mapping[str(event_id)] = name
        return mapping

    def retrieve_events(self, event_ids: list[str]) -> list[dict[str, Any]]:
        if not event_ids:
            return []
        payload = self._request(
            "POST",
            f"{NOTES_API}/retrieve-events",
            json={"eventIds": event_ids},
        )
        if not isinstance(payload, list):
            raise GenioAPIError(200, "/retrieve-events", "expected list")
        return payload

    def existing_blobs(self, event_id: str) -> list[str]:
        payload = self._request("GET", f"{NOTES_API}/event/{event_id}/existing-blobs")
        if isinstance(payload, dict):
            ids = payload.get("blobIdsHeldInStorage") or []
            return [str(item) for item in ids]
        return []

    def blob_download_urls(self, event_id: str, blob_ids: list[str]) -> list[dict[str, str]]:
        payload = self._request(
            "POST",
            f"{NOTES_API}/event/{event_id}/generate-blob-download-urls",
            json=blob_ids,
        )
        if not isinstance(payload, list):
            return []
        urls: list[dict[str, str]] = []
        for item in payload:
            if isinstance(item, dict) and item.get("id") and item.get("url"):
                urls.append({"id": str(item["id"]), "url": str(item["url"])})
        return urls

    def create_transcription_jobs(
        self,
        event_id: str,
        recording_ids: list[str],
        *,
        language_code: str = "en",
        regenerate: bool = False,
    ) -> list[dict[str, Any]]:
        payload = self._request(
            "POST",
            f"{NOTES_API}/transcription-job",
            json={
                "eventId": event_id,
                "recordingIds": recording_ids,
                "languageCode": language_code,
                "regenerateTranscript": regenerate,
            },
        )
        jobs = payload.get("jobs") if isinstance(payload, dict) else payload
        if not isinstance(jobs, list):
            raise GenioAPIError(200, "/transcription-job", "expected jobs list")
        return jobs

    def get_transcription_jobs(self, job_ids: list[str]) -> list[dict[str, Any]]:
        if not job_ids:
            return []
        params = [("jobId", job_id) for job_id in job_ids]
        payload = self._request("GET", f"{NOTES_API}/transcription-job", params=params)
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict) and isinstance(payload.get("jobs"), list):
            return payload["jobs"]
        raise GenioAPIError(200, "/transcription-job", "expected jobs list")
