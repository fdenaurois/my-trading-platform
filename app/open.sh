#!/usr/bin/env bash
# Open the workstation in its own 1920 x 1200 window (Chrome app mode, separate profile), with the service already running.
PORT="${PORT:-7568}"
cd "$(dirname "$0")"
open -na "Google Chrome" --args --app="http://127.0.0.1:$PORT/" --user-data-dir="$(pwd)/.app-window" --window-size=1920,1200 \
  --window-position=0,0 --no-first-run --no-default-browser-check
