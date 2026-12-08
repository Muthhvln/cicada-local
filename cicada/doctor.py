"""Environment diagnostics: `cicada doctor`.

Explains *why* something is not working without making the user read a
traceback. Critical failures produce a non-zero exit code.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
from dataclasses import dataclass

from .config import Config, default_model_dir


@dataclass
class Check:
    label: str
    ok: bool
    detail: str = ""
    critical: bool = True


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _sqlite_fts5() -> tuple[bool, str]:
    try:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        conn.close()
        return True, f"sqlite {sqlite3.sqlite_version}"
    except sqlite3.OperationalError as exc:
        return False, str(exc)


def _ollama(cfg: Config) -> Check:
    try:
        import httpx

        headers = {"Authorization": f"Bearer {cfg.llm.api_key}"}
        with httpx.Client(timeout=2.0) as client:
            resp = client.get(f"{cfg.llm.base_url}/models", headers=headers)
        if resp.status_code >= 400:
            return Check(
                "LLM endpoint", False, f"HTTP {resp.status_code} (notes disabled)", critical=False
            )
        models = [m.get("id", "") for m in resp.json().get("data", [])]
        want = cfg.llm.model
        present = any(m == want or m.split(":", 1)[0] == want for m in models)
        if present:
            return Check("LLM endpoint", True, f"{cfg.llm.base_url} · {want}", critical=False)
        return Check(
            "LLM endpoint",
            False,
            f"reachable, but model '{want}' is missing; run `ollama pull {want}`",
            critical=False,
        )
    except Exception as exc:  # noqa: BLE001
        return Check("LLM endpoint", False, f"unreachable: {exc} (notes disabled)", critical=False)


def _audio() -> Check:
    try:
        import soundcard as sc

        mics = sc.all_microphones(include_loopback=True)
        return Check("Audio capture", True, f"{len(mics)} device(s)")
    except Exception as exc:  # noqa: BLE001
        return Check("Audio capture", False, str(exc), critical=False)


def _gpu() -> Check:
    try:
        import ctranslate2

        count = ctranslate2.get_cuda_device_count()
        return Check("CUDA", count > 0, f"{count} device(s); CPU int8 is fine", critical=False)
    except Exception as exc:  # noqa: BLE001
        return Check("CUDA", False, f"{exc}", critical=False)


def run_checks(cfg: Config) -> list[Check]:
    checks: list[Check] = []
    version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    checks.append(Check("Python", sys.version_info >= (3, 10), version))

    fts_ok, fts_detail = _sqlite_fts5()
    checks.append(Check("SQLite FTS5", fts_ok, fts_detail))

    for label, module, critical in [
        ("onnxruntime (VAD)", "onnxruntime", True),
        ("faster-whisper (STT)", "faster_whisper", True),
        ("soundfile (decoding)", "soundfile", True),
        ("soundcard (capture)", "soundcard", False),
        ("PySide6 (HUD)", "PySide6", False),
    ]:
        checks.append(
            Check(label, _has(module), "installed" if _has(module) else "missing", critical=critical)
        )

    silero = cfg.vad_model_path()
    checks.append(
        Check(
            "Silero VAD model",
            silero.is_file() and silero.stat().st_size > 0,
            str(silero),
            critical=False,
        )
    )

    stt_cached = _whisper_cached(cfg)
    checks.append(
        Check(
            "Whisper model",
            stt_cached,
            f"{cfg.stt.model} (auto-downloads on first use)" if not stt_cached else f"{cfg.stt.model} cached",
            critical=False,
        )
    )

    checks.append(_audio())
    checks.append(_gpu())
    checks.append(_ollama(cfg))
    return checks


def _whisper_cached(cfg: Config) -> bool:
    import os
    from pathlib import Path

    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    needle = cfg.stt.model.replace("/", "--")
    if not hub.is_dir():
        return False
    return any(needle in p.name for p in hub.iterdir())


def render(checks: list[Check]) -> str:
    icons = {True: "✓", False: "✗"}
    lines = []
    for check in checks:
        icon = icons[check.ok]
        if not check.ok and not check.critical:
            icon = "!"
        line = f" {icon} {check.label}"
        if check.detail:
            line += f" — {check.detail}"
        lines.append(line)
    return "\n".join(lines)


def has_critical_failure(checks: list[Check]) -> bool:
    return any(check.critical and not check.ok for check in checks)


def model_dir_hint() -> str:
    return str(default_model_dir())
