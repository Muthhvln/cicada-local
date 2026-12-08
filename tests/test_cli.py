from cicada.cli import main
from cicada.store import Store


def test_show_and_search_use_the_db_override(tmp_path, capsys):
    db = tmp_path / "cli.db"
    with Store(db) as store:
        mid = store.create_meeting("Board meeting")
        store.add_segment(mid, 0.0, 3.0, "the budget is approved")

    assert main(["--db", str(db), "show", str(mid)]) == 0
    out = capsys.readouterr().out
    assert "Board meeting" in out
    assert "budget is approved" in out

    assert main(["--db", str(db), "search", "budget"]) == 0
    out = capsys.readouterr().out
    assert "Board meeting" in out
    assert "[budget]" in out


def test_meetings_lists_records(tmp_path, capsys):
    db = tmp_path / "cli.db"
    with Store(db) as store:
        store.create_meeting("Retro")
    assert main(["--db", str(db), "meetings"]) == 0
    assert "Retro" in capsys.readouterr().out


def test_show_missing_meeting_is_graceful(tmp_path, capsys):
    db = tmp_path / "cli.db"
    assert main(["--db", str(db), "show", "999"]) == 0
    assert "not found" in capsys.readouterr().err
