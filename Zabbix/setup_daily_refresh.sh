#!/bin/bash
# Setup script for daily Zabbix auth refresh

echo "Setting up daily Zabbix auth refresh..."

# Create logs directory
mkdir -p /root/agent/Zabbix/logs

# Make the auth refresh service executable
chmod +x /root/agent/Zabbix/auth_refresh_service.py

# Add cron job for daily auth refresh at 2 AM
# First check if cron job already exists
if crontab -l 2>/dev/null | grep -q "auth_refresh_service.py"; then
    echo "Cron job already exists"
else
    # Add the cron job
    (crontab -l 2>/dev/null; echo "0 2 * * * /usr/bin/python3 /root/agent/Zabbix/auth_refresh_service.py >> /root/agent/Zabbix/logs/cron.log 2>&1") | crontab -
    echo "Added daily cron job to refresh Zabbix tokens at 2 AM"
fi

echo "Setup complete!"
echo "Logs will be available at /root/agent/Zabbix/logs/"
echo "Current cron jobs:"
crontab -l
