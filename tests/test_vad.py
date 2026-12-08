import numpy as np
import pytest

from cicada.vad import EnergyVAD, VADSegmenter


SR = 16_000
FRAME = 512


def tone(seconds: float, amplitude: float = 0.3, freq: float = 220.0, sr: int = SR) -> np.ndarray:
    t = np.arange(int(seconds * sr)) / sr
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def silence(seconds: float, sr: int = SR) -> np.ndarray:
    return np.zeros(int(seconds * sr), dtype=np.float32)


def segment(audio: np.ndarray, **kwargs) -> list:
    seg = VADSegmenter(EnergyVAD(), sample_rate=SR, **kwargs)
    return seg.segment_array(audio, frame_size=FRAME)


def test_single_speech_burst_is_detected_with_padding():
    audio = np.concatenate([silence(0.6), tone(1.0), silence(1.0)])
    segments = segment(audio)
    assert len(segments) == 1
    seg = segments[0]
    # starts before the tone (preroll) and ends ~pad after it
    assert 0.2 <= seg.start_s <= 0.6
    assert 1.7 <= seg.end_s <= 1.85
    assert seg.duration_s > 1.0


def test_two_bursts_separated_by_long_silence_give_two_segments():
    audio = np.concatenate([tone(0.8), silence(1.2), tone(0.8)])
    segments = segment(audio)
    assert len(segments) == 2
    assert segments[0].start_s < segments[1].start_s


def test_short_blip_is_rejected_by_min_speech():
    audio = np.concatenate([silence(0.5), tone(0.05), silence(0.8)])
    assert segment(audio, min_speech_ms=250) == []


def test_continuous_speech_is_one_segment():
    segments = segment(tone(3.0))
    assert len(segments) == 1
    assert segments[0].duration_s >= 2.9


def test_flush_emits_open_segment():
    seg = VADSegmenter(EnergyVAD(), sample_rate=SR)
    clip = tone(0.6)
    frames = [clip[i : i + FRAME] for i in range(0, len(clip) - FRAME + 1, FRAME)]
    out = []
    for frame in frames:
        out.extend(seg.push(frame))
    out.extend(seg.flush())
    assert len(out) == 1


@pytest.mark.parametrize("min_silence_ms", [300, 500, 800])
def test_min_silence_controls_split(min_silence_ms):
    audio = np.concatenate([tone(0.8), silence(0.6), tone(0.8)])
    segments = segment(audio, min_silence_ms=min_silence_ms)
    expected = 2 if min_silence_ms <= 600 else 1
    assert len(segments) == expected
