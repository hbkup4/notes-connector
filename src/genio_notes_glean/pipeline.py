"""Watch Genio for new Events, transcribe them, clean the text, write a document."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from genio_notes_glean.cleanup import (
    format_cleaned_transcript,
    render_document,
    sentences_to_segments,
)
from genio_notes_glean.documents import upload_google_doc, write_markdown
from genio_notes_glean.env import load_env
from genio_notes_glean.export_client import format_transcript
from genio_notes_glean.genio_client import (
    GenioAPIError,
    GenioAuthError,
    GenioSessionClient,
    session_from_env,
)
from genio_notes_glean.models import GenioEvent, TranscriptSegment

DEFAULT_SETTLE_SECONDS = 8 * 60
DEFAULT_POLL_SECONDS = 20
DEFAULT_JOB_TIMEOUT = 90 * 60
RETRIEVE_BATCH = 8
INVENTORY_GRACE = timedelta(hours=12)


def state_path() -> Path:
    raw = os.environ.get("GENIO_STATE_PATH", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".local" / "share" / "genio-notes-glean" / "state.json"


def load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"events": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def unwrap_event(row: dict[str, Any]) -> dict[str, Any]:
    inner = row.get("event")
    if isinstance(inner, dict):
        return inner
    return row


def recording_ids(event: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for recording in event.get("recordings") or []:
        if isinstance(recording, dict) and recording.get("id"):
            ids.append(str(recording["id"]))
        elif isinstance(recording, str):
            ids.append(recording)
    return ids


def duration_ms(event: dict[str, Any]) -> int:
    total = 0
    for recording in event.get("recordings") or []:
        if isinstance(recording, dict) and isinstance(recording.get("duration"), (int, float)):
            total += int(recording["duration"])
    return total


def existing_transcript(event: dict[str, Any]) -> list[TranscriptSegment]:
    for recording in event.get("recordings") or []:
        if not isinstance(recording, dict):
            continue
        payload = recording.get("transcript")
        if isinstance(payload, dict) and payload.get("sentences"):
            return sentences_to_segments(payload["sentences"])
        if isinstance(payload, list):
            return sentences_to_segments(payload)
    return []


def job_transcript(job: dict[str, Any]) -> list[TranscriptSegment]:
    payload = job.get("transcript") or {}
    if isinstance(payload, dict) and payload.get("sentences"):
        return sentences_to_segments(payload["sentences"])
    return []


def collection_for(event_id: str, collections: dict[str, str]) -> str | None:
    return collections.get(event_id)


def upsert_export(export_path: Path, event: GenioEvent, owner_email: str) -> None:
    payload: dict[str, Any]
    if export_path.exists():
        payload = json.loads(export_path.read_text(encoding="utf-8"))
    else:
        payload = {"owner_email": owner_email, "events": []}
    events = payload.setdefault("events", [])
    replaced = False
    for index, existing in enumerate(events):
        if existing.get("id") == event["id"]:
            events[index] = event
            replaced = True
            break
    if not replaced:
        events.append(event)
    payload["exported_at"] = now_iso()
    payload["owner_email"] = owner_email
    export_path.parent.mkdir(parents=True, exist_ok=True)
    export_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def wait_for_jobs(
    client: GenioSessionClient,
    job_ids: list[str],
    *,
    timeout: int = DEFAULT_JOB_TIMEOUT,
    poll: int = DEFAULT_POLL_SECONDS,
) -> list[dict[str, Any]]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = client.get_transcription_jobs(job_ids)
        statuses = {str(job.get("status") or "").upper() for job in jobs}
        if jobs and statuses <= {"COMPLETE", "ERRORED", "ERROR", "FAILED"}:
            return jobs
        if jobs and all(str(job.get("status") or "").upper() in {"COMPLETE", "ERRORED"} for job in jobs):
            return jobs
        time.sleep(poll)
    raise TimeoutError(f"Transcription jobs {job_ids} did not finish in {timeout}s")


def publish_transcript(
    *,
    event_id: str,
    title: str,
    collection: str | None,
    created_at: str | None,
    owner_email: str,
    segments: list[TranscriptSegment],
    duration_seconds: int,
) -> dict[str, str]:
    view_url = f"https://app.genio.co/notes/event/{event_id}"
    cleaned = format_cleaned_transcript(segments)
    body = render_document(
        title=title,
        collection=collection,
        created_at=created_at,
        view_url=view_url,
        transcript=cleaned,
    )
    local_path = write_markdown(body, title=title, collection=collection)
    drive = upload_google_doc(title, body)
    event: GenioEvent = {
        "id": event_id,
        "title": title,
        "owner_email": owner_email,
        "created_at": created_at or now_iso(),
        "updated_at": now_iso(),
        "view_url": view_url,
        "duration_seconds": duration_seconds,
        "transcript": segments,
        "notes": format_transcript(segments),
        "tags": ["auto-transcript"],
    }
    if collection:
        event["collection"] = collection
    export_path = Path(os.environ.get("GENIO_EXPORT_PATH", "fixtures/live-export.json")).expanduser()
    upsert_export(export_path, event, owner_email)
    result = {"markdown": str(local_path)}
    if drive and drive.get("url"):
        result["google_doc"] = drive["url"]
        result["google_doc_id"] = drive.get("id") or ""
    return result


def parse_created(event: dict[str, Any]) -> datetime | None:
    raw = event.get("created") or event.get("created_at")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def is_recent_event(event: dict[str, Any], *, now: datetime | None = None) -> bool:
    created = parse_created(event)
    if created is None:
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return current - created <= INVENTORY_GRACE


def inventory_existing(state: dict[str, Any], event_ids: list[str]) -> int:
    events = state.setdefault("events", {})
    added = 0
    for event_id in event_ids:
        if event_id in events:
            continue
        events[event_id] = {
            "status": "inventory",
            "updated_at": now_iso(),
        }
        added += 1
    return added


def process_event(
    client: GenioSessionClient,
    *,
    event_id: str,
    wrapped: dict[str, Any],
    collection: str | None,
    owner_email: str,
    language: str,
) -> dict[str, str]:
    event = unwrap_event(wrapped)
    title = str(event.get("name") or event.get("title") or "Untitled event")
    created = event.get("created") or event.get("created_at")
    created_at = str(created) if created else None
    rec_ids = recording_ids(event)
    if not rec_ids:
        return {"status": "skipped_no_audio", "title": title}

    segments = existing_transcript(event)
    if not segments:
        jobs = client.create_transcription_jobs(event_id, rec_ids, language_code=language)
        job_ids = [str(job["jobId"]) for job in jobs if job.get("jobId")]
        if not job_ids:
            raise GenioAPIError(200, "/transcription-job", "no jobId returned")
        finished = wait_for_jobs(client, job_ids)
        failed = [job for job in finished if str(job.get("status") or "").upper() not in {"COMPLETE"}]
        if failed and not any(job_transcript(job) for job in finished):
            raise RuntimeError(f"Transcription failed for {title}")
        for job in finished:
            segments.extend(job_transcript(job))
    if not segments:
        raise RuntimeError(f"No transcript text for {title}")

    published = publish_transcript(
        event_id=event_id,
        title=title,
        collection=collection,
        created_at=created_at,
        owner_email=owner_email,
        segments=segments,
        duration_seconds=duration_ms(event) // 1000,
    )
    published["status"] = "complete"
    published["title"] = title
    return published


def run_once(
    client: GenioSessionClient,
    *,
    backfill: bool = False,
    only_event_id: str | None = None,
    settle_seconds: int = DEFAULT_SETTLE_SECONDS,
) -> list[dict[str, str]]:
    path = state_path()
    state = load_state(path)
    profile = client.profile()
    owner_email = str(profile.get("email") or os.environ.get("GENIO_OWNER_EMAIL") or "")
    metadata = client.event_metadata()
    live_ids: list[str] = []
    versions: dict[str, int] = {}
    for row in metadata:
        event_id = str(row.get("eventId") or "")
        meta = row.get("eventMetadata") or {}
        if not event_id or meta.get("deletedAt"):
            continue
        live_ids.append(event_id)
        if isinstance(meta.get("deltaVersion"), int):
            versions[event_id] = meta["deltaVersion"]

    reports: list[dict[str, str]] = []
    if not state.get("inventoried_at") and not backfill and not only_event_id:
        skip_recent: set[str] = set()
        for offset in range(0, len(live_ids), RETRIEVE_BATCH):
            rows = client.retrieve_events(live_ids[offset : offset + RETRIEVE_BATCH])
            for row in rows:
                inner = unwrap_event(row)
                event_id = str(inner.get("id") or row.get("id") or "")
                if event_id and is_recent_event(inner):
                    skip_recent.add(event_id)
        to_inventory = [event_id for event_id in live_ids if event_id not in skip_recent]
        inventory_existing(state, to_inventory)
        state["inventoried_at"] = now_iso()
        save_state(path, state)
        return [
            {
                "status": "inventory",
                "count": str(len(to_inventory)),
                "deferred": str(len(skip_recent)),
            }
        ]

    collections = client.collections()
    language = os.environ.get("GENIO_TRANSCRIBE_LANGUAGE", "en")
    min_ms = int(os.environ.get("GENIO_MIN_DURATION_MS", "30000"))
    candidates: list[str]
    if only_event_id:
        candidates = [only_event_id]
    elif backfill:
        candidates = [
            event_id
            for event_id in live_ids
            if (state.get("events") or {}).get(event_id, {}).get("status") not in {"complete"}
        ]
    else:
        known = state.setdefault("events", {})
        candidates = []
        for event_id in live_ids:
            record = known.get(event_id)
            if record is None:
                candidates.append(event_id)
            elif record.get("status") in {"settling", "pending", "skipped_no_audio", "error"}:
                candidates.append(event_id)

    for offset in range(0, len(candidates), RETRIEVE_BATCH):
        batch_ids = candidates[offset : offset + RETRIEVE_BATCH]
        rows = client.retrieve_events(batch_ids)
        by_id = {}
        for row in rows:
            inner = unwrap_event(row)
            by_id[str(inner.get("id") or row.get("id") or "")] = row

        for event_id in batch_ids:
            record = state.setdefault("events", {}).setdefault(event_id, {})
            wrapped = by_id.get(event_id)
            if not wrapped:
                record.update({"status": "missing", "updated_at": now_iso()})
                continue
            event = unwrap_event(wrapped)
            title = str(event.get("name") or "Untitled event")
            if duration_ms(event) < min_ms:
                record.update({"status": "skipped_no_audio", "title": title, "updated_at": now_iso()})
                reports.append({"status": "skipped_no_audio", "title": title, "id": event_id})
                continue

            current_version = versions.get(event_id)
            previous_version = record.get("delta_version")
            if not backfill and not only_event_id:
                if previous_version != current_version:
                    record.update(
                        {
                            "status": "settling",
                            "title": title,
                            "delta_version": current_version,
                            "settled_since": now_iso(),
                            "updated_at": now_iso(),
                        }
                    )
                    reports.append({"status": "settling", "title": title, "id": event_id})
                    continue
                settled_since = record.get("settled_since")
                if settled_since:
                    try:
                        started = datetime.fromisoformat(str(settled_since).replace("Z", "+00:00"))
                    except ValueError:
                        started = datetime.now(timezone.utc)
                    if (datetime.now(timezone.utc) - started).total_seconds() < settle_seconds:
                        reports.append({"status": "settling", "title": title, "id": event_id})
                        continue

            try:
                result = process_event(
                    client,
                    event_id=event_id,
                    wrapped=wrapped,
                    collection=collection_for(event_id, collections),
                    owner_email=owner_email,
                    language=language,
                )
            except (GenioAPIError, RuntimeError, TimeoutError) as exc:
                record.update({"status": "error", "error": str(exc), "updated_at": now_iso(), "title": title})
                reports.append({"status": "error", "title": title, "id": event_id, "error": str(exc)})
                continue
            record.update(
                {
                    "status": result.get("status", "complete"),
                    "title": title,
                    "markdown": result.get("markdown"),
                    "google_doc": result.get("google_doc"),
                    "updated_at": now_iso(),
                    "delta_version": current_version,
                }
            )
            reports.append(result | {"id": event_id})

    save_state(path, state)
    return reports


def watch_forever(interval: int, **kwargs: Any) -> None:
    while True:
        load_env()
        try:
            from genio_notes_glean.chrome_cookies import refresh_session_cookies

            try:
                refresh_session_cookies()
            except OSError:
                pass
            load_env()
            with GenioSessionClient(session_from_env()) as client:
                reports = run_once(client, **kwargs)
        except GenioAuthError as exc:
            print(exc, file=sys.stderr)
            sys.exit(2)
        for report in reports:
            status = report.get("status")
            title = report.get("title") or report.get("id") or ""
            extra = report.get("google_doc") or report.get("markdown") or report.get("error") or ""
            print(f"{status}: {title} {extra}".strip())
        time.sleep(interval)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Auto-transcribe new Genio Notes events and save a cleaned document."
    )
    parser.add_argument("command", choices=["once", "watch", "backfill"], nargs="?", default="once")
    parser.add_argument("--event-id", help="Process one event id now (ignores inventory skip).")
    parser.add_argument("--interval", type=int, default=120, help="Watch poll interval in seconds.")
    parser.add_argument(
        "--settle-seconds",
        type=int,
        default=DEFAULT_SETTLE_SECONDS,
        help="Wait this long after audio stops changing before transcribing.",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    load_env()
    args = build_parser().parse_args(argv)
    backfill = args.command == "backfill"
    kwargs = {
        "backfill": backfill,
        "only_event_id": args.event_id,
        "settle_seconds": args.settle_seconds,
    }
    if args.command == "watch":
        watch_forever(args.interval, **kwargs)
        return
    try:
        with GenioSessionClient(session_from_env()) as client:
            reports = run_once(client, **kwargs)
    except GenioAuthError as exc:
        print(exc, file=sys.stderr)
        sys.exit(2)
    if not reports:
        print("No events needed work.")
        return
    for report in reports:
        print(json.dumps({k: v for k, v in report.items() if k != "transcript"}, default=str))


if __name__ == "__main__":
    main()
