"""Voice activity detection and speech segmentation.

Two VAD engines share one contract — ``vad(frame) -> probability``:

* :class:`SileroVAD` — Silero v5 via onnxruntime (MIT). Preferred.
* :class:`EnergyVAD` — zero-dependency RMS/adaptive-noise fallback so the
  pipeline still runs before models are downloaded.

:class:`VADSegmenter` turns a stream of fixed frames into speech chunks
with sample-accurate offsets, pre-roll padding and silence trimming.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

log = logging.getLogger(__name__)


class VADFn(Protocol):
    def __call__(self, frame: np.ndarray) -> float: ...


class SileroVAD:
    """Silero VAD v5 ONNX wrapper.

    v5 expects 512-sample chunks at 16 kHz and 64 samples of carry-over
    context, plus a recurrent state tensor of shape ``(2, 1, 128)``.
    """

    context_size = 64
    state_shape = (2, 1, 128)

    def __init__(self, model_path: str | Path, sample_rate: int = 16_000) -> None:
        if sample_rate != 16_000:
            raise ValueError("Silero v5 requires a 16 kHz sample rate")
        import onnxruntime as ort

        model_path = Path(model_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"Silero VAD model not found: {model_path}")

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self._session = ort.InferenceSession(
            str(model_path), options, providers=["CPUExecutionProvider"]
        )
        self._state = np.zeros(self.state_shape, dtype=np.float32)
        self._context = np.zeros((1, self.context_size), dtype=np.float32)
        self._sample_rate = np.array(sample_rate, dtype=np.int64)

    def reset(self) -> None:
        self._state = np.zeros(self.state_shape, dtype=np.float32)
        self._context = np.zeros((1, self.context_size), dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.asarray(frame, dtype=np.float32).reshape(1, -1)
        x = np.concatenate([self._context, x], axis=1)
        self._context = x[:, -self.context_size :]
        output, self._state = self._session.run(
            None, {"input": x, "state": self._state, "sr": self._sample_rate}
        )
        return float(np.asarray(output).reshape(-1)[0])


class EnergyVAD:
    """Adaptive RMS energy VAD. Not as good as Silero, but dependency-free."""

    min_noise = 1e-4  # never adapt below this, or digital silence reads as speech

    def __init__(self, noise_floor: float = 1e-3, alpha: float = 0.98) -> None:
        self._noise = max(noise_floor, self.min_noise)
        self._alpha = alpha

    def __call__(self, frame: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)) + 1e-12))
        if rms < self._noise * 3.0:
            self._noise = max(
                self.min_noise, self._alpha * self._noise + (1 - self._alpha) * rms
            )
        ratio = rms / (self._noise + 1e-9)
        # Map 2x noise floor -> 0.0 up to 8x -> 1.0.
        return float(np.clip((ratio - 2.0) / 6.0, 0.0, 1.0))


def make_vad(engine: str, model_path: str | Path, sample_rate: int = 16_000) -> VADFn:
    """Build the configured VAD, degrading gracefully to energy VAD."""
    if engine == "energy":
        return EnergyVAD()
    if engine != "silero":
        raise ValueError(f"unknown VAD engine: {engine!r}")
    try:
        return SileroVAD(model_path, sample_rate)
    except (FileNotFoundError, ImportError) as exc:
        log.warning("Silero VAD unavailable (%s); falling back to energy VAD", exc)
        return EnergyVAD()


@dataclass(frozen=True)
class SpeechSegment:
    """A contiguous chunk of detected speech."""

    start_sample: int
    end_sample: int
    audio: np.ndarray
    sample_rate: int

    @property
    def start_s(self) -> float:
        return self.start_sample / self.sample_rate

    @property
    def end_s(self) -> float:
        return self.end_sample / self.sample_rate

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s


class VADSegmenter:
    """Streaming frame -> :class:`SpeechSegment` segmentation."""

    def __init__(
        self,
        vad: VADFn,
        sample_rate: int = 16_000,
        threshold: float = 0.5,
        min_speech_ms: int = 250,
        min_silence_ms: int = 500,
        speech_pad_ms: int = 200,
    ) -> None:
        self._vad = vad
        self._sr = sample_rate
        self._threshold = threshold
        self._min_speech = int(min_speech_ms * sample_rate / 1000)
        self._min_silence = int(min_silence_ms * sample_rate / 1000)
        self._pad = int(speech_pad_ms * sample_rate / 1000)

        self._preroll_budget = self._pad
        self._preroll: deque[np.ndarray] = deque()
        self._preroll_samples = 0

        self._consumed = 0  # total samples fed in
        self._in_speech = False
        self._buf: list[np.ndarray] = []
        self._seg_start = 0
        self._speech_samples = 0
        self._silence_samples = 0

    # -- preroll bookkeeping ------------------------------------------------
    def _push_preroll(self, frame: np.ndarray) -> None:
        self._preroll.append(frame)
        self._preroll_samples += len(frame)
        while self._preroll and self._preroll_samples - len(self._preroll[0]) >= self._preroll_budget:
            self._preroll_samples -= len(self._preroll.popleft())

    def _reset_preroll(self) -> None:
        self._preroll.clear()
        self._preroll_samples = 0

    # -- public API ---------------------------------------------------------
    def push(self, frame: np.ndarray) -> list[SpeechSegment]:
        """Feed one frame; return any segments completed by it."""
        frame = np.asarray(frame, dtype=np.float32)
        prob = self._vad(frame)
        n = len(frame)
        self._consumed += n
        completed: list[SpeechSegment] = []

        if prob >= self._threshold:
            if not self._in_speech:
                self._in_speech = True
                preroll = list(self._preroll)
                preroll_len = sum(len(f) for f in preroll)
                self._seg_start = self._consumed - n - preroll_len
                self._buf = preroll
                self._reset_preroll()
                self._speech_samples = 0
                self._silence_samples = 0
            self._buf.append(frame)
            self._speech_samples += n
            self._silence_samples = 0
        elif self._in_speech:
            self._buf.append(frame)
            self._silence_samples += n
            if self._silence_samples >= self._min_silence:
                seg = self._finalize()
                if seg is not None:
                    completed.append(seg)
        else:
            self._push_preroll(frame)

        return completed

    def flush(self) -> list[SpeechSegment]:
        """Finish any in-progress segment (call at end of stream)."""
        seg = self._finalize() if self._in_speech else None
        self._reset_preroll()
        return [seg] if seg is not None else []

    # -- internals ----------------------------------------------------------
    def _finalize(self) -> SpeechSegment | None:
        had_speech = self._speech_samples >= self._min_speech
        audio = np.concatenate(self._buf) if self._buf else np.zeros(0, dtype=np.float32)

        # Trim trailing silence down to the configured pad.
        trim = self._silence_samples - self._pad
        if trim > 0 and trim < len(audio):
            audio = audio[:-trim]

        start = self._seg_start
        self._in_speech = False
        self._buf = []
        self._speech_samples = 0
        self._silence_samples = 0
        self._seg_start = 0

        if not had_speech or len(audio) == 0:
            return None
        return SpeechSegment(
            start_sample=start,
            end_sample=start + len(audio),
            audio=np.ascontiguousarray(audio, dtype=np.float32),
            sample_rate=self._sr,
        )

    def segment_array(self, audio: np.ndarray, frame_size: int = 512) -> list[SpeechSegment]:
        """Convenience helper for offline files."""
        from .audio import iter_frames

        out: list[SpeechSegment] = []
        for frame in iter_frames(np.asarray(audio, dtype=np.float32), frame_size):
            out.extend(self.push(frame))
        out.extend(self.flush())
        return out
