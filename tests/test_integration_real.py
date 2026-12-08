"""Opt-in real-model checks (skipped by default).

Run with a real speech file and downloaded models:

    CICADA_INTEGRATION=1 CICADA_TEST_AUDIO=/path/to/speech.wav \
        pytest tests/test_integration_real.py -v -s
"""

import os
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("CICADA_INTEGRATION") != "1",
    reason="set CICADA_INTEGRATION=1 to run real-model tests",
)


@pytest.fixture(scope="module")
def audio_path() -> Path:
    path = Path(os.environ.get("CICADA_TEST_AUDIO", ""))
    if not path.is_file():
        pytest.skip("set CICADA_TEST_AUDIO to a speech file")
    return path


def test_silero_detects_speech_not_silence(audio_path):
    from cicada.audio import read_audio
    from cicada.config import Config
    from cicada.models import download_silero
    from cicada.vad import SileroVAD

    cfg = Config()
    vad = SileroVAD(download_silero(cfg.vad_model_path().parent))
    audio = read_audio(audio_path, 16_000)
    if len(audio) < 512 * 20:
        pytest.skip("audio too short")

    silence_probs = [vad(np.zeros(512, np.float32)) for _ in range(10)]
    # Scan the clip and take the strongest speech probability.
    speech_probs = [vad(audio[i : i + 512]) for i in range(0, len(audio) - 512, 512)]
    assert max(silence_probs) < 0.2
    assert max(speech_probs) > 0.7


def test_real_transcription_contains_words(tmp_path, audio_path):
    from cicada.config import Config
    from cicada.pipeline import make_pipeline
    from cicada.store import Store

    cfg = Config.load(None)
    cfg.llm.enabled = False
    cfg.stt.model = os.environ.get("CICADA_TEST_STT_MODEL", "base")
    cfg.stt.device = "cpu"
    cfg.store.path = str(tmp_path / "real.db")

    with Store(cfg.db_path()) as store:
        pipeline = make_pipeline(cfg, store)
        result = pipeline.process_file(audio_path, title="integration", summarize=False)
        text = store.transcript_text(result["meeting_id"])

    assert len(text.split()) >= 3
