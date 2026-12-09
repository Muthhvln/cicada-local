# Cicada Local

[![CI](https://github.com/Muthhvln/cicada-local/actions/workflows/ci.yml/badge.svg)](https://github.com/Muthhvln/cicada-local/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**Local-first meeting transcription, live captions, translation and notes — free, offline, open source.**

Cicada Local is an independent, fully open-source take on the "meeting recorder that
writes your notes" idea. Where cloud-first apps require paid API keys for every
transcription, Cicada Local runs the entire pipeline on your machine:
system audio → voice detection → speech-to-text → local LLM → searchable SQLite.

No accounts, no per-minute billing, no audio leaving your laptop. Cloud providers are
**opt-in**, never required.

```
┌────────────┐   ┌───────────┐   ┌────────────────┐   ┌──────────────┐   ┌──────────────┐
│ Audio      │──▶│ Silero    │──▶│ faster-whisper │──▶│ Ollama       │──▶│ SQLite+FTS5  │
│ (loopback) │   │ VAD       │   │ STT (int8/fp16)│   │ qwen2.5:3b   │   │ records      │
└────────────┘   └───────────┘   └────────────────┘   └──────────────┘   └──────────────┘
                                                    └──▶ optional speaker clustering
```

Every box is an adapter behind a small interface, so swapping in a cloud model is a
config change, not a rewrite.

![Cicada live subtitle HUD](docs/hud.png)

## Why it's free

| Layer | Component | License |
| --- | --- | --- |
| Audio capture | `soundcard` (WASAPI / CoreAudio / PulseAudio-PipeWire) | BSD-3 |
| Voice detection | Silero VAD v5 (ONNX) | MIT |
| Speech-to-text | `faster-whisper` (CTranslate2) | MIT |
| Notes & translation | Ollama + Qwen2.5 3B | MIT / Apache-2.0 |
| Speaker labels | built-in MFCC clustering (numpy) | Apache-2.0 |
| HUD | PySide6 / Qt 6 | LGPL-3 |
| Storage & search | SQLite + FTS5 | Public domain |

You pay in CPU/GPU and RAM instead of dollars. The defaults (`base` Whisper + `qwen2.5:3b`)
run in real time on a 16 GB laptop; CUDA is used automatically when present.

## Requirements

- **Python 3.10–3.14** (wheels confirmed on 3.14).
- ~2 GB disk for models (Whisper `base` ≈ 150 MB, Qwen2.5 3B ≈ 2 GB).
- Any CPU; an NVIDIA GPU with CUDA is used automatically if present.
- Linux: PipeWire/PulseAudio; macOS/Windows: playback loopback works out of the box.

## Quick start

Run everything **from the repository root**.

```bash
git clone https://github.com/Muthhvln/cicada-local
cd cicada-local
./scripts/bootstrap.sh            # venv + deps + Silero + checks
source .venv/bin/activate         # bootstrap only activates its own process

./scripts/ollama.sh               # optional: local summaries/translation (Ctrl-C later)
# in a second terminal:
ollama pull qwen2.5:3b

cicada doctor                     # verify every layer
cicada transcribe meeting.wav     # offline file -> transcript + notes
cicada record --title "Standup"   # live system audio; Ctrl-C to stop
cicada hud                        # floating live-caption overlay
cicada search budget              # full-text search across every meeting
```

Don't want to activate? Every command also works through the wrapper:

```bash
./bin/cicada doctor
./bin/cicada hud
```

`meeting.wav` is *your* recording — any format ffmpeg/libsndfile can read (wav, mp3,
m4a, flac, ogg, mp4, mkv, …).

## Desktop app (no commands)

Install once, then use it from your application menu:

```bash
./scripts/install-desktop.sh
```

That creates a `Cicada Local` launcher, an icon, and a `cicada` command on your
`PATH`. From the app you can:

- **Record live captions** — opens the floating overlay; the same button becomes
  **Stop recording**, which saves the final segment and notes
- **Import file…** — transcribe any audio/video without touching a terminal
- **Browse & search** every stored meeting
- **Read notes** (summary and translation) next to the transcript
- **Export** to Markdown, SRT or JSON
- **Set up models…** — one-click download of the speech model, Ollama and the
  local AI model, with progress. No terminal and **no separate Ollama install**.
- **Settings** — model, language and translation target chosen from dropdowns
  (auto-detect plus every supported language), Ollama, overlay, database

On first launch the app offers that one-time setup automatically. Everything is
downloaded into Cicada's data folder and then runs offline.

![Cicada Local desktop app](docs/app.png)

![One-click setup inside the app](docs/setup.png)

You can also launch it with `cicada app` (or `./bin/cicada app` from a checkout).
Release archives ship two builds: `cicada` (terminal) and `Cicada Local`
(double-click; `.exe` on Windows, `.app` on macOS).

From a release archive you do not need the installer:

- **Windows** — unzip and double-click `Cicada Local.exe`
- **macOS** — unzip and open `Cicada Local.app` (right-click → Open the first time).
  The release app is x86_64 and runs on Apple Silicon through Rosetta.
- **Linux** — unzip and run `./Cicada Local`, or use `install-desktop.sh` from a checkout

## Try the demo

One command downloads a public-domain speech clip, transcribes it, searches the
result, and exports subtitles:

```bash
./scripts/demo.sh
./scripts/demo.sh talk.mp3 Hindi English   # your file, source language, target language
```

![Animated Cicada HUD demo](docs/hud-demo.gif)

With Nix, `nix develop` provides Python, ffmpeg and Ollama in one shell.

## Commands

| Command | Purpose |
| --- | --- |
| `cicada app` | Open the desktop application |
| `cicada setup` | Download Silero (and optionally Whisper), check the environment |
| `cicada doctor` | Explain what is missing and whether it is critical |
| `cicada transcribe FILE` | Offline decode → segment → transcribe → summarise |
| `cicada record` | Live capture (system loopback by default, `--mic` for mic) |
| `cicada hud` | Frameless always-on-top captions; `--language`, `--translate`, click-through |
| `cicada search QUERY` | FTS5 search with highlighted snippets |
| `cicada meetings` / `show ID` | Browse stored records |
| `cicada export ID --format srt` | Markdown, SRT or JSON export |
| `cicada languages` | List all supported language codes |
| `cicada devices` | Enumerate capture devices |

## The HUD

`cicada hud` runs a translucent overlay above your call. It shows the last few
captions, colours speakers, and never steals focus. When translation is enabled each
caption is shown as two synced lines — the original source text above the bold
translated line. Double-click the panel to toggle **click-through** (mouse events
pass to the app underneath); drag to move it; `Esc`/closing ends the meeting and
writes notes. Clicking **Stop recording** in the desktop app also closes the overlay
once the final segment is saved.

Tune it in `cicada.toml`:

```toml
[ui]
max_lines = 3
line_ttl_s = 6.0
opacity = 0.82
font_size = 26
position = "bottom"   # bottom | top | center
click_through = false
```

The HUD is a thin view over `SubtitleModel`; the same pipeline drives `record`,
`transcribe`, or any future tray/socket front-end.

## Languages & translation

Whisper auto-detects the spoken language by default. On short or noisy chunks it
sometimes guesses English; forcing the language is both faster and more accurate.
Codes and names both work:

```bash
cicada languages                                  # list all 100 codes
cicada transcribe meeting.mp3 --language te       # Telugu (or --language Telugu)
cicada hud --language hi                          # Hindi live captions
cicada record --language es --model small         # Spanish, better accuracy
```

Use codes (`en`, `hi`, `te`, `ta`, `es`, `fr`, `de`, `zh`, `ja`, …) or names.
The `base` model is multilingual but weak on non-English speech; `--model small`
or `medium` is a large accuracy jump (Telugu/Hindi become native script instead
of romanised guesses). Model files download once, on first use.

To *translate* captions into another language, keep Whisper transcribing the source
language and let the local LLM translate each finished caption:

```bash
cicada hud --translate English          # Telugu/Hindi speech -> English captions
cicada hud --language te --translate English
cicada transcribe meeting.mp3 --translate English
```

Or set it once in `cicada.toml` (applies to HUD, record and files):

```toml
[llm]
enabled = true
translate_to = "English"
```

Translation needs a local LLM. **In the desktop app you do not install Ollama or
choose a model yourself:** open **Set up models…** (or accept the first-launch
offer) and Cicada downloads Ollama and `qwen2.5:3b` for you. If a different chat
model is already installed it is reused automatically; if none is installed, the
configured model is fetched the first time translation runs. Terminal users can
instead run `ollama serve` and `ollama pull qwen2.5:3b`, or point `[llm]` at any
OpenAI-compatible endpoint. If it is unavailable, captions fall back to the
original language instead of disappearing. The stored transcript always keeps the
source language; the translated text is saved as a `translation` note at the end.
Whisper's built-in `--task translate` (English-only) is not exposed because the
LLM route supports any target language.

## Speaker labels (beta)

Local diarization is opt-in because it is a heuristic, not a neural pipeline:

```toml
[diarize]
enabled = true
threshold = 0.86
max_speakers = 6
```

It computes MFCC statistics per speech segment and clusters them online with cosine
similarity. It separates two or three distinct voices well, and never runs unless asked,
so default transcripts stay untouched.

## Configuration

All defaults are local. Copy [`cicada.example.toml`](cicada.example.toml) to
`cicada.toml` (project dir) or `~/.local/share/cicada/cicada.toml`:

```toml
[stt]
model = "small"          # better accuracy, still CPU-friendly
language = "en"

[llm]
translate_to = "English" # add a translated copy of the transcript
```

Environment overrides: `CICADA_DATA_DIR`, `CICADA_DB`, `CICADA_LLM_BASE_URL`,
`CICADA_LLM_MODEL`, `CICADA_LLM_API_KEY`.

**Switching to the cloud later** is a config change — Ollama speaks the
OpenAI-compatible API:

```toml
[llm]
base_url = "https://openrouter.ai/api/v1"
model = "qwen/qwen-2.5-7b-instruct"
api_key = "sk-..."
```

## Architecture

```
cicada/
  audio.py      file decode, resampling, live loopback/mic capture
  vad.py        Silero VAD + energy fallback + streaming segmenter
  stt.py        faster-whisper adapter (auto CPU/CUDA)
  diarize.py    MFCC speaker clustering (optional)
  llm.py        Ollama / OpenAI-compatible client (notes, translation)
  store.py      SQLite schema, FTS5 index, search
  pipeline.py   frames → segments → transcript → notes (UI-agnostic core)
  export.py     Markdown / SRT / JSON
  doctor.py     environment diagnostics
  cli.py        command-line front-end
  ui/           PySide6 HUD (optional, LGPL)
```

`MeetingPipeline` emits `SegmentEvent`s through an `on_segment` callback, which is how the
HUD stays decoupled: the core never imports Qt.

### Design notes

- **Silero VAD runs first**, so Whisper never wastes cycles on silence and
  hallucination on quiet audio is avoided.
- **Segment-bounded transcription** (`condition_on_previous_text=False`) keeps each
  chunk independent, which is what makes real-time subtitles stable.
- **FTS5 with external content** means one source of truth for text plus instant search.
- **No model weights in git** — they are fetched on demand and ignored.
- **Notes are best-effort**: a missing Ollama never blocks a meeting from being saved.

## Running on NixOS

From source (recommended — avoids the NixOS ELF loader problem):

```bash
git clone https://github.com/Muthhvln/cicada-local.git
cd cicada-local
./scripts/bootstrap.sh      # venv, deps, Silero, loader wiring
./bin/cicada doctor         # check audio, models and Ollama
./bin/cicada app            # open the desktop app
```

Or use the flake dev shell, which provides Python, ffmpeg, libsndfile and Ollama:

```bash
nix develop
./bin/cicada app
```

To install a launcher and icon into your app menu:

```bash
./scripts/install-desktop.sh
```

The prebuilt release binary must be run through an FHS environment on NixOS:

```bash
nix-shell -p steam-run --run 'steam-run ./dist/Cicada Local'   # desktop
nix-shell -p steam-run --run 'steam-run ./dist/cicada doctor'  # CLI
```

For a persistent Ollama service add `services.ollama.enable = true;` to your NixOS
configuration (or run `systemctl --user enable --now ollama`). The app can also
install and start Ollama itself via **Set up models…**.

## Packaging

```bash
pip install -e ".[ui,build]"
python scripts/build.py          # -> dist/cicada (or dist/cicada.exe)
```

The PyInstaller bundle includes the engines and the Qt HUD but **not** model weights;
first run downloads Silero and Whisper into the user data dir. Tagging `v*` triggers
`.github/workflows/release.yml`, which tests and publishes the Linux and Windows
archives. macOS is built by `.github/workflows/release-macos.yml`: GitHub-hosted
macOS runners have been scarce since November 2026, so the macOS asset can lag
behind (or be missing) without affecting the other platforms. On macOS you can
always install from source with `./scripts/bootstrap.sh`.

## Development

```bash
nix develop                             # or: ./scripts/bootstrap.sh
pip install -e ".[ui,dev,build]"
ruff check .
pytest
./scripts/build.py                      # -> dist/cicada
./scripts/build.py --app                # -> dist/Cicada Local
```

On NixOS use the dev shell (the bare system Python cannot load the pip wheels);
`ruff` is available via `nix-shell -p ruff --run "ruff check ."`.

The default suite is offline and fast: heavy dependencies are imported lazily and the
pipeline is tested with deterministic fakes. Real-model checks are opt-in:

```bash
CICADA_INTEGRATION=1 CICADA_TEST_AUDIO=/path/to/speech.wav \
  pytest tests/test_integration_real.py -v
```

UI tests run with `QT_QPA_PLATFORM=offscreen` and skip automatically if Qt cannot load.

## Troubleshooting

- Run `cicada doctor` first. It separates critical problems (missing VAD/STT) from
  optional ones (no Ollama, no GPU) and prints the model directory.
- **No audio device / loopback missing (Linux):** install `libpulse`; PipeWire's
  PulseAudio compatibility provides loopback. Then `cicada devices`.
- **Notes/translation empty:** in the desktop app open **Set up models…** — it
  installs and starts Ollama and pulls the model. Terminal users: run
  `./scripts/ollama.sh`, then `ollama pull qwen2.5:3b`. `cicada doctor` now tells
  you if the model is missing.
- **Non-English text is gibberish:** use `--model small` (or `medium`) and force the
  language, e.g. `cicada transcribe talk.mp3 --model small --language te`. Hindi is
  good with `small`; Telugu/Tamil usually need `medium` or `large-v3`.
- **Ollama disappears after reboot (NixOS):** `./scripts/ollama.sh` is a foreground
  helper. For a persistent service add `services.ollama.enable = true;` to your NixOS
  configuration, or run `systemctl --user enable --now ollama` on a normal distro.
- **“NixOS cannot run dynamically linked executables”** when using a release binary:
  NixOS does not use the standard ELF loader. Use `./scripts/install-desktop.sh`
  (recommended), `nix develop`, or the Python install instead.
- **Desktop entry missing:** run `./scripts/install-desktop.sh`, then log out/in (or
  `update-desktop-database`). Launch with `cicada app` to verify.
- **Whisper invents phrases on music/noise:** low-confidence segments are filtered by
  default. To be stricter, raise `[stt] log_prob_threshold` toward `-0.5`, lower
  `compression_ratio_threshold` to `2.0`, or use `model = "small"`. Pass
  `filter_hallucinations = false` to see everything again.
- **NixOS:** pip wheels need system libraries on the loader path; use the provided
  `flake.nix` dev shell rather than the bare system Python.
- **HUD import error on a headless box:** expected; the CLI and `record` still work.

## Privacy

Audio never leaves the device by default. The only network calls in the default
configuration are the first-run model downloads. Your database lives at
`~/.local/share/cicada/cicada.db` and is excluded from git.

## License

Apache-2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). PySide6 is LGPL-3 and is
an optional, dynamically linked front-end.
