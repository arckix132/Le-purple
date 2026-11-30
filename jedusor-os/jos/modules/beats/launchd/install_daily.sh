#!/usr/bin/env bash
# Installe un LaunchAgent macOS qui lance le digger chaque jour, même si Jédusor OS est fermé.
#   bash jos/modules/beats/launchd/install_daily.sh [HH:MM]     (défaut 08:00)
#   bash jos/modules/beats/launchd/install_daily.sh --uninstall
set -euo pipefail

LABEL="com.jedusor.os.digger"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "Ce script est pour macOS (launchd)." >&2; exit 1
fi

if [[ "${1:-}" == "--uninstall" ]]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "LaunchAgent supprimé."; exit 0
fi

TIME="${1:-08:00}"
if ! [[ "$TIME" =~ ^([01]?[0-9]|2[0-3]):[0-5][0-9]$ ]]; then
  echo "Heure invalide : $TIME (format HH:MM)" >&2; exit 1
fi
HOUR=$((10#${TIME%%:*})); MINUTE=$((10#${TIME##*:}))

# Racine du dépôt = 4 niveaux au-dessus de ce script (jos/modules/beats/launchd).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
if [[ -x "$ROOT/.venv/bin/python" ]]; then PY="$ROOT/.venv/bin/python"
elif [[ -x "$ROOT/venv/bin/python" ]]; then PY="$ROOT/venv/bin/python"
else PY="$(command -v python3)"; fi
if ! "$PY" -c "import yt_dlp, librosa" 2>/dev/null; then
  echo "Attention : $PY ne trouve pas yt_dlp/librosa. Installe : $PY -m pip install -r $ROOT/jos/modules/beats/requirements.txt" >&2
fi
if ! command -v ffmpeg >/dev/null && [[ ! -x /opt/homebrew/bin/ffmpeg && ! -x /usr/local/bin/ffmpeg ]]; then
  echo "Attention : ffmpeg introuvable. Installe-le : brew install ffmpeg" >&2
fi

JOS_HOME_DIR="${JOS_HOME:-$HOME/JedusorOS}"
LOG_DIR="$JOS_HOME_DIR/beats/logs"
mkdir -p "$LOG_DIR" "$(dirname "$PLIST")"

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string><string>-m</string><string>jos.modules.beats.cli</string><string>dig</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    <key>JOS_HOME</key><string>$JOS_HOME_DIR</string>
    <key>PYTHONPATH</key><string>$ROOT</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MINUTE</integer></dict>
  <key>StandardOutPath</key><string>$LOG_DIR/digger.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/digger.log</string>
  <key>ProcessType</key><string>Background</string>
</dict>
</plist>
PLIST

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
echo "Digger programmé chaque jour à $(printf '%02d:%02d' "$HOUR" "$MINUTE") (Mac allumé ; s'il dormait, launchd le lance au réveil)."
echo "Python : $PY"
echo "Journal : $LOG_DIR/digger.log"
echo "Tester tout de suite : launchctl kickstart -k $DOMAIN/$LABEL"
echo "Désinstaller : bash $0 --uninstall"
