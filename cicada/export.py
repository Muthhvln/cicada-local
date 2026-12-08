"""Export meetings to Markdown, SRT or JSON."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .store import Store


def _ts_srt(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ts_short(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "meeting"


def to_markdown(store: Store, meeting_id: int) -> str:
    meeting = store.get_meeting(meeting_id)
    if meeting is None:
        raise KeyError(f"meeting {meeting_id} not found")
    lines = [f"# {meeting['title']}", ""]
    lines.append(f"- **Started:** {meeting['started_at']}")
    if meeting.get("ended_at"):
        lines.append(f"- **Ended:** {meeting['ended_at']}")
    lines.append(f"- **Source:** {meeting['source']}")
    if meeting.get("language"):
        lines.append(f"- **Language:** {meeting['language']}")
    lines.append("")
    lines.append("## Transcript")
    lines.append("")
    segments = store.segments(meeting_id)
    if not segments:
        lines.append("_No speech detected._")
    for seg in segments:
        who = f"**{seg.speaker}:** " if seg.speaker else ""
        lines.append(f"`{_ts_short(seg.start_s)}` {who}{seg.text}")
    for kind in ("summary", "translation"):
        note = store.get_note(meeting_id, kind)
        if note:
            lines.append("")
            lines.append(f"## {kind.capitalize()}")
            lines.append("")
            lines.append(note)
    lines.append("")
    return "\n".join(lines)


def to_srt(store: Store, meeting_id: int) -> str:
    blocks = []
    for i, seg in enumerate(store.segments(meeting_id), start=1):
        text = f"{seg.speaker}: {seg.text}" if seg.speaker else seg.text
        blocks.append(f"{i}\n{_ts_srt(seg.start_s)} --> {_ts_srt(seg.end_s)}\n{text}\n")
    return "\n".join(blocks)


def to_json(store: Store, meeting_id: int) -> str:
    meeting = store.get_meeting(meeting_id)
    if meeting is None:
        raise KeyError(f"meeting {meeting_id} not found")
    payload = {
        "meeting": meeting,
        "segments": [
            {
                "start_s": s.start_s,
                "end_s": s.end_s,
                "speaker": s.speaker,
                "text": s.text,
            }
            for s in store.segments(meeting_id)
        ],
        "notes": {
            kind: store.get_note(meeting_id, kind)
            for kind in ("summary", "translation")
            if store.get_note(meeting_id, kind)
        },
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


EXPORTERS = {"md": to_markdown, "markdown": to_markdown, "srt": to_srt, "json": to_json}


def export_meeting(
    store: Store, meeting_id: int, fmt: str = "md", out: Path | None = None
) -> Path:
    if fmt not in EXPORTERS:
        raise ValueError(f"unknown format: {fmt!r} (use md, srt or json)")
    content = EXPORTERS[fmt](store, meeting_id)
    if out is None:
        meeting = store.get_meeting(meeting_id)
        title = _slug(meeting["title"] if meeting else str(meeting_id))
        out = store.path.parent / "exports" / f"{meeting_id:03d}-{title}.{fmt.split('_')[0]}"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    return out
