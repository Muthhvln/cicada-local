import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cicada.config import Config
from cicada.doctor import _ollama

MODELS = ["qwen2.5:3b", "llama3:8b"]


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server API
        payload = json.dumps({"object": "list", "data": [{"id": m} for m in MODELS]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


@pytest.fixture()
def base_url():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


def test_ollama_reports_the_configured_model(base_url):
    cfg = Config()
    cfg.llm.base_url = base_url
    cfg.llm.model = "qwen2.5:3b"
    check = _ollama(cfg)
    assert check.ok
    assert "qwen2.5:3b" in check.detail


def test_ollama_flags_a_missing_model(base_url):
    cfg = Config()
    cfg.llm.base_url = base_url
    cfg.llm.model = "qwen2.5:14b"
    check = _ollama(cfg)
    assert not check.ok
    assert "ollama pull qwen2.5:14b" in check.detail


def test_ollama_unreachable_is_not_critical():
    cfg = Config()
    cfg.llm.base_url = "http://127.0.0.1:9/v1"
    check = _ollama(cfg)
    assert not check.ok
    assert not check.critical
    assert "unreachable" in check.detail
