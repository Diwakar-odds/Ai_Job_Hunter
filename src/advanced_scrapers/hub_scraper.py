"""
hub_scraper.py - AI-Powered Scraper for Startup Hubs.

Uses 3 levels of intelligence:
  Level 1: crawl4ai  — Fast, LLM-ready page extraction (if Python 3.11+)
  Level 2: browser-use — AI Agent that navigates sites like a human (if Python 3.11+)
  Level 3: Playwright + Stealth — Headless browser scraping (Python 3.10+)

Falls back gracefully if a tool is unavailable.
"""
import asyncio
import logging
import json
import re
import time
from typing import List, Dict

logger = logging.getLogger('JobHunter')

# ---------------------------------------------------------------------------
# Check available tools
# ---------------------------------------------------------------------------
CRAWL4AI_AVAILABLE = False
BROWSER_USE_AVAILABLE = False
PLAYWRIGHT_AVAILABLE = False

try:
    from crawl4ai import AsyncWebCrawler
    CRAWL4AI_AVAILABLE = True
    logger.debug("crawl4ai is available.")
except ImportError:
    pass

try:
    from browser_use import Agent
    from langchain_google_genai import ChatGoogleGenerativeAI
    BROWSER_USE_AVAILABLE = True
    logger.debug("browser-use is available.")
except ImportError:
    pass

try:
    from playwright.sync_api import sync_playwright
    from playwright_stealth import stealth_sync
    PLAYWRIGHT_AVAILABLE = True
    logger.debug("Playwright is available.")
except ImportError:
    pass


def _matches_keywords(text: str, keywords: List[str]) -> bool:
    if not keywords:
        return True
    return any(k.lower() in text.lower() for k in keywords)


# ---------------------------------------------------------------------------
# Level 1: crawl4ai — Fast page extraction (Python 3.11+)
# ---------------------------------------------------------------------------
def scrape_with_crawl4ai(url: str, keywords: List[str]) -> List[Dict]:
    """Use crawl4ai to extract job listings from a career page."""
    if not CRAWL4AI_AVAILABLE:
        return []

    jobs = []
    try:
        async def _crawl():
            async with AsyncWebCrawler() as crawler:
                result = await crawler.arun(url=url)
                return result.markdown if result.success else ""

        markdown_content = asyncio.run(_crawl())
        if not markdown_content:
            return []

        lines = markdown_content.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if any(k.lower() in line.lower() for k in keywords):
                link_match = re.search(r'\[([^\]]+)\]\(([^)]+)\)', line)
                title = link_match.group(1) if link_match else line[:100]
                job_url = link_match.group(2) if link_match else url

                jobs.append({
                    'id': f"c4a_{hash(title + url) % 100000}",
                    'title': title.strip('*# '),
                    'company': url.split('/')[2],
                    'location': 'See listing',
                    'url': job_url if job_url.startswith('http') else url,
                    'source': f'crawl4ai ({url.split("/")[2]})',
                })
    except Exception as e:
        logger.error(f"crawl4ai error for {url}: {e}")
    return jobs


# ---------------------------------------------------------------------------
# Level 2: browser-use — AI Agent Navigation (Python 3.11+)
# ---------------------------------------------------------------------------
def scrape_with_browser_agent(platform_url: str, search_query: str, gemini_api_key: str = None) -> List[Dict]:
    """Use browser-use AI agent to navigate a job platform with filters."""
    if not BROWSER_USE_AVAILABLE or not gemini_api_key:
        return []

    jobs = []
    try:
        import os
        os.environ["GOOGLE_API_KEY"] = gemini_api_key
        llm = ChatGoogleGenerativeAI(model="gemini-2.5-flash")

        task_prompt = f"""
Go to {platform_url}.
Search for jobs matching: {search_query}
Apply filters: Remote, Full-time
Extract the first 20 job listings.
For each job, extract: job_title, company_name, location, and apply_url.
Return the results as a JSON array.
"""
        async def _run_agent():
            agent = Agent(task=task_prompt, llm=llm)
            return await agent.run()

        result = asyncio.run(_run_agent())
        if result:
            result_str = str(result)
            json_match = re.search(r'\[.*\]', result_str, re.DOTALL)
            if json_match:
                parsed = json.loads(json_match.group())
                for item in parsed:
                    jobs.append({
                        'id': f"ba_{hash(str(item)) % 100000}",
                        'title': item.get('job_title', item.get('title', 'Unknown')),
                        'company': item.get('company_name', item.get('company', 'Unknown')),
                        'location': item.get('location', 'Remote'),
                        'url': item.get('apply_url', item.get('url', platform_url)),
                        'source': f'AI Agent ({platform_url.split("/")[2]})',
                    })
    except Exception as e:
        logger.error(f"browser-use agent error for {platform_url}: {e}")
    return jobs


