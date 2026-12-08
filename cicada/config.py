"""Configuration objects and TOML loading.

Defaults are deliberately local and free:

    audio  -> system/mic capture at 16 kHz mono
    vad    -> Silero VAD (falls back to a zero-dependency energy VAD)
    stt    -> faster-whisper "base" on CPU int8
    llm    -> Ollama at http://localhost:11434/v1 with qwen2.5:3b
    store  -> SQLite + FTS5 under the user data dir
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):  # pragma: no cover - version dependent
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

APP_NAME = "cicada"


def default_data_dir() -> Path:
    """XDG-compliant user data directory (Linux/macOS friendly)."""
    override = os.environ.get("CICADA_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_NAME


def default_model_dir() -> Path:
    override = os.environ.get("CICADA_MODEL_DIR")
    if override:
        return Path(override).expanduser()
    return default_data_dir() / "models"


@dataclass
class AudioConfig:
    sample_rate: int = 16_000
    frame_size: int = 512  # 32 ms; required by Silero v5
    device: str | None = None
    loopback: bool = True  # capture system output, not just the mic


@dataclass
class VADConfig:
    engine: str = "silero"  # "silero" | "energy"
    model_path: str | None = None
    threshold: float = 0.5
    min_speech_ms: int = 250
    min_silence_ms: int = 500
    speech_pad_ms: int = 200


@dataclass
class STTConfig:
    engine: str = "faster-whisper"  # "faster-whisper" | "null"
    model: str = "base"  # tiny | base | small | medium; "small" recommended
    device: str = "auto"  # auto | cpu | cuda
    compute_type: str = "auto"  # auto | int8 | int8_float16 | float16 | float32
    language: str | None = None  # None = autodetect
    beam_size: int = 1
    # Drop low-confidence / repetitive output (Whisper hallucinates on music).
    filter_hallucinations: bool = True
    no_speech_threshold: float = 0.6
    log_prob_threshold: float = -1.0
    compression_ratio_threshold: float = 2.4


@dataclass
class LLMConfig:
    enabled: bool = True
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen2.5:3b"
    api_key: str = "ollama"
    translate_to: str | None = None  # e.g. "English"
    timeout_s: float = 180.0


@dataclass
class DiarizeConfig:
    enabled: bool = False  # beta heuristic; opt-in
    threshold: float = 0.86
    max_speakers: int = 6
    min_segment_s: float = 0.5


@dataclass
class UIConfig:
    max_lines: int = 3
    line_ttl_s: float = 6.0
    opacity: float = 0.82
    font_size: int = 22
    position: str = "bottom"  # bottom | top | center
    click_through: bool = False


@dataclass
class StoreConfig:
    path: str | None = None  # defaults to <data_dir>/cicada.db


@dataclass
class Config:
    audio: AudioConfig = field(default_factory=AudioConfig)
    vad: VADConfig = field(default_factory=VADConfig)
    stt: STTConfig = field(default_factory=STTConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    diarize: DiarizeConfig = field(default_factory=DiarizeConfig)
    ui: UIConfig = field(default_factory=UIConfig)
    store: StoreConfig = field(default_factory=StoreConfig)

    # -- resolution helpers -------------------------------------------------
    def db_path(self) -> Path:
        return Path(self.store.path).expanduser() if self.store.path else default_data_dir() / "cicada.db"

    def vad_model_path(self) -> Path:
        if self.vad.model_path:
            return Path(self.vad.model_path).expanduser()
        return default_model_dir() / "silero_vad.onnx"

    # -- saving -------------------------------------------------------------
    def save(self, path: str | Path | None = None) -> Path:
        """Write the current configuration as TOML (used by the desktop app)."""
        target = Path(path) if path else default_data_dir() / "cicada.toml"
        target.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Written by the Cicada desktop app. Edit freely.\n"]
        for section_field in fields(self):
            section = getattr(self, section_field.name)
            if not is_dataclass(section):
                continue
            lines.append(f"[{section_field.name}]\n")
            for item in fields(section):
                lines.append(f"{item.name} = {_toml_value(getattr(section, item.name))}\n")
            lines.append("\n")
        target.write_text("".join(lines), encoding="utf-8")
        return target

    # -- loading ------------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path | None = None) -> Config:
        """Load ``cicada.toml`` if present, then apply env overrides."""
        cfg = cls()
        candidates = [Path(path)] if path else [Path.cwd() / "cicada.toml", default_data_dir() / "cicada.toml"]
        for candidate in candidates:
            if candidate and candidate.is_file():
                with candidate.open("rb") as fh:
                    data = tomllib.load(fh)
                cfg = _apply(cfg, data)
                break

        if env_url := os.environ.get("CICADA_LLM_BASE_URL"):
            cfg.llm.base_url = env_url
        if env_model := os.environ.get("CICADA_LLM_MODEL"):
            cfg.llm.model = env_model
        if env_key := os.environ.get("CICADA_LLM_API_KEY"):
            cfg.llm.api_key = env_key
        if env_db := os.environ.get("CICADA_DB"):
            cfg.store.path = env_db
        # TOML has no null, so users write `language = ""` for "autodetect".
        # Normalise both empty strings to None before they reach Whisper.
        cfg.stt.language = cfg.stt.language or None
        cfg.audio.device = cfg.audio.device or None
        cfg.llm.translate_to = cfg.llm.translate_to or None
        return cfg


def _toml_value(value: Any) -> str:
    if value is None:
        return '""'
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def _apply(cfg: Config, data: dict[str, Any]) -> Config:
    """Merge a TOML dict into a Config dataclass, ignoring unknown keys."""
    for section_field in fields(cfg):
        section_value = data.get(section_field.name)
        if not isinstance(section_value, dict):
            continue
        section = getattr(cfg, section_field.name)
        if not is_dataclass(section):
            continue
        for item_field in fields(section):
            if item_field.name in section_value:
                setattr(section, item_field.name, section_value[item_field.name])
    return cfg


DEFAULT_CONFIG = Config()
