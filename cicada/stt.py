"""Speech-to-text adapters.

Default is :class:`FasterWhisperTranscriber` (MIT), which runs the
CTranslate2 Whisper implementation locally:

* CPU: ``compute_type="int8"``
* NVIDIA GPU: ``compute_type="float16"``
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from .languages import resolve_code

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str | None = None


class Transcriber(Protocol):
    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription: ...

    def detect_language(self, audio: np.ndarray) -> str | None: ...

    def warmup(self) -> None: ...


class NullTranscriber:
    """No-op transcriber used when STT is disabled (e.g. unit tests)."""

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription:
        return Transcription(text="", language=language)

    def detect_language(self, audio: np.ndarray) -> str | None:
        return None

    def warmup(self) -> None:
        return None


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
        filter_hallucinations: bool = True,
        no_speech_threshold: float = 0.6,
        log_prob_threshold: float = -1.0,
        compression_ratio_threshold: float = 2.4,
    ) -> None:
        self.model_name = model
        self.device, self.compute_type = _resolve_device(device, compute_type)
        self.beam_size = beam_size
        self.download_root = download_root
        self.filter_hallucinations = filter_hallucinations
        self.no_speech_threshold = no_speech_threshold
        self.log_prob_threshold = log_prob_threshold
        self.compression_ratio_threshold = compression_ratio_threshold
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            def build(device: str, compute_type: str):
                log.info(
                    "loading faster-whisper %s on %s (%s)",
                    self.model_name,
                    device,
                    compute_type,
                )
                # CTranslate2 defaults to 4 threads; use the whole machine so
                # file transcription and live captions are noticeably faster.
                cpu_threads = max(1, os.cpu_count() or 4) if device == "cpu" else 0
                return WhisperModel(
                    self.model_name,
                    device=device,
                    compute_type=compute_type,
                    cpu_threads=cpu_threads,
                    download_root=self.download_root,
                )

            try:
                self._model = build(self.device, self.compute_type)
            except Exception as exc:  # noqa: BLE001 - GPU libraries may be missing
                if self.device == "cpu":
                    raise
                log.warning(
                    "could not load the speech model on %s (%s); falling back to CPU",
                    self.device,
                    exc,
                )
                self.device, self.compute_type = "cpu", "int8"
                self._model = build(self.device, self.compute_type)
        return self._model

    def warmup(self) -> None:
        """Load the model before capture starts, hiding the one-time delay."""
        try:
            self._load()
        except Exception as exc:  # noqa: BLE001 - a real error surfaces on transcribe
            log.info("model warmup failed: %s", exc)

    def detect_language(self, audio: np.ndarray) -> str | None:
        """Detect the language once, so per-segment calls can skip detection."""
        if audio.size == 0:
            return None
        try:
            model = self._load()
            # 30 s is plenty for language detection and keeps long files fast.
            sample = np.asarray(audio[: 16_000 * 30], dtype=np.float32)
            code, _prob, _all = model.detect_language(
                sample,
                vad_filter=True,
                language_detection_segments=1,
            )
            return code or None
        except Exception as exc:  # noqa: BLE001 - detection is an optimisation
            log.debug("language detection failed: %s", exc)
            return None

    def _force_cpu(self) -> None:
        log.warning("retrying the speech model on CPU")
        self.device, self.compute_type = "cpu", "int8"
        self._model = None

    def transcribe(self, audio: np.ndarray, language: str | None = None) -> Transcription:
        # Accept names too ("Hindi"), not just codes; "" means autodetect.
        try:
            language = resolve_code(language)
        except ValueError:
            language = language or None
        if audio.size == 0:
            return Transcription(text="", language=language)
        audio = np.asarray(audio, dtype=np.float32)

        def run(model):
            segments, info = model.transcribe(
                audio,
                language=language,
                beam_size=self.beam_size,
                vad_filter=False,  # we already segmented with Silero
                without_timestamps=True,  # segment times come from the VAD
                condition_on_previous_text=False,
                no_speech_threshold=self.no_speech_threshold,
                log_prob_threshold=self.log_prob_threshold,
                compression_ratio_threshold=self.compression_ratio_threshold,
            )
            kept = [seg.text.strip() for seg in segments if self._keep(seg)]
            return kept, info

        try:
            kept, info = run(self._load())
        except Exception as exc:  # noqa: BLE001 - CUDA libs can be missing at run time
            message = str(exc).lower()
            if self.device == "cpu" or not any(
                hint in message for hint in ("cublas", "cuda", "cudnn")
            ):
                raise
            self._force_cpu()
            kept, info = run(self._load())
        text = " ".join(part for part in kept if part).strip()
        return Transcription(text=text, language=getattr(info, "language", language))

    def _keep(self, segment) -> bool:
        """Reject empty, low-confidence or repetitive decoder output.

        Whisper happily emits plausible-sounding sentences for music or
        background noise; these three signals catch most of them.
        """
        text = (getattr(segment, "text", "") or "").strip()
        if not text:
            return False
        if not self.filter_hallucinations:
            return True
        if getattr(segment, "no_speech_prob", 0.0) > self.no_speech_threshold:
            return False
        if getattr(segment, "avg_logprob", 0.0) < self.log_prob_threshold:
            return False
        return (
            getattr(segment, "compression_ratio", 0.0) <= self.compression_ratio_threshold
        )


def make_transcriber(
    engine: str,
    model: str,
    device: str = "auto",
    compute_type: str = "auto",
    beam_size: int = 1,
    download_root: str | None = None,
    filter_hallucinations: bool = True,
    no_speech_threshold: float = 0.6,
    log_prob_threshold: float = -1.0,
    compression_ratio_threshold: float = 2.4,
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
            filter_hallucinations=filter_hallucinations,
            no_speech_threshold=no_speech_threshold,
            log_prob_threshold=log_prob_threshold,
            compression_ratio_threshold=compression_ratio_threshold,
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

    def detect_language(self, audio: np.ndarray) -> str | None:
        return None

    def warmup(self) -> None:
        return None
