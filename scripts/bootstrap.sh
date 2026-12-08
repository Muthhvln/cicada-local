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

if [ "${CICADA_SKIP_SETUP:-0}" != "1" ]; then
  echo "→ fetching Silero VAD and checking Whisper"
  cicada setup || true
fi

# NixOS does not expose system libraries to pip wheels. Publish a loader
# path (from a flat FHS root, if present) that ./bin/cicada and the
# activation hook below can use.
if [ -e /etc/NIXOS ] && [ ! -f .venv/cicada-env.sh ]; then
  FHS="$(ls -d /nix/store/*-fhsenv-rootfs 2>/dev/null | head -n1 || true)"
  if [ -n "$FHS" ]; then
    printf 'export LD_LIBRARY_PATH="%s/usr/lib64:%s/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n' \
      "$FHS" "$FHS" > .venv/cicada-env.sh
    echo "→ NixOS audio/Qt libraries wired up (.venv/cicada-env.sh)"
  fi
fi

echo
echo "Done. Activate this shell with:"
echo "  source .venv/bin/activate"
echo
echo "Or skip activation and use the wrapper from the repo root:"
echo "  ./bin/cicada doctor"
echo
echo "Next:"
echo "  ollama pull qwen2.5:3b     # optional: local notes (needs Ollama installed)"
echo "  cicada transcribe /path/to/your-meeting.wav"
echo "  cicada hud"
