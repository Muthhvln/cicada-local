# Changelog

All notable changes to Cicada Local are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/); versions use SemVer.

## [0.4.3] — 2026-12-09

### Added
- Language picker in the desktop Settings (Speech and Notes & translation tabs) so
  the spoken language and the translation target can be selected from dropdowns
  instead of typing codes or names.
- Overlay now shows the source caption and the translated caption together,
  clearly visible (source line plus bold translation).

### Fixed
- Clicking **Stop recording** now closes the overlay window after the meeting is
  saved.
- Clearer overlay text rendering and larger default caption font.

## [0.4.2] — 2026-12-09

### Fixed
- **Auto-detect language** now detects once per meeting and reuses the result,
  instead of re-detecting unreliable short snippets for every caption.
- **Translation works without manual setup**: the local Ollama server is
  started automatically, any installed chat model is reused, and the configured
  model is downloaded automatically the first time translation or notes run.
- **Translation no longer slows file imports**: imported files translate the
  final transcript once instead of calling the LLM for every VAD segment.
- **Setup no longer pops up on every launch**: a successful setup is recorded,
  and a stopped Ollama server or a missing model is prepared lazily instead of
  triggering the first-run dialog again.
- **Stop recording button**: the desktop Record button now toggles to
  “Stop recording”, which stops capture, flushes the last segment and saves
  notes before the app returns to idle.

### Changed
- Transcription is faster on multi-core CPUs: faster-whisper now uses all
  available threads, and the speech model is loaded before capture begins so
  the first caption is not delayed.

## [0.4.1] — 2026-12-09

### Fixed
- Notes tab renders Markdown headings and bullets instead of raw `##` markers.

## [0.4.0] — 2026-12-09

### Added
- **In-app one-click setup** (`Set up models…`) downloads the speech detector,
  the chosen Whisper model, Ollama and `qwen2.5:3b` with progress — no terminal
  and no separate Ollama installation. Offered automatically on first launch.
- Ollama is started and managed by the app (`cicada.ollama_manager`), including
  detection of existing system installs on Linux, macOS and Windows.
- Windowed desktop build (`Cicada Local`) shipped next to the terminal binary in
  releases; `python scripts/build.py --app`.

### Fixed
- Windows `cp1252` consoles no longer crash on checkmark output (`doctor`,
  installer and build scripts).
- macOS CI is advisory when hosted runners are unavailable, so Linux/Windows
  results still gate the build.

## [0.3.0] — 2026-12-08

### Added
- PySide6 floating subtitle HUD (`cicada hud`): translucent, always-on-top,
  draggable, double-click click-through, auto-sizing, speaker colours.
- Optional local speaker diarization (MFCC + online cosine clustering), opt-in.
- `cicada doctor` environment diagnostics with critical vs. optional failures.
- `cicada setup` first-run model downloader (Silero + Whisper prefetch).
- Export to Markdown, SRT and JSON (`cicada export`).
- Non-blocking `FramePump` so transcription never drops captured audio.
- PyInstaller spec, `scripts/build.py`, and tag-driven release workflow for
  Linux/macOS/Windows.
- Real-model integration tests (opt-in) and headless HUD render tests.
- `--language` on `hud` and `record`, and per-caption live translation
  (`--translate LANG` / `[llm] translate_to`) for any target language.
- `cicada languages`; language flags accept codes *or* names (`hi` / `Hindi`).
- `--model` override on `transcribe`, `record` and `hud`.
- `doctor` now reports whether the configured LLM model is actually pulled.
- One-command demo (`scripts/demo.sh`, `make demo`) and an animated HUD GIF.
- Desktop application (`cicada app`): record, import, browse, search, notes,
  exports and settings, with no terminal required.
- One-shot Linux installer (`scripts/install-desktop.sh`) adding an app-menu
  entry, icon and `cicada` command.
- Release archives now include a windowed desktop build (`Cicada Local`) next to
  the console binary (`cicada`).

### Fixed
- Qt parsed `#RRGGBBAA` spans as `#AARRGGBB`, tinting HUD text teal.
- HUD wrote to SQLite from the capture thread (now a serialized connection).
- `show --db` read the default database instead of the override.
- `process_frames` returned `0` after ending the meeting.
- Energy VAD classified digital silence as speech after its noise floor collapsed.
- `transcribe --language` was parsed but never applied; empty `language = ""` now
  means autodetect instead of being passed to Whisper as a literal code.
- Requirements were capped below Python 3.13 despite working wheels.

## [0.1.0] — 2026-12-08

### Added
- Headless pipeline: Silero VAD → faster-whisper → SQLite FTS5 → Ollama notes.
- CLI: `transcribe`, `record`, `search`, `meetings`, `show`, `devices`, `models`.
- Apache-2.0 license, NOTICE, docs, Nix dev shell and CI matrix.
