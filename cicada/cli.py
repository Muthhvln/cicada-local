"""Command-line entry point.

    cicada app                           # desktop application (click-to-run)
    cicada setup                         # fetch models, check everything
    cicada doctor                        # explain environment problems
    cicada transcribe meeting.wav        # offline file -> transcript + notes
    cicada record --title "Standup"      # live system audio (Ctrl-C to stop)
    cicada hud                           # floating live-caption overlay
    cicada search budget                 # full-text search across meetings
    cicada meetings / show ID             # browse stored records
    cicada export ID --format srt         # markdown / srt / json
    cicada devices                        # list capture devices
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import Config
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
    p_transcribe.add_argument("--language", help="force a language: 'hi', 'Hindi', …")
    p_transcribe.add_argument("--model", help="override the Whisper model (tiny|base|small|medium|large-v3)")
    p_transcribe.add_argument(
        "--translate", metavar="LANG", help="translate captions/notes into LANG (needs the LLM)"
    )
    p_transcribe.add_argument("--no-summary", action="store_true")

    p_record = sub.add_parser("record", help="capture live system audio")
    p_record.add_argument("--title", default="Live meeting")
    p_record.add_argument("--duration", type=float, help="stop after N seconds (default: Ctrl-C)")
    p_record.add_argument("--language", help="force a language: 'hi', 'Hindi', …")
    p_record.add_argument("--model", help="override the Whisper model (tiny|base|small|medium|large-v3)")
    p_record.add_argument("--translate", metavar="LANG", help="translate captions/notes into LANG")
    p_record.add_argument("--no-summary", action="store_true")
    p_record.add_argument("--mic", action="store_true", help="use the microphone instead of loopback")

    p_hud = sub.add_parser("hud", help="floating live-caption overlay")
    p_hud.add_argument("--title", default="Live meeting")
    p_hud.add_argument("--duration", type=float, help="close after N seconds")
    p_hud.add_argument("--language", help="force a language: 'hi', 'Hindi', …")
    p_hud.add_argument("--model", help="override the Whisper model (tiny|base|small|medium|large-v3)")
    p_hud.add_argument("--translate", metavar="LANG", help="show captions translated into LANG")
    p_hud.add_argument("--mic", action="store_true", help="use the microphone instead of loopback")

    p_search = sub.add_parser("search", help="full-text search across all meetings")
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=20)

    sub.add_parser("meetings", help="list stored meetings")

    p_show = sub.add_parser("show", help="print a meeting transcript and notes")
    p_show.add_argument("meeting_id", type=int)

    p_export = sub.add_parser("export", help="export a meeting to md, srt or json")
    p_export.add_argument("meeting_id", type=int)
    p_export.add_argument("--format", default="md", choices=["md", "markdown", "srt", "json"])
    p_export.add_argument("--out", type=Path, help="output path (default: <data>/exports/)")

    sub.add_parser("app", help="open the desktop application")
    sub.add_parser("languages", help="list supported language codes")
    sub.add_parser("devices", help="list audio capture devices")
    sub.add_parser("doctor", help="check the local environment")

    p_setup = sub.add_parser("setup", help="download models and verify the environment")
    p_setup.add_argument("--stt-model", help="Whisper model to prefetch (default: config value)")
    p_setup.add_argument("--no-whisper", action="store_true", help="skip the Whisper download")

    p_models = sub.add_parser("models", help="download model assets")
    p_models.add_argument("--prefetch-whisper", action="store_true")
    p_models.add_argument("--stt-model")

    return parser


def _config(args: argparse.Namespace) -> Config:
    cfg = Config.load(args.config)
    if args.db:
        cfg.store.path = str(args.db)
    return cfg


def _apply_capture_options(args: argparse.Namespace, cfg: Config) -> None:
    """Apply --language/--model/--translate shared by transcribe/record/hud."""
    from .languages import resolve_code, resolve_name

    if getattr(args, "language", None):
        cfg.stt.language = resolve_code(args.language)
    if getattr(args, "model", None):
        cfg.stt.model = args.model
    if getattr(args, "translate", None):
        cfg.llm.translate_to = resolve_name(args.translate)


# -- commands --------------------------------------------------------------
def _cmd_transcribe(args: argparse.Namespace, cfg: Config) -> int:
    from .pipeline import make_pipeline

    try:
        _apply_capture_options(args, cfg)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("hint: run `cicada languages` to see supported codes", file=sys.stderr)
        return 2

    path = args.file.expanduser()
    if not path.is_file():
        print(f"error: file not found: {path}", file=sys.stderr)
        print(
            "hint: pass a real audio/video file (wav, mp3, m4a, flac, mp4, mkv, …)",
            file=sys.stderr,
        )
        return 2

    with Store(cfg.db_path()) as store:
        pipeline = make_pipeline(cfg, store)
        print(f"transcribing {path} …", file=sys.stderr)
        try:
            result = pipeline.process_file(
                path,
                title=args.title,
                summarize=not args.no_summary,
                translate_to=args.translate,
            )
        except (RuntimeError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    _print_meeting(result["meeting_id"], cfg)
    return 0


def _cmd_record(args: argparse.Namespace, cfg: Config) -> int:
    import time

    from .audio import AudioCapture
    from .pipeline import FramePump, make_pipeline

    try:
        _apply_capture_options(args, cfg)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("hint: run `cicada languages` to see supported codes", file=sys.stderr)
        return 2

    with Store(cfg.db_path()) as store:
        pipeline = make_pipeline(cfg, store)
        pipeline.on_segment = lambda event: print(event.text, flush=True)
        pipeline.begin(args.title, source="live")
        deadline = time.monotonic() + args.duration if args.duration else None
        pump = FramePump(pipeline)
        try:
            with AudioCapture(
                sample_rate=cfg.audio.sample_rate,
                frame_size=cfg.audio.frame_size,
                device=cfg.audio.device,
                loopback=not args.mic,
            ) as capture:
                for frame in capture.frames():
                    pump.push(frame)
                    if deadline is not None and time.monotonic() >= deadline:
                        break
        except KeyboardInterrupt:
            print("\nstopping …", file=sys.stderr)
        finally:
            pump.close()
            if pump.dropped:
                print(f"note: dropped {pump.dropped} frames (CPU behind)", file=sys.stderr)
        result = pipeline.end(summarize=not args.no_summary, translate_to=args.translate)
    _print_meeting(result["meeting_id"], cfg)
    return 0


def _cmd_hud(args: argparse.Namespace, cfg: Config) -> int:
    from .ui import available

    if not available():
        print(
            "the HUD needs PySide6: pip install 'cicada-local[ui]'",
            file=sys.stderr,
        )
        return 1
    from .ui.app import run_hud

    try:
        _apply_capture_options(args, cfg)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("hint: run `cicada languages` to see supported codes", file=sys.stderr)
        return 2

    return run_hud(cfg, title=args.title, mic=args.mic, duration_s=args.duration)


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
        print(f"#{row['id']:<4} {row['started_at']}  {row['segment_count']:>3} seg  {row['title']}")
    return 0


def _cmd_show(args: argparse.Namespace, cfg: Config) -> int:
    _print_meeting(args.meeting_id, cfg)
    return 0


def _cmd_export(args: argparse.Namespace, cfg: Config) -> int:
    from .export import export_meeting

    with Store(cfg.db_path()) as store:
        try:
            path = export_meeting(store, args.meeting_id, fmt=args.format, out=args.out)
        except KeyError as exc:
            print(exc.args[0], file=sys.stderr)
            return 1
    print(path)
    return 0


def _cmd_app(_args: argparse.Namespace, cfg: Config) -> int:
    from .ui import available

    if not available():
        print("the desktop app needs PySide6: pip install 'cicada-local[ui]'", file=sys.stderr)
        return 1
    from .ui.desktop import run_app

    return run_app(cfg)


def _cmd_languages(_args: argparse.Namespace, _cfg: Config) -> int:
    from .languages import format_table

    print("Whisper transcription languages (use the code or the name):\n")
    print(format_table())
    print("\nTranslation targets can be any language name, e.g. --translate English")
    return 0


def _cmd_devices(_args: argparse.Namespace, _cfg: Config) -> int:
    try:
        from .audio import list_devices

        for name in list_devices():
            print(name)
    except Exception as exc:  # noqa: BLE001
        print(f"could not enumerate devices: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_doctor(_args: argparse.Namespace, cfg: Config) -> int:
    from .doctor import has_critical_failure, render, run_checks

    checks = run_checks(cfg)
    print(render(checks))
    print(f"\nmodels: {cfg.vad_model_path().parent}")
    return 1 if has_critical_failure(checks) else 0


def _cmd_setup(args: argparse.Namespace, cfg: Config) -> int:
    from .doctor import has_critical_failure, render, run_checks
    from .models import download_silero, prefetch_whisper

    silero = download_silero(cfg.vad_model_path().parent)
    print(f"✓ Silero VAD: {silero}")

    if not args.no_whisper:
        model = args.stt_model or cfg.stt.model
        print(f"↓ Whisper '{model}' (first download may take a minute) …")
        prefetch_whisper(model, download_root=None)
        print(f"✓ Whisper '{model}' ready")

    print("→ Notes model: run `ollama pull qwen2.5:3b` (https://ollama.com)")
    checks = run_checks(cfg)
    print()
    print(render(checks))
    return 1 if has_critical_failure(checks) else 0


def _cmd_models(args: argparse.Namespace, cfg: Config) -> int:
    from .models import download_silero, prefetch_whisper

    path = download_silero(cfg.vad_model_path().parent)
    print(f"Silero VAD: {path}")
    if args.prefetch_whisper:
        model = args.stt_model or cfg.stt.model
        print(f"↓ Whisper '{model}' …")
        prefetch_whisper(model)
    print("Whisper: downloaded automatically on first transcription.")
    print("Notes model: run `ollama pull qwen2.5:3b` (needs https://ollama.com).")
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
            who = f"{seg.speaker}: " if seg.speaker else ""
            print(f"[{ts}] {who}{seg.text}")
        for kind in ("summary", "translation"):
            note = store.get_note(meeting_id, kind)
            if note:
                print(f"\n=== {kind} ===\n{note}")


def _configure_stdio() -> None:
    """Use UTF-8 for redirected output (Windows defaults to cp1252)."""
    import contextlib

    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s: %(message)s")
    if args.log_level != "DEBUG":
        # Library chatter (HF HTTP calls, per-chunk decoder stats) is noise for users.
        for noisy in (
            "httpx",
            "httpx2",
            "httpcore",
            "httpcore2",
            "urllib3",
            "faster_whisper",
            "huggingface_hub",
            "filelock",
            "onnxruntime",
        ):
            logging.getLogger(noisy).setLevel(logging.WARNING)
    cfg = _config(args)

    handlers = {
        "transcribe": _cmd_transcribe,
        "record": _cmd_record,
        "hud": _cmd_hud,
        "search": _cmd_search,
        "meetings": _cmd_meetings,
        "show": _cmd_show,
        "export": _cmd_export,
        "app": _cmd_app,
        "languages": _cmd_languages,
        "devices": _cmd_devices,
        "doctor": _cmd_doctor,
        "setup": _cmd_setup,
        "models": _cmd_models,
    }
    try:
        return handlers[args.command](args, cfg)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
