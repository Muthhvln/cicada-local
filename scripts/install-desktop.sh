#!/usr/bin/env bash
# Install Cicada Local as a normal desktop application (Linux).
#
#   ./scripts/install-desktop.sh              # set up + download models
#   ./scripts/install-desktop.sh --no-setup   # skip the model download
#
# Creates:
#   ~/.local/bin/cicada                              CLI shortcut
#   ~/.local/share/applications/cicada.desktop       app-menu entry
#   ~/.local/share/icons/hicolor/scalable/apps/cicada.svg
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
SETUP=1
[ "${1:-}" = "--no-setup" ] && SETUP=0

echo "→ Installing Cicada Local from $ROOT"

if [ ! -x "$ROOT/.venv/bin/cicada" ]; then
  echo "→ first run: creating the virtualenv and downloading models"
  CICADA_SKIP_SETUP=$((1 - SETUP)) "$ROOT/scripts/bootstrap.sh"
fi

if [ ! -x "$ROOT/bin/cicada" ]; then
  echo "error: $ROOT/bin/cicada is missing" >&2
  exit 1
fi

if [ "$SETUP" = "1" ] && [ -f "$ROOT/.venv/bin/cicada" ]; then
  "$ROOT/bin/cicada" setup --no-whisper >/dev/null 2>&1 || true
fi

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"

cat > "$BIN_DIR/cicada" <<EOF
#!/usr/bin/env bash
exec "$ROOT/bin/cicada" "\$@"
EOF
chmod +x "$BIN_DIR/cicada"

install -m 644 "$ROOT/cicada/ui/icon.svg" "$ICON_DIR/cicada.svg"

sed "s#@EXEC@#$ROOT/bin/cicada#" "$ROOT/packaging/cicada.desktop.in" > "$APP_DIR/cicada.desktop"
chmod 644 "$APP_DIR/cicada.desktop"

command -v update-desktop-database >/dev/null 2>&1 && \
  update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && \
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

echo
echo "✔ Installed."
echo "  Desktop: open “Cicada Local” from your application menu"
echo "  Terminal: cicada app"
echo
echo "If the menu entry does not appear immediately, log out and back in."
