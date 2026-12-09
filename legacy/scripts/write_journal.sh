#!/bin/zsh
set -euo pipefail

cd "/Users/temiilori/Claude Bot trader/ai-trader"
mkdir -p logs journal

exec /usr/bin/python3 -m trader.journal
