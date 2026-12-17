"""
scrapers.py - Production-grade job scrapers for free APIs and public boards.

Fetches job listings across multiple categories without browser automation:
- Tech & Remote: RemoteOK, Arbeitnow, Jobicy, Remotive, Himalayas
- Entry-Level & Internships: SimplifyJobs (GitHub), The Muse, Unstop
- Global Professional: LinkedIn (Guest API)
- Startup ATS APIs: Greenhouse, Lever, Ashby
"""

import time
import logging
import re
from typing import Optional, List, Dict
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger('JobHunter')

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/html',
}

REQUEST_TIMEOUT = 12  # seconds
POLITE_DELAY = 1.5    # seconds between requests


def _safe_get(url: str, headers: Optional[dict] = None, params: Optional[dict] = None) -> Optional[requests.Response]:
    """Make a safe GET request with timeout and error handling."""
    h = headers or HEADERS
    try:
        response = requests.get(url, headers=h, params=params, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        return response
    except requests.exceptions.Timeout:
        logger.warning(f'Timeout fetching {url}')
    except requests.exceptions.ConnectionError:
        logger.warning(f'Connection error fetching {url}')
    except requests.exceptions.HTTPError as e:
        logger.warning(f'HTTP error fetching {url}: {e}')
    except requests.exceptions.RequestException as e:
        logger.warning(f'Request error fetching {url}: {e}')
    return None


def _matches_keywords(text: str, keywords: list) -> bool:
    """Check if any keyword appears in the text (case-insensitive)."""
    if not keywords:
        return True
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in keywords)


