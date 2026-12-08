import numpy as np
import pytest

from cicada.store import Store


@pytest.fixture()
def store(tmp_path):
    with Store(tmp_path / "cicada.db") as s:
        yield s


def test_meeting_and_segments_roundtrip(store):
    mid = store.create_meeting("Weekly sync", source="live")
    store.add_segment(mid, 0.0, 2.5, "we need to ship the budget review", speaker="Ana")
    store.add_segment(mid, 2.5, 4.0, "agreed, I will draft the plan")
    store.end_meeting(mid, language="en")

    meeting = store.get_meeting(mid)
    assert meeting["title"] == "Weekly sync"
    assert meeting["ended_at"] is not None
    assert meeting["language"] == "en"

    segs = store.segments(mid)
    assert [s.start_s for s in segs] == [0.0, 2.5]
    assert "budget review" in store.transcript_text(mid)


def test_full_text_search_ranks_and_snippets(store):
    mid = store.create_meeting("Planning")
    store.add_segment(mid, 1.0, 2.0, "the quarterly budget needs approval")
    store.add_segment(mid, 2.0, 3.0, "lunch orders for friday")
    other = store.create_meeting("Retro")
    store.add_segment(other, 0.0, 1.0, "budget was overrun again")

    hits = store.search("budget")
    assert len(hits) == 2
    assert all("budget" in h.snippet.lower() for h in hits)
    assert {h.segment.meeting_id for h in hits} == {mid, other}

    assert store.search("budget approval")
    assert store.search("nonexistentterm") == []
    assert store.search("   ") == []


def test_notes_upsert(store):
    mid = store.create_meeting("Notes")
    store.set_note(mid, "summary", "v1")
    store.set_note(mid, "summary", "v2")
    assert store.get_note(mid, "summary") == "v2"
    assert store.get_note(mid, "translation") is None


def test_fts_index_follows_updates_and_deletes(store):
    mid = store.create_meeting("Indexing")
    seg_id = store.add_segment(mid, 0.0, 1.0, "alpha bravo")
    assert store.search("bravo")
    store._conn.execute("UPDATE segments SET text = 'charlie delta' WHERE id = ?", (seg_id,))
    store._conn.commit()
    assert store.search("bravo") == []
    assert store.search("charlie")
    store._conn.execute("DELETE FROM segments WHERE id = ?", (seg_id,))
    store._conn.commit()
    assert store.search("charlie") == []


def test_store_is_safe_to_use_from_a_worker_thread(store):
    # The HUD writes segments from the capture thread while the UI reads.
    mid = store.create_meeting("Threaded")
    import threading

    errors = []

    def writer():
        try:
            for i in range(25):
                store.add_segment(mid, i, i + 1, f"segment {i}")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=writer)
    thread.start()
    for _ in range(10):
        store.search("segment")
        store.list_meetings()
    thread.join()
    assert errors == []
    assert len(store.segments(mid)) == 25


def test_search_dedupes_across_meetings(store):
    m1 = store.create_meeting("A")
    m2 = store.create_meeting("B")
    store.add_segment(m1, 0, 1, "roadmap")
    store.add_segment(m2, 0, 1, "roadmap")
    assert len(store.search("roadmap")) == 2
    assert np.isfinite(store.segments(m1)[0].start_s)
