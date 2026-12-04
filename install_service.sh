#!/bin/bash
# Install NineS as a background service (macOS launch agent):
#  - starts automatically when you log in
#  - restarts itself if it crashes
#  - keeps the Mac from idle-sleeping while it runs (caffeinate -i)
# Logs: logs/nines.log   Stop/remove: ./uninstall_service.sh
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.nines.travel-companion"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PY="$DIR/.venv/bin/python"

if [ ! -x "$PY" ]; then
  echo "❌ $PY not found. Create the environment first:"
  echo "   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  echo "   (python3 must be 3.11 or newer: check with python3 --version)"
  exit 1
fi
SERVICE_LOADED=0
launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1 && SERVICE_LOADED=1
if [ "$SERVICE_LOADED" = 0 ] && pgrep -f "python[0-9.]* (.*/)?run\.py" >/dev/null 2>&1; then
  echo "⚠️  NineS looks like it's already running in a Terminal window. Stop it there (Ctrl+C) first."
  exit 1
fi

mkdir -p "$DIR/logs" "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string>
    <string>-i</string>
    <string>$PY</string>
    <string>$DIR/run.py</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>NINES_SERVICE</key><string>1</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$DIR/logs/launchd.out.log</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd.err.log</string>
</dict>
</plist>
PLIST

DOMAIN="gui/$(id -u)"
chmod 644 "$PLIST"
if ! plutil -lint "$PLIST" >/dev/null; then
  echo "❌ The service file is invalid:"; plutil -lint "$PLIST"; exit 1
fi

# Clear a "disabled" flag left by an earlier install/uninstall.
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true

# Unload any old copy and WAIT until macOS has really let go of it:
# loading again too soon is what causes "Bootstrap failed: 5: Input/output error".
if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then
  echo "↻ Unloading the previous NineS service..."
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || launchctl bootout "$DOMAIN" "$PLIST" 2>/dev/null || true
  for _ in $(seq 1 20); do
    launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1 || break
    sleep 0.5
  done
fi

loaded=0
for attempt in 1 2 3; do
  if launchctl bootstrap "$DOMAIN" "$PLIST" 2>/tmp/nines_bootstrap.err; then
    loaded=1; break
  fi
  sleep 2
done
if [ "$loaded" = 0 ]; then
  # Older macOS loader as a fallback.
  launchctl load -w "$PLIST" 2>>/tmp/nines_bootstrap.err && loaded=1
fi
if [ "$loaded" = 0 ]; then
  echo "❌ macOS refused to load the NineS service:"
  sed 's/^/   /' /tmp/nines_bootstrap.err
  if launchctl print-disabled "$DOMAIN" 2>/dev/null | grep -q "\"$LABEL\" => \(true\|disabled\)"; then
    echo "   It's marked as disabled. Run:  launchctl enable $DOMAIN/$LABEL   then try again."
  fi
  echo "   Also check System Settings → General → Login Items & Extensions:"
  echo "   under 'Allow in the Background', make sure python / caffeinate isn't switched off."
  echo "   Then run ./install_service.sh again (or use ./NineS.bat in Terminal for now)."
  exit 1
fi

launchctl kickstart "$DOMAIN/$LABEL" 2>/dev/null || true
sleep 3
if launchctl print "$DOMAIN/$LABEL" 2>/dev/null | grep -q "state = running"; then
  echo "✅ NineS is now running in the background and will start at every login."
else
  echo "⚠️  The service is installed but NineS isn't running yet. Check the log:"
  echo "   tail -n 30 \"$DIR/logs/nines.log\""
fi
echo "   Live log:  tail -f \"$DIR/logs/nines.log\""
echo "   Restart:   launchctl kickstart -k gui/$(id -u)/$LABEL"
echo "   Stop:      ./uninstall_service.sh"
