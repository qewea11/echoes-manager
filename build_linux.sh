#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PY="python3"
if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
fi

echo "==> Сборка Echoes Manager для Linux..."
"$PY" -m PyInstaller \
    --noconfirm \
    --clean \
    --onefile \
    --windowed \
    --name "EchoesManager" \
    --icon "assets/icon.png" \
    --add-data "assets:assets" \
    main.py

echo "==> Готово! Бинарный файл: dist/EchoesManager"
