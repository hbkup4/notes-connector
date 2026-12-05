"""Write a cleaned transcript to a local markdown file and, optionally, Google Docs."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]+")


def safe_filename(title: str) -> str:
    cleaned = _UNSAFE.sub("", title).strip().replace("  ", " ")
    return (cleaned or "untitled")[:120]


def local_doc_dir() -> Path:
    raw = os.environ.get("GENIO_DOC_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Documents" / "Genio Transcripts"


def write_markdown(body: str, *, title: str, collection: str | None) -> Path:
    filename = f"{safe_filename(title)}.md"

    def write_into(root: Path) -> Path:
        folder = root
        if collection:
            folder = folder / safe_filename(collection)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / filename
        path.write_text(body, encoding="utf-8")
        return path

    path = write_into(local_doc_dir())
    drive = os.environ.get("GENIO_DRIVE_DIR", "").strip()
    if drive:
        write_into(Path(drive).expanduser())
    return path


def upload_google_doc(title: str, body: str, *, folder_id: str | None = None) -> dict[str, str] | None:
    """Create a Google Doc. Returns None if Drive libraries / OAuth are not set up."""
    creds_path = os.environ.get("GENIO_GOOGLE_CREDENTIALS", "").strip()
    token_path = os.environ.get(
        "GENIO_GOOGLE_TOKEN",
        str(Path.home() / ".config" / "genio-notes-glean" / "google-token.json"),
    )
    folder_id = folder_id or os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "").strip() or None
    if not creds_path and not Path(token_path).expanduser().exists():
        return None
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaInMemoryUpload
    except ImportError:
        return None

    scopes = ["https://www.googleapis.com/auth/drive.file"]
    token_file = Path(token_path).expanduser()
    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), scopes)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")
    if not creds or not creds.valid:
        if not creds_path:
            return None
        flow = InstalledAppFlow.from_client_secrets_file(creds_path, scopes)
        creds = flow.run_local_server(port=0)
        token_file.parent.mkdir(parents=True, exist_ok=True)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    metadata: dict[str, Any] = {
        "name": title,
        "mimeType": "application/vnd.google-apps.document",
    }
    if folder_id:
        metadata["parents"] = [folder_id]
    media = MediaInMemoryUpload(body.encode("utf-8"), mimetype="text/plain", resumable=False)
    created = (
        drive.files()
        .create(
            body=metadata,
            media_body=media,
            fields="id,webViewLink,name",
        )
        .execute()
    )
    return {
        "id": str(created.get("id") or ""),
        "url": str(created.get("webViewLink") or ""),
        "name": str(created.get("name") or title),
    }
