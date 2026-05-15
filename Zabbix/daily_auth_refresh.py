#!/usr/bin/env python3
"""
Daily Zabbix Auth Refresh Scheduler

This script runs continuously and automatically refreshes the Zabbix authentication token
every 24 hours. It ensures that authentication remains valid for ongoing monitoring tasks.
"""

import asyncio
import datetime
import signal
import sys
import os
from pathlib import Path

# Add the Zabbix directory to the path
sys.path.insert(0, str(Path(__file__).parent))

from zabbix_auth_manager import ZabbixAuthManager


class DailyAuthScheduler:
    """Handles scheduling of daily auth refresh"""
    
    def __init__(self):
        self.manager = ZabbixAuthManager()
        self.running = True
        
        # Register signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals gracefully"""
        print(f"\nReceived signal {signum}, shutting down gracefully...")
        self.running = False
    
    def _get_next_refresh_time(self):
        """Calculate the time for next auth refresh (next day at 2:00 AM)"""
        now = datetime.datetime.now()
        
        # Calculate next 2:00 AM - this ensures we refresh early in the day
        next_refresh = now.replace(hour=2, minute=0, second=0, microsecond=0)
        
        # If it's already past 2 AM today, schedule for tomorrow
        if now.time() >= datetime.time(2, 0):
            next_refresh += datetime.timedelta(days=1)
        
        return next_refresh
    
    async def _refresh_auth_if_needed(self):
        """Refresh auth if it's close to expiration or already expired"""
        try:
            if self.manager.is_auth_expired():
                print(f"[{datetime.datetime.now()}] Token is expired, refreshing...")
                await self.manager.refresh_auth()
                print(f"[{datetime.datetime.now()}] Token refreshed successfully!")
            else:
                age_hours = self.manager.get_current_token_age_hours()
                print(f"[{datetime.datetime.now()}] Token is {age_hours:.1f} hours old (still valid)")
        except Exception as e:
            print(f"[{datetime.datetime.now()}] Error refreshing token: {e}")
            # Continue running even if refresh fails - try again next cycle
    
    async def run_scheduler(self):
        """Run the continuous scheduling loop"""
        print("="*60)
        print("ZABBIX AUTH REFRESH SCHEDULER STARTED")
        print("="*60)
        
        while self.running:
            try:
                # Check if token needs refresh (run this check every hour)
                await self._refresh_auth_if_needed()
                
                # Calculate time until next refresh
                now = datetime.datetime.now()
                next_refresh = self._get_next_refresh_time()
                sleep_duration = (next_refresh - now).total_seconds()
                
                print(f"[{now}] Next refresh scheduled for: {next_refresh}")
                print(f"[{now}] Sleeping for {sleep_duration/3600:.1f} hours...")
                
                # Sleep in 1-hour increments to check for shutdown signals
                total_sleep = min(sleep_duration, 3600)  # Check every hour or until next refresh
                slept = 0
                
                while slept < sleep_duration and self.running:
                    sleep_time = min(3600, sleep_duration - slept)  # Max 1 hour per sleep
                    await asyncio.sleep(sleep_time)
                    slept += sleep_time
                    
                    # Check if we need to refresh now (token may have expired due to other factors)
                    if self.manager.is_token_expired():
                        print(f"[{datetime.datetime.now()}] Token expired unexpectedly, refreshing...")
                        await self.manager.refresh_token()
                        print(f"[{datetime.datetime.now()}] Emergency token refresh completed!")
                        break
                
                if not self.running:
                    break
                    
            except KeyboardInterrupt:
                print("\nKeyboard interrupt received, shutting down...")
                break
            except Exception as e:
                print(f"[{datetime.datetime.now()}] Unexpected error in scheduler: {e}")
                # Sleep briefly before retrying
                await asyncio.sleep(60)
        
        print("Auth refresh scheduler stopped.")


async def main():
    """Main entry point"""
    scheduler = DailyAuthScheduler()
    await scheduler.run_scheduler()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nProgram interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)
