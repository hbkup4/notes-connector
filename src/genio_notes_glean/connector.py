"""Map Genio Notes events onto Glean documents the way Otter.ai does.

Otter's native Glean connector indexes transcripts, AI notes/summaries,
and action items. This connector does the same for Genio Events:

| Otter.ai (native Glean connector) | Genio Notes document        |
| --------------------------------- | --------------------------- |
| Meeting recording                 | Event                       |
| Transcript                        | Transcript                  |
| AI notes / summary                | Outline + StudyNotes        |
| Action items                      | ActionItem                  |
| (lecture-specific)                | Notes (student feed)        |
"""

from __future__ import annotations

from typing import Any, Sequence

from glean.api_client.models import (
    CustomProperty,
    DocumentPermissionsDefinition,
    ObjectDefinition,
    PropertyDefinition,
    PropertyDefinitionPropertyType,
)
from glean.indexing.connectors import BaseDatasourceConnector
from glean.indexing.models import (
    ContentDefinition,
    CustomDatasourceConfig,
    DocumentDefinition,
    UserReferenceDefinition,
)

from genio_notes_glean.export_client import format_transcript, to_epoch_seconds
from genio_notes_glean.models import GenioEvent

DATASOURCE_NAME = "genionotes"
DEFAULT_APP_URL = "https://app.genio.co"

_SHARED_PROPERTIES = [
    PropertyDefinition(
        name="collection",
        display_label="Collection",
        display_label_plural="Collections",
        property_type=PropertyDefinitionPropertyType.TEXT,
        hide_ui_facet=False,
    ),
    PropertyDefinition(
        name="course",
        display_label="Course",
        display_label_plural="Courses",
        property_type=PropertyDefinitionPropertyType.TEXT,
        hide_ui_facet=False,
    ),
    PropertyDefinition(
        name="professor",
        display_label="Professor",
        display_label_plural="Professors",
        property_type=PropertyDefinitionPropertyType.TEXT,
        hide_ui_facet=False,
    ),
]


def _object(name: str, label: str) -> ObjectDefinition:
    return ObjectDefinition(
        name=name,
        display_label=label,
        property_definitions=_SHARED_PROPERTIES,
        summarizable=True,
    )


DATASOURCE_CONFIG = CustomDatasourceConfig(
    name=DATASOURCE_NAME,
    display_name="Genio Notes",
    datasource_category="COLLABORATIVE_CONTENT",
    url_regex=r"https://(app\.)?genio\.co/.*",
    home_url=DEFAULT_APP_URL,
    suggestion_text="Search lecture transcripts, study notes, and action items",
    aliases=["genio", "genionotes", "notes"],
    is_user_referenced_by_email=True,
    connector_type="PUSH_API",
    object_definitions=[
        _object("Event", "Event"),
        _object("Transcript", "Transcript"),
        _object("Notes", "Notes"),
        _object("Outline", "AI Outline"),
        _object("StudyNotes", "Study Notes"),
        _object("ActionItem", "Action Item"),
    ],
)


def event_url(event: GenioEvent, app_url: str = DEFAULT_APP_URL) -> str:
    return event.get("view_url") or f"{app_url.rstrip('/')}/events/{event['id']}"


def _user(email: str | None) -> UserReferenceDefinition | None:
    if not email:
        return None
    return UserReferenceDefinition(email=email)


def _permissions(email: str | None) -> DocumentPermissionsDefinition:
    user = _user(email)
    if user is None:
        return DocumentPermissionsDefinition(allow_anonymous_access=False)
    return DocumentPermissionsDefinition(allowed_users=[user])


def _properties(event: GenioEvent) -> list[CustomProperty]:
    props: list[CustomProperty] = []
    for name in ("collection", "course", "professor"):
        value = event.get(name)
        if value:
            props.append(CustomProperty(name=name, value=value))
    duration = event.get("duration_seconds")
    if duration is not None:
        props.append(CustomProperty(name="durationSeconds", value=duration))
    return props


def _document(
    *,
    datasource: str,
    doc_id: str,
    title: str,
    object_type: str,
    event: GenioEvent,
    body: str,
    summary: str | None = None,
    extra_tags: Sequence[str] = (),
    app_url: str = DEFAULT_APP_URL,
) -> DocumentDefinition:
    owner = _user(event.get("owner_email"))
    created = to_epoch_seconds(event.get("created_at"))
    updated = to_epoch_seconds(event.get("updated_at") or event.get("created_at"))
    tags = [tag for tag in (event.get("tags") or []) if tag]
    tags.extend(extra_tags)
    kwargs: dict[str, Any] = {
        "id": doc_id[:200],
        "title": title,
        "datasource": datasource,
        "object_type": object_type,
        "view_url": event_url(event, app_url),
        "body": ContentDefinition(mime_type="text/plain", text_content=body),
        "author": owner,
        "owner": owner,
        "permissions": _permissions(event.get("owner_email")),
        "container": event.get("collection"),
        "custom_properties": _properties(event) or None,
        "tags": tags or None,
    }
    if summary:
        kwargs["summary"] = ContentDefinition(mime_type="text/plain", text_content=summary)
    if created is not None:
        kwargs["created_at"] = created
    if updated is not None:
        kwargs["updated_at"] = updated
    return DocumentDefinition(**kwargs)


