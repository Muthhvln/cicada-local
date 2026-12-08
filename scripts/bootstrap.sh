#!/usr/bin/env bash
# One-shot developer/user bootstrap for Linux and macOS.
# Usage: ./scripts/bootstrap.sh [--cpu]
set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info < (3,15) else 1)'; then
  echo "Need Python 3.10–3.14; found $("$PYTHON" --version 2>&1)" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  echo "→ creating .venv"
  "$PYTHON" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "→ installing Cicada + HUD"
python -m pip install --upgrade pip
pip install -e ".[ui]"

echo "→ fetching Silero VAD and checking Whisper"
cicada setup || true

echo
echo "Next:"
echo "  ollama pull qwen2.5:3b     # optional but recommended"
echo "  cicada doctor"
echo "  cicada transcribe recording.wav"
echo "  cicada hud"
