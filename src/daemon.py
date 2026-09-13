"""
daemon.py - Runs the AI Job Hunter in a continuous 24/7 background loop.
"""
import time
import logging
from main import run, load_config

logger = logging.getLogger('JobHunter')

def start_daemon():
    logger.info("Starting AI Job Hunter 24/7 Daemon...")
    config = load_config()
    interval_minutes = config.get('schedule', {}).get('interval_minutes', 60)
    
    while True:
        logger.info("--- Starting New Job Search Cycle ---")
        try:
            run()
        except Exception as e:
            logger.error(f"Error in job cycle: {e}")
            
        logger.info(f"Sleeping for {interval_minutes} minutes...")
        time.sleep(interval_minutes * 60)

if __name__ == '__main__':
    start_daemon()
