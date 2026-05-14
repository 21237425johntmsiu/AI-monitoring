#!/usr/bin/env bash
# Stop all monitor background processes

PIDS=$(pgrep -f "daemon_runner.py\|run_monitor_and_alert.py" 2>/dev/null)

if [ -z "$PIDS" ]; then
  echo "No monitor processes running."
  exit 0
fi

echo "Stopping monitor processes: $PIDS"
echo "$PIDS" | xargs kill 2>/dev/null
sleep 2

# Verify
REMAINING=$(pgrep -f "daemon_runner.py\|run_monitor_and_alert.py" 2>/dev/null)
if [ -n "$REMAINING" ]; then
  echo "Force killing remaining: $REMAINING"
  echo "$REMAINING" | xargs kill -9 2>/dev/null
fi

echo "All monitors stopped."
