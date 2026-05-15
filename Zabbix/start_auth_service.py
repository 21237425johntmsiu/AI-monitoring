#!/usr/bin/env python3
"""
Start the continuous Zabbix auth refresh service as a background process
"""

import subprocess
import sys
import os
from pathlib import Path


def start_background_service():
    """Start the continuous auth refresh service in the background"""
    script_path = Path(__file__).parent / "continuous_auth_refresh.py"
    log_path = Path(__file__).parent / "logs" / "auth_service.log"
    
    # Create logs directory
    log_path.parent.mkdir(exist_ok=True)
    
    # Start the service in the background
    with open(log_path, 'a') as log_file:
        process = subprocess.Popen(
            [sys.executable, str(script_path)],
            stdout=log_file,
            stderr=log_file,
            cwd=str(Path(__file__).parent)
        )
    
    print(f"Continuous auth refresh service started with PID: {process.pid}")
    print(f"Service logs available at: {log_path}")
    print("Service will automatically refresh Zabbix tokens daily at 2:00 AM")
    
    return process.pid


if __name__ == "__main__":
    pid = start_background_service()
    print(f"Background service running with PID: {pid}")
