#!/usr/bin/env bash
# Lance Jédusor OS sur le Mac : crée l'environnement Python au premier lancement, puis ouvre le navigateur.
#   ./start.sh            -> http://127.0.0.1:7777
#   JOS_PORT=8000 ./start.sh
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then PY="$candidate"; break; fi
  done
fi
if [[ -z "$PY" ]]; then
  echo "Python 3.11+ introuvable. Installe-le : brew install python@3.12" >&2
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "Python 3.11 minimum (trouvé : $("$PY" --version)). brew install python@3.12" >&2
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "Note : ffmpeg manque (nécessaire pour Beat Digger). Installe-le : brew install ffmpeg"
fi

if [[ ! -d .venv ]]; then
  echo "Premier lancement : création de l'environnement…"
  "$PY" -m venv .venv
fi

# Réinstalle seulement si une liste de dépendances a changé.
STAMP=.venv/.deps-stamp
HASH=$(cat requirements.txt jos/modules/*/requirements.txt 2>/dev/null | shasum | cut -d' ' -f1)
if [[ ! -f "$STAMP" || "$(cat "$STAMP")" != "$HASH" ]]; then
  echo "Installation des dépendances…"
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
  for req in jos/modules/*/requirements.txt; do
    [[ -f "$req" ]] && .venv/bin/python -m pip install --quiet -r "$req"
  done
  echo "$HASH" > "$STAMP"
fi

exec .venv/bin/python -m jos
