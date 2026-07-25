#!/bin/bash
# Race-morning launcher. Keeps the Mac awake and restarts the notifier if it
# ever crashes, so a hiccup at mile 6 doesn't cost you the rest of the updates.
#
#   ./run.sh            dry run (safe — composes but sends nothing)
#   ./run.sh --live     the real thing
#
cd "$(dirname "$0")" || exit 1

echo "Starting race notifier $* — the dashboard URL is printed below."
echo "Leave this window open. Ctrl-C to stop."

# -dimsu: no display/idle/disk/system sleep while this runs.
caffeinate -dimsu bash -c '
  while true; do
    python3 race_bot.py "$@"
    code=$?
    # Clean exit means the finish line was recorded — we are done.
    if [ $code -eq 0 ]; then break; fi
    echo "notifier exited ($code) — restarting in 10s"
    sleep 10
  done
' _ "$@"
