#!/bin/bash
# Pack NineS into one zip to move to a Windows PC (or any other computer).
# Includes: code, .env (your keys!), and data/ (trip journal, stops, learned
# strategy, custom keywords, settings). Leaves out: .venv, logs, backups, caches.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$(dirname "$DIR")/NineS-transfer-$(date +%Y%m%d-%H%M).zip"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/NineS"
rsync -a \
  --exclude '.venv' --exclude '.venv-old' --exclude 'logs' --exclude '__pycache__' \
  --exclude '_backup_before_claude' --exclude 'data/backups' \
  --exclude 'data/*.db' --exclude 'data/*.db-wal' --exclude 'data/*.db-shm' \
  "$DIR/" "$TMP/NineS/"

# Consistent copy of the database even if NineS is running right now.
if [ -f "$DIR/data/nines_companion.db" ]; then
  "$DIR/.venv/bin/python" - "$DIR/data/nines_companion.db" "$TMP/NineS/data/nines_companion.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1]); dst = sqlite3.connect(sys.argv[2])
src.backup(dst); dst.close(); src.close()
PY
fi

(cd "$TMP" && zip -qr "$OUT" NineS)
echo "✅ Created: $OUT"
echo "   It contains your API keys (.env): move it privately (USB stick, AirDrop to yourself, etc.)."
echo "   On Windows: unzip it, double-click NineS.bat once, then install_service_windows.bat."
echo "   Then stop NineS on this Mac: ./uninstall_service.sh (only one computer should run NineS)."
