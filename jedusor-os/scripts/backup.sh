#!/usr/bin/env bash
# Sauvegarde ~/JedusorOS (base + fichiers) dans une archive datée.
#   scripts/backup.sh [dossier_de_destination]   (défaut : ~/Documents/Sauvegardes JedusorOS)
set -euo pipefail
SRC="${JOS_HOME:-$HOME/JedusorOS}"
DEST="${1:-$HOME/Documents/Sauvegardes JedusorOS}"
mkdir -p "$DEST"
STAMP=$(date +%Y-%m-%d_%Hh%M)
OUT="$DEST/jedusor-os_$STAMP.tar.gz"
# Copie cohérente de la base SQLite même si l'app tourne.
if command -v sqlite3 >/dev/null 2>&1 && [[ -f "$SRC/jedusor.db" ]]; then
  sqlite3 "$SRC/jedusor.db" ".backup '$SRC/jedusor.backup.db'"
fi
# Les mp3 de la bibliothèque sont exclus par défaut (lourds et re-téléchargeables) ; FULL=1 pour tout garder.
EXCLUDES=(--exclude 'jedusor.db-wal' --exclude 'jedusor.db-shm')
[[ "${FULL:-0}" == "1" ]] || EXCLUDES+=(--exclude 'beats/library')
tar -czf "$OUT" "${EXCLUDES[@]}" -C "$(dirname "$SRC")" "$(basename "$SRC")"
rm -f "$SRC/jedusor.backup.db"
echo "Sauvegarde : $OUT ($(du -h "$OUT" | cut -f1))"
# Garde les 20 dernières.
ls -1t "$DEST"/jedusor-os_*.tar.gz 2>/dev/null | tail -n +21 | while read -r old; do rm -f "$old"; done
