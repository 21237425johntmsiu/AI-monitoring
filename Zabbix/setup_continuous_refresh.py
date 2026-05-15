#!/usr/bin/env python3
"""
Setup script for continuous Zabbix auth refresh using Python scheduler
"""

import subprocess
import sys
import os
from pathlib import Path
import time


def setup_continuous_refresh():
    """Setup continuous auth refresh using Python instead of cron"""
    print("Setting up continuous Zabbix auth refresh...")
    
    # Create logs directory
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(exist_ok=True)
    
    # Make scripts executable
    scripts_to_chmod = [
        "continuous_auth_refresh.py",
        "start_auth_service.py",
        "setup_continuous_refresh.py"
    ]
    
    for script in scripts_to_chmod:
        script_path = Path(__file__).parent / script
        os.chmod(script_path, 0o755)
        print(f"Made {script} executable")
    
    # Check if service is already running by looking for Python process
    print("Checking if auth refresh service is already running...")
    result = subprocess.run(['ps', 'aux'], capture_output=True, text=True)
    service_running = 'continuous_auth_refresh.py' in result.stdout or 'continuous_auth_refresher' in result.stdout
    
    if not service_running:
        # Start the background service
        print("Starting continuous auth refresh service...")
        
        # Start the service using subprocess
        service_script = Path(__file__).parent / "continuous_auth_refresh.py"
        log_file = log_dir / "auth_service.log"
        
        with open(log_file, 'a') as log:
            process = subprocess.Popen(
                [sys.executable, str(service_script)],
                stdout=log,
                stderr=log,
                cwd=str(Path(__file__).parent)
            )
        
        print(f"Continuous auth refresh service started with PID: {process.pid}")
        print(f"Service logs available at: {log_file}")
        print("Service will automatically refresh Zabbix tokens daily at 2:00 AM")
        
        # Wait a moment to ensure service started
        time.sleep(2)
        
        # Verify the service is running
        result = subprocess.run(['ps', '-p', str(process.pid)], capture_output=True, text=True)
        if result.returncode == 0:
            print("✓ Service confirmed to be running")
        else:
            print("⚠ Service may not have started properly")
    else:
        print("Continuous auth refresh service is already running")
    
    print("\nSetup complete!")
    print(f"Logs directory: {log_dir}")
    print("The service will automatically refresh Zabbix tokens daily at 2:00 AM")
    

if __name__ == "__main__":
    setup_continuous_refresh()
