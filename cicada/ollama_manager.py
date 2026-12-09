"""One-click Ollama setup used by the desktop app.

Ollama is the only external runtime Cicada needs for summaries and
translation. To keep the app to a single download-and-run experience, this
module can fetch the official Ollama build into Cicada's data directory,
start it, and pull the configured model — all from the GUI, no terminal.

Everything here is optional: transcription works without Ollama, and an
already-running OpenAI-compatible server is used as-is.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from .config import Config, default_data_dir

log = logging.getLogger(__name__)

Progress = Callable[[int, int], None]  # bytes done, total (0 = unknown)

DOWNLOAD_URLS = {
    "linux": "https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst",
    "linux-arm64": "https://github.com/ollama/ollama/releases/latest/download/ollama-linux-arm64.tar.zst",
    "darwin": "https://github.com/ollama/ollama/releases/latest/download/ollama-darwin.tgz",
    "windows": "https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip",
    "windows-arm64": "https://github.com/ollama/ollama/releases/latest/download/ollama-windows-arm64.zip",
}

MAC_APP_BINARIES = (
    Path("/Applications/Ollama.app/Contents/Resources/ollama"),
    Path.home() / "Applications/Ollama.app/Contents/Resources/ollama",
)


def install_dir() -> Path:
    """Where a self-installed Ollama build lives."""
    override = os.environ.get("CICADA_OLLAMA_DIR")
    return Path(override).expanduser() if override else default_data_dir() / "ollama"


def _platform_key() -> str:
    system = platform.system().lower()
    machine = platform.machine().lower()
    arm = machine in {"aarch64", "arm64"}
    if system == "linux":
        return "linux-arm64" if arm else "linux"
    if system == "darwin":
        return "darwin"
    if system == "windows":
        return "windows-arm64" if arm else "windows"
    raise RuntimeError(f"automatic Ollama install is not supported on {system!r}")


def bundled_binary(root: Path | None = None) -> Path | None:
    """Return the binary inside a self-installed Ollama directory, if present."""
    root = Path(root) if root else install_dir()
    candidates = [
        root / "bin" / "ollama",
        root / "ollama.exe",
        root / "Ollama.app" / "Contents" / "Resources" / "ollama",
        root / "Ollama.app" / "Contents" / "MacOS" / "ollama",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    # Archives unpack differently across versions; take any executable named
    # "ollama" that is not a GUI helper.
    matches = [p for p in root.rglob("ollama*") if p.is_file() and not p.suffix]
    for match in matches:
        if os.access(match, os.X_OK):
            return match
    return None


def find_binary() -> Path | None:
    """Find an Ollama binary: env override, self-install, PATH, common spots."""
    override = os.environ.get("CICADA_OLLAMA")
    if override:
        path = Path(override).expanduser()
        return path if path.is_file() else None

    if found := bundled_binary():
        return found
    if found := shutil.which("ollama"):
        return Path(found)

    home = Path.home()
    local_appdata = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    for candidate in (
        home / ".nix-profile" / "bin" / "ollama",
        local_appdata / "Programs" / "Ollama" / "ollama.exe",
        Path("/usr/local/bin/ollama"),
        Path("/opt/homebrew/bin/ollama"),
        Path("/usr/bin/ollama"),
        *MAC_APP_BINARIES,
    ):
        if candidate.is_file():
            return candidate
    return None


def api_base(cfg: Config) -> str:
    """Ollama's native API root (without the OpenAI ``/v1`` suffix)."""
    base = cfg.llm.base_url.rstrip("/")
    return base[:-3] if base.endswith("/v1") else base


def is_local_endpoint(cfg: Config) -> bool:
    host = urlsplit(api_base(cfg)).hostname or ""
    return host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


def _ollama_host(cfg: Config) -> str:
    parts = urlsplit(api_base(cfg))
    host = parts.hostname or "127.0.0.1"
    port = parts.port or 11434
    return f"{host}:{port}"


def is_running(cfg: Config, timeout_s: float = 1.5) -> bool:
    try:
        import httpx

        with httpx.Client(timeout=timeout_s) as client:
            resp = client.get(f"{api_base(cfg)}/api/tags")
        return resp.status_code < 400
    except Exception:  # noqa: BLE001 - unreachable is a normal state
        return False


