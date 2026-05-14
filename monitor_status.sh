#!/usr/bin/env bash
# Show status of all monitor processes

echo "=== Monitor Processes ==="
ps aux | grep -E "daemon_runner|run_monitor_and_alert" | grep -v grep

if [ $? -ne 0 ]; then
  echo "(none running)"
fi

echo ""
echo "=== Log File Sizes ==="
ls -lh /home/hermes/logs/*monitor.log 2>/dev/null || echo "(no log files yet)"
