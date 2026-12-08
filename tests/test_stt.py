from dataclasses import dataclass

import numpy as np

from cicada.stt import FasterWhisperTranscriber


@dataclass
class FakeSegment:
    text: str
    no_speech_prob: float = 0.0
    avg_logprob: float = -0.2
    compression_ratio: float = 1.2


class FakeModel:
    def __init__(self, segments):
        self._segments = segments
        self.kwargs = None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs
        return iter(self._segments), type("Info", (), {"language": "en"})()


def transcriber_with(segments) -> FasterWhisperTranscriber:
    t = FasterWhisperTranscriber(device="cpu", compute_type="int8")
    t._model = FakeModel(segments)
    return t


def test_low_confidence_segments_are_dropped():
    t = transcriber_with(
        [
            FakeSegment("real speech"),
            FakeSegment("invented words", avg_logprob=-1.8),
            FakeSegment("noise", no_speech_prob=0.95),
            FakeSegment("loop loop loop", compression_ratio=3.5),
            FakeSegment("   "),
        ]
    )
    result = t.transcribe(np.zeros(1024, np.float32))
    assert result.text == "real speech"


def test_filter_can_be_disabled():
    t = transcriber_with([FakeSegment("kept", no_speech_prob=0.99)])
    t.filter_hallucinations = False
    assert t.transcribe(np.zeros(512, np.float32)).text == "kept"


def test_thresholds_are_forwarded_to_whisper():
    t = transcriber_with([FakeSegment("ok")])
    t.transcribe(np.zeros(512, np.float32))
    kwargs = t._model.kwargs
    assert kwargs["condition_on_previous_text"] is False
    assert kwargs["no_speech_threshold"] == 0.6
    assert kwargs["log_prob_threshold"] == -1.0
    assert kwargs["compression_ratio_threshold"] == 2.4


def test_empty_language_is_autodetect():
    t = transcriber_with([FakeSegment("ok")])
    t.transcribe(np.zeros(512, np.float32), language="")
    assert t._model.kwargs["language"] is None


def test_language_names_are_mapped_to_codes():
    t = transcriber_with([FakeSegment("ok")])
    t.transcribe(np.zeros(512, np.float32), language="Hindi")
    assert t._model.kwargs["language"] == "hi"


def test_empty_audio_short_circuits():
    t = transcriber_with([FakeSegment("should not be used")])
    assert t.transcribe(np.zeros(0, np.float32)).text == ""
