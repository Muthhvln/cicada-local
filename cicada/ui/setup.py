"""First-run setup inside the desktop app — no terminal required.

Downloads the speech detector, the chosen Whisper model, Ollama and the
configured notes model with visible progress. Everything is optional: users
can close the dialog and Cicada still transcribes (Silero falls back to the
energy VAD, Whisper downloads on first use).
"""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import Config, default_data_dir
from ..models import download_silero, prefetch_whisper, silero_ready, whisper_cached


def _setup_marker():
    return default_data_dir() / "setup-complete"


def setup_complete() -> bool:
    """Whether the in-app setup finished successfully before."""
    return _setup_marker().is_file()


def mark_setup_complete() -> None:
    marker = _setup_marker()
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("ok\n", encoding="utf-8")
    except OSError:
        pass  # a read-only data dir must not break a successful setup


def setup_needed(cfg: Config) -> bool:
    """Cheap check used to offer setup on first launch.

    Only the speech assets are hard requirements. The assistant stack is
    prepared lazily on first use, so a stopped Ollama server or a model that
    was moved must not make the first-run dialog reappear on every launch.
    """
    from ..ollama_manager import find_binary, is_local_endpoint

    if not silero_ready(cfg.vad_model_path()):
        return True
    if not whisper_cached(cfg.stt.model):
        return True
    if setup_complete():
        return False
    # Never installed Ollama at all: offer the one-click download once.
    return cfg.llm.enabled and is_local_endpoint(cfg) and find_binary() is None


class SetupWorker(QThread):
    """Download everything the app needs, off the UI thread."""

    step = Signal(str)
    progress = Signal(int, int)  # bytes done, total (0 total = unknown)
    log = Signal(str)
    done = Signal(bool, str)

    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self.cfg = cfg

    def run(self) -> None:  # pragma: no cover - exercised via the GUI
        from ..ollama_manager import (
            download_ollama,
            find_binary,
            has_model,
            is_local_endpoint,
            is_running,
            pull_model,
            start_server,
        )

        try:
            cfg = self.cfg
            if not silero_ready(cfg.vad_model_path()):
                self.step.emit("Downloading the speech detector…")
                path = download_silero(cfg.vad_model_path().parent)
                self.log.emit(f"✓ Speech detector ready ({path})")
            else:
                self.log.emit("✓ Speech detector already installed")

            if not whisper_cached(cfg.stt.model):
                self.step.emit(f"Downloading Whisper “{cfg.stt.model}” — the largest step…")
                self.progress.emit(0, 0)
                prefetch_whisper(cfg.stt.model)
                self.log.emit(f"✓ Whisper “{cfg.stt.model}” ready")
            else:
                self.log.emit(f"✓ Whisper “{cfg.stt.model}” already installed")

            if not cfg.llm.enabled:
                self.log.emit("Notes and translation are turned off in Settings")
            elif not is_local_endpoint(cfg):
                self.log.emit("Using the external LLM endpoint configured in Settings")
            else:
                if find_binary() is None:
                    self.step.emit("Downloading Ollama (about 1 GB)…")
                    binary = download_ollama(self.progress.emit)
                    self.log.emit(f"✓ Ollama installed ({binary})")
                else:
                    self.log.emit("✓ Ollama already installed")

                if not is_running(cfg):
                    self.step.emit("Starting Ollama…")
                    start_server(cfg)
                self.log.emit("✓ Ollama is running")

                if has_model(cfg):
                    self.log.emit(f"✓ Model “{cfg.llm.model}” already downloaded")
                else:
                    self.step.emit(f"Downloading model “{cfg.llm.model}” (about 2 GB)…")
                    self.progress.emit(0, 0)
                    pull_model(cfg, self.progress.emit)
                    self.log.emit(f"✓ Model “{cfg.llm.model}” ready")

            self.done.emit(True, "Everything is ready.")
            mark_setup_complete()
        except Exception as exc:  # noqa: BLE001 - shown in the dialog
            self.log.emit(f"✗ {exc}")
            self.done.emit(False, str(exc))


class SetupDialog(QDialog):
    def __init__(self, cfg: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.worker: SetupWorker | None = None
        self.setWindowTitle("Set up Cicada Local")
        self.setMinimumWidth(620)

        title = QLabel("One-time download, then everything runs offline")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        intro = QLabel(
            "Cicada can fetch the speech model, Ollama and the local AI model for you. "
            "Nothing is uploaded; models are stored in your Cicada data folder and can "
            "be used by any meeting afterwards."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #6b7280;")

        self.status = QLabel("Ready to download.")
        self.status.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(140)
        self.log.setStyleSheet("font-family: monospace;")

        self.buttons = QDialogButtonBox()
        self.install_button = QPushButton("Download and set up")
        self.install_button.setDefault(True)
        self.install_button.clicked.connect(self.start)
        self.close_button = self.buttons.addButton(
            "Close", QDialogButtonBox.ButtonRole.RejectRole
        )
        self.close_button.clicked.connect(self.reject)
        self.buttons.addButton(
            self.install_button, QDialogButtonBox.ButtonRole.AcceptRole
        )

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addSpacing(6)
        layout.addWidget(self.status)
        layout.addWidget(self.bar)
        layout.addWidget(self.log, 1)
        layout.addWidget(self.buttons)
        self.install_button.setFocus()

    # -- actions -----------------------------------------------------------
    def start(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        self.install_button.setEnabled(False)
        self.install_button.setText("Installing…")
        self.close_button.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.status.setText("Preparing…")
        self.log.clear()

        self.worker = SetupWorker(self.cfg)
        self.worker.step.connect(self.status.setText)
        self.worker.progress.connect(self._on_progress)
        self.worker.log.connect(self._append)
        self.worker.done.connect(self._on_done)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        if total <= 0:
            self.bar.setRange(0, 0)
            return
        self.bar.setRange(0, 100)
        self.bar.setValue(min(100, int(done * 100 / total)))
        if done > 0:
            self.bar.setFormat(f"{done / 1e6:.0f} / {total / 1e6:.0f} MB")

    def _append(self, line: str) -> None:
        self.log.appendPlainText(line)

    def _on_done(self, ok: bool, message: str) -> None:
        self.bar.hide()
        self.close_button.setEnabled(True)
        self.install_button.setEnabled(True)
        self.install_button.setText("Retry" if not ok else "Download and set up")
        if ok:
            self.status.setText("✓ Everything is ready — you can close this window.")
            self.install_button.hide()
        else:
            self.status.setText(f"Setup failed: {message}")

    def _on_worker_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None

    def reject(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return  # don't leave signals pointing at a deleted dialog
        super().reject()