# ---------------------------------------------------------------------------
# Level 3: Playwright + Stealth — Headless browser (Python 3.10+)
# ---------------------------------------------------------------------------
def scrape_with_playwright(url: str, keywords: List[str], scroll: bool = True) -> List[Dict]:
    """Use Playwright stealth to load page, scroll, and extract job links."""
    if not PLAYWRIGHT_AVAILABLE:
        return []

    jobs = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            page = context.new_page()
            stealth_sync(page)
            page.goto(url, timeout=30000)
            page.wait_for_load_state("networkidle", timeout=15000)

            # Scroll down to load lazy-loaded content
            if scroll:
                for _ in range(5):
                    page.evaluate("window.scrollBy(0, window.innerHeight)")
                    time.sleep(1)

            # Generic: find all links that might be job listings
            links = page.query_selector_all("a")
            seen_urls = set()
            for link in links:
                try:
                    text = link.inner_text().strip()
                    href = link.get_attribute("href") or ""
                except Exception:
                    continue

                if not text or len(text) < 5 or href in seen_urls:
                    continue

                if text and _matches_keywords(text, keywords):
                    full_url = href if href.startswith("http") else url.rstrip('/') + '/' + href.lstrip('/')
                    seen_urls.add(href)
                    jobs.append({
                        'id': f"pw_{hash(text + href) % 100000}",
                        'title': text[:120],
                        'company': url.split('/')[2],
                        'location': 'See listing',
                        'url': full_url,
                        'source': f'Playwright ({url.split("/")[2]})',
                    })

            browser.close()
    except Exception as e:
        logger.error(f"Playwright error for {url}: {e}")
    return jobs


# ---------------------------------------------------------------------------
# Platform-specific configurations
# ---------------------------------------------------------------------------
JOB_PLATFORMS = [
    # Startup Hubs
    {"name": "Wellfound", "url": "https://wellfound.com/jobs", "type": "agent"},
    {"name": "Peerlist", "url": "https://peerlist.io/jobs", "type": "crawl"},
    {"name": "YC Jobs", "url": "https://www.ycombinator.com/jobs", "type": "crawl"},
    {"name": "Otta", "url": "https://otta.com/jobs", "type": "agent"},

    # Remote Job Boards
    {"name": "We Work Remotely", "url": "https://weworkremotely.com/remote-jobs/search?term=", "type": "crawl"},
    {"name": "Remotive", "url": "https://remotive.com/remote-jobs/software-dev", "type": "crawl"},
    {"name": "Himalayas", "url": "https://himalayas.app/jobs", "type": "crawl"},

    # India-focused
    {"name": "Cutshort", "url": "https://cutshort.io/jobs", "type": "agent"},
    {"name": "Instahyre", "url": "https://www.instahyre.com/search-jobs/", "type": "agent"},

    # Tech-focused
    {"name": "BuiltIn", "url": "https://builtin.com/jobs/remote", "type": "crawl"},
    {"name": "Dice", "url": "https://www.dice.com/jobs", "type": "crawl"},
    {"name": "HackerNews Jobs", "url": "https://news.ycombinator.com/jobs", "type": "crawl"},

    # Startup-specific
    {"name": "Work at a Startup (YC)", "url": "https://www.workatastartup.com/jobs", "type": "agent"},
    {"name": "Startup.jobs", "url": "https://startup.jobs/", "type": "crawl"},
    {"name": "F6S", "url": "https://www.f6s.com/jobs", "type": "crawl"},
]

POLITE_DELAY = 3  # seconds between platform requests


def scrape_hubs(keywords: list, gemini_api_key: str = None) -> list:
    """
    Master function: scrapes all job platforms using the best available tool.

    Strategy:
      - 'crawl' platforms → crawl4ai first, then Playwright fallback
      - 'agent' platforms → browser-use AI agent, then crawl4ai fallback, then Playwright
    """
    logger.info(f"🌐 Starting Hub Scraper across {len(JOB_PLATFORMS)} platforms...")
    all_jobs = []
    search_query = " OR ".join(keywords[:5]) if keywords else "Software Engineer"

    for platform in JOB_PLATFORMS:
        name = platform["name"]
        url = platform["url"]
        ptype = platform["type"]

        logger.info(f"  → Scraping {name}...")
        jobs = []

        if ptype == "crawl":
            # Try crawl4ai first
            jobs = scrape_with_crawl4ai(url, keywords)
            if not jobs:
                # Fallback to Playwright
                jobs = scrape_with_playwright(url, keywords)

        elif ptype == "agent":
            # Try AI agent for complex sites (needs API key)
            jobs = scrape_with_browser_agent(url, search_query, gemini_api_key)
            if not jobs:
                # Fallback to crawl4ai
                jobs = scrape_with_crawl4ai(url, keywords)
            if not jobs:
                # Final fallback to Playwright
                jobs = scrape_with_playwright(url, keywords)

        all_jobs.extend(jobs)
        logger.info(f"    ✅ {name}: {len(jobs)} jobs found")

        # Be polite between requests
        time.sleep(POLITE_DELAY)

    logger.info(f"🏁 Hub Scraper complete: {len(all_jobs)} total jobs from all platforms")
    return all_jobs
