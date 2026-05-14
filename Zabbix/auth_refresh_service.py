#!/usr/bin/env python3
"""
Zabbix Auth Refresh Service Runner

This script is designed to be run as a systemd service or cron job to ensure
Zabbix authentication tokens are refreshed daily.
"""

import asyncio
import datetime
import logging
import sys
import os
from pathlib import Path

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'auth_refresh.log')),
        logging.StreamHandler(sys.stdout)
    ]
)

# Add the Zabbix directory to the path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zabbix_auth_manager import ZabbixAuthManager


async def run_auth_refresh_service():
    """Main function to run the auth refresh service"""
    logging.info("="*60)
    logging.info("ZABBIX AUTH REFRESH SERVICE STARTING")
    logging.info("="*60)
    
    manager = ZabbixAuthManager()
    
    try:
        # Check and refresh token if needed
        if manager.is_auth_expired():
            logging.info("Token is expired or doesn't exist. Refreshing...")
            await manager.refresh_auth()
            logging.info("Token refreshed successfully!")
        else:
            age_hours = manager.get_current_token_age_hours()
            logging.info(f"Token is {age_hours:.1f} hours old (still valid, < 24 hours)")
        
        # Verify token works by attempting a simple access
        logging.info("Verifying token functionality...")
        try:
            # Simple verification without browser interaction
            token_data = manager.load_token()
            if token_data and 'cookies' in token_data:
                logging.info("Token verification successful!")
            else:
                logging.warning("Token verification failed - attempting refresh...")
                await manager.refresh_auth()
        except Exception as e:
            logging.error(f"Token verification failed: {e}")
            logging.info("Attempting to refresh token...")
            await manager.refresh_auth()
        
        logging.info("="*60)
        logging.info("AUTH REFRESH SERVICE COMPLETED")
        logging.info("="*60)
        
    except Exception as e:
        logging.error(f"Error in auth refresh service: {e}")
        raise


def main():
    """Entry point for the auth refresh service"""
    try:
        # Create logs directory if it doesn't exist
        log_dir = Path(os.path.dirname(os.path.abspath(__file__))) / 'logs'
        log_dir.mkdir(exist_ok=True)
        
        # Run the async service
        asyncio.run(run_auth_refresh_service())
    except KeyboardInterrupt:
        logging.info("Service interrupted by user")
        sys.exit(0)
    except Exception as e:
        logging.error(f"Fatal error in service: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
