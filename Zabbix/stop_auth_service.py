#!/usr/bin/env python3
"""Stop the Zabbix Auth Refresh Service."""

import os
import signal
import sys
from pathlib import Path

PID_FILE = Path(__file__).parent / "auth_refresh.pid"

if not PID_FILE.exists():
    print("Auth refresh service is not running (no PID file found).")
    sys.exit(0)

try:
    with open(PID_FILE) as f:
        pid = int(f.read().strip())

    print(f"Stopping auth refresh service (PID {pid})...")
    os.kill(pid, signal.SIGTERM)

    # Wait for process to stop
    import time
    for _ in range(10):
        try:
            os.kill(pid, 0)
            time.sleep(0.5)
        except ProcessLookupError:
            break
    else:
        print("Process did not stop gracefully, sending SIGKILL...")
        os.kill(pid, signal.SIGKILL)

    print("Service stopped.")

except ProcessLookupError:
    print(f"Process {pid} not found (already stopped).")
except ValueError:
    print("Invalid PID file.")

# Clean up PID file
if PID_FILE.exists():
    PID_FILE.unlink()
