# Contributing to Cicada Local

Thanks for helping make local-first meeting notes better.

## Ground rules

1. **Local-first by default.** New features must work offline with open weights.
   Cloud support is welcome only as an opt-in adapter.
2. **No mandatory paid services.** Tests must pass without network access or API keys.
3. **Keep the core headless.** `cicada/pipeline.py` and below must not import UI or
   platform-specific code. Add a front-end on top instead.
4. **Licenses stay compatible.** New dependencies must be MIT/BSD/Apache-2.0/LGPL.
   Do not add GPL-only libraries to the core (PyQt6 is fine only for an optional
   front-end, since it would force that component to be GPL).

## Setting up

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[ui,dev,build]"
```

Python 3.10–3.14 are supported (wheels confirmed on 3.14).

## Before opening a PR

```bash
ruff check .
QT_QPA_PLATFORM=offscreen pytest
```

Both run in CI on Linux, macOS and Windows. The HUD tests need `QT_QPA_PLATFORM=offscreen`
headless; they skip automatically when Qt's system libraries are unavailable.

Real-model checks are opt-in so CI stays offline:

```bash
CICADA_INTEGRATION=1 CICADA_TEST_AUDIO=/path/to/speech.wav \
  pytest tests/test_integration_real.py -v
```

## Where to add things

| Layer | File | Protocol / factory |
| --- | --- | --- |
| Audio input | `cicada/audio.py` | `read_audio`, `AudioCapture` |
| Voice detection | `cicada/vad.py` | `VADFn`, `make_vad` |
| Speech-to-text | `cicada/stt.py` | `Transcriber`, `make_transcriber` |
| Notes / translation | `cicada/llm.py` | `LLM`, `OllamaLLM` |
| Speaker labels | `cicada/diarize.py` | `Diarizer`, `make_diarizer` |
| Front-ends | `cicada/ui/`, `cicada/cli.py` | consume `SegmentEvent` |

Add a backend by implementing the protocol and registering it in the matching factory —
the core should not need edits.

## Reporting bugs

Include:

- OS and Python version (`python -V`)
- `cicada --version`
- exact command and full traceback
- whether it reproduces with `[vad] engine = "energy"` and `[stt] engine = "null"`
  (this isolates audio vs. model issues)

Never paste API keys or raw meeting audio into an issue.

## Commit style

Short imperative subject lines (`store: index speaker column`). Explain *why* in the
body when the change is not obvious.
