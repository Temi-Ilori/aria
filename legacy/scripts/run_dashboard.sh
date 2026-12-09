#!/bin/zsh
set -euo pipefail

cd "/Users/temiilori/Claude Bot trader/ai-trader"
mkdir -p logs

export PORT="${PORT:-5001}"
export PYTHONWARNINGS="ignore:urllib3 v2 only supports OpenSSL"
exec /usr/bin/python3 -m dashboard.app
