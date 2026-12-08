"""Speech-to-text adapters.

Default is :class:`FasterWhisperTranscriber` (MIT), which runs the
CTranslate2 Whisper implementation locally:

* CPU: ``compute_type="int8"``
* NVIDIA GPU: ``compute_type="float16"``
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None = None


class Transcriber(Protocol):
    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription: ...


class NullTranscriber:
    """No-op transcriber used when STT is disabled (e.g. unit tests)."""

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription:
        return Transcription(text="", language=language)


def _resolve_device(device: str, compute_type: str) -> tuple[str, str]:
    if device != "auto":
        return device, ("int8" if compute_type == "auto" else compute_type)
    try:  # pragma: no cover - hardware dependent
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", ("float16" if compute_type == "auto" else compute_type)
    except Exception:  # noqa: BLE001 - probe only
        pass
    return "cpu", ("int8" if compute_type == "auto" else compute_type)


class FasterWhisperTranscriber:
    """Lazy wrapper around :class:`faster_whisper.WhisperModel`."""

    def __init__(
        self,
        model: str = "base",
        device: str = "auto",
        compute_type: str = "auto",
        beam_size: int = 1,
        download_root: str | None = None,
    ) -> None:
        self.model_name = model
        self.device, self.compute_type = _resolve_device(device, compute_type)
        self.beam_size = beam_size
        self.download_root = download_root
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            log.info("loading faster-whisper %s on %s (%s)", self.model_name, self.device, self.compute_type)
            self._model = WhisperModel(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
                download_root=self.download_root,
            )
        return self._model

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription:
        if audio.size == 0:
            return Transcription(text="", language=language)
        model = self._load()
        segments, info = model.transcribe(
            np.asarray(audio, dtype=np.float32),
            language=language,
            beam_size=self.beam_size,
            vad_filter=False,  # we already segmented with Silero
            condition_on_previous_text=False,
        )
        text = " ".join(seg.text.strip() for seg in segments).strip()
        return Transcription(text=text, language=getattr(info, "language", language))


def make_transcriber(
    engine: str,
    model: str,
    device: str = "auto",
    compute_type: str = "auto",
    beam_size: int = 1,
    download_root: str | None = None,
) -> Transcriber:
    if engine == "null":
        return NullTranscriber()
    if engine == "faster-whisper":
        return FasterWhisperTranscriber(
            model=model,
            device=device,
            compute_type=compute_type,
            beam_size=beam_size,
            download_root=download_root,
        )
    raise ValueError(f"unknown STT engine: {engine!r}")


class EchoTranscriber:
    """Deterministic test double: maps a known tone to a fixed phrase."""

    def __init__(self, phrase: str = "hello world") -> None:
        self.phrase = phrase
        self.calls = 0

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription:
        self.calls += 1
        return Transcription(text=self.phrase if audio.size else "", language=language)
