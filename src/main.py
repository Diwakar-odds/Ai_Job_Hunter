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
    """Load configuration from config.yaml, with environment variable fallbacks."""
    config_path = ROOT / 'config.yaml'
    config = {}
    if config_path.exists():
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f) or {}

    # Environment variables fallback (useful for CI/CD like GitHub Actions)
    if 'telegram' not in config:
        config['telegram'] = {}
    if 'ai' not in config:
        config['ai'] = {}
    if 'schedule' not in config:
        config['schedule'] = {'interval_minutes': 60}

    bot_token_env = os.environ.get('TELEGRAM_BOT_TOKEN')
    if bot_token_env:
        config['telegram']['bot_token'] = bot_token_env

    chat_id_env = os.environ.get('TELEGRAM_CHAT_ID')
    if chat_id_env:
        config['telegram']['chat_id'] = chat_id_env

    gemini_key_env = os.environ.get('GEMINI_API_KEY')
    if gemini_key_env:
        config['ai']['gemini_api_key'] = gemini_key_env

    return config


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
        from scrapers import run_all_scrapers
        
        db = JobDatabase(str(DATA_DIR / 'jobs.db'))

        # ------------------------------------------------------------------
        # Step 0: Cleanup expired jobs (>20 days old)
        # ------------------------------------------------------------------
        deleted_count = db.delete_expired_jobs(max_age_days=20)
        if deleted_count > 0:
            logger.info(f'🧹 Purged {deleted_count} expired jobs (>20 days old) from database')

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
        # Step 4: Cleanup Expired Jobs (> 30 days old)
        # ------------------------------------------------------------------
        deleted = db.delete_expired_jobs(max_age_days=30)
        if deleted > 0:
            logger.info(f'🧹 Cleaned up {deleted} expired jobs (>30 days old)')

        # ------------------------------------------------------------------
        # Step 5: Update dashboard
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
    """Find and notify users about new jobs matching their profile with per-user tracking."""
    from matcher import JobMatcher
    import requests
    bot_token = config['telegram'].get('bot_token', '')
    if not bot_token or bot_token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        return

    users = db.get_all_users()
    if not users:
        return

    for user in users:
        chat_id = user['chat_id']
        # Fetch fresh jobs (<20 days) that have NOT yet been sent to THIS user
        unsent_jobs = db.get_unsent_jobs_for_user(chat_id, max_age_days=20, limit=5000)
        if not unsent_jobs:
            continue

        user_skills = user.get('skills', [])
        user_job_type = user.get('job_type', '').lower()
        user_branch = user.get('branch', '').lower()

        level_keywords = []
        if 'intern' in user_job_type:
            level_keywords.extend(["Intern", "Internship", "Trainee"])
        if 'fresher' in user_job_type or 'entry' in user_job_type or '6-12' in user_job_type or '6-8' in user_job_type:
            level_keywords.extend(["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "Associate", "Trainee"])
        if 'apprentice' in user_job_type or 'diploma' in user_job_type or 'det' in user_job_type or 'get' in user_job_type or 'diploma' in user_branch:
            level_keywords.extend(["Apprentice", "Apprenticeship", "Diploma", "DET", "GET", "Trainee", "Technician"])

        combined_keywords = user_skills + level_keywords

        matcher = JobMatcher(
            skills=user_skills,
            keywords=combined_keywords,
            location_preferences=user.get('locations', []),
            job_type=user.get('job_type', ''),
            industries=user.get('industries', []),
            branch=user.get('branch', ''),
        )

        watchlist = [w.lower() for w in user.get('watchlist', [])]
        matched_jobs = matcher.filter_jobs(unsent_jobs, min_score=45.0)

        # Priority boost for Dream Company Watchlist
        for job in unsent_jobs:
            if any(w in job.get('company', '').lower() for w in watchlist) and job not in matched_jobs:
                job['match_score'] = 99.0
                job['skills_matched'] = '⭐ Dream Company Watchlist'
                matched_jobs.insert(0, job)

        if matched_jobs:
            top_jobs = matched_jobs[:10]
            # Send header message
            try:
                requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                    "chat_id": chat_id,
                    "text": f"🔔 *{len(top_jobs)} New Jobs Matching Your Profile!*",
                    "parse_mode": "Markdown",
                })
            except Exception:
                pass

            # Send individual rich cards with action buttons & description
            import re as _re
            import html as _html

            for job in top_jobs:
                is_wl = any(w in job.get('company', '').lower() for w in watchlist)
                wl_badge = " ⭐ *Dream Company!*" if is_wl else ""
                matched_str = f"✨ *Skills:* {job.get('skills_matched')}\n" if job.get('skills_matched') else ""

                # Clean description snippet
                raw_desc = job.get('description', '')
                unescaped_desc = _html.unescape(raw_desc)
                clean_desc = _re.sub(r'<[^>]+>', '', unescaped_desc).strip()
                # Remove excessive whitespace/newlines
                clean_desc = _re.sub(r'\s+', ' ', clean_desc).strip()
                desc_snippet = clean_desc[:200].rsplit(' ', 1)[0] + '...' if len(clean_desc) > 200 else clean_desc

                # Job type tag
                title_l = job.get('title', '').lower()
                if 'intern' in title_l:
                    type_tag = "🎓 Internship"
                elif any(t in title_l for t in ['trainee', 'apprentice', 'graduate']):
                    type_tag = "🌱 Trainee / Graduate"
                elif any(t in title_l for t in ['junior', 'entry', 'fresher', 'sde 1', 'engineer 1']):
                    type_tag = "🚀 Fresher / Entry-Level"
                else:
                    type_tag = "💼 Job"

                # Location display
                loc = job.get('location', '')
                if not loc or loc.strip().lower() in ['', 'remote']:
                    loc_display = "🌍 Remote"
                elif 'remote' in loc.lower():
                    loc_display = f"🌍 {loc} (Remote OK)"
                else:
                    loc_display = f"📍 {loc}"

                # Posted date (if available)
                posted = job.get('posted_date', job.get('found_date', ''))
                if posted:
                    if str(posted).isdigit() and len(str(posted)) >= 10:
                        import datetime
                        date_str = datetime.datetime.fromtimestamp(int(str(posted)[:10])).strftime('%Y-%m-%d')
                    else:
                        date_str = str(posted)[:10]
                    posted_line = f"📅 *Posted:* {date_str}\n"
                else:
                    posted_line = ""

                # Salary (if available in description)
                salary_info = ""
                salary_patterns = _re.findall(r'(?:₹|INR|Rs\.?)\s*[\d,]+(?:\s*-\s*[\d,]+)?(?:\s*(?:LPA|lpa|per\s*(?:month|annum|year)))?', clean_desc)
                if not salary_patterns:
                    salary_patterns = _re.findall(r'(?:\$|USD)\s*[\d,]+(?:\s*-\s*[\d,]+)?(?:\s*/\s*(?:hr|hour|month|year))?', clean_desc)
                if salary_patterns:
                    salary_info = f"💰 *Salary:* {salary_patterns[0]}\n"

                source_badge = f"🏷 *Source:* {job.get('source', 'Unknown')}"

                card = (
                    f"{'━' * 28}\n"
                    f"{type_tag} {wl_badge}\n"
                    f"*{job['title']}*\n"
                    f"🏢 *{job.get('company', 'Company')}*\n"
                    f"{loc_display}\n"
                    f"\n"
                    f"💯 *Match:* {job.get('match_score', 0)}%\n"
                    f"{matched_str}"
                    f"{salary_info}"
                    f"{posted_line}"
                    f"{source_badge}\n"
                    f"\n"
                    f"📝 _{desc_snippet}_\n"
                    f"\n"
                    f"🔗 [Click to Apply]({job['url']})"
                )

                # Build compact inline keyboard
                job_id_val = job.get('id', 0)
                buttons = {
                    "inline_keyboard": [
                        [
                            {"text": "🚀 Apply Now", "url": job['url']},
                            {"text": "📝 Cover Letter", "callback_data": f"act_cov:{job_id_val}"},
                            {"text": "📌 Track", "callback_data": f"act_trk:{job_id_val}"},
                        ]
                    ]
                }
                try:
                    requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                        "chat_id": chat_id,
                        "text": card,
                        "parse_mode": "Markdown",
                        "disable_web_page_preview": True,
                        "reply_markup": buttons,
                    })
                except Exception as e:
                    logger.error(f"Failed to send job card to {user['name']}: {e}")

            logger.info(f"Notified {user['name']} about {len(top_jobs)} new jobs")
            db.record_notification(chat_id, [j['id'] for j in top_jobs])


