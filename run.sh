#!/usr/bin/env bash
# Запуск ChatWheel2 из репозитория (Linux).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
exec "${PYTHON:-python3}" -m chatwheel2 "$@"
