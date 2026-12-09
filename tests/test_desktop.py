import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from cicada.config import Config  # noqa: E402
from cicada.store import Store  # noqa: E402
from cicada.ui.desktop import MainWindow, SettingsDialog  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def meeting(tmp_path):
    cfg = Config()
    cfg.store.path = str(tmp_path / "desktop.db")
    with Store(cfg.db_path()) as store:
        mid = store.create_meeting("Board meeting", source="file")
        store.add_segment(mid, 0.0, 3.0, "the budget is approved")
        store.add_segment(mid, 3.0, 6.0, "ship it on Friday", speaker="Speaker 2")
        store.end_meeting(mid, language="en")
        store.set_note(mid, "summary", "## Summary\n- budget approved")
    return cfg, mid


def test_window_lists_and_renders_a_meeting(qapp, meeting):
    cfg, mid = meeting
    window = MainWindow(cfg)
    assert window.list.count() == 1
    window.load_meeting(mid)
    assert window.title_label.text() == "Board meeting"
    assert "budget is approved" in window.transcript.toPlainText()
    assert "budget approved" in window.notes.toPlainText()
    assert "## Summary" not in window.notes.toPlainText()
    assert window.export_action.isEnabled()
    window.close()


def test_search_narrows_to_hits(qapp, meeting):
    cfg, mid = meeting
    window = MainWindow(cfg)
    window.search.setText("budget")
    assert window.list.count() == 1
    assert window.list.item(0).data(Qt.ItemDataRole.UserRole) == mid
    window.search.setText("nothing-matches-this")
    assert "No matches" in window.list.item(0).text()
    window.close()


def test_settings_roundtrip_writes_config(qapp, meeting, monkeypatch, tmp_path):
    cfg, _ = meeting
    monkeypatch.setenv("CICADA_DATA_DIR", str(tmp_path / "config-home"))
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    dialog = SettingsDialog(cfg)
    dialog.model.setCurrentText("small")
    dialog.language.setCurrentText("Hindi")
    dialog.translate_to.setCurrentText("English")
    dialog._save()

    assert cfg.stt.model == "small"
    assert cfg.stt.language == "hi"
    assert cfg.llm.translate_to == "English"
    saved = (tmp_path / "config-home" / "cicada.toml").read_text(encoding="utf-8")
    assert 'model = "small"' in saved
    assert 'language = "hi"' in saved
    assert "translate_to = \"English\"" in saved
