"""
main.py - Main orchestrator for the AI Job Hunter agent.

Coordinates scraping, matching, database storage, Telegram notifications,
and dashboard data export.
"""

import yaml
import os
import sys
import json
import logging
import time
from pathlib import Path
from datetime import datetime

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
ROOT = Path(__file__).parent.parent.resolve()
DATA_DIR = ROOT / 'data'
DATA_DIR.mkdir(exist_ok=True)
DASHBOARD_DATA = ROOT / 'dashboard' / 'data.js'

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(DATA_DIR / 'job_hunter.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger('JobHunter')


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------
def load_config() -> dict:
    """Load configuration from config.yaml.

    Returns:
        Parsed configuration dictionary.
    """
    config_path = ROOT / 'config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def save_config(config: dict) -> None:
    """Persist the configuration back to config.yaml.

    Args:
        config: Configuration dictionary to save.
    """
    config_path = ROOT / 'config.yaml'
    with open(config_path, 'w', encoding='utf-8') as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True)


# ---------------------------------------------------------------------------
# Dashboard export
# ---------------------------------------------------------------------------
def update_dashboard(db) -> None:
    """Export jobs data as a JS file consumed by the dashboard.

    Args:
        db: JobDatabase instance.
    """
    try:
        jobs_json = db.export_for_dashboard()
        DASHBOARD_DATA.parent.mkdir(parents=True, exist_ok=True)
        with open(DASHBOARD_DATA, 'w', encoding='utf-8') as f:
            f.write(f'const JOBS_DATA = {jobs_json};\n')
            f.write(f'const LAST_UPDATED = "{datetime.now().isoformat()}";\n')
        logger.info(f'Dashboard data updated: {len(json.loads(jobs_json))} jobs')
    except Exception as e:
        logger.error(f'Failed to update dashboard: {e}')


# ---------------------------------------------------------------------------
# Main run
# ---------------------------------------------------------------------------
def run() -> None:
    """Execute one full cycle of the job hunting pipeline."""
    try:
        logger.info('=' * 50)
        logger.info('🚀 AI Job Hunter - Starting search...')
        logger.info('=' * 50)

        config = load_config()

        # ------------------------------------------------------------------
        # Initialize components
        # ------------------------------------------------------------------
        from database import JobDatabase
        from database import JobDatabase
        from scrapers import run_all_scrapers
        
        db = JobDatabase(str(DATA_DIR / 'jobs.db'))

        # ------------------------------------------------------------------
        # Step 1: Scrape jobs (Generic keywords for daemon)
        # ------------------------------------------------------------------
        logger.info('📡 Scraping job boards (Daemon Mode)...')
        generic_keywords = ["Software Engineer", "Developer", "Data", "AI", "Intern", "Graduate", "Fresher"]
        raw_jobs = run_all_scrapers(generic_keywords)
        logger.info(f'Found {len(raw_jobs)} raw jobs across all sources')

        # ------------------------------------------------------------------
        # Step 2: Save to database (Store everything, match per user later)
        # ------------------------------------------------------------------
        new_count = 0
        for job in raw_jobs:
            if db.add_job(job):
                new_count += 1

        logger.info(f'💾 {new_count} NEW jobs saved to database')

        # Log search activity
        db.log_search(
            source='all',
            found=len(raw_jobs),
            new=new_count,
        )

        # ------------------------------------------------------------------
        # Step 3: Notify users of their new matches
        # ------------------------------------------------------------------
        if new_count > 0:
            notify_users_of_new_jobs(db, config)

        # ------------------------------------------------------------------
        # Step 4: Update dashboard
        # ------------------------------------------------------------------
        update_dashboard(db)

        # ------------------------------------------------------------------
        # Step 5: Log stats
        # ------------------------------------------------------------------
        stats = db.get_stats()
        logger.info(f'📊 Stats: {stats}')
        logger.info('✅ Search complete!')

    except FileNotFoundError as e:
        logger.error(f'Configuration file not found: {e}')
        sys.exit(1)
    except yaml.YAMLError as e:
        logger.error(f'Invalid YAML in config file: {e}')
        sys.exit(1)
    except KeyError as e:
        logger.error(f'Missing required config key: {e}')
        sys.exit(1)
    except Exception as e:
        logger.error(f'Unexpected error during job hunt: {e}', exc_info=True)
        sys.exit(1)


