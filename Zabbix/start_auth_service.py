#!/usr/bin/env python3
"""Start the Zabbix Auth Refresh Service in the background."""

import os
import sys
import subprocess
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
LOG_FILE = "/home/hermes/logs/zabbix_auth_refresh.log"
PID_FILE = SCRIPT_DIR / "auth_refresh.pid"

os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)

# Check if already running
if PID_FILE.exists():
    try:
        with open(PID_FILE) as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)  # Check if process exists
        print(f"Auth refresh service is already running (PID {pid})")
        sys.exit(0)
    except (ProcessLookupError, ValueError):
        print("Stale PID file found, removing.")
        PID_FILE.unlink()

# Start the service
cmd = [sys.executable, str(SCRIPT_DIR / "auth_refresh_service.py")]
print(f"Starting auth refresh service...")
print(f"Command: {' '.join(cmd)}")
print(f"Log file: {LOG_FILE}")

with open(LOG_FILE, "a") as log:
    process = subprocess.Popen(
        cmd,
        stdout=log,
        stderr=subprocess.STDOUT,
    )

# Save PID
with open(PID_FILE, "w") as f:
    f.write(str(process.pid))

print(f"Service started with PID {process.pid}")
