import numpy as np
import pytest

from cicada.llm import NullLLM
from cicada.pipeline import MeetingPipeline
from cicada.stt import EchoTranscriber
from cicada.store import Store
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
