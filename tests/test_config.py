from pathlib import Path

from cicada.config import Config


def test_defaults_are_local_and_free():
    cfg = Config()
    assert cfg.llm.base_url == "http://localhost:11434/v1"
    assert cfg.llm.model == "qwen2.5:3b"
    assert cfg.stt.engine == "faster-whisper"
    assert cfg.vad.engine == "silero"
    assert cfg.audio.sample_rate == 16_000


def test_toml_overrides_are_applied(tmp_path):
    config_path = tmp_path / "cicada.toml"
    config_path.write_text(
        """
[stt]
model = "small"
language = "de"

[llm]
model = "qwen2.5:7b"
enabled = false

[unknown]
ignored = true
""",
        encoding="utf-8",
    )
    cfg = Config.load(config_path)
    assert cfg.stt.model == "small"
    assert cfg.stt.language == "de"
    assert cfg.llm.model == "qwen2.5:7b"
    assert cfg.llm.enabled is False
    assert cfg.audio.sample_rate == 16_000  # untouched


def test_empty_language_means_autodetect(tmp_path):
    config_path = tmp_path / "cicada.toml"
    config_path.write_text('[stt]\nlanguage = ""\n\n[llm]\ntranslate_to = ""\n', encoding="utf-8")
    cfg = Config.load(config_path)
    assert cfg.stt.language is None
    assert cfg.llm.translate_to is None


def test_save_roundtrip(tmp_path):
    cfg = Config()
    cfg.stt.model = "small"
    cfg.stt.language = "hi"
    cfg.llm.translate_to = "English"
    cfg.ui.opacity = 0.5
    cfg.diarize.enabled = True
    path = cfg.save(tmp_path / "cicada.toml")

    loaded = Config.load(path)
    assert loaded.stt.model == "small"
    assert loaded.stt.language == "hi"
    assert loaded.llm.translate_to == "English"
    assert loaded.ui.opacity == 0.5
    assert loaded.diarize.enabled is True


def test_env_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("CICADA_LLM_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("CICADA_LLM_API_KEY", "sk-test")
    monkeypatch.setenv("CICADA_DB", str(tmp_path / "x.db"))
    cfg = Config.load(tmp_path / "missing.toml")
    assert cfg.llm.base_url == "https://openrouter.ai/api/v1"
    assert cfg.llm.api_key == "sk-test"
    assert cfg.db_path() == Path(tmp_path / "x.db")


def test_data_dir_env_override(monkeypatch, tmp_path):
    from cicada.config import default_data_dir

    monkeypatch.setenv("CICADA_DATA_DIR", str(tmp_path / "data"))
    assert default_data_dir() == tmp_path / "data"
