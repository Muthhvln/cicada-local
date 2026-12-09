"""The meeting pipeline: audio frames in, searchable transcript out.

This is the seam every front-end (CLI, HUD, GTK app) uses. It owns no
UI and no platform code, mirroring Cicada's decoupled-core approach.

    frames -> VADSegmenter -> Transcriber -> Store -> (optional) LLM notes
"""

from __future__ import annotations

import contextlib
import logging
import queue
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .audio import iter_frames, read_audio
from .config import Config
from .diarize import Diarizer, NullDiarizer, make_diarizer
from .llm import LLM, ManagedOllamaLLM
from .store import Store
from .stt import Transcriber
from .vad import VADFn, VADSegmenter, make_vad

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SegmentEvent:
    """One finished caption; emitted to any front-end (HUD, tray, socket)."""

    text: str
    start_s: float
    end_s: float
    speaker: str | None = None
    meeting_id: int | None = None
    # Original (source-language) text when a caption was translated; kept
    # alongside the caption so UIs can show both.
    source: str = ""


class MeetingPipeline:
    def __init__(
        self,
        store: Store,
        segmenter: VADSegmenter,
        transcriber: Transcriber,
        llm: LLM | None = None,
        sample_rate: int = 16_000,
        language: str | None = None,
        translated_to: str | None = None,
        diarizer: Diarizer | None = None,
        on_segment: Callable[[SegmentEvent], None] | None = None,
    ) -> None:
        self.store = store
        self.segmenter = segmenter
        self.transcriber = transcriber
        self.llm = llm
        self.sample_rate = sample_rate
        self.language = language
        # When set, every finished caption is also translated for the UI.
        # The stored transcript stays in the source language.
        self.translated_to = translated_to
        self._translation_warned = False
        self.diarizer: Diarizer = diarizer or NullDiarizer()
        self.on_segment = on_segment
        self.meeting_id: int | None = None
        self._language_seen: str | None = None

    # -- configuration factory ---------------------------------------------
    @classmethod
    def from_config(cls, config: Config, store: Store | None = None) -> MeetingPipeline:
        from .stt import make_transcriber

        store = store or Store(config.db_path())
        vad: VADFn = make_vad(config.vad.engine, config.vad_model_path(), config.audio.sample_rate)
        segmenter = VADSegmenter(
            vad,
            sample_rate=config.audio.sample_rate,
            threshold=config.vad.threshold,
            min_speech_ms=config.vad.min_speech_ms,
            min_silence_ms=config.vad.min_silence_ms,
            speech_pad_ms=config.vad.speech_pad_ms,
        )
        transcriber = make_transcriber(
            config.stt.engine,
            config.stt.model,
            config.stt.device,
            config.stt.compute_type,
            config.stt.beam_size,
            filter_hallucinations=config.stt.filter_hallucinations,
            no_speech_threshold=config.stt.no_speech_threshold,
            log_prob_threshold=config.stt.log_prob_threshold,
            compression_ratio_threshold=config.stt.compression_ratio_threshold,
        )
        llm = ManagedOllamaLLM(config) if config.llm.enabled else None
        if config.llm.translate_to and llm is None:
            log.warning(
                "translation requested (%s) but [llm] enabled=false; captions stay in the source language",
                config.llm.translate_to,
            )
        diarizer = make_diarizer(
            config.diarize.enabled,
            threshold=config.diarize.threshold,
            max_speakers=config.diarize.max_speakers,
            min_segment_s=config.diarize.min_segment_s,
            sample_rate=config.audio.sample_rate,
        )
        return cls(
            store,
            segmenter,
            transcriber,
            llm,
            config.audio.sample_rate,
            config.stt.language,
            translated_to=config.llm.translate_to,
            diarizer=diarizer,
        )

    # -- session lifecycle --------------------------------------------------
    def warmup(self) -> None:
        """Load the speech model before the first segment arrives."""
        warm = getattr(self.transcriber, "warmup", None)
        if warm is not None:
            warm()

    def begin(self, title: str, source: str = "live") -> int:
        self.meeting_id = self.store.create_meeting(title, source)
        log.info("meeting #%d started: %s", self.meeting_id, title)
        return self.meeting_id

    def _require_meeting(self) -> int:
        if self.meeting_id is None:
            raise RuntimeError("call begin() before feeding audio")
        return self.meeting_id

    def feed(self, frame: np.ndarray) -> list[str]:
        """Feed one audio frame; returns texts of segments completed now."""
        meeting_id = self._require_meeting()
        texts: list[str] = []
        for seg in self.segmenter.push(frame):
            text = self._handle_segment(meeting_id, seg.start_s, seg.end_s, seg.audio)
            if text:
                texts.append(text)
        return texts

    def _handle_segment(self, meeting_id: int, start_s: float, end_s: float, audio: np.ndarray) -> str:
        result = self.transcriber.transcribe(audio, self.language)
        text = result.text.strip()
        if result.language:
            self._language_seen = result.language
            if self.language is None:
                # Pin the auto-detected language: detecting it for every
                # segment is both slow and inconsistent.
                self.language = result.language
                log.info("language detected: %s (pinned for this meeting)", self.language)
        if not text:
            return ""
        speaker = self.diarizer.assign(audio)
        self.store.add_segment(meeting_id, start_s, end_s, text, speaker=speaker)
        log.debug("[%0.1fs]%s %s", start_s, f" {speaker}:" if speaker else "", text)

        caption = text
        source_text = text
        if self.translated_to and self.llm is not None:
            caption = self._translate_for_caption(text)

        if self.on_segment is not None:
            event = SegmentEvent(caption, start_s, end_s, speaker, meeting_id, source=source_text)
            try:
                self.on_segment(event)
            except Exception:  # noqa: BLE001 - a broken front-end must not stop capture
                log.exception("segment callback failed")
        return text

    def _translate_for_caption(self, text: str) -> str:
        """Best-effort per-segment translation for live captions.

        Keeps the original transcript in storage; only the caption shown in
        the UI is translated. If the local model is down we keep the source
        text rather than dropping the caption.
        """
        try:
            translated = self.llm.translate(text, self.translated_to)
        except Exception as exc:  # noqa: BLE001 - captions must keep flowing
            if not self._translation_warned:
                log.warning("translation unavailable (%s); showing source captions", exc)
                log.warning("start Ollama and `ollama pull qwen2.5:3b` to enable translation")
                self._translation_warned = True
            else:
                log.debug("caption translation failed: %s", exc)
            return text
        return translated.strip() or text

    def end(self, summarize: bool = True, translate_to: str | None = None) -> dict:
        """Flush the segmenter, close the meeting and optionally add notes."""
        meeting_id = self._require_meeting()
        for seg in self.segmenter.flush():
            self._handle_segment(meeting_id, seg.start_s, seg.end_s, seg.audio)
        self.store.end_meeting(meeting_id, self._language_seen)

        notes: dict[str, str] = {}
        # A file/record run passes the target explicitly; live caption runs
        # only need the final note when notes were requested too.
        target = translate_to or (self.translated_to if summarize else None)
        if self.llm is not None and (summarize or target):
            transcript = self.store.transcript_text(meeting_id)
            if transcript.strip():
                try:
                    if summarize:
                        summary = self.llm.summarize(transcript)
                        if summary:
                            self.store.set_note(meeting_id, "summary", summary)
                            notes["summary"] = summary
                    if target:
                        translated = self.llm.translate(transcript, target)
                        if translated:
                            self.store.set_note(meeting_id, "translation", translated)
                            notes["translation"] = translated
                except Exception as exc:  # noqa: BLE001 - notes are best-effort
                    log.info("notes skipped (LLM unavailable): %s", exc)
                    log.info("hint: start Ollama and `ollama pull qwen2.5:3b`, or set [llm] enabled=false")

        self.meeting_id = None
        return {"meeting_id": meeting_id, "notes": notes}

    # -- offline helpers ----------------------------------------------------
    def process_frames(self, frames: Iterable[np.ndarray], title: str, source: str = "file") -> int:
        meeting_id = self.begin(title, source)
        for frame in frames:
            self.feed(frame)
        self.end(summarize=False)
        return meeting_id

    def process_file(
        self,
        path: str | Path,
        title: str | None = None,
        frame_size: int = 512,
        summarize: bool = True,
        translate_to: str | None = None,
        on_progress: Callable[[float], None] | None = None,
    ) -> dict:
        p = Path(path)
        audio = read_audio(p, self.sample_rate)
        self.begin(title or p.stem, source="file")

        # Detect once on the whole recording instead of on every segment.
        if self.language is None:
            detect = getattr(self.transcriber, "detect_language", None)
            if detect is not None:
                code = detect(audio)
                if code:
                    self.language = code
                    self._language_seen = code
                    log.info("language detected: %s", code)

        total = max(1, len(audio))
        done = 0
        last_report = 0.0
        import time

        # File transcription translates once at the end. Translating every
        # caption would make imports several times slower for no benefit.
        live_target = self.translated_to
        self.translated_to = None
        try:
            for frame in iter_frames(audio, frame_size):
                self.feed(frame)
                done += len(frame)
                if on_progress is not None:
                    now = time.monotonic()
                    if now - last_report >= 0.4 or done >= total:
                        last_report = now
                        on_progress(min(1.0, done / total))
        finally:
            self.translated_to = live_target
        return self.end(summarize=summarize, translate_to=translate_to)