def installed_models(cfg: Config, timeout_s: float = 3.0) -> list[str]:
    try:
        import httpx

        with httpx.Client(timeout=timeout_s) as client:
            resp = client.get(f"{api_base(cfg)}/api/tags")
        resp.raise_for_status()
        return [str(item.get("name", "")) for item in resp.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return []


def has_model(cfg: Config) -> bool:
    want = cfg.llm.model
    short = want.split(":", 1)[0]
    return any(name == want or name.split(":", 1)[0] == short for name in installed_models(cfg))


def best_installed_model(cfg: Config) -> str | None:
    """Pick a usable chat model from what is already on disk.

    Prefers the configured model, then common small chat models, then any
    non-embedding model. This is what makes translation work when the user
    downloaded a different model than the default.
    """
    names = installed_models(cfg)
    if not names:
        return None
    want = cfg.llm.model
    short = want.split(":", 1)[0]
    for name in names:
        if name == want or name.split(":", 1)[0] == short:
            return want
    for preferred in ("qwen2.5:3b", "qwen2.5", "qwen2.5:1.5b", "llama3.2:3b", "llama3.2", "gemma3"):
        for name in names:
            if name == preferred or name.split(":", 1)[0] == preferred:
                return name
    for name in names:
        if "embed" not in name.lower():
            return name
    return None


def ensure_local_llm(
    cfg: Config,
    pull_missing: bool = False,
    progress: Progress | None = None,
) -> str | None:
    """Start a local Ollama and return a model that can actually be used.

    Returns ``None`` when no local installation/model exists; cloud endpoints
    are passed through unchanged. When ``pull_missing`` is true (translation
    or notes were requested) the configured model is downloaded automatically
    instead of leaving the user to pick one.
    """
    if not cfg.llm.enabled:
        return None
    if not is_local_endpoint(cfg):
        return cfg.llm.model
    if not is_running(cfg):
        binary = find_binary()
        if binary is None:
            return None
        try:
            start_server(cfg, binary=binary)
        except Exception as exc:  # noqa: BLE001 - notes are best-effort
            log.info("could not start Ollama: %s", exc)
            return None
    model = best_installed_model(cfg)
    if model is None and pull_missing:
        try:
            log.info("no chat model installed; fetching %r automatically", cfg.llm.model)
            pull_model(cfg, progress)
            model = cfg.llm.model
        except Exception as exc:  # noqa: BLE001 - chat will report the failure
            log.info("could not download %r: %s", cfg.llm.model, exc)
            return None
    if model and model != cfg.llm.model:
        log.info("using installed model %r instead of %r", model, cfg.llm.model)
        cfg.llm.model = model
    return model


def start_server(cfg: Config, binary: Path | None = None, wait_s: float = 30.0) -> None:
    """Start ``ollama serve`` detached and wait until it answers."""
    if is_running(cfg):
        return
    binary = binary or find_binary()
    if binary is None:
        raise RuntimeError("Ollama is not installed yet")

    log_dir = install_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "ollama.log"
    env = os.environ.copy()
    env.setdefault("OLLAMA_HOST", _ollama_host(cfg))
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    with log_path.open("ab") as log_file:
        subprocess.Popen(  # noqa: S603 - path comes from find_binary
            [str(binary), "serve"],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env=env,
            **kwargs,
        )

    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if is_running(cfg, timeout_s=1.0):
            return
        time.sleep(0.5)
    raise RuntimeError(f"Ollama did not start; see {log_path}")


def download_ollama(progress: Progress | None = None) -> Path:
    """Download and unpack the official Ollama build; return the binary."""
    key = _platform_key()
    url = DOWNLOAD_URLS[key]
    root = install_dir()
    root.mkdir(parents=True, exist_ok=True)
    suffix = ".zip" if key.startswith("windows") else (".tgz" if key == "darwin" else ".tar.zst")
    archive = root / f"ollama{suffix}"

    log.info("downloading Ollama from %s", url)
    request = urllib.request.Request(url, headers={"User-Agent": "cicada-local"})
    with urllib.request.urlopen(request, timeout=120) as resp, archive.open("wb") as fh:  # noqa: S310
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while chunk := resp.read(1024 * 1024):
            fh.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)

    if key.startswith("windows"):
        _safe_extract_zip(archive, root)
    elif key == "darwin":
        _safe_extract_tar(archive, root)
    else:
        _safe_extract_tar_zst(archive, root)
    archive.unlink(missing_ok=True)

    binary = bundled_binary(root)
    if binary is None:
        raise RuntimeError("Ollama downloaded but no executable was found in the archive")
    if sys.platform != "win32":
        binary.chmod(binary.stat().st_mode | 0o111)
    return binary


def _is_within(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _safe_extract_tar(archive: Path, target: Path) -> None:
    with tarfile.open(archive) as tar:
        members = [m for m in tar.getmembers() if _is_within(target, target / m.name)]
        try:
            tar.extractall(target, members=members, filter="data")
        except TypeError:  # Python < 3.12 has no filter=
            tar.extractall(target, members=members)


def _safe_extract_tar_zst(archive: Path, target: Path) -> None:
    import zstandard

    with (
        archive.open("rb") as fh,
        zstandard.ZstdDecompressor().stream_reader(fh) as stream,
        tarfile.open(fileobj=stream, mode="r|") as tar,
    ):
        for member in tar:
            if not _is_within(target, target / member.name):
                continue
            try:
                tar.extract(member, target, filter="data")
            except TypeError:  # Python < 3.12 has no filter=
                tar.extract(member, target)


def _safe_extract_zip(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        members = [m for m in zf.infolist() if _is_within(target, target / m.filename)]
        zf.extractall(target, members=members)


def pull_model(cfg: Config, progress: Progress | None = None) -> None:
    """Pull the configured model through Ollama's streaming API."""
    import httpx

    payload = {"model": cfg.llm.model, "stream": True}
    with (
        httpx.Client(timeout=None) as client,
        client.stream("POST", f"{api_base(cfg)}/api/pull", json=payload) as resp,
    ):
        resp.raise_for_status()
        for line in resp.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if error := event.get("error"):
                    raise RuntimeError(str(error))
                if progress:
                    progress(int(event.get("completed") or 0), int(event.get("total") or 0))


def prepare(cfg: Config, progress: Progress | None = None) -> Path:
    """Make notes/translation ready and return the Ollama binary in use."""
    binary = find_binary()
    if binary is None:
        binary = download_ollama(progress)
    if not is_running(cfg):
        start_server(cfg, binary=binary)
    if not has_model(cfg):
        pull_model(cfg, progress)
    return binary
