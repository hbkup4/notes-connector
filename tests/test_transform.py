from genio_notes_glean.connector import GenioNotesConnector, documents_for_event
from genio_notes_glean.models import GenioEvent


def test_lecture_expands_to_otter_style_objects(events: list[GenioEvent]):
    lecture = events[0]
    docs = documents_for_event(lecture)
    types = {doc.object_type for doc in docs}
    assert types == {"Event", "Transcript", "Notes", "Outline", "StudyNotes", "ActionItem"}
    ids = {doc.id for doc in docs}
    assert "event:evt-sample-03" in ids
    assert "transcript:evt-sample-03" in ids
    assert "action:evt-sample-03:a1" in ids


def test_owner_only_acl(events: list[GenioEvent]):
    doc = documents_for_event(events[0])[0]
    assert doc.owner.email == "student@university.edu"
    assert doc.permissions.allowed_users[0].email == "student@university.edu"
    assert doc.permissions.allow_anonymous_access is not True


def test_timestamps_are_epoch_seconds(events: list[GenioEvent]):
    doc = documents_for_event(events[0])[0]
    assert isinstance(doc.created_at, int)
    assert doc.created_at > 1_700_000_000


def test_custom_facets(events: list[GenioEvent]):
    props = {prop.name: prop.value for prop in documents_for_event(events[0])[0].custom_properties}
    assert props["course"] == "Sample course"
    assert props["professor"] == "Instructor"
    assert props["collection"] == "Sample course"


def test_connector_transform_posts_multiple_docs_per_event(events: list[GenioEvent]):
    connector = GenioNotesConnector(name="genionotes", data_client=None)
    docs = connector.transform(events)
    assert len(docs) >= 8
    assert all(doc.datasource == "genionotes" for doc in docs)
    assert all(doc.view_url.startswith("https://app.genio.co/") for doc in docs)
