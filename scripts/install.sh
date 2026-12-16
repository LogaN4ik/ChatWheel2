#!/usr/bin/env bash
# Установка ярлыка и иконок ChatWheel2 в меню приложений текущего пользователя (Linux).
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_DIR/applications"
ICON_256_DIR="$DATA_DIR/icons/hicolor/256x256/apps"
ICON_512_DIR="$DATA_DIR/icons/hicolor/512x512/apps"

mkdir -p "$APP_DIR" "$ICON_256_DIR" "$ICON_512_DIR"
cp "$ROOT/assets/chatwheel2.png" "$ICON_256_DIR/chatwheel2.png"
cp "$ROOT/assets/chatwheel2-512.png" "$ICON_512_DIR/chatwheel2.png"

sed \
    -e "s|@ROOT@|$ROOT|g" \
    -e "s|@ICON@|chatwheel2|g" \
    "$ROOT/scripts/chatwheel2.desktop.in" > "$APP_DIR/chatwheel2.desktop"

chmod +x "$ROOT/run.sh" "$ROOT/scripts/install.sh"

# Обновить кэш иконок, если утилита доступна (не критично).
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t "$DATA_DIR/icons/hicolor" 2>/dev/null || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APP_DIR" 2>/dev/null || true
fi

echo "Ярлык установлен: $APP_DIR/chatwheel2.desktop"
echo "Иконки: $ICON_256_DIR/chatwheel2.png, $ICON_512_DIR/chatwheel2.png"
echo "Запуск: $ROOT/run.sh (или найдите ChatWheel2 в меню приложений)"
