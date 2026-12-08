"""Command-line entry point.

    cicada transcribe meeting.wav        # offline file -> transcript + notes
    cicada record --title "Standup"      # live system audio (Ctrl-C to stop)
    cicada search budget                  # full-text search across meetings
    cicada meetings / show ID             # browse stored records
    cicada devices                        # list capture devices
    cicada models                         # fetch Silero + print Ollama hint
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import Config, default_model_dir
from .store import Store


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cicada", description="Local-first meeting transcription")
    parser.add_argument("--config", type=Path, help="path to cicada.toml")
    parser.add_argument("--db", type=Path, help="override SQLite database path")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--version", action="version", version=f"cicada-local {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_transcribe = sub.add_parser("transcribe", help="transcribe an audio/video file")
    p_transcribe.add_argument("file", type=Path)
    p_transcribe.add_argument("--title")
    p_transcribe.add_argument("--language", help="force a Whisper language code, e.g. 'en'")
    p_transcribe.add_argument("--translate", metavar="LANG", help="also translate notes into LANG")
    p_transcribe.add_argument("--no-summary", action="store_true")

    p_record = sub.add_parser("record", help="capture live system audio")
    p_record.add_argument("--title", default="Live meeting")
    p_record.add_argument("--duration", type=float, help="stop after N seconds (default: Ctrl-C)")
    p_record.add_argument("--translate", metavar="LANG")
    p_record.add_argument("--no-summary", action="store_true")
    p_record.add_argument("--mic", action="store_true", help="use the microphone instead of loopback")

    p_search = sub.add_parser("search", help="full-text search across all meetings")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)

    sub.add_parser("meetings", help="list stored meetings")

    p_show = sub.add_parser("show", help="print a meeting transcript and notes")
    p_show.add_argument("meeting_id", type=int)

    sub.add_parser("devices", help="list audio capture devices")
    sub.add_parser("models", help="download local models / print setup hints")
    return parser


def _config(args: argparse.Namespace) -> Config:
    cfg = Config.load(args.config)
    if args.db:
        cfg.store.path = str(args.db)
    return cfg


def _cmd_transcribe(args: argparse.Namespace, cfg: Config) -> int:
    from .pipeline import make_pipeline

    with Store(cfg.db_path()) as store:
        pipeline = make_pipeline(cfg, store)
        print(f"transcribing {args.file} …", file=sys.stderr)
        result = pipeline.process_file(
            args.file,
            title=args.title,
            summarize=not args.no_summary,
            translate_to=args.translate,
        )
    _print_meeting(result["meeting_id"], cfg)
    return 0


def _cmd_record(args: argparse.Namespace, cfg: Config) -> int:
    import time

    from .audio import AudioCapture
    from .pipeline import make_pipeline

    with Store(cfg.db_path()) as store:
        pipeline = make_pipeline(cfg, store)
        pipeline.begin(args.title, source="live")
        deadline = time.monotonic() + args.duration if args.duration else None
        try:
            with AudioCapture(
                sample_rate=cfg.audio.sample_rate,
                frame_size=cfg.audio.frame_size,
                device=cfg.audio.device,
                loopback=not args.mic,
            ) as capture:
                for frame in capture.frames():
                    for text in pipeline.feed(frame):
                        print(text, flush=True)
                    if deadline is not None and time.monotonic() >= deadline:
                        break
        except KeyboardInterrupt:
            print("\nstopping …", file=sys.stderr)
        result = pipeline.end(summarize=not args.no_summary, translate_to=args.translate)
    _print_meeting(result["meeting_id"], cfg)
    return 0


def _cmd_search(args: argparse.Namespace, cfg: Config) -> int:
    with Store(cfg.db_path()) as store:
        hits = store.search(args.query, limit=args.limit)
    if not hits:
        print("no matches")
        return 0
    for hit in hits:
        ts = f"{int(hit.segment.start_s // 60):02d}:{int(hit.segment.start_s % 60):02d}"
        print(f"[{hit.segment.meeting_id}] {ts}  {hit.meeting_title}")
        print(f"    {hit.snippet}")
    return 0


def _cmd_meetings(args: argparse.Namespace, cfg: Config) -> int:
    with Store(cfg.db_path()) as store:
        rows = store.list_meetings()
    if not rows:
        print("no meetings yet")
        return 0
    for row in rows:
        print(
            f"#{row['id']:<4} {row['started_at']}  {row['segment_count']:>3} seg  {row['title']}"
        )
    return 0


def _cmd_show(args: argparse.Namespace, cfg: Config) -> int:
    _print_meeting(args.meeting_id, cfg)
    return 0


def _print_meeting(meeting_id: int, cfg: Config) -> None:
    with Store(cfg.db_path()) as store:
        meeting = store.get_meeting(meeting_id)
        if not meeting:
            print(f"meeting {meeting_id} not found", file=sys.stderr)
            return
        print(f"# {meeting['title']}  ({meeting['started_at']})")
        for seg in store.segments(meeting_id):
            ts = f"{int(seg.start_s // 60):02d}:{int(seg.start_s % 60):02d}"
            print(f"[{ts}] {seg.text}")
        for kind in ("summary", "translation"):
            note = store.get_note(meeting_id, kind)
            if note:
                print(f"\n=== {kind} ===\n{note}")


def _cmd_devices(_args: argparse.Namespace, _cfg: Config) -> int:
    try:
        from .audio import list_devices

        for name in list_devices():
            print(name)
    except Exception as exc:  # noqa: BLE001
        print(f"could not enumerate devices: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_models(_args: argparse.Namespace, _cfg: Config) -> int:
    from .models import download_silero

    target = default_model_dir()
    path = download_silero(target)
    print(f"Silero VAD: {path}")
    print("Whisper: downloaded automatically on first transcription.")
    print("Notes model: run `ollama pull qwen2.5:3b` (needs https://ollama.com).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s: %(message)s")
    cfg = _config(args)

    handlers = {
        "transcribe": _cmd_transcribe,
        "record": _cmd_record,
        "search": _cmd_search,
        "meetings": _cmd_meetings,
        "show": _cmd_show,
        "devices": _cmd_devices,
        "models": _cmd_models,
    }
    try:
        return handlers[args.command](args, cfg)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
