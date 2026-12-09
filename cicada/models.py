"""Model asset management.

Weights are never committed. They are fetched on demand into the user
data dir (``~/.local/share/cicada/models`` by default).
"""

from __future__ import annotations

import logging
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

SILERO_URL = (
    "https://raw.githubusercontent.com/snakers4/silero-vad/master/"
    "src/silero_vad/data/silero_vad.onnx"
)


def prefetch_whisper(
    model: str,
    download_root: str | Path | None = None,
    device: str = "cpu",
    compute_type: str = "int8",
) -> str:
    """Trigger the faster-whisper download now rather than mid-meeting."""
    from faster_whisper import WhisperModel

    WhisperModel(model, device=device, compute_type=compute_type, download_root=download_root)
    return model


def silero_ready(path: str | Path) -> bool:
    p = Path(path)
    return p.is_file() and p.stat().st_size > 0


def whisper_cached(model: str) -> bool:
    """Whether faster-whisper already has the weights in the Hugging Face cache."""
    import os

    hub = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"
    needle = model.replace("/", "--")
    if not hub.is_dir():
        return False
    return any(needle in p.name for p in hub.iterdir())


def download_silero(target_dir: str | Path) -> Path:
    """Download the Silero VAD v5 ONNX model if it is not present."""
    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    dest = target_dir / "silero_vad.onnx"
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    log.info("downloading Silero VAD -> %s", dest)
    tmp = dest.with_suffix(".onnx.part")
    with urllib.request.urlopen(SILERO_URL, timeout=60) as resp, tmp.open("wb") as fh:
        fh.write(resp.read())
    tmp.replace(dest)
    return dest
