import io
import tarfile
import zipfile

import pytest

from cicada import ollama_manager as om
from cicada.config import Config


def test_api_base_strips_openai_suffix():
    cfg = Config()
    assert om.api_base(cfg) == "http://localhost:11434"
    cfg.llm.base_url = "http://localhost:11434"
    assert om.api_base(cfg) == "http://localhost:11434"
    cfg.llm.base_url = "https://openrouter.ai/api/v1"
    assert om.api_base(cfg) == "https://openrouter.ai/api"


def test_local_endpoint_detection():
    cfg = Config()
    assert om.is_local_endpoint(cfg)
    cfg.llm.base_url = "https://api.openai.com/v1"
    assert not om.is_local_endpoint(cfg)


def test_find_binary_prefers_env_override(tmp_path, monkeypatch):
    binary = tmp_path / "ollama"
    binary.write_text("#!/bin/sh\n")
    monkeypatch.setenv("CICADA_OLLAMA", str(binary))
    assert om.find_binary() == binary


def test_bundled_binary_layouts(tmp_path):
    assert om.bundled_binary(tmp_path) is None
    binary = tmp_path / "bin" / "ollama"
    binary.parent.mkdir(parents=True)
    binary.write_text("x")
    assert om.bundled_binary(tmp_path) == binary


def test_safe_extract_zip_skips_traversal(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("bin/ollama", "ok")
        zf.writestr("../escaped.txt", "no")
    target = tmp_path / "out"
    target.mkdir()
    om._safe_extract_zip(archive, target)
    assert (target / "bin" / "ollama").read_text() == "ok"
    assert not (tmp_path / "escaped.txt").exists()


def test_safe_extract_tar_zst(tmp_path):
    zstandard = pytest.importorskip("zstandard")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        payload = b"ok"
        info = tarfile.TarInfo("bin/ollama")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    archive = tmp_path / "ollama.tar.zst"
    archive.write_bytes(zstandard.ZstdCompressor().compress(buffer.getvalue()))
    target = tmp_path / "out"
    target.mkdir()
    om._safe_extract_tar_zst(archive, target)
    assert (target / "bin" / "ollama").read_text() == "ok"


def test_safe_extract_tar_skips_traversal(tmp_path):
    archive = tmp_path / "bad.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        data = b"ok"
        info = tarfile.TarInfo("bin/ollama")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
        outside = tarfile.TarInfo("../escaped.txt")
        outside.size = len(data)
        tar.addfile(outside, io.BytesIO(data))
    target = tmp_path / "out"
    target.mkdir()
    om._safe_extract_tar(archive, target)
    assert (target / "bin" / "ollama").read_text() == "ok"
    assert not (tmp_path / "escaped.txt").exists()
