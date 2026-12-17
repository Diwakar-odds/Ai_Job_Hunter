"""
database.py - SQLite database manager for AI Job Hunter.

Manages job storage, status tracking, search logging, and dashboard export.
"""

import sqlite3
import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger('JobHunter')


class JobDatabase:
    """SQLite database manager for job listings and search activity."""

    def __init__(self, db_path: str) -> None:
        """Initialize the database, creating tables if they don't exist.

        Args:
            db_path: Absolute or relative path to the SQLite database file.
        """
        self.db_path = db_path
        # Ensure parent directory exists
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._create_tables()

    def _get_connection(self) -> sqlite3.Connection:
        """Create and return a new database connection with row factory."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _create_tables(self) -> None:
        """Create the jobs and search_log tables if they don't exist."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS jobs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT,
                        company TEXT,
                        location TEXT,
                        url TEXT UNIQUE,
                        description TEXT,
                        source TEXT,
                        tags TEXT,
                        match_score REAL,
                        skills_matched TEXT,
                        posted_date TEXT,
                        found_date TEXT DEFAULT CURRENT_TIMESTAMP,
                        status TEXT DEFAULT 'new',
                        applied_date TEXT
                    )
                ''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS search_log (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        search_time TEXT DEFAULT CURRENT_TIMESTAMP,
                        source TEXT,
                        jobs_found INTEGER,
                        new_jobs INTEGER
                    )
                ''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS users (
                        chat_id TEXT PRIMARY KEY,
                        name TEXT,
                        branch TEXT,
                        year TEXT,
                        skills TEXT,
                        job_type TEXT,
                        industries TEXT,
                        locations TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS user_jobs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id TEXT,
                        job_url TEXT,
                        status TEXT DEFAULT 'saved',
                        applied_date TEXT DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (chat_id) REFERENCES users(chat_id)
                    )
                ''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS user_notifications (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        chat_id TEXT NOT NULL,
                        job_id INTEGER NOT NULL,
                        sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(chat_id, job_id)
                    )
                ''')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_user_notif_chat_job ON user_notifications(chat_id, job_id)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_jobs_found_date ON jobs(found_date)')
                cursor.execute('CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)')
                # Auto-migrate new columns for users table if not present
                for col, col_type in [('expected_salary', 'TEXT'), ('watchlist', 'TEXT')]:
                    try:
                        cursor.execute(f'ALTER TABLE users ADD COLUMN {col} {col_type}')
                    except sqlite3.OperationalError:
                        pass

                # Auto-seed users from data/users_seed.json if users table is empty,
                # or backfill empty watchlist from seed when a user has no watchlist yet
                seed_path = Path(__file__).parent.parent / 'data' / 'users_seed.json'
                if seed_path.exists():
                    try:
                        with open(seed_path, 'r', encoding='utf-8') as f:
                            seed_users = json.load(f)
                        cursor.execute('SELECT COUNT(*) as cnt FROM users')
                        if cursor.fetchone()['cnt'] == 0:
                            for u in seed_users:
                                cursor.execute('''
                                    INSERT INTO users (chat_id, name, branch, year, skills, job_type, industries, locations, expected_salary, watchlist)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                ''', (
                                    u.get('chat_id'),
                                    u.get('name'),
                                    u.get('branch'),
                                    u.get('year'),
                                    json.dumps(u.get('skills', [])),
                                    u.get('job_type'),
                                    json.dumps(u.get('industries', [])),
                                    json.dumps(u.get('locations', [])),
                                    u.get('expected_salary'),
                                    json.dumps(u.get('watchlist', []))
                                ))
                            logger.info(f'Auto-seeded {len(seed_users)} users from users_seed.json')
                        else:
                            for u in seed_users:
                                seed_wl = u.get('watchlist', [])
                                if not seed_wl:
                                    continue
                                cursor.execute('SELECT watchlist FROM users WHERE chat_id = ?', (u.get('chat_id'),))
                                row = cursor.fetchone()
                                if row and (not row['watchlist'] or row['watchlist'].strip() in ('[]', 'null', '')):
                                    cursor.execute(
                                        'UPDATE users SET watchlist = ? WHERE chat_id = ?',
                                        (json.dumps(seed_wl), u.get('chat_id'))
                                    )
                    except Exception as se:
                        logger.warning(f'Could not auto-seed users: {se}')

                conn.commit()
                logger.info('Database tables initialized.')
        except sqlite3.Error as e:
            logger.error(f'Failed to create database tables: {e}')
            raise

    def add_job(self, job_data: dict) -> bool:
        """Add a job to the database.

        Args:
            job_data: Dictionary containing job fields (title, company,
                      location, url, description, source, tags, match_score,
                      skills_matched, posted_date).

        Returns:
            True if the job was inserted, False if the URL already exists.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO jobs (title, company, location, url, description,
                                     source, tags, match_score, skills_matched,
                                     posted_date)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    str(job_data.get('title', '')),
                    str(job_data.get('company', '')),
                    str(job_data.get('location', '')),
                    str(job_data.get('url', '')),
                    str(job_data.get('description', '')),
                    str(job_data.get('source', '')),
                    json.dumps(job_data.get('tags', '')) if isinstance(job_data.get('tags'), list) else str(job_data.get('tags', '')),
                    float(job_data.get('match_score', 0.0)),
                    json.dumps(job_data.get('skills_matched', '')) if isinstance(job_data.get('skills_matched'), list) else str(job_data.get('skills_matched', '')),
                    str(job_data.get('posted_date', '')),
                ))
                conn.commit()
                return True
        except sqlite3.IntegrityError:
            # URL already exists
            logger.debug(f'Duplicate job URL skipped: {job_data.get("url", "")}')
            return False
        except sqlite3.Error as e:
            logger.error(f'Failed to add job: {e}')
            return False

    def get_new_jobs(self) -> list:
        """Return all jobs with status 'new'.

        Returns:
            List of job dictionaries.
        """
        return self.get_all_jobs(status='new')

    def get_all_jobs(self, status: Optional[str] = None) -> list:
        """Return jobs, optionally filtered by status.

        Args:
            status: Filter by this status value. If None, returns all jobs.

        Returns:
            List of job dictionaries.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                if status:
                    cursor.execute(
                        'SELECT * FROM jobs WHERE status = ? ORDER BY found_date DESC',
                        (status,)
                    )
                else:
                    cursor.execute('SELECT * FROM jobs ORDER BY found_date DESC')
                rows = cursor.fetchall()
                return [dict(row) for row in rows]
        except sqlite3.Error as e:
            logger.error(f'Failed to fetch jobs: {e}')
            return []

    def get_job_by_id(self, job_id: int) -> Optional[dict]:
        """Fetch a single job by its ID."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT * FROM jobs WHERE id = ?', (job_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except sqlite3.Error as e:
            logger.error(f'Failed to fetch job {job_id}: {e}')
            return None

    def get_job_by_url(self, url: str) -> Optional[dict]:
        """Fetch a single job by its URL."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT * FROM jobs WHERE url = ?', (url,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except sqlite3.Error as e:
            logger.error(f'Failed to fetch job by url: {e}')
            return None

    def update_status(self, job_id: int, status: str) -> None:
        """Update the status of a job.

        Args:
            job_id: The database ID of the job.
            status: New status value (new/viewed/applied/rejected).
        """
        valid_statuses = {'new', 'viewed', 'applied', 'rejected'}
        if status not in valid_statuses:
            logger.warning(f'Invalid status "{status}". Must be one of {valid_statuses}.')
            return
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                if status == 'applied':
                    cursor.execute(
                        'UPDATE jobs SET status = ?, applied_date = CURRENT_TIMESTAMP WHERE id = ?',
                        (status, job_id)
                    )
                else:
                    cursor.execute(
                        'UPDATE jobs SET status = ? WHERE id = ?',
                        (status, job_id)
                    )
                conn.commit()
                logger.debug(f'Job {job_id} status updated to "{status}".')
        except sqlite3.Error as e:
            logger.error(f'Failed to update job {job_id} status: {e}')

    def get_stats(self) -> dict:
        """Return a count of jobs grouped by status.

        Returns:
            Dictionary mapping status strings to their counts.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT status, COUNT(*) as count FROM jobs GROUP BY status'
                )
                rows = cursor.fetchall()
                stats = {row['status']: row['count'] for row in rows}
                cursor.execute('SELECT COUNT(*) as total FROM jobs')
                stats['total'] = cursor.fetchone()['total']
                return stats
        except sqlite3.Error as e:
            logger.error(f'Failed to get stats: {e}')
            return {}

    def log_search(self, source: str, found: int, new: int) -> None:
        """Log a search activity.

        Args:
            source: The source/scraper name.
            found: Total number of jobs found.
            new: Number of new (previously unseen) jobs.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'INSERT INTO search_log (source, jobs_found, new_jobs) VALUES (?, ?, ?)',
                    (source, found, new)
                )
                conn.commit()
        except sqlite3.Error as e:
            logger.error(f'Failed to log search: {e}')

    def mark_as_notified(self, job_ids: list) -> None:
        """Mark a list of jobs as 'viewed' (notified).

        Args:
            job_ids: List of job database IDs to mark.
        """
        if not job_ids:
            return
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                placeholders = ','.join('?' for _ in job_ids)
                cursor.execute(
                    f"UPDATE jobs SET status = 'viewed' WHERE id IN ({placeholders})",
                    job_ids
                )
                conn.commit()
                logger.info(f'Marked {len(job_ids)} jobs as notified/viewed.')
        except sqlite3.Error as e:
            logger.error(f'Failed to mark jobs as notified: {e}')

    def record_notification(self, chat_id: str, job_ids: list) -> None:
        """Record that a set of jobs was notified to a specific user.

        Args:
            chat_id: User's chat ID.
            job_ids: List of job database IDs.
        """
        if not job_ids:
            return
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                rows = [(str(chat_id), jid) for jid in job_ids]
                cursor.executemany(
                    'INSERT OR IGNORE INTO user_notifications (chat_id, job_id) VALUES (?, ?)',
                    rows
                )
                conn.commit()
                logger.info(f'Recorded notification of {len(job_ids)} jobs for user {chat_id}.')
        except sqlite3.Error as e:
            logger.error(f'Failed to record user notification: {e}')

    def get_sent_job_ids_for_user(self, chat_id: str) -> set:
        """Get set of job IDs already notified to a user."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT job_id FROM user_notifications WHERE chat_id = ?',
                    (str(chat_id),)
                )
                return {row[0] for row in cursor.fetchall()}
        except sqlite3.Error as e:
            logger.error(f'Failed to get sent job IDs: {e}')
            return set()

    def get_unsent_jobs_for_user(self, chat_id: str, max_age_days: int = 20, limit: int = 500) -> list:
        """Get fresh jobs that have NOT yet been sent to this user.

        Args:
            chat_id: User chat ID.
            max_age_days: Maximum age of job from found_date (default: 20 days).
            limit: Maximum jobs to return.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                query = f"""
                    SELECT j.* FROM jobs j
                    LEFT JOIN user_notifications un 
                        ON j.id = un.job_id AND un.chat_id = ?
                    WHERE un.id IS NULL
                      AND j.found_date >= datetime('now', '-{int(max_age_days)} days')
                    ORDER BY j.found_date DESC, j.id DESC
                    LIMIT ?
                """
                cursor.execute(query, (str(chat_id), limit))
                return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f'Failed to fetch unsent jobs for {chat_id}: {e}')
            return []

    def get_fresh_jobs(self, max_age_days: int = 20, limit: int = 500) -> list:
        """Return jobs found within the last max_age_days.

        Args:
            max_age_days: Maximum age in days (default: 20 days).
            limit: Maximum jobs to return.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    f"""SELECT * FROM jobs 
                        WHERE found_date >= datetime('now', '-{int(max_age_days)} days')
                        ORDER BY found_date DESC, id DESC
                        LIMIT ?""",
                    (limit,)
                )
                return [dict(row) for row in cursor.fetchall()]
        except sqlite3.Error as e:
            logger.error(f'Failed to fetch fresh jobs: {e}')
            return []

    def delete_expired_jobs(self, max_age_days: int = 20) -> int:
        """Permanently delete jobs older than max_age_days from the database.

        Args:
            max_age_days: Jobs found before this many days ago are deleted.

        Returns:
            Number of deleted job records.
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                # 1. Clean up user_notifications for expired jobs
                cursor.execute(
                    f"""DELETE FROM user_notifications WHERE job_id IN (
                        SELECT id FROM jobs WHERE found_date < datetime('now', '-{int(max_age_days)} days')
                    )"""
                )
                # 2. Delete the expired jobs themselves
                cursor.execute(
                    f"DELETE FROM jobs WHERE found_date < datetime('now', '-{int(max_age_days)} days')"
                )
                deleted_count = cursor.rowcount
                conn.commit()
                if deleted_count > 0:
                    logger.info(f'Deleted {deleted_count} expired jobs (> {max_age_days} days old).')
                return deleted_count
        except sqlite3.Error as e:
            logger.error(f'Failed to delete expired jobs: {e}')
            return 0

    def reset_viewed_jobs(self) -> int:
        """Reset jobs stuck in 'viewed' status back to 'new' for per-user processing."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("UPDATE jobs SET status = 'new' WHERE status = 'viewed'")
                updated = cursor.rowcount
                conn.commit()
                logger.info(f'Reset {updated} jobs from "viewed" to "new".')
                return updated
        except sqlite3.Error as e:
            logger.error(f'Failed to reset viewed jobs: {e}')
            return 0

    def export_for_dashboard(self) -> str:
        """Export all jobs as a JSON string for the dashboard.

        Returns:
            JSON string of all job records.
        """
        try:
            jobs = self.get_all_jobs()
            return json.dumps(jobs, indent=2, default=str, ensure_ascii=False)
        except Exception as e:
            logger.error(f'Failed to export dashboard data: {e}')
            return '[]'

    # --- User Management ---
    def save_user(self, user_data: dict) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO users (chat_id, name, branch, year, skills, job_type, industries, locations, expected_salary, watchlist)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chat_id) DO UPDATE SET
                        name=excluded.name,
                        branch=excluded.branch,
                        year=excluded.year,
                        skills=excluded.skills,
                        job_type=excluded.job_type,
                        industries=excluded.industries,
                        locations=excluded.locations,
                        expected_salary=coalesce(excluded.expected_salary, users.expected_salary),
                        watchlist=coalesce(excluded.watchlist, users.watchlist)
                ''', (
                    str(user_data.get('chat_id', '')),
                    user_data.get('name', ''),
                    user_data.get('branch', ''),
                    user_data.get('year', ''),
                    json.dumps(user_data.get('skills', [])),
                    user_data.get('job_type', ''),
                    json.dumps(user_data.get('industries', [])),
                    json.dumps(user_data.get('locations', [])),
                    str(user_data.get('expected_salary', 'Any')),
                    json.dumps(user_data.get('watchlist', []))
                ))
                conn.commit()
                return True
        except sqlite3.Error as e:
            logger.error(f"Failed to save user: {e}")
            return False

    def get_user(self, chat_id: str) -> Optional[dict]:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM users WHERE chat_id = ?", (str(chat_id),))
                row = cursor.fetchone()
                if not row:
                    return None
                user = dict(row)
                # Parse JSON fields
                for field in ['skills', 'industries', 'locations', 'watchlist']:
                    if user.get(field):
                        try:
                            user[field] = json.loads(user[field])
                        except:
                            user[field] = []
                    else:
                        user[field] = []
                if not user.get('expected_salary'):
                    user['expected_salary'] = 'Any'
                return user
        except sqlite3.Error as e:
            logger.error(f"Failed to get user: {e}")
            return None
            
    def get_all_users(self) -> list:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM users")
                users = []
                for row in cursor.fetchall():
                    u = dict(row)
                    for field in ['skills', 'industries', 'locations', 'watchlist']:
                        if u.get(field):
                            try:
                                u[field] = json.loads(u[field])
                            except:
                                u[field] = []
                        else:
                            u[field] = []
                    if not u.get('expected_salary'):
                        u['expected_salary'] = 'Any'
                    users.append(u)
                return users
        except sqlite3.Error as e:
            logger.error(f"Failed to get all users: {e}")
            return []

    def update_user_field(self, chat_id: str, field: str, value) -> bool:
        """Update a specific field for a user."""
        allowed_fields = {'name', 'branch', 'year', 'skills', 'job_type', 'industries', 'locations', 'expected_salary', 'watchlist'}
        if field not in allowed_fields:
            return False
        if field in {'skills', 'industries', 'locations', 'watchlist'} and isinstance(value, (list, dict)):
            val_str = json.dumps(value)
        else:
            val_str = str(value)
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(f"UPDATE users SET {field} = ? WHERE chat_id = ?", (val_str, str(chat_id)))
                conn.commit()
                return True
        except sqlite3.Error as e:
            logger.error(f"Failed to update user field {field}: {e}")
            return False

    def add_to_watchlist(self, chat_id: str, company: str) -> bool:
        user = self.get_user(chat_id)
        if not user:
            return False
        watchlist = user.get('watchlist') or []
        c_clean = company.strip()
        if c_clean and c_clean.lower() not in [w.lower() for w in watchlist]:
            watchlist.append(c_clean)
            return self.update_user_field(chat_id, 'watchlist', watchlist)
        return True

    def remove_from_watchlist(self, chat_id: str, company: str) -> bool:
        user = self.get_user(chat_id)
        if not user:
            return False
        watchlist = user.get('watchlist') or []
        watchlist = [w for w in watchlist if w.lower() != company.strip().lower()]
        return self.update_user_field(chat_id, 'watchlist', watchlist)

    def get_user_watchlist(self, chat_id: str) -> list:
        user = self.get_user(chat_id)
        if not user:
            return []
        return user.get('watchlist') or []

    def delete_user(self, chat_id: str) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("DELETE FROM user_jobs WHERE chat_id = ?", (str(chat_id),))
                cursor.execute("DELETE FROM users WHERE chat_id = ?", (str(chat_id),))
                conn.commit()
                return True
        except sqlite3.Error as e:
            logger.error(f"Failed to delete user: {e}")
            return False

    # --- User Job Tracking ---
    def track_job(self, chat_id: str, job_url: str, status: str = 'applied') -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM user_jobs WHERE chat_id = ? AND job_url = ?", (str(chat_id), job_url))
                if cursor.fetchone():
                    cursor.execute("UPDATE user_jobs SET status = ? WHERE chat_id = ? AND job_url = ?", (status, str(chat_id), job_url))
                else:
                    cursor.execute("INSERT INTO user_jobs (chat_id, job_url, status) VALUES (?, ?, ?)", (str(chat_id), job_url, status))
                conn.commit()
                return True
        except sqlite3.Error as e:
            logger.error(f"Failed to track job: {e}")
            return False

    def get_user_tracked_jobs(self, chat_id: str) -> dict:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT status, COUNT(*) FROM user_jobs WHERE chat_id = ? GROUP BY status", (str(chat_id),))
                stats = {row[0]: row[1] for row in cursor.fetchall()}
                return stats
        except sqlite3.Error as e:
            logger.error(f"Failed to get user tracked jobs: {e}")
            return {}

