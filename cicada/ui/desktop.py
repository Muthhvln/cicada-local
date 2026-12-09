"""Desktop application: record, import, browse, search and export meetings.

This is the click-to-run front-end. It stays a thin layer over the same
headless pipeline: capture happens in the HUD subprocess, file transcription
in a worker thread, and all state lives in SQLite.
"""

from __future__ import annotations

import copy
import html
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..config import Config, default_data_dir
from ..export import export_meeting
from ..languages import AUTO_LANGUAGE, LANGUAGE_NAMES, display_names, resolve_code, resolve_name
from ..store import Store


def _ts(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _pretty_time(value: str | None) -> str:
    if not value:
        return ""
    try:
        return datetime.fromisoformat(value).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value


class TranscribeWorker(QThread):
    """Transcribe a file without freezing the interface."""

    succeeded = Signal(int)
    failed = Signal(str)

    def __init__(self, config: Config, path: str, title: str) -> None:
        super().__init__()
        self.config = config
        self.path = path
        self.title = title

    def run(self) -> None:  # pragma: no cover - exercised via the GUI
        from ..pipeline import make_pipeline

        try:
            with Store(self.config.db_path()) as store:
                pipeline = make_pipeline(self.config, store)
                result = pipeline.process_file(
                    self.path,
                    title=self.title,
                    summarize=self.config.llm.enabled,
                    translate_to=self.config.llm.translate_to,
                )
            self.succeeded.emit(int(result["meeting_id"]))
        except Exception as exc:  # noqa: BLE001 - shown in a dialog
            self.failed.emit(str(exc))


class SettingsDialog(QDialog):
    def __init__(self, config: Config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)

        tabs = QTabWidget()
        tabs.addTab(self._speech_tab(), "Speech")
        tabs.addTab(self._notes_tab(), "Notes & translation")
        tabs.addTab(self._overlay_tab(), "Overlay")
        tabs.addTab(self._storage_tab(), "Storage")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    def _speech_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.addItems(["tiny", "base", "small", "medium", "large-v3"])
        self.model.setCurrentText(self.config.stt.model)
        form.addRow("Whisper model", self.model)

        self.language = QComboBox()
        self.language.setEditable(True)
        self.language.setToolTip("Spoken language of the meeting; empty means auto-detect")
        self.language.addItem(AUTO_LANGUAGE)
        for name in display_names():
            self.language.addItem(name)
        self._set_language_combo(self.config.stt.language)
        form.addRow("Spoken language", self.language)

        self.diarize = QCheckBox("Separate speakers (beta, slower)")
        self.diarize.setChecked(self.config.diarize.enabled)
        form.addRow(self.diarize)

        self.loopback = QCheckBox("Record system audio by default (otherwise microphone)")
        self.loopback.setChecked(self.config.audio.loopback)
        form.addRow(self.loopback)
        return page

    def _notes_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.llm_enabled = QCheckBox("Write summaries and translations with a local LLM")
        self.llm_enabled.setChecked(self.config.llm.enabled)
        form.addRow(self.llm_enabled)

        self.llm_url = QLineEdit(self.config.llm.base_url)
        form.addRow("OpenAI-compatible URL", self.llm_url)
        self.llm_model = QLineEdit(self.config.llm.model)
        form.addRow("Model", self.llm_model)
        self.llm_key = QLineEdit(self.config.llm.api_key)
        self.llm_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("API key", self.llm_key)

        self.translate_to = QComboBox()
        self.translate_to.setEditable(True)
        self.translate_to.setToolTip("Translate captions/notes into this language")
        self.translate_to.addItem("No translation (source)")
        for name in display_names():
            self.translate_to.addItem(name)
        self._set_translate_combo(self.config.llm.translate_to)
        form.addRow("Translate into", self.translate_to)

        self.setup_button = QPushButton("Set up Ollama and model automatically…")
        self.setup_button.clicked.connect(self._run_setup)
        form.addRow(self.setup_button)
        return page

    def _run_setup(self) -> None:
        from .setup import SetupDialog

        SetupDialog(self.config, self).exec()

    def _overlay_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.max_lines = QSpinBox()
        self.max_lines.setRange(1, 10)
        self.max_lines.setValue(self.config.ui.max_lines)
        form.addRow("Caption lines", self.max_lines)

        self.line_ttl = QDoubleSpinBox()
        self.line_ttl.setRange(1.0, 60.0)
        self.line_ttl.setSingleStep(0.5)
        self.line_ttl.setValue(self.config.ui.line_ttl_s)
        form.addRow("Seconds per line", self.line_ttl)

        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0.2, 1.0)
        self.opacity.setSingleStep(0.05)
        self.opacity.setValue(self.config.ui.opacity)
        form.addRow("Opacity", self.opacity)

        self.font_size = QSpinBox()
        self.font_size.setRange(10, 64)
        self.font_size.setValue(self.config.ui.font_size)
        form.addRow("Font size", self.font_size)

        self.position = QComboBox()
        self.position.addItems(["bottom", "center", "top"])
        self.position.setCurrentText(self.config.ui.position)
        form.addRow("Position", self.position)

        self.click_through = QCheckBox("Start with click-through enabled")
        self.click_through.setChecked(self.config.ui.click_through)
        form.addRow(self.click_through)
        return page

    def _storage_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.db_path = QLineEdit(str(self.config.db_path()))
        form.addRow("Database", self.db_path)
        note = QLabel(
            "Audio never leaves this machine. Models are cached in "
            f"{default_data_dir() / 'models'}."
        )
        note.setWordWrap(True)
        form.addRow(note)
        return page

    def _save(self) -> None:
        try:
            self.config.stt.language = self._language_value()
        except ValueError as exc:
            QMessageBox.warning(self, "Spoken language", str(exc))
            return
        self.config.stt.model = self.model.currentText().strip() or "base"
        self.config.audio.loopback = self.loopback.isChecked()
        self.config.diarize.enabled = self.diarize.isChecked()

        self.config.llm.enabled = self.llm_enabled.isChecked()
        self.config.llm.base_url = self.llm_url.text().strip()
        self.config.llm.model = self.llm_model.text().strip()
        self.config.llm.api_key = self.llm_key.text().strip()
        self.config.llm.translate_to = self._translate_value()

        self.config.ui.max_lines = self.max_lines.value()
        self.config.ui.line_ttl_s = self.line_ttl.value()
        self.config.ui.opacity = self.opacity.value()
        self.config.ui.font_size = self.font_size.value()
        self.config.ui.position = self.position.currentText()
        self.config.ui.click_through = self.click_through.isChecked()

        self.config.store.path = self.db_path.text().strip() or None
        path = self.config.save()
        QMessageBox.information(self, "Saved", f"Settings written to\n{path}")
        self.accept()

    # -- language helpers ----------------------------------------------------
    def _set_language_combo(self, value: str | None) -> None:
        code = resolve_code(value) if value else None
        text = (LANGUAGE_NAMES.get(code, code) if code else None) or AUTO_LANGUAGE
        idx = self.language.findText(text) if text else 0
        self.language.setCurrentIndex(idx if idx >= 0 else 0)

    def _language_value(self) -> str | None:
        text = self.language.currentText().strip()
        if not text or text == AUTO_LANGUAGE:
            return None
        return resolve_code(text)

    def _set_translate_combo(self, value: str | None) -> None:
        idx = 0 if not value else self.translate_to.findText(value)
        self.translate_to.setCurrentIndex(idx if idx >= 0 else 0)

    def _translate_value(self) -> str | None:
        text = self.translate_to.currentText().strip()
        if not text or text == "No translation (source)":
            return None
        return resolve_name(text)