def documents_for_event(
    event: GenioEvent,
    *,
    datasource: str = DATASOURCE_NAME,
    app_url: str = DEFAULT_APP_URL,
) -> list[DocumentDefinition]:
    """Expand one Genio Event into Otter-style Glean documents."""
    event_id = event["id"]
    title = event.get("title") or f"Event {event_id}"
    notes = (event.get("notes") or "").strip()
    outline = (event.get("outline") or "").strip()
    study_notes = (event.get("study_notes") or "").strip()
    transcript = format_transcript(event.get("transcript"))
    labels = event.get("labels") or []
    action_items = event.get("action_items") or []

    event_parts = [f"Event: {title}"]
    if event.get("course"):
        event_parts.append(f"Course: {event['course']}")
    if event.get("professor"):
        event_parts.append(f"Professor: {event['professor']}")
    if event.get("collection"):
        event_parts.append(f"Collection: {event['collection']}")
    if notes:
        event_parts.append("Notes:\n" + notes)
    if outline:
        event_parts.append("AI Outline:\n" + outline)
    if study_notes:
        event_parts.append("Study notes:\n" + study_notes)
    if transcript:
        event_parts.append("Transcript:\n" + transcript)
    if action_items:
        event_parts.append(
            "Action items:\n" + "\n".join(f"- {item.get('text', '')}" for item in action_items)
        )

    docs = [
        _document(
            datasource=datasource,
            doc_id=f"event:{event_id}",
            title=title,
            object_type="Event",
            event=event,
            body="\n\n".join(event_parts),
            summary=outline or notes or None,
            extra_tags=["event"],
            app_url=app_url,
        )
    ]

    if transcript:
        docs.append(
            _document(
                datasource=datasource,
                doc_id=f"transcript:{event_id}",
                title=f"{title} — Transcript",
                object_type="Transcript",
                event=event,
                body=transcript,
                extra_tags=["transcript"],
                app_url=app_url,
            )
        )
    if notes:
        docs.append(
            _document(
                datasource=datasource,
                doc_id=f"notes:{event_id}",
                title=f"{title} — Notes",
                object_type="Notes",
                event=event,
                body=notes,
                extra_tags=["notes"],
                app_url=app_url,
            )
        )
    if outline:
        docs.append(
            _document(
                datasource=datasource,
                doc_id=f"outline:{event_id}",
                title=f"{title} — AI Outline",
                object_type="Outline",
                event=event,
                body=outline,
                extra_tags=["outline"],
                app_url=app_url,
            )
        )
    if study_notes:
        docs.append(
            _document(
                datasource=datasource,
                doc_id=f"studynotes:{event_id}",
                title=f"{title} — Study Notes",
                object_type="StudyNotes",
                event=event,
                body=study_notes,
                extra_tags=["studynotes"],
                app_url=app_url,
            )
        )

    for index, item in enumerate(action_items):
        text = (item.get("text") or "").strip()
        if not text:
            continue
        item_id = item.get("id") or f"{index}"
        docs.append(
            _document(
                datasource=datasource,
                doc_id=f"action:{event_id}:{item_id}",
                title=f"Action: {text[:80]}",
                object_type="ActionItem",
                event=event,
                body=text,
                extra_tags=["action"],
                app_url=app_url,
            )
        )

    if labels and not action_items:
        for index, label in enumerate(labels):
            note = (label.get("note") or label.get("type") or "").strip()
            if not note:
                continue
            docs.append(
                _document(
                    datasource=datasource,
                    doc_id=f"action:{event_id}:label-{index}",
                    title=f"Label: {note[:80]}",
                    object_type="ActionItem",
                    event=event,
                    body=note,
                    extra_tags=["label", str(label.get("type") or "label")],
                    app_url=app_url,
                )
            )

    return docs


class GenioNotesConnector(BaseDatasourceConnector[GenioEvent]):
    """Push Genio Notes into Glean, mirroring the Otter.ai connector."""

    configuration = DATASOURCE_CONFIG

    def __init__(self, name: str, data_client, app_url: str = DEFAULT_APP_URL):
        super().__init__(name=name, data_client=data_client)
        self.app_url = app_url

    def transform(self, data: Sequence[GenioEvent]) -> list[DocumentDefinition]:
        documents: list[DocumentDefinition] = []
        for event in data:
            documents.extend(documents_for_event(event, datasource=self.name, app_url=self.app_url))
        return documents
