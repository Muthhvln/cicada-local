"""The meeting pipeline: audio frames in, searchable transcript out.

This is the seam every front-end (CLI, HUD, GTK app) uses. It owns no
UI and no platform code, mirroring Cicada's decoupled-core approach.

    frames -> VADSegmenter -> Transcriber -> Store -> (optional) LLM notes
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

import numpy as np

from .audio import iter_frames, read_audio
from .config import Config
from .llm import LLM, OllamaLLM
from .store import Store
from .stt import Transcriber
from .vad import VADSegmenter, VADFn, make_vad

log = logging.getLogger(__name__)


class MeetingPipeline:
    def __init__(
        self,
        store: Store,
        segmenter: VADSegmenter,
        transcriber: Transcriber,
        llm: LLM | None = None,
        sample_rate: int = 16_000,
        language: str | None = None,
    ) -> None:
        self.store = store
        self.segmenter = segmenter
        self.transcriber = transcriber
        self.llm = llm
        self.sample_rate = sample_rate
        self.language = language
        self.meeting_id: int | None = None
        self._language_seen: str | None = None

    # -- configuration factory ---------------------------------------------
    @classmethod
    def from_config(cls, config: Config, store: Store | None = None) -> "MeetingPipeline":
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
        )
        llm = OllamaLLM(
            config.llm.base_url, config.llm.model, config.llm.api_key, config.llm.timeout_s
        ) if config.llm.enabled else None
        return cls(store, segmenter, transcriber, llm, config.audio.sample_rate, config.stt.language)

    # -- session lifecycle --------------------------------------------------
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
        if not text:
            return ""
        self.store.add_segment(meeting_id, start_s, end_s, text)
        log.debug("[%0.1fs] %s", start_s, text)
        return text

    def end(self, summarize: bool = True, translate_to: str | None = None) -> dict:
        """Flush the segmenter, close the meeting and optionally add notes."""
        meeting_id = self._require_meeting()
        for seg in self.segmenter.flush():
            self._handle_segment(meeting_id, seg.start_s, seg.end_s, seg.audio)
        self.store.end_meeting(meeting_id, self._language_seen)

        notes: dict[str, str] = {}
        if self.llm is not None and summarize:
            transcript = self.store.transcript_text(meeting_id)
            if transcript.strip():
                try:
                    summary = self.llm.summarize(transcript)
                    if summary:
                        self.store.set_note(meeting_id, "summary", summary)
                        notes["summary"] = summary
                    target = translate_to
                    if target:
                        translated = self.llm.translate(transcript, target)
                        if translated:
                            self.store.set_note(meeting_id, "translation", translated)
                            notes["translation"] = translated
                except Exception as exc:  # noqa: BLE001 - notes are best-effort
                    log.warning("LLM notes skipped: %s", exc)

        self.meeting_id = None
        return {"meeting_id": meeting_id, "notes": notes}

    # -- offline helpers ----------------------------------------------------
    def process_frames(self, frames: Iterable[np.ndarray], title: str, source: str = "file") -> int:
        self.begin(title, source)
        for frame in frames:
            self.feed(frame)
        self.end(summarize=False)
        return self.meeting_id or 0

    def process_file(
        self,
        path: str | Path,
        title: str | None = None,
        frame_size: int = 512,
        summarize: bool = True,
        translate_to: str | None = None,
    ) -> dict:
        p = Path(path)
        audio = read_audio(p, self.sample_rate)
        self.begin(title or p.stem, source="file")
        for frame in iter_frames(audio, frame_size):
            self.feed(frame)
        return self.end(summarize=summarize, translate_to=translate_to)


def make_pipeline(config: Config, store: Store | None = None) -> MeetingPipeline:
    """Convenience constructor used by the CLI."""
    return MeetingPipeline.from_config(config, store)
