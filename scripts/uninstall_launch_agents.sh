#!/bin/zsh
set -euo pipefail

LAUNCH_DIR="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN" "$LAUNCH_DIR/com.temiilori.ai-trader.dashboard.plist" 2>/dev/null || true
launchctl bootout "$DOMAIN" "$LAUNCH_DIR/com.temiilori.ai-trader.journal.plist" 2>/dev/null || true

rm -f "$LAUNCH_DIR/com.temiilori.ai-trader.dashboard.plist"
rm -f "$LAUNCH_DIR/com.temiilori.ai-trader.journal.plist"

echo "Removed AI Trader LaunchAgents."
