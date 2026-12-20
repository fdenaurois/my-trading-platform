#!/usr/bin/env bash
# Start the Trading Application: builds the Parquet base if missing, starts the local service, opens Chrome.
#   ./run.sh            start on port 7568
#   ./run.sh --rebuild  regenerate the base from the generator first (the working copy is then reset)
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
PORT="${PORT:-7568}"

if [ ! -d .venv ]; then
  python3 -m venv .venv
  ./.venv/bin/pip install --quiet --upgrade pip
  ./.venv/bin/pip install --quiet -r requirements.txt
fi
PY="$(pwd)/.venv/bin/python"

if [ "${1:-}" = "--rebuild" ] || [ ! -f "$ROOT/data/base/_manifest.json" ]; then
  echo "Building the base from the generator..."
  (cd "$ROOT/generator" && rm -rf "$ROOT/data/base" && "$PY" build_base.py "$ROOT/data/base")
  rm -f "$ROOT/data/work/trading_app.duckdb" "$ROOT/data/work/trading_app.duckdb.wal"
fi

URL="http://127.0.0.1:$PORT/"
# A standalone 1920 x 1200 window: Chrome in app mode (no tabs, no address bar) with its own profile, so the size applies.
# Set HG_BROWSER=tab to open a normal Chrome tab instead.
PROFILE="$(pwd)/.app-window"
if [ "${HG_BROWSER:-app}" = "tab" ]; then
  ( sleep 1.5; open -a "Google Chrome" "$URL" 2>/dev/null || open "$URL" ) &
else
  ( sleep 1.5; open -na "Google Chrome" --args --app="$URL" --user-data-dir="$PROFILE" --window-size=1920,1200 --window-position=0,0 \
      --no-first-run --no-default-browser-check 2>/dev/null || open "$URL" ) &
fi
exec "$PY" -m trading_app.server --port "$PORT"
