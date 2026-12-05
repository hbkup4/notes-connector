from genio_notes_glean.search import event_by_id, search_events


def test_search_hits_transcript_not_just_title(events):
    hits = search_events(events, "revolver draws")
    assert hits
    assert hits[0].event_id == "evt-sample-03"
    assert hits[0].field == "transcript"
    assert "revolver" in hits[0].snippet.lower()


def test_search_finds_action_item(events):
    hits = search_events(events, "cash roll-forward")
    assert hits[0].event_id == "evt-sample-03"


def test_event_by_id(events):
    event = event_by_id(events, "evt-office-hours-01")
    assert event is not None
    assert "mid-year" in (event.get("notes") or "").lower()


def test_empty_query(events):
    assert search_events(events, "   ") == []