class MainWindow(QMainWindow):
    def __init__(self, config: Config) -> None:
        super().__init__()
        self.config = config
        self.store = Store(config.db_path())
        self.current_id: int | None = None
        self._proc: QProcess | None = None
        self._worker: TranscribeWorker | None = None

        self.setWindowTitle("Cicada Local")
        self.resize(1180, 760)
        self._build_ui()
        self._build_toolbar()
        self.refresh()
        self.statusBar().showMessage("Ready — local and offline")
        self._setup_offered = False
        QTimer.singleShot(600, self.offer_setup)

    # -- construction -------------------------------------------------------
    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(10, 10, 6, 10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search every meeting…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._on_search)
        left_layout.addWidget(self.search)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.setWordWrap(True)
        self.list.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSpacing(2)
        self.list.itemSelectionChanged.connect(self._on_select)
        left_layout.addWidget(self.list, 1)

        self.record_button = QPushButton("●  Record live captions")
        self.record_button.setMinimumHeight(38)
        self.record_button.clicked.connect(self.toggle_recording)
        left_layout.addWidget(self.record_button)
        splitter.addWidget(left)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 10, 10, 10)
        self.title_label = QLabel("Select a meeting")
        self.title_label.setStyleSheet("font-size: 20px; font-weight: 600;")
        self.meta_label = QLabel("")
        self.meta_label.setStyleSheet("color: #8b93a7;")
        right_layout.addWidget(self.title_label)
        right_layout.addWidget(self.meta_label)

        self.tabs = QTabWidget()
        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(False)
        self.notes = QTextBrowser()
        self.tabs.addTab(self.transcript, "Transcript")
        self.tabs.addTab(self.notes, "Notes")
        right_layout.addWidget(self.tabs, 1)
        splitter.addWidget(right)

        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        splitter.setSizes([340, 840])
        self.setCentralWidget(splitter)

    def _build_toolbar(self) -> None:
        bar = self.addToolBar("Main")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

        def action(text: str, slot, shortcut: str | None = None, icon: str | None = None):
            act = QAction(text, self)
            if icon:
                act.setIcon(QIcon.fromTheme(icon))
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            bar.addAction(act)
            return act

        action("Import file…", self.import_file, "Ctrl+O", "document-open")
        self.export_action = action("Export…", self.export_current, "Ctrl+E", "document-save-as")
        bar.addSeparator()
        action("Set up models…", self.open_setup, None, "system-software-install")
        action("Refresh", self.refresh, "F5", "view-refresh")
        action("Settings", self.open_settings, "Ctrl+,", "preferences-system")
        self.export_action.setEnabled(False)

    # -- meeting list -------------------------------------------------------
    def refresh(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._show_meetings()

    def _show_meetings(self) -> None:
        self.list.clear()
        for row in self.store.list_meetings(limit=200):
            stamp = _pretty_time(row.get("started_at"))
            text = f"#{row['id']}  {stamp}\n{row['title']}  ·  {row['segment_count']} segments"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, row["id"])
            self.list.addItem(item)
        if self.list.count() == 0:
            self.list.addItem("No meetings yet — record or import one.")

    def _on_search(self, text: str) -> None:
        query = text.strip()
        if not query:
            self._show_meetings()
            return
        hits = self.store.search(query, limit=100)
        self.list.clear()
        if not hits:
            self.list.addItem("No matches.")
            return
        for hit in hits:
            text = (
                f"#{hit.segment.meeting_id}  [{_ts(hit.segment.start_s)}]  "
                f"{hit.meeting_title}\n{hit.snippet}"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, hit.segment.meeting_id)
            self.list.addItem(item)

    def _on_select(self) -> None:
        items = self.list.selectedItems()
        if not items:
            return
        meeting_id = items[0].data(Qt.ItemDataRole.UserRole)
        if meeting_id is None:
            return
        self.load_meeting(int(meeting_id))

    # -- rendering ----------------------------------------------------------
    def load_meeting(self, meeting_id: int) -> None:
        meeting = self.store.get_meeting(meeting_id)
        if meeting is None:
            return
        self.current_id = meeting_id
        self.export_action.setEnabled(True)
        self.title_label.setText(meeting["title"])
        segments = self.store.segments(meeting_id)
        meta = [
            _pretty_time(meeting.get("started_at")),
            f"{len(segments)} segments",
            f"source: {meeting.get('source', '?')}",
        ]
        if meeting.get("language"):
            meta.append(f"language: {meeting['language']}")
        self.meta_label.setText("   •   ".join(meta))

        parts = ['<div style="line-height: 150%;">']
        for seg in segments:
            who = (
                f'<b style="color:#d9a441">{html.escape(seg.speaker)}</b>: '
                if seg.speaker
                else ""
            )
            parts.append(
                f'<p style="margin:0 0 8px 0">'
                f'<span style="color:#8b93a7">[{_ts(seg.start_s)}]</span> '
                f"{who}{html.escape(seg.text)}</p>"
            )
        if not segments:
            parts.append("<p><i>No speech was detected in this meeting.</i></p>")
        parts.append("</div>")
        self.transcript.setHtml("".join(parts))

        notes = []
        summary = self.store.get_note(meeting_id, "summary")
        if summary:
            notes.append(summary)
        translation = self.store.get_note(meeting_id, "translation")
        if translation:
            notes.append(f"### Translation\n\n{translation}")
        if notes:
            self.notes.setMarkdown("\n\n".join(notes))
        else:
            self.notes.setHtml(
                "<p><i>No notes yet. Notes are generated when Ollama is available.</i></p>"
            )

    # -- actions ------------------------------------------------------------
    def _cli_command(self, args: list[str]) -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, *args]
        return [sys.executable, "-m", "cicada", *args]

    def _is_recording(self) -> bool:
        return (
            self._proc is not None
            and self._proc.state() != QProcess.ProcessState.NotRunning
        )

    def toggle_recording(self) -> None:
        """Start live captions, or stop them when a recording is running."""
        if self._is_recording():
            self.stop_recording()
        else:
            self.record_live()

    def stop_recording(self) -> None:
        """Ask the overlay process to shut down and save the meeting."""
        if not self._is_recording():
            return
        assert self._proc is not None
        self.record_button.setEnabled(False)
        self.record_button.setText("Saving meeting…")
        self.statusBar().showMessage("Stopping live captions and saving notes…")
        # SIGTERM is handled by the overlay: it flushes the last audio, writes
        # notes, then exits. Give it time, but never hang the desktop app.
        self._proc.terminate()
        QTimer.singleShot(60_000, self._force_stop)

    def _force_stop(self) -> None:
        if self._is_recording():
            assert self._proc is not None
            self._proc.kill()

    def record_live(self) -> None:
        if self._is_recording():
            QMessageBox.information(self, "Recording", "Live captions are already running.")
            return
        default = f"Meeting {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        title, ok = QInputDialog.getText(self, "Live captions", "Meeting title:", text=default)
        if not ok or not title.strip():
            return

        args = ["hud", "--title", title.strip(), "--model", self.config.stt.model]
        if self.config.stt.language:
            args += ["--language", self.config.stt.language]
        if self.config.llm.translate_to:
            args += ["--translate", self.config.llm.translate_to]
        if not self.config.audio.loopback:
            args.append("--mic")

        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
        self._proc.finished.connect(self._on_recording_finished)
        self._proc.start(self._cli_command(args)[0], self._cli_command(args)[1:])
        if not self._proc.waitForStarted(5000):
            QMessageBox.critical(self, "Recording", "Could not start the overlay.")
            self._proc = None
            return
        self.record_button.setEnabled(True)
        self.record_button.setText("■  Stop recording")
        self.record_button.setToolTip("Stop the overlay and save this meeting")
        self.statusBar().showMessage("Live captions running — press Stop when you are done")

    def _on_recording_finished(self, *_args) -> None:
        self._proc = None
        self.record_button.setEnabled(True)
        self.record_button.setText("●  Record live captions")
        self.record_button.setToolTip("")
        self.statusBar().showMessage("Meeting saved")
        self.refresh()

    def import_file(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "Busy", "A transcription is already running.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Transcribe an audio or video file",
            "",
            "Media (*.wav *.mp3 *.m4a *.flac *.ogg *.opus *.mp4 *.mkv *.webm);;All files (*)",
        )
        if not path:
            return
        title, ok = QInputDialog.getText(
            self, "Transcribe", "Meeting title:", text=Path(path).stem
        )
        if not ok or not title.strip():
            return

        self.statusBar().showMessage(f"Transcribing {Path(path).name} … (this can take a while)")
        self.record_button.setEnabled(False)
        self._worker = TranscribeWorker(copy.deepcopy(self.config), path, title.strip())
        self._worker.succeeded.connect(self._on_transcribed)
        self._worker.failed.connect(self._on_transcribe_failed)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()

    def _on_transcribed(self, meeting_id: int) -> None:
        self.record_button.setEnabled(True)
        self.statusBar().showMessage("Transcription complete")
        self.refresh()
        self.load_meeting(meeting_id)

    def _on_transcribe_failed(self, message: str) -> None:
        self.record_button.setEnabled(True)
        self.statusBar().showMessage("Transcription failed")
        QMessageBox.critical(self, "Transcription failed", message)

    def export_current(self) -> None:
        if self.current_id is None:
            return
        path, selected = QFileDialog.getSaveFileName(
            self, "Export meeting", f"meeting-{self.current_id}.md",
            "Markdown (*.md);;Subtitles (*.srt);;JSON (*.json)",
        )
        if not path:
            return
        fmt = "md"
        if selected.startswith("Subtitles") or path.lower().endswith(".srt"):
            fmt = "srt"
        elif selected.startswith("JSON") or path.lower().endswith(".json"):
            fmt = "json"
        try:
            out = export_meeting(self.store, self.current_id, fmt=fmt, out=Path(path))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Export failed", str(exc))
            return
        self.statusBar().showMessage(f"Exported {out}")

    def offer_setup(self) -> None:
        """Prompt once per launch when models are missing."""
        if self._setup_offered:
            return
        from .setup import setup_needed

        if setup_needed(self.config):
            self._setup_offered = True
            self.open_setup()

    def open_setup(self) -> None:
        from .setup import SetupDialog

        dialog = SetupDialog(self.config, self)
        dialog.exec()
        self.statusBar().showMessage("Setup closed — models are kept for next time")

    def open_settings(self) -> None:
        old_db = str(self.config.db_path())
        dialog = SettingsDialog(self.config, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if str(self.config.db_path()) != old_db:
            self.store.close()
            self.store = Store(self.config.db_path())
        self.current_id = None
        self.title_label.setText("Select a meeting")
        self.meta_label.setText("")
        self.transcript.clear()
        self.notes.clear()
        self.export_action.setEnabled(False)
        self.refresh()
        self.statusBar().showMessage("Settings saved — new options apply to the next run")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self._is_recording():
            assert self._proc is not None
            self._proc.terminate()
            self._proc.waitForFinished(3000)
        if self._worker is not None and self._worker.isRunning():
            self._worker.wait(3000)
        self.store.close()
        super().closeEvent(event)


def run_app(config: Config) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Cicada Local")
    app.setDesktopFileName("cicada")
    icon = Path(__file__).with_name("icon.svg")
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    window = MainWindow(config)
    window.show()
    return int(app.exec())