def run_user_hunt(chat_id: str) -> None:
    """Run a personalized job hunt for a specific user from fresh DB jobs with dedup."""
    try:
        config = load_config()
        db = JobDatabase(str(DATA_DIR / 'jobs.db'))
        user = db.get_user(chat_id)
        if not user:
            logger.error(f"User {chat_id} not found.")
            return

        logger.info(f"🚀 Running personalized hunt for {user['name']}...")

        user_skills = user.get('skills', [])
        user_job_type = user.get('job_type', '').lower()
        user_branch = user.get('branch', '').lower()

        level_keywords = []
        if 'intern' in user_job_type:
            level_keywords.extend(["Intern", "Internship", "Trainee"])
        if 'fresher' in user_job_type or 'entry' in user_job_type or '6-12' in user_job_type or '6-8' in user_job_type:
            level_keywords.extend(["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "Associate", "Trainee"])
        if 'apprentice' in user_job_type or 'diploma' in user_job_type or 'det' in user_job_type or 'get' in user_job_type or 'diploma' in user_branch:
            level_keywords.extend(["Apprentice", "Apprenticeship", "Diploma", "DET", "GET", "Trainee", "Technician"])

        combined_keywords = user_skills + level_keywords

        matcher = JobMatcher(
            skills=user_skills,
            keywords=combined_keywords,
            location_preferences=user.get('locations', []),
            job_type=user.get('job_type', ''),
            industries=user.get('industries', []),
            branch=user.get('branch', ''),
        )

        # 1. Fetch fresh jobs (<20 days old) that have NOT been shown to this user yet
        candidate_jobs = db.get_unsent_jobs_for_user(chat_id, max_age_days=20, limit=5000)
        watchlist = [w.lower() for w in user.get('watchlist', [])]
        matched_jobs = matcher.filter_jobs(candidate_jobs, min_score=45.0)

        # Priority boost for Dream Company Watchlist
        for job in candidate_jobs:
            if any(w in job.get('company', '').lower() for w in watchlist) and job not in matched_jobs:
                job['match_score'] = 99.0
                job['skills_matched'] = '⭐ Dream Company Watchlist'
                matched_jobs.insert(0, job)

        # 2. Fallback: if all fresh matches have already been sent, show top recent fresh jobs
        is_repeat = False
        if not matched_jobs:
            fresh_jobs = db.get_fresh_jobs(max_age_days=20, limit=5000)
            matched_jobs = matcher.filter_jobs(fresh_jobs, min_score=45.0)
            is_repeat = True

        if not matched_jobs:
            import requests
            bot_token = config['telegram'].get('bot_token', '')
            requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                "chat_id": chat_id,
                "text": "I've shown you all the highly relevant jobs (Match Score > 45%). 🎯\nThe remaining jobs don't match your profile closely enough right now. New jobs are added every hour!",
                "parse_mode": "Markdown",
            })
        else:
            import requests
            import re as _re
            bot_token = config['telegram'].get('bot_token', '')
            top_jobs = matched_jobs[:10]
            header = f"🎯 *Found {len(matched_jobs)} fresh matches for your profile:*" if not is_repeat else "🔄 *You've seen all latest fresh jobs! Here are top recent matches:*"
            requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                "chat_id": chat_id,
                "text": header,
                "parse_mode": "Markdown",
            })

            for job in top_jobs:
                is_wl = any(w in job.get('company', '').lower() for w in watchlist)
                wl_badge = " ⭐ *Dream Company!*" if is_wl else ""
                matched_str = f"✨ Skills: {job.get('skills_matched')}\n" if job.get('skills_matched') else ""
                import re as _re
                import html as _html
                raw_desc = job.get('description', '')
                unescaped_desc = _html.unescape(raw_desc)
                clean_desc = _re.sub(r'<[^>]+>', '', unescaped_desc).strip()
                desc_snippet = clean_desc[:150].rsplit(' ', 1)[0] + '...' if len(clean_desc) > 150 else clean_desc
                source_badge = f"🏷 {job.get('source', 'Unknown')}"
                card = (
                    f"💼 *{job['title']}*{wl_badge}\n"
                    f"🏢 *{job.get('company', 'Company')}* | 📍 {job.get('location', 'Remote')}\n"
                    f"💯 *Match Score:* {job.get('match_score', 0)}%\n"
                    f"{matched_str}"
                    f"{source_badge}\n"
                    f"\n📝 _{desc_snippet}_"
                )
                job_id_val = job.get('id', 0)
                buttons = {
                    "inline_keyboard": [
                        [
                            {"text": "🚀 Apply", "url": job['url']},
                            {"text": "📝 Cover Letter", "callback_data": f"act_cov:{job_id_val}"},
                            {"text": "📌 Track", "callback_data": f"act_trk:{job_id_val}"},
                        ]
                    ]
                }
                try:
                    requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage", json={
                        "chat_id": chat_id,
                        "text": card,
                        "parse_mode": "Markdown",
                        "disable_web_page_preview": True,
                        "reply_markup": buttons,
                    })
                except Exception as e:
                    logger.error(f"Failed to send job card: {e}")

            # Record these jobs so the next /hunt shows the next batch
            if not is_repeat:
                db.record_notification(chat_id, [j['id'] for j in top_jobs])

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
