#!/bin/bash
# Stop the NineS background service and remove it from login items.
LABEL="com.nines.travel-companion"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null && echo "🛑 NineS background service stopped." || echo "NineS background service wasn't running."
rm -f "$PLIST"
echo "Removed. You can run NineS in Terminal again with ./NineS.bat"
