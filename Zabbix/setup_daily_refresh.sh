#!/bin/bash
# Setup daily Zabbix auth refresh service
# Creates a systemd timer or cron entry to refresh auth cookies daily

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Setting up daily Zabbix auth refresh..."
echo "Schedule: 02:00 daily (1 hour before 03:00 monitoring run)"

# Add to user crontab
CRON_CMD="0 2 * * * cd $SCRIPT_DIR && python3 -c \"import asyncio; from zabbix_auth_manager import ZabbixAuthManager; asyncio.run(ZabbixAuthManager().refresh_auth())\" >> /home/hermes/logs/zabbix_auth_refresh.log 2>&1"

# Check if already exists
if crontab -l 2>/dev/null | grep -q "zabbix_auth_manager"; then
    echo "Daily auth refresh already configured in crontab."
else
    (crontab -l 2>/dev/null; echo "$CRON_CMD") | crontab -
    echo "Added daily auth refresh to crontab (02:00 daily)."
fi

echo "Done."
