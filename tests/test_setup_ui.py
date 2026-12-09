import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from cicada.config import Config  # noqa: E402
from cicada.ui.setup import (
    SetupDialog,
    mark_setup_complete,
    setup_complete,
    setup_needed,
)  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_setup_needed_when_speech_model_missing(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: False)
    assert setup_needed(Config()) is True


def test_setup_needed_false_when_everything_present(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: True)
    monkeypatch.setattr("cicada.ui.setup.whisper_cached", lambda _model: True)
    monkeypatch.setattr("cicada.ui.setup.setup_complete", lambda: True)
    monkeypatch.setattr("cicada.ollama_manager.find_binary", lambda: None)
    monkeypatch.setattr("cicada.ollama_manager.is_running", lambda *_a, **_k: False)
    monkeypatch.setattr("cicada.ollama_manager.has_model", lambda _cfg: False)
    assert setup_needed(Config()) is False


def test_setup_dialog_does_not_reappear_when_ollama_is_stopped(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: True)
    monkeypatch.setattr("cicada.ui.setup.whisper_cached", lambda _model: True)
    monkeypatch.setattr("cicada.ui.setup.setup_complete", lambda: True)
    monkeypatch.setattr("cicada.ollama_manager.find_binary", lambda: None)
    assert setup_needed(Config()) is False


def test_setup_offer_when_ollama_never_installed(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: True)
    monkeypatch.setattr("cicada.ui.setup.whisper_cached", lambda _model: True)
    monkeypatch.setattr("cicada.ui.setup.setup_complete", lambda: False)
    monkeypatch.setattr("cicada.ollama_manager.find_binary", lambda: None)
    assert setup_needed(Config()) is True


def test_setup_marker_persists(tmp_path, monkeypatch):
    marker = tmp_path / "setup-complete"
    monkeypatch.setattr("cicada.ui.setup._setup_marker", lambda: marker)
    assert not setup_complete()
    mark_setup_complete()
    assert marker.read_text(encoding="utf-8").strip() == "ok"
    assert setup_complete()


def test_setup_dialog_starts_without_a_worker(qapp):
    dialog = SetupDialog(Config())
    assert dialog.worker is None
    assert dialog.install_button.text() == "Download and set up"
    assert dialog.close_button.isEnabled()
    dialog.close()