class FramePump:
    """Decouple audio capture from transcription.

    ``pipeline.feed`` blocks for the duration of a Whisper call. If the
    capture loop called it directly, the OS would drop audio while the
    model works. The pump keeps a bounded backlog on a worker thread:
    capture stays real-time, and if inference falls behind we drop the
    oldest frames rather than silently losing the newest speech.
    """

    _STOP = object()

    def __init__(self, pipeline: MeetingPipeline, max_frames: int = 512) -> None:
        self.pipeline = pipeline
        self.dropped = 0
        self._queue: queue.Queue = queue.Queue(maxsize=max_frames)
        self._thread = threading.Thread(target=self._run, name="cicada-transcribe", daemon=True)
        self._thread.start()

    def push(self, frame: np.ndarray) -> None:
        try:
            self._queue.put_nowait(frame)
        except queue.Full:
            with contextlib.suppress(queue.Empty):  # race with consumer
                self._queue.get_nowait()
            with contextlib.suppress(queue.Full):
                self._queue.put_nowait(frame)
            self.dropped += 1

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is self._STOP:
                self._queue.task_done()
                return
            try:
                self.pipeline.feed(item)
            except Exception:  # noqa: BLE001 - never kill the capture pipeline
                log.exception("frame processing failed")
            finally:
                self._queue.task_done()

    def close(self, timeout: float = 30.0) -> None:
        """Drain remaining frames, then stop the worker."""
        self._queue.put(self._STOP)
        self._thread.join(timeout=timeout)


def make_pipeline(config: Config, store: Store | None = None) -> MeetingPipeline:
    """Convenience constructor used by the CLI."""
    return MeetingPipeline.from_config(config, store)
