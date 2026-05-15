#!/usr/bin/env python3
"""
Check the status of the continuous auth refresh service
"""

import subprocess
import sys
from pathlib import Path


def check_service_status():
    """Check if the continuous auth refresh service is running"""
    print("Checking continuous auth refresh service status...")
    
    # Check for Python processes containing our service
    result = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
    
    service_processes = []
    for line in result.stdout.split('\n'):
        if 'continuous_auth_refresh.py' in line and 'python' in line and not 'check_service_status.py' in line:
            service_processes.append(line.strip())
    
    if service_processes:
        print("✓ Continuous auth refresh service is RUNNING")
        for proc in service_processes:
            print(f"  Process: {proc}")
        
        # Check the log file
        log_file = Path(__file__).parent / "logs" / "auth_service.log"
        if log_file.exists():
            print(f"\nLatest log entries from {log_file}:")
            try:
                with open(log_file, 'r') as f:
                    lines = f.readlines()
                    # Print last 5 lines
                    for line in lines[-5:]:
                        print(f"  {line.rstrip()}")
            except Exception as e:
                print(f"  Could not read log file: {e}")
    else:
        print("✗ Continuous auth refresh service is NOT RUNNING")
        print("To start the service, run: python setup_continuous_refresh.py")
    
    return len(service_processes) > 0


if __name__ == "__main__":
    check_service_status()
