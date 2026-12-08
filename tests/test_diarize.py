import numpy as np

from cicada.diarize import NullDiarizer, SpeakerClusterer, cosine, speaker_embedding

SR = 16_000


def tone(freq: float, seconds: float = 1.0, amplitude: float = 0.3) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    return (amplitude * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def test_embedding_is_length_normalised():
    emb = speaker_embedding(tone(220))
    assert emb is not None
    assert abs(float(np.linalg.norm(emb)) - 1.0) < 1e-6


def test_embedding_rejects_too_short_audio():
    assert speaker_embedding(np.zeros(100, dtype=np.float32)) is None


def test_similar_spectra_are_closer_than_different_ones():
    a = speaker_embedding(tone(220))
    b = speaker_embedding(tone(220, amplitude=0.05))  # quieter, same pitch
    c = speaker_embedding(tone(1200))
    assert cosine(a, b) > cosine(a, c)


def test_clusterer_groups_same_voice_and_separates_others():
    clusterer = SpeakerClusterer(threshold=0.86, min_segment_s=0.3)
    first = clusterer.assign(tone(220))
    second = clusterer.assign(tone(1000))
    third = clusterer.assign(tone(220))

    assert first == "Speaker 1"
    assert second == "Speaker 2"
    assert third == first
    assert clusterer.n_speakers == 2


def test_clusterer_ignores_short_segments():
    clusterer = SpeakerClusterer(min_segment_s=1.0)
    assert clusterer.assign(tone(220, seconds=0.2)) is None
    assert clusterer.n_speakers == 0


def test_max_speakers_is_respected():
    clusterer = SpeakerClusterer(threshold=0.99, max_speakers=2, min_segment_s=0.3)
    labels = {clusterer.assign(tone(f)) for f in (200, 500, 1000, 2000)}
    assert labels == {"Speaker 1", "Speaker 2"}
    assert clusterer.n_speakers == 2


def test_null_diarizer_is_a_noop():
    assert NullDiarizer().assign(tone(220)) is None
