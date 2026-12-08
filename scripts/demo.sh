#!/usr/bin/env bash
# One-command tour of Cicada Local.
#
#   ./scripts/demo.sh                          # downloads a public-domain JFK clip
#   ./scripts/demo.sh meeting.mp3 Hindi English
#   ./scripts/demo.sh talk.mp3 te
#
# Runs: transcription -> optional translation/notes -> search -> SRT export.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CICADA="$ROOT/bin/cicada"
DB="${CICADA_DEMO_DB:-/tmp/cicada-demo.db}"
AUDIO="${1:-}"
LANGUAGE="${2:-}"
TRANSLATE="${3:-}"

if [ ! -x "$CICADA" ]; then
  echo "Cicada is not installed yet. Run: ./scripts/bootstrap.sh" >&2
  exit 1
fi

PYTHON="$ROOT/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

if [ -z "$AUDIO" ]; then
  AUDIO="/tmp/cicada-demo.wav"
  if [ ! -f "$AUDIO" ]; then
    echo "→ downloading public-domain sample (JFK, 11 s) …"
    curl -fsSL -o "$AUDIO" \
      "https://github.com/ggml-org/whisper.cpp/raw/master/samples/jfk.wav"
  fi
fi

if [ ! -f "$AUDIO" ]; then
  echo "error: audio file not found: $AUDIO" >&2
  exit 2
fi

rm -f "$DB"
ARGS=(--db "$DB" transcribe "$AUDIO" --title "Cicada demo")
[ -n "$LANGUAGE" ] && ARGS+=(--language "$LANGUAGE")
[ -n "$TRANSLATE" ] && ARGS+=(--translate "$TRANSLATE")

echo
echo "1) Transcribe${LANGUAGE:+ ($LANGUAGE)}${TRANSLATE:+ → $TRANSLATE}"
"$CICADA" "${ARGS[@]}"

echo
echo "2) Search the stored meeting"
"$CICADA" --db "$DB" search country || true

echo
echo "3) Export subtitles"
"$CICADA" --db "$DB" export 1 --format srt --out /tmp/cicada-demo.srt
head -12 /tmp/cicada-demo.srt

echo
echo "4) Render the HUD (docs/hud-demo.gif already exists)"
QT_QPA_PLATFORM=offscreen "$PYTHON" "$ROOT/scripts/render_hud_demo.py" >/dev/null 2>&1 || true

echo
echo "Done. Browse it with:  ./bin/cicada --db $DB show 1"
