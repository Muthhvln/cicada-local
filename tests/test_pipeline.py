import numpy as np
import pytest

from cicada.llm import NullLLM
from cicada.pipeline import MeetingPipeline
from cicada.store import Store
from cicada.stt import EchoTranscriber
from cicada.vad import EnergyVAD, VADSegmenter

SR = 16_000
FRAME = 512


def make_pipeline(tmp_path, phrase="we shipped the budget"):
    store = Store(tmp_path / "cicada.db")
    segmenter = VADSegmenter(EnergyVAD(), sample_rate=SR)
    return MeetingPipeline(
        store=store,
        segmenter=segmenter,
        transcriber=EchoTranscriber(phrase),
        llm=NullLLM(),
        sample_rate=SR,
    )


def test_frames_flow_into_searchable_transcript(tmp_path):
    pipeline = make_pipeline(tmp_path)
    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])

    mid = pipeline.begin("Standup", source="test")
    texts = []
    for start in range(0, len(audio), FRAME):
        texts.extend(pipeline.feed(audio[start : start + FRAME]))
    pipeline.end(summarize=True)

    assert texts == ["we shipped the budget"]
    assert pipeline.store.get_meeting(mid)["ended_at"] is not None
    hits = pipeline.store.search("budget")
    assert len(hits) == 1
    assert hits[0].segment.meeting_id == mid
    pipeline.store.close()


def test_empty_audio_produces_no_segments(tmp_path):
    pipeline = make_pipeline(tmp_path)
    mid = pipeline.begin("Empty")
    assert pipeline.feed(np.zeros(FRAME, np.float32)) == []
    pipeline.end(summarize=False)
    assert pipeline.store.segments(mid) == []
    pipeline.store.close()


def test_feed_before_begin_raises(tmp_path):
    pipeline = make_pipeline(tmp_path)
    with pytest.raises(RuntimeError):
        pipeline.feed(np.zeros(FRAME, np.float32))
    pipeline.store.close()


class FixedDiarizer:
    def assign(self, audio):
        return "Speaker 1"


def test_speaker_labels_are_stored_and_events_emitted(tmp_path):
    pipeline = make_pipeline(tmp_path)
    pipeline.diarizer = FixedDiarizer()
    events = []
    pipeline.on_segment = events.append

    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])
    pipeline.begin("With speakers")
    for start in range(0, len(audio), FRAME):
        pipeline.feed(audio[start : start + FRAME])
    pipeline.end(summarize=False)

    segments = pipeline.store.segments(1)
    assert [s.speaker for s in segments] == ["Speaker 1"]
    assert len(events) == 1
    assert events[0].speaker == "Speaker 1"
    assert events[0].meeting_id == 1
    pipeline.store.close()


class FakeTranslator(NullLLM):
    def __init__(self, mapping):
        self.mapping = mapping
        self.calls = []

    def translate(self, text, target_language):
        self.calls.append((text, target_language))
        return self.mapping.get(text, f"[{target_language}] {text}")


def test_live_captions_are_translated_but_transcript_is_kept(tmp_path):
    pipeline = make_pipeline(tmp_path)
    pipeline.llm = FakeTranslator({"we shipped the budget": "हमने बजट भेज दिया"})
    pipeline.translated_to = "Hindi"
    events = []
    pipeline.on_segment = events.append

    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])
    pipeline.begin("Translated")
    for start in range(0, len(audio), FRAME):
        pipeline.feed(audio[start : start + FRAME])
    pipeline.end(summarize=False)

    assert [e.text for e in events] == ["हमने बजट भेज दिया"]
    assert pipeline.store.segments(1)[0].text == "we shipped the budget"
    assert pipeline.llm.calls == [("we shipped the budget", "Hindi")]
    pipeline.store.close()


def test_translation_failure_falls_back_to_source_text(tmp_path):
    class BrokenLLM(NullLLM):
        def translate(self, text, target_language):
            raise RuntimeError("ollama down")

    pipeline = make_pipeline(tmp_path)
    pipeline.llm = BrokenLLM()
    pipeline.translated_to = "French"
    events = []
    pipeline.on_segment = events.append

    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])
    pipeline.begin("Fallback")
    for start in range(0, len(audio), FRAME):
        pipeline.feed(audio[start : start + FRAME])
    pipeline.end(summarize=False)

    assert [e.text for e in events] == ["we shipped the budget"]
    pipeline.store.close()


def test_file_translation_runs_once_and_is_saved_without_a_summary(tmp_path):
    import soundfile as sf

    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])
    path = tmp_path / "meeting.wav"
    sf.write(path, audio, SR)

    pipeline = make_pipeline(tmp_path)
    translator = FakeTranslator({})
    pipeline.llm = translator

    result = pipeline.process_file(
        path, title="Translated file", summarize=False, translate_to="Hindi"
    )

    # One call over the whole transcript, not one per VAD segment.
    assert len(translator.calls) == 1
    transcript = pipeline.store.transcript_text(result["meeting_id"])
    assert translator.calls[0] == (transcript, "Hindi")
    note = pipeline.store.get_note(result["meeting_id"], "translation")
    assert note == f"[Hindi] {transcript}"
    pipeline.store.close()


def test_broken_callback_does_not_break_capture(tmp_path):
    pipeline = make_pipeline(tmp_path)

    def boom(_event):
        raise RuntimeError("ui crashed")

    pipeline.on_segment = boom
    t = np.arange(SR) / SR
    speech = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    audio = np.concatenate([np.zeros(SR // 2, np.float32), speech, np.zeros(SR, np.float32)])
    pipeline.begin("Resilient")
    for start in range(0, len(audio), FRAME):
        pipeline.feed(audio[start : start + FRAME])
    pipeline.end(summarize=False)
    assert len(pipeline.store.segments(1)) == 1
    pipeline.store.close()
