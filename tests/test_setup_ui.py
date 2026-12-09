import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from cicada.config import Config  # noqa: E402
from cicada.ui.setup import SetupDialog, setup_needed  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_setup_needed_when_speech_model_missing(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: False)
    assert setup_needed(Config()) is True


def test_setup_needed_false_when_everything_present(monkeypatch):
    monkeypatch.setattr("cicada.ui.setup.silero_ready", lambda _path: True)
    monkeypatch.setattr("cicada.ui.setup.whisper_cached", lambda _model: True)
    monkeypatch.setattr("cicada.ollama_manager.find_binary", lambda: True)
    monkeypatch.setattr("cicada.ollama_manager.is_running", lambda *_a, **_k: True)
    monkeypatch.setattr("cicada.ollama_manager.has_model", lambda _cfg: True)
    assert setup_needed(Config()) is False


def test_setup_dialog_starts_without_a_worker(qapp):
    dialog = SetupDialog(Config())
    assert dialog.worker is None
    assert dialog.install_button.text() == "Download and set up"
    assert dialog.close_button.isEnabled()
    dialog.close()
