#!/bin/zsh
set -euo pipefail

ROOT="/Users/temiilori/Claude Bot trader/ai-trader"
LAUNCH_DIR="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
DASHBOARD_PLIST="$LAUNCH_DIR/com.temiilori.ai-trader.dashboard.plist"
JOURNAL_PLIST="$LAUNCH_DIR/com.temiilori.ai-trader.journal.plist"

mkdir -p "$LAUNCH_DIR"
mkdir -p "$ROOT/logs"

cp "$ROOT/launchd/com.temiilori.ai-trader.dashboard.plist" "$LAUNCH_DIR/"
cp "$ROOT/launchd/com.temiilori.ai-trader.journal.plist" "$LAUNCH_DIR/"

launchctl bootout "$DOMAIN" "$DASHBOARD_PLIST" 2>/dev/null || true
launchctl bootout "$DOMAIN" "$JOURNAL_PLIST" 2>/dev/null || true

if lsof -nP -iTCP:5001 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port 5001 is already in use. Stop the manual dashboard first, then rerun this script."
  exit 1
fi

launchctl bootstrap "$DOMAIN" "$DASHBOARD_PLIST"
launchctl bootstrap "$DOMAIN" "$JOURNAL_PLIST"
launchctl enable "$DOMAIN/com.temiilori.ai-trader.dashboard"
launchctl enable "$DOMAIN/com.temiilori.ai-trader.journal"
launchctl kickstart -k "$DOMAIN/com.temiilori.ai-trader.dashboard"

echo "Installed AI Trader LaunchAgents."
echo "Dashboard: http://127.0.0.1:5001"
echo "Logs: $ROOT/logs"
