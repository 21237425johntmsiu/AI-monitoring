#!/usr/bin/env python3
"""
Continuous Zabbix Auth Refresh Service

This script runs continuously and automatically refreshes Zabbix authentication tokens 
at regular intervals using Python's datetime and time modules instead of cron jobs.
"""

import asyncio
import datetime
import time
import signal
import sys
import os
from pathlib import Path
import logging

# Add the Zabbix directory to the path
sys.path.insert(0, str(Path(__file__).parent))

from zabbix_auth_manager import ZabbixAuthManager


class ContinuousAuthRefresher:
    """Continuous auth refresher that runs without cron jobs"""
    
    def __init__(self):
        self.manager = ZabbixAuthManager()
        self.running = True
        self.refresh_interval = 24 * 3600  # 24 hours in seconds
        self.check_interval = 3600  # Check every hour if needed
        
        # Set up logging
        log_dir = Path(__file__).parent / "logs"
        log_dir.mkdir(exist_ok=True)
        
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_dir / "continuous_auth_refresh.log"),
                logging.StreamHandler(sys.stdout)
            ]
        )
        
        # Register signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals gracefully"""
        logging.info(f"Received signal {signum}, shutting down gracefully...")
        self.running = False
    
    def _get_next_refresh_time(self):
        """Calculate the time for next auth refresh (every day at 2:00 AM)"""
        now = datetime.datetime.now()
        
        # Calculate next 2:00 AM - this ensures we refresh early in the day
        next_refresh = now.replace(hour=2, minute=0, second=0, microsecond=0)
        
        # If it's already past 2 AM today, schedule for tomorrow
        if now.time() >= datetime.time(2, 0):
            next_refresh += datetime.timedelta(days=1)
        
        return next_refresh
    
    def _should_refresh_now(self):
        """Check if we should refresh the token now"""
        # Always refresh if token is expired
        if self.manager.is_auth_expired():
            return True
        
        # Check if it's around 2 AM (within 15 minutes)
        now = datetime.datetime.now()
        target_time = now.replace(hour=2, minute=0, second=0, microsecond=0)
        
        # If it's past 2 AM today and we haven't refreshed yet
        if now.time() >= datetime.time(2, 0) and now.time() < datetime.time(2, 15):
            # Check if last refresh was yesterday
            token_age_hours = self.manager.get_current_token_age_hours()
            if token_age_hours >= 23:  # If token is from yesterday
                return True
        
        return False
    
    async def _refresh_auth_if_needed(self):
        """Refresh auth if it's close to expiration or already expired"""
        try:
            if self._should_refresh_now():
                logging.info("Refreshing Zabbix authentication token...")
                await self.manager.refresh_auth()
                logging.info("Token refreshed successfully!")
            else:
                age_hours = self.manager.get_current_token_age_hours()
                logging.info(f"Token is {age_hours:.1f} hours old (still valid)")
        except Exception as e:
            logging.error(f"Error refreshing token: {e}")
            # Continue running even if refresh fails - try again next cycle
    
    async def run_continuous_service(self):
        """Run the continuous auth refresh service"""
        logging.info("="*60)
        logging.info("CONTINUOUS ZABBIX AUTH REFRESH SERVICE STARTED")
        logging.info("="*60)
        
        while self.running:
            try:
                # Check if token needs refresh
                await self._refresh_auth_if_needed()
                
                # Calculate time until next check
                now = datetime.datetime.now()
                next_check = now + datetime.timedelta(seconds=self.check_interval)
                
                logging.info(f"Next check scheduled for: {next_check.strftime('%Y-%m-%d %H:%M:%S')}")
                
                # Sleep in smaller intervals to check for shutdown signals
                remaining_sleep = self.check_interval
                while remaining_sleep > 0 and self.running:
                    sleep_time = min(60, remaining_sleep)  # Check every minute for shutdown
                    await asyncio.sleep(sleep_time)
                    remaining_sleep -= sleep_time
                
                if not self.running:
                    break
                    
            except KeyboardInterrupt:
                logging.info("Keyboard interrupt received, shutting down...")
                break
            except Exception as e:
                logging.error(f"Unexpected error in service: {e}")
                # Sleep briefly before retrying
                await asyncio.sleep(60)
        
        logging.info("Continuous auth refresh service stopped.")


async def main():
    """Main entry point"""
    refresher = ContinuousAuthRefresher()
    await refresher.run_continuous_service()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nProgram interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)
