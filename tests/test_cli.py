import os
import subprocess
import sys
from pathlib import Path

from cicada.cli import main
from cicada.store import Store

ROOT = Path(__file__).resolve().parent.parent


def test_cli_survives_a_cp1252_console():
    """Windows redirects output as cp1252; our checkmarks must not crash."""
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    proc = subprocess.run(
        [sys.executable, "-m", "cicada", "doctor"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    assert "UnicodeEncodeError" not in proc.stderr
    assert proc.returncode in (0, 1), proc.stderr


def test_windowed_entry_forwards_helper_commands(monkeypatch):
    import cicada.app_main as app_main

    calls = []

    def fake_main(argv=None):
        calls.append(argv)
        return 7

    monkeypatch.setattr(sys, "argv", ["Cicada Local", "hud", "--title", "x"])
    monkeypatch.setattr("cicada.cli.main", fake_main)
    assert app_main.main() == 7
    assert calls == [None]


def test_entry_point_works_as_a_script():
    """PyInstaller executes __main__.py as a top-level script (no package)."""
    proc = subprocess.run(
        [sys.executable, str(ROOT / "cicada" / "__main__.py"), "--version"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert "cicada-local" in proc.stdout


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


def test_transcribe_missing_file_is_a_clean_error(tmp_path, capsys):
    missing = tmp_path / "nope.wav"
    assert main(["--db", str(tmp_path / "x.db"), "transcribe", str(missing)]) == 2
    err = capsys.readouterr().err
    assert "file not found" in err
    assert "hint:" in err
    assert "Traceback" not in err


def test_unknown_language_is_a_clean_error(tmp_path, capsys):
    missing = tmp_path / "nope.wav"
    assert main(["--db", str(tmp_path / "x.db"), "transcribe", str(missing), "--language", "klingon"]) == 2
    err = capsys.readouterr().err
    assert "unknown language" in err
    assert "cicada languages" in err


def test_languages_command_lists_codes(capsys):
    assert main(["languages"]) == 0
    out = capsys.readouterr().out
    assert "Hindi" in out and "Telugu" in out and "hi" in out


def test_show_missing_meeting_is_graceful(tmp_path, capsys):
    db = tmp_path / "cli.db"
    assert main(["--db", str(db), "show", "999"]) == 0
    assert "not found" in capsys.readouterr().err
