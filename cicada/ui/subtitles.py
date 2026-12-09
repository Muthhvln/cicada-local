"""Rolling subtitle buffer — pure Python, trivially unit-testable.

The Qt window renders what this model says is visible; all timing and
trimming logic lives here so it can be tested without a display.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Caption:
    text: str
    speaker: str | None
    start_s: float
    created_at: float
    expires_at: float
    source: str = ""


class SubtitleModel:
    def __init__(
        self,
        max_lines: int = 3,
        line_ttl_s: float = 6.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_lines = max(1, max_lines)
        self.line_ttl_s = max(0.5, line_ttl_s)
        self._clock = clock
        self._captions: deque[Caption] = deque(maxlen=self.max_lines)

    def push(
        self,
        text: str,
        speaker: str | None = None,
        start_s: float = 0.0,
        now: float | None = None,
    ) -> Caption | None:
        text = " ".join(text.split())
        if not text:
            return None
        return self._append(text, text, speaker, start_s, now)

    def push_translated(
        self,
        source: str,
        text: str,
        speaker: str | None = None,
        start_s: float = 0.0,
        now: float | None = None,
    ) -> Caption | None:
        """Show a translated caption alongside the original text."""
        source = " ".join((source or "").split())
        text = " ".join((text or source).split())
        if not source and not text:
            return None
        return self._append(text, source, speaker, start_s, now)

    def _append(
        self,
        text: str,
        source: str,
        speaker: str | None,
        start_s: float,
        now: float | None,
    ) -> Caption | None:
        now = self._clock() if now is None else now
        caption = Caption(
            text=text,
            speaker=speaker,
            start_s=start_s,
            created_at=now,
            expires_at=now + self.line_ttl_s,
            source=source,
        )
        self._captions.append(caption)
        return caption

    def visible(self, now: float | None = None) -> list[Caption]:
        now = self._clock() if now is None else now
        return [c for c in self._captions if c.expires_at > now]

    def lines(self, now: float | None = None) -> list[str]:
        return [format_caption(c) for c in self.visible(now)]

    def clear(self) -> None:
        self._captions.clear()


def format_caption(caption: Caption) -> str:
    if caption.speaker:
        return f"{caption.speaker}: {caption.text}"
    return caption.text
