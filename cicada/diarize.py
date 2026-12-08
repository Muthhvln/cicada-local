"""Lightweight local speaker diarization (beta).

No gated models, no network: MFCC statistics per speech segment plus
online cosine clustering. This is a heuristic, not pyannote — it reliably
separates two or three distinct voices and degrades gracefully on similar
voices. It is opt-in (``[diarize] enabled = true``) so it never makes the
default transcript worse.

Contract: ``diarizer.assign(audio) -> "Speaker 1" | None``.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np

N_FFT = 512
HOP = 160  # 10 ms at 16 kHz
N_MELS = 24
N_MFCC = 13


def _hz_to_mel(f: float) -> float:
    return 2595.0 * np.log10(1.0 + f / 700.0)


def _mel_to_hz(m: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (m / 2595.0) - 1.0)


def _mel_filterbank(sr: int, n_fft: int = N_FFT, n_mels: int = N_MELS) -> np.ndarray:
    fmin, fmax = 80.0, sr / 2.0
    mel_points = np.linspace(_hz_to_mel(fmin), _hz_to_mel(fmax), n_mels + 2)
    hz = _mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float64)
    for i in range(n_mels):
        left, center, right = bins[i], bins[i + 1], bins[i + 2]
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(left, min(center, fb.shape[1])):
            fb[i, k] = (k - left) / (center - left)
        for k in range(center, min(right, fb.shape[1])):
            fb[i, k] = (right - k) / (right - center)
    return fb


def _dct_matrix(n_in: int, n_out: int) -> np.ndarray:
    k = np.arange(n_out)[:, None]
    n = np.arange(n_in)[None, :]
    return np.cos(np.pi * k * (2 * n + 1) / (2 * n_in))


def speaker_embedding(audio: np.ndarray, sample_rate: int = 16_000) -> np.ndarray | None:
    """Return a length-normalised embedding (mean+std of MFCCs, mean log-mel)."""
    audio = np.asarray(audio, dtype=np.float64)
    if len(audio) < N_FFT or sample_rate <= 0:
        return None
    # Trim/normalise level so loudness doesn't drive clustering.
    audio = audio / (np.sqrt(np.mean(audio**2)) + 1e-9)

    n_frames = 1 + (len(audio) - N_FFT) // HOP
    if n_frames < 3:
        return None
    window = np.hanning(N_FFT)
    frames = np.lib.stride_tricks.as_strided(
        audio,
        shape=(n_frames, N_FFT),
        strides=(audio.strides[0] * HOP, audio.strides[0]),
    )
    spectrum = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
    log_mel = np.log(_mel_filterbank(sample_rate) @ spectrum.T + 1e-10)  # (n_mels, n_frames)
    mfcc = _dct_matrix(N_MELS, N_MFCC) @ log_mel  # (n_mfcc, n_frames)
    mfcc = mfcc[1:]  # drop c0 (energy)

    feat = np.concatenate([mfcc.mean(axis=1), mfcc.std(axis=1), log_mel.mean(axis=1)])
    norm = np.linalg.norm(feat)
    return feat / norm if norm > 0 else None


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1e-12
    return float(np.dot(a, b) / denom)


class Diarizer(Protocol):
    def assign(self, audio: np.ndarray) -> str | None: ...


class NullDiarizer:
    def assign(self, audio: np.ndarray) -> str | None:
        return None


class SpeakerClusterer:
    """Online nearest-centroid speaker assignment."""

    def __init__(
        self,
        threshold: float = 0.86,
        max_speakers: int = 6,
        min_segment_s: float = 0.5,
        sample_rate: int = 16_000,
    ) -> None:
        self.threshold = threshold
        self.max_speakers = max_speakers
        self.min_segment_s = min_segment_s
        self.sample_rate = sample_rate
        self._centroids: list[np.ndarray] = []
        self._counts: list[int] = []

    @property
    def n_speakers(self) -> int:
        return len(self._centroids)

    def assign(self, audio: np.ndarray) -> str | None:
        if len(audio) / self.sample_rate < self.min_segment_s:
            return None
        feat = speaker_embedding(audio, self.sample_rate)
        if feat is None:
            return None

        if not self._centroids:
            self._add(feat)
            return self.label(0)

        sims = [cosine(feat, c) for c in self._centroids]
        best = int(np.argmax(sims))
        if sims[best] >= self.threshold:
            self._update(best, feat)
            return self.label(best)
        if len(self._centroids) < self.max_speakers:
            self._add(feat)
            return self.label(len(self._centroids) - 1)
        self._update(best, feat)
        return self.label(best)

    def _add(self, feat: np.ndarray) -> None:
        self._centroids.append(feat.copy())
        self._counts.append(1)

    def _update(self, idx: int, feat: np.ndarray) -> None:
        n = self._counts[idx]
        merged = (self._centroids[idx] * n + feat) / (n + 1)
        norm = np.linalg.norm(merged)
        self._centroids[idx] = merged / norm if norm else merged
        self._counts[idx] = n + 1

    @staticmethod
    def label(idx: int) -> str:
        return f"Speaker {idx + 1}"


def make_diarizer(
    enabled: bool,
    threshold: float = 0.86,
    max_speakers: int = 6,
    min_segment_s: float = 0.5,
    sample_rate: int = 16_000,
) -> Diarizer:
    if not enabled:
        return NullDiarizer()
    return SpeakerClusterer(
        threshold=threshold,
        max_speakers=max_speakers,
        min_segment_s=min_segment_s,
        sample_rate=sample_rate,
    )
