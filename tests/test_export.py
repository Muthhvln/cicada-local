import json

import pytest

from cicada.export import export_meeting, to_json, to_markdown, to_srt
from cicada.store import Store


@pytest.fixture()
def meeting(tmp_path):
    store = Store(tmp_path / "cicada.db")
    mid = store.create_meeting("Roadmap review", source="file")
    store.add_segment(mid, 0.0, 2.0, "we should ship in March", speaker="Speaker 1")
    store.add_segment(mid, 65.5, 68.0, "agreed, I own the launch", speaker="Speaker 2")
    store.end_meeting(mid, language="en")
    store.set_note(mid, "summary", "Ship in March.")
    yield store, mid
    store.close()


def test_markdown_has_metadata_transcript_and_notes(meeting):
    store, mid = meeting
    md = to_markdown(store, mid)
    assert "# Roadmap review" in md
    assert "Source:** file" in md
    assert "**Speaker 1:** we should ship in March" in md
    assert "01:05" in md
    assert "## Summary" in md
    assert "Ship in March." in md


def test_srt_is_numbered_with_valid_timestamps(meeting):
    store, mid = meeting
    srt = to_srt(store, mid)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,000")
    assert "2\n00:01:05,500 --> 00:01:08,000" in srt


def test_json_roundtrips(meeting):
    store, mid = meeting
    data = json.loads(to_json(store, mid))
    assert data["meeting"]["title"] == "Roadmap review"
    assert len(data["segments"]) == 2
    assert data["segments"][1]["speaker"] == "Speaker 2"
    assert data["notes"]["summary"] == "Ship in March."


def test_export_writes_default_and_explicit_paths(meeting):
    store, mid = meeting
    path = export_meeting(store, mid, fmt="md")
    assert path.is_file()
    assert path.name.startswith(f"{mid:03d}-roadmap-review")
    custom = store.path.parent / "out" / "meeting.srt"
    assert export_meeting(store, mid, fmt="srt", out=custom) == custom
    assert custom.is_file()


def test_unknown_format_raises(meeting):
    store, mid = meeting
    with pytest.raises(ValueError):
        export_meeting(store, mid, fmt="pdf")


def test_missing_meeting_raises(tmp_path):
    store = Store(tmp_path / "x.db")
    with pytest.raises(KeyError):
        to_markdown(store, 42)
    store.close()