def notify_users_of_new_jobs(db, config) -> None:
    """Find and notify users about new jobs that match their profile."""
    from matcher import JobMatcher
    import requests
    bot_token = config['telegram'].get('bot_token', '')
    if not bot_token or bot_token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        return

    new_jobs = db.get_new_jobs()
    if not new_jobs:
        return

    users = db.get_all_users()
    for user in users:
        chat_id = user['chat_id']
        keywords = []
        if 'Intern' in user.get('job_type', ''):
            keywords = ["Intern", "Internship", "Trainee"]
        elif 'Fresher' in user.get('job_type', ''):
            keywords = ["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "SDE 1"]
        else:
            keywords = user.get('skills', [])

        matcher = JobMatcher(
            skills=user.get('skills', []),
            keywords=keywords,
            location_preferences=user.get('locations', []),
            job_type=user.get('job_type', ''),
        )

        matched_jobs = matcher.filter_jobs(new_jobs, min_score=20.0)
        if matched_jobs:
            msg = f"🔔 **New Jobs Match Your Profile!**\n\n"
            for i, job in enumerate(matched_jobs[:5]):
                msg += f"**{job['title']}** at {job['company']}\n"
                msg += f"📍 {job['location']} | 💯 Match: {job.get('match_score', 0)}%\n"
                msg += f"🔗 [Apply Here]({job['url']})\n\n"
            
            try:
                requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                    "chat_id": chat_id,
                    "text": msg,
                    "parse_mode": "Markdown",
                    "disable_web_page_preview": True
                })
                logger.info(f"Notified {user['name']} about {len(matched_jobs)} new jobs")
            except Exception as e:
                logger.error(f"Failed to notify {user['name']}: {e}")

    # Mark all new jobs as viewed so they aren't processed again
    db.mark_as_notified([j['id'] for j in new_jobs])


def run_user_hunt(chat_id: str) -> None:
    """Run a personalized job hunt for a specific user from existing DB jobs."""
    import asyncio
    try:
        config = load_config()
        db = JobDatabase(str(DATA_DIR / 'jobs.db'))
        user = db.get_user(chat_id)
        if not user:
            logger.error(f"User {chat_id} not found.")
            return

        logger.info(f"🚀 Running personalized hunt for {user['name']}...")
        
        # Build keywords based on job_type
        keywords = []
        if 'Intern' in user.get('job_type', ''):
            keywords = ["Intern", "Internship", "Trainee"]
        elif 'Fresher' in user.get('job_type', ''):
            keywords = ["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "SDE 1"]
        else:
            keywords = user.get('skills', [])

        matcher = JobMatcher(
            skills=user.get('skills', []),
            keywords=keywords,
            location_preferences=user.get('locations', []),
            job_type=user.get('job_type', ''),
        )

        # Get recent jobs from DB
        all_jobs = db.get_all_jobs()
        # Sort by id descending to get newest
        all_jobs.sort(key=lambda j: j.get('id', 0), reverse=True)
        recent_jobs = all_jobs[:500]  # Look at the last 500 jobs

        # Score them
        matched_jobs = matcher.filter_jobs(recent_jobs, min_score=20.0)
        
        # Send top 10 matches
        if not matched_jobs:
            msg = "I couldn't find any recent jobs matching your profile. Check back later!"
        else:
            msg = f"🎯 Found {len(matched_jobs)} matching jobs! Here are your top matches:\n\n"
            for i, job in enumerate(matched_jobs[:10]):
                msg += f"{i+1}. **{job['title']}** at {job['company']}\n"
                msg += f"📍 {job['location']} | 💯 Match: {job.get('match_score', 0)}%\n"
                msg += f"🔗 [Apply Here]({job['url']})\n\n"

        # Send via telegram
        import requests
        bot_token = config['telegram'].get('bot_token', '')
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": msg,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }
        requests.post(url, json=payload)
        logger.info(f"✅ Sent personalized results to {user['name']}")

    except Exception as e:
        logger.error(f"Error in user hunt: {e}")

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--user', type=str, help='Run personalized hunt for a specific chat_id')
    args = parser.parse_args()

    if args.user:
        run_user_hunt(args.user)
    else:
        run()
