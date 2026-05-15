#!/usr/bin/env python3
"""
Stop the continuous auth refresh service
"""

import subprocess
import sys
import signal
import os
from pathlib import Path


def stop_service():
    """Stop the continuous auth refresh service"""
    print("Stopping continuous auth refresh service...")
    
    # Find the process ID
    result = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
    
    service_pids = []
    for line in result.stdout.split('\n'):
        if 'continuous_auth_refresh.py' in line and 'python' in line and not 'stop_auth_service.py' in line:
            # Extract PID (second column)
            parts = line.split()
            if len(parts) > 1:
                try:
                    pid = int(parts[1])
                    service_pids.append(pid)
                except ValueError:
                    continue
    
    if service_pids:
        for pid in service_pids:
            try:
                print(f"Sending SIGTERM to process {pid}...")
                os.kill(pid, signal.SIGTERM)
                print(f"✓ Sent termination signal to PID {pid}")
            except ProcessLookupError:
                print(f"Process {pid} not found (may have already exited)")
            except PermissionError:
                print(f"Permission denied to terminate process {pid}")
                return False
        
        print("✓ Termination signal sent to auth refresh service(s)")
        print("Note: Processes may take a few seconds to fully stop")
    else:
        print("No continuous auth refresh service found running")
    
    return True


if __name__ == "__main__":
    stop_service()
