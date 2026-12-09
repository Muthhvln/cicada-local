"""Desktop HUD application: capture -> pipeline -> floating subtitles."""

from __future__ import annotations

import contextlib
import logging
import signal
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from ..audio import AudioCapture
from ..config import Config
from ..pipeline import FramePump, MeetingPipeline
from ..store import Store
from .hud import HudWindow
from .subtitles import Caption, SubtitleModel

log = logging.getLogger(__name__)


class CaptureWorker(QObject):
    """Runs blocking audio capture off the GUI thread; emits Qt signals."""

    segment = Signal(object)
    failed = Signal(str)
    status = Signal(str)
    finished = Signal()

    def __init__(self, pipeline: MeetingPipeline, capture: AudioCapture) -> None:
        super().__init__()
        self.pipeline = pipeline
        self.capture = capture
        self._stop = threading.Event()
        pipeline.on_segment = self.segment.emit

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        pump = FramePump(self.pipeline)
        try:
            self.status.emit("Loading the speech model…")
            self.pipeline.warmup()
            self.status.emit("Listening…")
            with self.capture:
                for frame in self.capture.frames():
                    if self._stop.is_set():
                        break
                    pump.push(frame)
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            log.exception("capture failed")
            self.failed.emit(str(exc))
        finally:
            pump.close()
            try:
                self.pipeline.end(summarize=True)
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"could not save notes: {exc}")
            self.finished.emit()


def run_hud(
    config: Config,
    title: str = "Live meeting",
    mic: bool = False,
    duration_s: float | None = None,
) -> int:
    """Launch the overlay. Returns a process exit code."""
    from ..pipeline import make_pipeline

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Cicada")

    store = Store(config.db_path())
    pipeline = make_pipeline(config, store)
    pipeline.begin(title, source="live")

    capture = AudioCapture(
        sample_rate=config.audio.sample_rate,
        frame_size=config.audio.frame_size,
        device=config.audio.device,
        loopback=not mic,
    )
    worker = CaptureWorker(pipeline, capture)

    subtitles = SubtitleModel(
        max_lines=config.ui.max_lines,
        line_ttl_s=config.ui.line_ttl_s,
    )
    window = HudWindow(
        max_lines=config.ui.max_lines,
        opacity=config.ui.opacity,
        font_size=config.ui.font_size,
        click_through=config.ui.click_through,
        position=config.ui.position,
    )
    window.set_captions([])
    window.show()
    window.reposition()

    def on_segment(event) -> None:
        subtitles.push_translated(event.source, event.text, event.speaker, event.start_s)
        window.set_captions(subtitles.visible())

    def on_failed(message: str) -> None:
        log.error("%s", message)
        subtitles.clear()
        window.set_captions([])
        window.setWindowTitle(f"Cicada — error: {message}")
        # Never leave the user with a frozen overlay: surface the error, then exit.
        QTimer.singleShot(2500, app.quit)

    def on_status(message: str) -> None:
        window.setWindowTitle(f"Cicada — {message}")

    worker.segment.connect(on_segment)
    worker.failed.connect(on_failed)
    worker.status.connect(on_status)
    worker.finished.connect(app.quit)

    def request_stop(*_args) -> None:
        """Graceful stop from the desktop app's Stop button (SIGTERM).

        The capture loop notices quickly, then flushes the final segment and
        writes notes before the worker's ``finished`` signal quits the app.
        """
        worker.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, request_stop)

    # Expire old captions from the overlay.
    prune = QTimer(window)
    prune.setInterval(500)
    prune.timeout.connect(lambda: window.set_captions(subtitles.visible()))
    prune.start()

    thread = threading.Thread(target=worker.run, name="cicada-capture", daemon=True)
    thread.start()

    if duration_s:
        QTimer.singleShot(int(duration_s * 1000), worker.stop)

    try:
        code = app.exec()
    finally:
        worker.stop()
        thread.join(timeout=30.0)
        if not thread.is_alive():
            store.close()
    return int(code)


def hud_selftest(screenshot_path: str, text: str = "Testing the Cicada overlay") -> int:
    """Headless-friendly render of the HUD, used by tests and CI."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = HudWindow(click_through=False)
    window.set_captions(
        [Caption(text=text, speaker="Speaker 1", start_s=0.0, created_at=0.0, expires_at=1e9)]
    )
    window.resize(980, 170)
    window.show()
    app.processEvents()
    ok = window.grab().save(screenshot_path)
    window.close()
    return 0 if ok else 1
