# Cicada Local

**Local-first meeting transcription, translation and notes — free, offline, and open source.**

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
```

Every box is an adapter behind a small interface, so swapping in a cloud model is a
config change, not a rewrite.

## Why it's free

| Layer | Component | License |
| --- | --- | --- |
| Audio capture | `soundcard` (WASAPI / CoreAudio / PulseAudio-PipeWire) | BSD-3 |
| Voice detection | Silero VAD v5 (ONNX) | MIT |
| Speech-to-text | `faster-whisper` (CTranslate2) | MIT |
| Notes & translation | Ollama + Qwen2.5 3B | MIT / Apache-2.0 |
| Storage & search | SQLite + FTS5 | Public domain |

You pay in CPU/GPU and RAM instead of dollars. The defaults (`base` Whisper + `qwen2.5:3b`)
are sized to run in real time on a 16 GB laptop, GPU optional.

## Requirements

- **Python 3.11 or 3.12** (3.13/3.14 do not have `onnxruntime` wheels yet).
- ~2 GB disk for models (Whisper `base` ≈ 150 MB, Qwen2.5 3B ≈ 2 GB).
- Any CPU; an NVIDIA GPU with CUDA is used automatically if present.
- Linux: PipeWire/PulseAudio; macOS/Windows: no extra setup for playback loopback.

## Quick start

```bash
git clone https://github.com/your-org/cicada-local
cd cicada-local
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e .

cicada models                 # downloads Silero VAD, prints Ollama instructions
ollama pull qwen2.5:3b        # local notes model (install Ollama first)

cicada devices                # list loopback + microphone devices
cicada transcribe meeting.wav # -> transcript, searchable record, summary
cicada record --title "Standup"   # live system audio; Ctrl-C to stop
cicada search budget          # full-text search across every meeting
```

With Nix, `nix develop` gives you Python 3.11, ffmpeg and Ollama in one shell.

## Commands

| Command | Purpose |
| --- | --- |
| `cicada transcribe FILE` | Offline decode → segment → transcribe → summarise |
| `cicada record` | Live capture (system loopback by default, `--mic` for mic) |
| `cicada search QUERY` | FTS5 search with highlighted snippets |
| `cicada meetings` / `show ID` | Browse stored records |
| `cicada devices` | Enumerate capture devices |
| `cicada models` | Fetch VAD weights / print model setup |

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
  audio.py     file decode, resampling, live loopback/mic capture
  vad.py       Silero VAD + energy fallback + streaming segmenter
  stt.py       faster-whisper adapter (auto CPU/CUDA)
  llm.py       Ollama / OpenAI-compatible client (notes, translation)
  store.py     SQLite schema, FTS5 index, search
  pipeline.py  frames → segments → transcript → notes (UI-agnostic core)
  cli.py       command-line front-end
```

The core is deliberately headless and platform-free, mirroring Cicada's decoupled
meeting engines. A GTK/PySide HUD, a tray app, or a server endpoint can all drive
`MeetingPipeline` without touching audio or storage code.

### Design notes

- **Silero VAD runs first**, so Whisper never wastes cycles on silence and
  hallucination on quiet audio is avoided.
- **Segment-bounded transcription** (`condition_on_previous_text=False`) keeps each
  chunk independent, which is what makes real-time subtitles stable.
- **FTS5 with external content** means one source of truth for text plus instant search.
- **No model weights in git** — they are fetched on demand and ignored.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

The test suite needs only `numpy` + `pytest`: heavy dependencies are imported lazily,
and the pipeline is tested with deterministic fakes (`EnergyVAD`, `EchoTranscriber`).

## Roadmap

- [x] Headless pipeline, CLI, SQLite/FTS5 search
- [x] Silero VAD + energy fallback, streaming segmenter
- [x] Ollama summaries and translation
- [ ] Floating subtitle HUD (PySide6, LGPL) with click-through mode
- [ ] Speaker diarization (local embedding clustering)
- [ ] Tray app + first-run model downloader
- [ ] Optional stateless sharing endpoint (Cloudflare Worker + D1)
- [ ] Signed release bundles for Linux / macOS / Windows via GitHub Actions

## Privacy

Audio never leaves the device by default. The only network calls in the default
configuration are the first-run model downloads. Your database lives at
`~/.local/share/cicada/cicada.db` and is excluded from git.

## License

Apache-2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
