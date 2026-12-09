"""Local LLM adapter (Ollama) for notes, summaries and translation.

Ollama exposes an OpenAI-compatible endpoint at ``/v1``, so this same
client works against any OpenAI-compatible server: point ``base_url`` at
OpenRouter/OpenAI/ZenMux and set ``api_key`` to opt into the cloud.
"""

from __future__ import annotations

import logging
from typing import Protocol

log = logging.getLogger(__name__)

SUMMARY_SYSTEM = (
    "You are a concise meeting assistant. Given a raw transcript, produce Markdown with "
    "three sections: '## Summary' (3-6 bullets), '## Decisions' (or 'None'), and "
    "'## Action items' as a checklist with owners when mentioned. Do not invent details."
)

TRANSLATE_SYSTEM = (
    "You are a professional translator. Translate the user's text faithfully into the "
    "requested language. Preserve line breaks and names. Never repeat sentences, never "
    "summarise, and output only the translation with no commentary."
)


class LLM(Protocol):
    def chat(self, system: str, user: str) -> str: ...


class OllamaLLM:
    def __init__(
        self,
        base_url: str = "http://localhost:11434/v1",
        model: str = "qwen2.5:3b",
        api_key: str = "ollama",
        timeout_s: float = 180.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s

    def chat(self, system: str, user: str) -> str:
        import httpx

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
            "stream": False,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        with httpx.Client(timeout=self.timeout_s) as client:
            resp = client.post(f"{self.base_url}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"].strip()

    def summarize(self, transcript: str) -> str:
        return self.chat(SUMMARY_SYSTEM, transcript)

    def translate(self, text: str, target_language: str) -> str:
        return self.chat(
            TRANSLATE_SYSTEM,
            f"Translate the following transcript into {target_language}:\n\n{text}",
        )


class ManagedOllamaLLM(OllamaLLM):
    """Ollama client that starts the server and picks a model on first use.

    This is what makes translation work without the user starting anything:
    the first summary/translation lazily ensures the local server is up and
    falls back to an installed model when the configured one is missing.
    """

    def __init__(self, config, **kwargs) -> None:
        super().__init__(
            config.llm.base_url,
            config.llm.model,
            config.llm.api_key,
            config.llm.timeout_s,
            **kwargs,
        )
        self._config = config
        self._prepared = False

    def _prepare(self) -> None:
        if self._prepared:
            return
        self._prepared = True
        try:
            from .ollama_manager import ensure_local_llm

            # Translation is requested but no chat model may be installed yet.
            # Pull the configured one automatically so the user never has to
            # choose or fetch a model by hand.
            model = ensure_local_llm(self._config, pull_missing=True)
            if model:
                self.model = model
        except Exception as exc:  # noqa: BLE001 - chat will surface a clear error
            log.info("could not prepare the local LLM: %s", exc)

    def chat(self, system: str, user: str) -> str:
        self._prepare()
        return super().chat(system, user)


class NullLLM:
    def chat(self, system: str, user: str) -> str:
        return ""

    def summarize(self, transcript: str) -> str:
        return ""

    def translate(self, text: str, target_language: str) -> str:
        return ""
