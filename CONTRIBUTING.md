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
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
# heavier optional pieces, only if you need them:
pip install -e ".[ui]"
```

Python 3.11 or 3.12 is required — `onnxruntime` has no 3.13+ wheels yet.

## Before opening a PR

```bash
ruff check .
pytest
```

Both run in CI on Linux, macOS and Windows. Keep PRs focused; one logical change each.

## Reporting bugs

Include:

- OS and Python version (`python -V`)
- `cicada --version`
- exact command and full traceback
- whether it reproduces with `[vad] engine = "energy"` and `[stt] engine = "null"`
  (this isolates audio vs. model issues)

Never paste API keys or raw meeting audio into an issue.

## Adding a backend

Implement one of the protocols in `cicada/stt.py`, `cicada/llm.py` or `cicada/vad.py`,
register it in the matching `make_*` factory, and add a test using a fake transport.
That is the whole surface area — no core edits required.

## Commit style

Short imperative subject lines (`store: index speaker column`). Explain *why* in the
body when the change is not obvious.
