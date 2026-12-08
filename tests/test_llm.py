import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from cicada.llm import OllamaLLM

REPLY = "## Summary\n- shipped it"


class _Handler(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append(
            {"path": self.path, "body": body, "auth": self.headers.get("Authorization")}
        )
        payload = json.dumps(
            {"choices": [{"message": {"role": "assistant", "content": REPLY}}]}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):  # silence test output
        pass


@pytest.fixture()
def server():
    _Handler.requests = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/v1"
    httpd.shutdown()


def test_chat_posts_openai_compatible_payload(server):
    llm = OllamaLLM(base_url=server, model="qwen2.5:3b", api_key="ollama")
    assert llm.summarize("hello transcript") == REPLY

    req = _Handler.requests[-1]
    assert req["path"] == "/v1/chat/completions"
    assert req["body"]["model"] == "qwen2.5:3b"
    assert req["body"]["messages"][0]["role"] == "system"
    assert "hello transcript" in req["body"]["messages"][1]["content"]
    assert req["auth"] == "Bearer ollama"


def test_translate_prompt_targets_language(server):
    llm = OllamaLLM(base_url=server, model="m")
    llm.translate("bonjour", "English")
    user = _Handler.requests[-1]["body"]["messages"][1]["content"]
    assert "English" in user and "bonjour" in user
