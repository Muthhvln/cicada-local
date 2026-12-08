#!/usr/bin/env bash
# Start a local Ollama server without installing it system-wide.
#
#   ./scripts/ollama.sh          # run the server in this terminal (Ctrl-C to stop)
#
# In a second terminal, pull the model once:
#   nix-shell -p ollama --run "ollama pull qwen2.5:3b"
#
# On a normal Linux/macOS box, just install Ollama from https://ollama.com and
# run `ollama serve` instead.
set -euo pipefail

if command -v ollama >/dev/null 2>&1; then
  exec ollama serve
fi

if command -v nix-shell >/dev/null 2>&1; then
  exec nix-shell -p ollama --run "ollama serve"
fi

echo "Ollama is not installed. See https://ollama.com/download" >&2
exit 1
