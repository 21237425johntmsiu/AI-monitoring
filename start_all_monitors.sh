#!/usr/bin/env bash
# Start all 4 monitors as nohup background processes
# Each handles its own daily schedule via Python datetime

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
RUNNER="$SCRIPT_DIR/daemon_runner.py"
LOG_DIR="$SCRIPT_DIR/logs"
mkdir -p "$LOG_DIR"

# Kill existing monitor processes first
"$SCRIPT_DIR/stop_all_monitors.sh" 2>/dev/null || true

echo "Starting monitors..."

# 1. 3PAR -- 06:00 daily
nohup python3 "$RUNNER" \
  --cmd "cd /home/hermes/3par && python3 daily_report.py" \
  --hour 6 --minute 0 \
  --name "3PAR" \
  > "$LOG_DIR/3par_monitor.log" 2>&1 &
echo "3PAR daemon started (PID=$!, 06:00 daily)"

# 2. Zabbix -- 22:30 daily
nohup python3 "$RUNNER" \
  --cmd "cd /home/hermes/Zabbix && python3 run_once.py" \
  --hour 22 --minute 30 \
  --name "Zabbix" \
  > "$LOG_DIR/zabbix_monitor.log" 2>&1 &
echo "Zabbix daemon started (PID=$!, 22:30 daily)"

# 3. Prometheus -- 04:30 daily
nohup python3 "$RUNNER" \
  --cmd "cd /home/hermes && python3 -m prometheus.run_once --dingtalk" \
  --hour 4 --minute 30 \
  --name "Prometheus" \
  > "$LOG_DIR/prometheus_monitor.log" 2>&1 &
echo "Prometheus daemon started (PID=$!, 04:30 daily)"

# 4. Kibana -- 06:00 daily (has its own daemon mode)
nohup python3 /home/hermes/Kibana/run_monitor_and_alert.py \
  > "$LOG_DIR/kibana_monitor.log" 2>&1 &
echo "Kibana daemon started (PID=$!, 06:00 daily)"

echo ""
echo "All monitors started. Logs in $LOG_DIR/"
echo "Check status: $SCRIPT_DIR/monitor_status.sh"
