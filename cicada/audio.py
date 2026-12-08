"""Audio input: file decoding and live system/microphone capture.

All audio is normalised to mono ``float32`` at a target sample rate
(16 kHz by default) so downstream VAD/STT code has one contract.

Live capture uses `soundcard` (BSD-3), which talks to WASAPI on Windows,
CoreAudio on macOS and PulseAudio/PipeWire on Linux. Loopback capture
(system output) is requested where the platform supports it.
"""

from __future__ import annotations

import subprocess
import wave
from collections.abc import Iterator
from pathlib import Path

import numpy as np


def to_mono(data: np.ndarray) -> np.ndarray:
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 2:
        arr = arr.mean(axis=1)
    return np.ascontiguousarray(arr.reshape(-1), dtype=np.float32)


def resample(data: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    """Dependency-free linear resampling (fine for speech at 16 kHz)."""
    if sr_in == sr_out or len(data) == 0:
        return data.astype(np.float32, copy=False)
    n_out = int(round(len(data) * sr_out / sr_in))
    if n_out <= 0:
        return np.zeros(0, dtype=np.float32)
    t_in = np.arange(len(data), dtype=np.float64) / sr_in
    t_out = np.arange(n_out, dtype=np.float64) / sr_out
    return np.interp(t_out, t_in, data).astype(np.float32)


def _read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        raw = wav.readframes(wav.getnframes())

    if width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported WAV sample width: {width} bytes")

    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data.astype(np.float32), rate


def _read_with_ffmpeg(path: Path, sr: int) -> np.ndarray:
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"],
            capture_output=True,
            check=True,
        )
    except FileNotFoundError as exc:  # pragma: no cover - platform dependent
        raise RuntimeError(
            f"cannot decode {path.name!r}: install `soundfile` or put ffmpeg on PATH"
        ) from exc
    except subprocess.CalledProcessError as exc:  # pragma: no cover
        raise RuntimeError(f"ffmpeg failed for {path}: {exc.stderr.decode(errors='replace')}") from exc
    return np.frombuffer(proc.stdout, dtype="<f4").astype(np.float32)


def read_audio(path: str | Path, sample_rate: int = 16_000) -> np.ndarray:
    """Decode *any* supported file to mono float32 at ``sample_rate``."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(p)

    try:
        import soundfile as sf

        data, file_sr = sf.read(str(p), dtype="float32", always_2d=True)
        return resample(to_mono(data), int(file_sr), sample_rate)
    except ImportError:
        pass

    if p.suffix.lower() == ".wav":
        data, file_sr = _read_wav(p)
        return resample(data, file_sr, sample_rate)

    return _read_with_ffmpeg(p, sample_rate)


def iter_frames(data: np.ndarray, frame_size: int) -> Iterator[np.ndarray]:
    """Yield fixed-size frames; the final frame is zero-padded."""
    total = len(data)
    for start in range(0, total, frame_size):
        chunk = data[start : start + frame_size]
        if len(chunk) < frame_size:
            chunk = np.pad(chunk, (0, frame_size - len(chunk)))
        yield chunk


class AudioCapture:
    """Live capture of the default loopback (system audio) or microphone.

    Yields frames of exactly ``frame_size`` samples at ``sample_rate``.
    """

    def __init__(
        self,
        sample_rate: int = 16_000,
        frame_size: int = 512,
        device: str | None = None,
        loopback: bool = True,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_size = frame_size
        self.device = device
        self.loopback = loopback
        self._recorder = None
        self._mic = None

    def _pick_microphone(self):
        import soundcard as sc

        if self.device:
            mic = sc.get_microphone(id=self.device, include_loopback=self.loopback)
            if mic is None:
                raise RuntimeError(f"audio device not found: {self.device!r}")
            return mic
        if self.loopback:
            speaker = sc.default_speaker()
            if speaker is not None:
                loopback_mic = sc.get_microphone(id=str(speaker.name), include_loopback=True)
                if loopback_mic is not None:
                    return loopback_mic
        mic = sc.default_microphone()
        if mic is None:
            raise RuntimeError("no default audio input device available")
        return mic

    def __enter__(self) -> "AudioCapture":
        self._mic = self._pick_microphone()
        # soundcard handles device-side resampling to our rate.
        self._recorder = self._mic.recorder(samplerate=self.sample_rate, channels=1, blocksize=self.frame_size)
        self._recorder.__enter__()
        return self

    def __exit__(self, *_exc) -> None:
        if self._recorder is not None:
            self._recorder.__exit__(None, None, None)
        self._recorder = None
        self._mic = None

    def frames(self) -> Iterator[np.ndarray]:
        if self._recorder is None:
            raise RuntimeError("AudioCapture must be used as a context manager")
        pending = np.zeros(0, dtype=np.float32)
        while True:
            block = self._recorder.record(numframes=self.frame_size)
            pending = np.concatenate([pending, to_mono(block)])
            while len(pending) >= self.frame_size:
                yield pending[: self.frame_size]
                pending = pending[self.frame_size :]


def list_devices(include_loopback: bool = True) -> list[str]:
    """Human-readable list of capture devices (speakers appear as loopback)."""
    import soundcard as sc

    names: list[str] = []
    for mic in sc.all_microphones(include_loopback=include_loopback):
        names.append(str(mic.name))
    return names