# ---------------------------------------------------------------------------
# 1. RemoteOK
# ---------------------------------------------------------------------------
def scrape_remoteok(keywords: list) -> list:
    """Scrape jobs from RemoteOK API."""
    logger.info('Scraping RemoteOK...')
    jobs = []
    response = _safe_get('https://remoteok.com/api')
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data[1:] if isinstance(data, list) and len(data) > 1 else []
        for item in listings:
            title = item.get('position', '')
            company = item.get('company', '')
            description = item.get('description', '')
            tags_list = item.get('tags', [])
            tags_str = ', '.join(tags_list) if isinstance(tags_list, list) else str(tags_list)

            combined_text = f'{title} {company} {description} {tags_str}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': item.get('location', 'Remote'),
                'url': item.get('url', ''),
                'description': description[:2000],
                'source': 'RemoteOK',
                'tags': tags_str,
                'posted_date': item.get('date', ''),
            })
    except Exception as e:
        logger.warning(f'Error parsing RemoteOK response: {e}')

    logger.info(f'RemoteOK: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 2. Arbeitnow
# ---------------------------------------------------------------------------
def scrape_arbeitnow(keywords: list) -> list:
    """Scrape jobs from Arbeitnow API."""
    logger.info('Scraping Arbeitnow...')
    time.sleep(POLITE_DELAY)
    jobs = []
    response = _safe_get('https://www.arbeitnow.com/api/job-board-api')
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data.get('data', [])
        for item in listings:
            title = item.get('title', '')
            company = item.get('company_name', '')
            description = item.get('description', '')
            tags_list = item.get('tags', [])
            tags_str = ', '.join(tags_list) if isinstance(tags_list, list) else str(tags_list)

            combined_text = f'{title} {company} {description} {tags_str}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': item.get('location', ''),
                'url': item.get('url', ''),
                'description': description[:2000],
                'source': 'Arbeitnow',
                'tags': tags_str,
                'posted_date': item.get('created_at', ''),
            })
    except Exception as e:
        logger.warning(f'Error parsing Arbeitnow response: {e}')

    logger.info(f'Arbeitnow: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 3. Jobicy
# ---------------------------------------------------------------------------
def scrape_jobicy(keywords: list) -> list:
    """Scrape jobs from Jobicy API."""
    logger.info('Scraping Jobicy...')
    time.sleep(POLITE_DELAY)
    jobs = []
    response = _safe_get('https://jobicy.com/api/v2/remote-jobs', params={'count': 50})
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data.get('jobs', [])
        for item in listings:
            title = item.get('jobTitle', '')
            company = item.get('companyName', '')
            description = item.get('jobDescription', '')
            job_type = item.get('jobType', '')
            geo = item.get('jobGeo', '')

            combined_text = f'{title} {company} {description} {job_type}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': geo if geo else 'Remote',
                'url': item.get('url', ''),
                'description': description[:2000],
                'source': 'Jobicy',
                'tags': job_type,
                'posted_date': item.get('pubDate', ''),
            })
    except Exception as e:
        logger.warning(f'Error parsing Jobicy response: {e}')

    logger.info(f'Jobicy: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 4. Remotive (NEW)
# ---------------------------------------------------------------------------
def scrape_remotive(keywords: list) -> list:
    """Scrape remote software & tech jobs from Remotive API."""
    logger.info('Scraping Remotive...')
    time.sleep(POLITE_DELAY)
    jobs = []
    response = _safe_get('https://remotive.com/api/remote-jobs', params={'limit': 60})
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data.get('jobs', [])
        for item in listings:
            title = item.get('title', '')
            company = item.get('company_name', '')
            description = item.get('description', '')
            loc = item.get('candidate_required_location', 'Remote')
            tags_list = item.get('tags', [])
            tags_str = ', '.join(tags_list) if isinstance(tags_list, list) else str(tags_list)

            combined_text = f'{title} {company} {description} {tags_str}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': loc,
                'url': item.get('url', ''),
                'description': description[:2000],
                'source': 'Remotive',
                'tags': tags_str,
                'posted_date': item.get('publication_date', ''),
            })
    except Exception as e:
        logger.warning(f'Error parsing Remotive response: {e}')

    logger.info(f'Remotive: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 5. Himalayas (NEW)
# ---------------------------------------------------------------------------
def scrape_himalayas(keywords: list) -> list:
    """Scrape tech startup jobs from Himalayas API."""
    logger.info('Scraping Himalayas...')
    time.sleep(POLITE_DELAY)
    jobs = []
    response = _safe_get('https://himalayas.app/jobs/api?limit=50')
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data.get('jobs', [])
        for item in listings:
            title = item.get('title', '')
            company = item.get('companyName', '')
            description = item.get('description', '') or item.get('excerpt', '')
            loc = ', '.join(item.get('locationRestrictions', [])) or 'Remote'
            cats = item.get('categories', [])
            tags_str = ', '.join(cats) if isinstance(cats, list) else str(cats)

            combined_text = f'{title} {company} {description} {tags_str}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': loc,
                'url': item.get('applicationLink', '') or item.get('guid', ''),
                'description': description[:2000],
                'source': 'Himalayas',
                'tags': tags_str,
                'posted_date': str(item.get('pubDate', '')),
            })
    except Exception as e:
        logger.warning(f'Error parsing Himalayas response: {e}')

    logger.info(f'Himalayas: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 6. The Muse (NEW - Entry Level & Internships)
# ---------------------------------------------------------------------------
def scrape_themuse(keywords: list) -> list:
    """Scrape Entry-Level and Internship engineering roles from The Muse."""
    logger.info('Scraping The Muse (Entry-Level & Internships)...')
    time.sleep(POLITE_DELAY)
    jobs = []
    params = {
        'category': 'Software Engineering',
        'level': ['Entry Level', 'Internship'],
        'page': 1,
    }
    response = _safe_get('https://www.themuse.com/api/public/jobs', params=params)
    if not response:
        return jobs

    try:
        data = response.json()
        listings = data.get('results', [])
        for item in listings:
            title = item.get('name', '')
            company_obj = item.get('company', {})
            company = company_obj.get('name', 'Unknown')
            description = item.get('contents', '')
            locations_list = [l.get('name', '') for l in item.get('locations', [])]
            loc = ', '.join(locations_list) if locations_list else 'Flexible / US'
            levels_list = [lvl.get('name', '') for lvl in item.get('levels', [])]
            tags_str = ', '.join(levels_list)
            url = item.get('refs', {}).get('landing_page', '')

            combined_text = f'{title} {company} {description}'
            if not _matches_keywords(combined_text, keywords):
                continue

            jobs.append({
                'title': title,
                'company': company,
                'location': loc,
                'url': url,
                'description': description[:2000],
                'source': 'The Muse',
                'tags': tags_str,
                'posted_date': item.get('publication_date', ''),
            })
    except Exception as e:
        logger.warning(f'Error parsing The Muse response: {e}')

    logger.info(f'The Muse: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 7. SimplifyJobs (NEW - Top Fresher & Intern GitHub Repo)
# ---------------------------------------------------------------------------
def scrape_simplify_jobs(keywords: list, max_jobs: int = 250) -> list:
    """Scrape verified New Grad & Summer Internship roles from SimplifyJobs community."""
    logger.info('Scraping SimplifyJobs (New Grad & Internships)...')
    sources = [
        ('New Grad', 'https://raw.githubusercontent.com/SimplifyJobs/New-Grad-Positions/dev/README.md'),
        ('Internship', 'https://raw.githubusercontent.com/SimplifyJobs/Summer2026-Internships/dev/README.md'),
    ]
    jobs = []
    for category, url in sources:
        try:
            response = _safe_get(url)
            if not response:
                continue
            soup = BeautifulSoup(response.text, 'html.parser')
            rows = soup.find_all('tr')
            for row in rows[1:]:
                tds = row.find_all('td')
                if len(tds) < 4:
                    continue
                company = tds[0].get_text(strip=True)
                title = tds[1].get_text(strip=True)
                loc = tds[2].get_text(strip=True)

                links = [a.get('href') for a in tds[3].find_all('a') if a.get('href')]
                apply_url = links[0] if links else ''
                if not apply_url:
                    continue

                combined_text = f'{title} {company} {loc}'
                if not _matches_keywords(combined_text, keywords):
                    continue

                posted = tds[4].get_text(strip=True) if len(tds) > 4 else ''
                jobs.append({
                    'title': title,
                    'company': company,
                    'location': loc,
                    'url': apply_url,
                    'description': f'{title} at {company} ({category}) - Location: {loc}',
                    'source': f'SimplifyJobs ({category})',
                    'tags': category,
                    'posted_date': posted,
                })
                if len(jobs) >= max_jobs:
                    break
        except Exception as e:
            logger.warning(f'Error parsing SimplifyJobs ({category}): {e}')

    logger.info(f'SimplifyJobs: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 8. Unstop (NEW - Indian Freshers & Internships)
# ---------------------------------------------------------------------------
def scrape_unstop(keywords: list, max_jobs: int = 60) -> list:
    """Scrape Indian campus, fresher, and internship roles from Unstop."""
    logger.info('Scraping Unstop (India Freshers & Internships)...')
    jobs = []
    headers = {'User-Agent': 'Mozilla/5.0'}
    for opp_type in ['internships', 'jobs']:
        url = f'https://unstop.com/api/public/opportunity/search-result?opportunity={opp_type}&per_page=40'
        try:
            r = _safe_get(url, headers=headers)
            if not r:
                continue
            data = r.json()
            items = data.get('data', {}).get('data', [])
            for item in items:
                title = item.get('title', '')
                org = item.get('organisation', {})
                company = org.get('name', 'Unstop Partner') if org else 'Unstop Partner'
                desc = item.get('seo_details', {}).get('meta_description', '') if item.get('seo_details') else ''
                purl = item.get('public_url', '')
                job_url = f'https://unstop.com/{purl}' if purl else 'https://unstop.com'

                combined_text = f'{title} {company} {desc}'
                if not _matches_keywords(combined_text, keywords):
                    continue

                jobs.append({
                    'title': title,
                    'company': company,
                    'location': 'India / Remote',
                    'url': job_url,
                    'description': desc[:2000],
                    'source': f'Unstop ({opp_type.capitalize()})',
                    'tags': opp_type,
                    'posted_date': str(item.get('start_date', '')),
                })
                if len(jobs) >= max_jobs:
                    break
        except Exception as e:
            logger.warning(f'Error parsing Unstop ({opp_type}): {e}')

    logger.info(f'Unstop: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 9. LinkedIn (NEW - Guest API, Zero Credentials, Experience Filtered)
# ---------------------------------------------------------------------------
def scrape_linkedin_guest(keywords: list, location: str = 'India', max_pages: int = 2) -> list:
    """Scrape LinkedIn job cards via unauthenticated guest API."""
    logger.info('Scraping LinkedIn (Guest API - Fresher/Intern)...')
    base_url = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9',
    }
    kw_str = ' '.join(keywords[:3]) if keywords else 'Software Engineer'
    jobs = []
    for page in range(max_pages):
        start = page * 25
        params = {
            'keywords': kw_str,
            'location': location,
            'start': start,
            'f_E': '1,2',  # 1=Internship, 2=Entry level
        }
        try:
            r = _safe_get(base_url, headers=headers, params=params)
            if not r or not r.text.strip():
                break
            soup = BeautifulSoup(r.text, 'html.parser')
            cards = soup.find_all('li')
            for card in cards:
                title_elem = card.find('h3', class_='base-search-card__title')
                company_elem = card.find('h4', class_='base-search-card__subtitle')
                location_elem = card.find('span', class_='job-search-card__location')
                link_elem = card.find('a', class_='base-card__full-link')
                date_elem = card.find('time')
                if not title_elem or not link_elem:
                    continue
                job_url = link_elem.get('href', '').split('?')[0]
                jobs.append({
                    'title': title_elem.get_text(strip=True),
                    'company': company_elem.get_text(strip=True) if company_elem else 'Unknown',
                    'location': location_elem.get_text(strip=True) if location_elem else location,
                    'url': job_url,
                    'description': title_elem.get_text(strip=True),
                    'source': 'LinkedIn',
                    'tags': 'intern,entry-level',
                    'posted_date': date_elem.get('datetime', '') if date_elem else '',
                })
            time.sleep(1)
        except Exception as e:
            logger.warning(f'Error in LinkedIn guest scraper: {e}')
            break

    logger.info(f'LinkedIn: found {len(jobs)} matching jobs')
    return jobs


# ---------------------------------------------------------------------------
# 10. Indian Govt & PSU Tech Jobs (FreeJobAlert + IndGovtJobs RSS)
# ---------------------------------------------------------------------------
_GOVT_CS_PATTERN = re.compile(
    r'\b(computer|cs/it|cs|cse|software|full stack|fullstack|data engineer|data scientist|ai|ml|machine learning|artificial intelligence|cyber|cloud|devops|python|java|developer|programmer|it officer|it support|application support|scientist|mca|bca|barc|bhel|isro|drdo|meity|nicsi|nic|cdac|c-dac|afcat|cds)\b',
    re.IGNORECASE,
)
_GOVT_TECH_PATTERN = re.compile(
    r'\b(b\.tech|b\.e|engineer trainee|executive trainee|graduate apprentice|project engineer|project associate|trainee engineer|internship|bel|ntpc|pgcil|iocl|ongc|aai|sebi|ibps)\b',
    re.IGNORECASE,
)
_GOVT_EXCLUDE_PATTERN = re.compile(
    r'\b(mbbs|medical officer|staff nurse|nursing|pharmacist|ayurved|dental|radiographer|anm|gnm|cook|driver|peon|watchman|attendant|sweeper|plumber|welder|carpenter|fitter|wireman|machinist|turner|fireman|iti|trade apprentice|stenographer|civil|mechanical|electrical|electronics|mining|metallurgy|horticulture|veterinary)\b',
    re.IGNORECASE,
)


def _is_relevant_govt_tech(text: str) -> bool:
    has_cs = bool(_GOVT_CS_PATTERN.search(text))
    if not (has_cs or _GOVT_TECH_PATTERN.search(text)):
        return False
    if _GOVT_EXCLUDE_PATTERN.search(text) and not has_cs:
        return False
    return True


def scrape_govt_psu_jobs(keywords: list) -> list:
    """Scrape Indian Govt, PSU, Research Lab, and Defence tech/engineering openings."""
    import xml.etree.ElementTree as ET
    jobs: list = []
    seen_urls: set = set()

    # 1. FreeJobAlert Engineering / Tech Table
    fja_url = 'https://www.freejobalert.com/engineering-jobs/'
    resp = _safe_get(fja_url)
    if resp:
        try:
            soup = BeautifulSoup(resp.text, 'html.parser')
            for tr in soup.select('table tr'):
                cols = [td.get_text(' ', strip=True) for td in tr.find_all(['td', 'th'])]
                if len(cols) < 6 or cols[0].lower() == 'post date':
                    continue
                post_date, board, post_name, qual, advt_no, last_date = cols[:6]
                a = tr.find('a', href=True)
                url = a['href'] if a else fja_url
                combined = f'{board} {post_name} {qual}'
                if not _is_relevant_govt_tech(combined) or url in seen_urls:
                    continue
                seen_urls.add(url)
                desc = (
                    f"Qualification: {qual} | Last Date: {last_date} | "
                    f"Advt: {advt_no} | Posted: {post_date} | Govt/PSU Engineering & IT Recruitment."
                )
                jobs.append({
                    'title': f"{post_name} ({board})",
                    'company': f"{board} (Govt/PSU)",
                    'location': 'India',
                    'url': url,
                    'description': desc,
                    'source': 'FreeJobAlert (Govt/PSU)',
                    'tags': f"govt, psu, india, {qual.lower()}",
                    'posted_date': '',
                })
        except Exception as e:
            logger.warning(f'Error parsing FreeJobAlert engineering jobs: {e}')

    # 2. IndGovtJobs RSS Feed
    rss_url = 'https://www.indgovtjobs.in/feeds/posts/default?alt=rss'
    rss_resp = _safe_get(rss_url)
    if rss_resp:
        try:
            root = ET.fromstring(rss_resp.text)
            for item in root.findall('.//item')[:60]:
                title = (item.findtext('title') or '').strip()
                link = (item.findtext('link') or '').strip()
                raw_desc = item.findtext('description') or ''
                clean_desc = BeautifulSoup(raw_desc, 'html.parser').get_text(' ', strip=True)
                if not link or link in seen_urls:
                    continue
                if not _is_relevant_govt_tech(f'{title} {clean_desc[:400]}'):
                    continue
                seen_urls.add(link)
                jobs.append({
                    'title': title,
                    'company': 'Govt of India / PSU',
                    'location': 'India',
                    'url': link,
                    'description': clean_desc[:400],
                    'source': 'IndGovtJobs (Govt/PSU)',
                    'tags': 'govt, psu, india, sarkari, engineering, it',
                    'posted_date': '',
                })
        except Exception as e:
            logger.warning(f'Error parsing IndGovtJobs RSS: {e}')

    logger.info(f'Govt/PSU scrapers found {len(jobs)} relevant tech/engineering postings')
    return jobs


# ---------------------------------------------------------------------------
# 11. FindWork (Optional / Graceful)
# ---------------------------------------------------------------------------
def scrape_findwork(keywords: list) -> list:
    """Scrape jobs from FindWork API (returns [] if unauthorized)."""
    jobs = []
    # FindWork requires an API token; try politely but return quickly if 401
    return jobs


# ---------------------------------------------------------------------------
# Master Runner
# ---------------------------------------------------------------------------
def run_all_scrapers(keywords: list) -> list:
    """Run all high-yield, browserless scrapers and return combined deduplicated results."""
    import concurrent.futures
    all_jobs: list = []

    core_scrapers = [
        ('Govt & PSU India (FreeJobAlert/IndGovtJobs)', scrape_govt_psu_jobs),
        ('SimplifyJobs (New Grad & Intern)', scrape_simplify_jobs),
        ('LinkedIn (Guest API)', lambda kw: scrape_linkedin_guest(kw, location='India', max_pages=2)),
        ('Unstop (India)', scrape_unstop),
        ('The Muse (Entry-Level & Intern)', scrape_themuse),
        ('Remotive', scrape_remotive),
        ('Himalayas', scrape_himalayas),
        ('RemoteOK', scrape_remoteok),
        ('Arbeitnow', scrape_arbeitnow),
        ('Jobicy', scrape_jobicy),
    ]

    # ATS Scraper for Target Companies (Greenhouse, Lever, Ashby)
    try:
        from advanced_scrapers.ats_scraper import scrape_ats_for_company
        from company_manager import get_target_companies

        def ats_wrapper(kw: list) -> list:
            companies = get_target_companies()
            names = [
                (c if isinstance(c, str) else c.get('name', ''))
                for c in companies
            ]
            names = [n for n in names if n]
            all_ats_jobs = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
                futures = [executor.submit(scrape_ats_for_company, name, kw) for name in names]
                for fut in concurrent.futures.as_completed(futures):
                    try:
                        all_ats_jobs.extend(fut.result())
                    except Exception:
                        pass
            return all_ats_jobs

        core_scrapers.append(('ATS APIs (Greenhouse/Lever/Ashby)', ats_wrapper))
    except Exception as e:
        logger.warning(f"Could not load ATS scraper: {e}")

    for name, scraper_fn in core_scrapers:
        try:
            jobs = scraper_fn(keywords)
            all_jobs.extend(jobs)
            logger.info(f'{name} contributed {len(jobs)} jobs')
        except Exception as e:
            logger.error(f'Unexpected error in {name} scraper: {e}')

    # Deduplicate by URL and filter out stale jobs (>20 days if posted_date is specified)
    from datetime import datetime, timezone, timedelta
    now_utc = datetime.now(timezone.utc)
    max_delta = timedelta(days=20)

    def is_fresh(posted_str: str) -> bool:
        if not posted_str:
            return True
        try:
            # Handle ISO formats
            clean_str = posted_str.replace('Z', '+00:00')
            dt = datetime.fromisoformat(clean_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if now_utc - dt > max_delta:
                return False
        except Exception:
            pass
        return True

    seen_urls: set = set()
    unique_jobs: list = []
    stale_count = 0
    for job in all_jobs:
        url = job.get('url', '')
        if not url or url in seen_urls:
            continue
        if not is_fresh(job.get('posted_date', '')):
            stale_count += 1
            continue
        seen_urls.add(url)
        unique_jobs.append(job)

    if stale_count > 0:
        logger.info(f'Filtered out {stale_count} stale jobs (> 20 days old) during scraping')
    logger.info(f'Total unique fresh jobs across all platforms: {len(unique_jobs)}')
    return unique_jobs
