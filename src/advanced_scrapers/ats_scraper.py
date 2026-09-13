"""
ats_scraper.py - Directly queries Greenhouse and Lever APIs for jobs.
"""
import requests
import logging
import re
from typing import List, Dict

logger = logging.getLogger('JobHunter')

HEADERS = {'User-Agent': 'Mozilla/5.0'}

def clean_company_name(name: str) -> str:
    """Creates a URL-friendly board token from a company name."""
    name = name.lower()
    name = re.sub(r'\b(inc|corp|ltd|llc|co)\b\.?', '', name)
    name = re.sub(r'[^a-z0-9]', '-', name)
    name = re.sub(r'-+', '-', name).strip('-')
    return name

def scrape_greenhouse(board_token: str, keywords: List[str]) -> List[Dict]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs"
    try:
        res = requests.get(url, headers=HEADERS, timeout=10)
        if res.status_code != 200:
            return []
        data = res.json()
        jobs = []
        for job in data.get('jobs', []):
            title = job.get('title', '')
            location = job.get('location', {}).get('name', '')
            job_url = job.get('absolute_url', '')
            
            combined_text = (title + " " + location).lower()
            if keywords:
                # Basic keyword check
                if not any(k.lower() in combined_text for k in keywords):
                    continue
                    
            jobs.append({
                'id': f"gh_{job.get('id')}",
                'title': title,
                'company': data.get('name', board_token),
                'location': location,
                'url': job_url,
                'source': 'Greenhouse'
            })
        return jobs
    except Exception as e:
        logger.debug(f"Greenhouse fetch failed for {board_token}: {e}")
        return []

def scrape_lever(board_token: str, keywords: List[str]) -> List[Dict]:
    url = f"https://api.lever.co/v0/postings/{board_token}"
    try:
        res = requests.get(url, headers=HEADERS, timeout=10)
        if res.status_code != 200:
            return []
        data = res.json()
        jobs = []
        for job in data:
            title = job.get('text', '')
            location = job.get('categories', {}).get('location', '')
            job_url = job.get('hostedUrl', '')
            
            combined_text = (title + " " + location).lower()
            if keywords:
                if not any(k.lower() in combined_text for k in keywords):
                    continue
                    
            jobs.append({
                'id': f"lv_{job.get('id')}",
                'title': title,
                'company': board_token.capitalize(),
                'location': location,
                'url': job_url,
                'source': 'Lever'
            })
        return jobs
    except Exception as e:
        logger.debug(f"Lever fetch failed for {board_token}: {e}")
        return []

def scrape_ats_for_company(company_name: str, keywords: List[str]) -> List[Dict]:
    board_token = clean_company_name(company_name)
    logger.debug(f"Checking ATS APIs for {company_name} ({board_token})...")
    
    # Try Greenhouse
    jobs = scrape_greenhouse(board_token, keywords)
    if jobs:
        logger.info(f"Found {len(jobs)} jobs on Greenhouse for {company_name}")
        return jobs
        
    # Try Lever
    jobs = scrape_lever(board_token, keywords)
    if jobs:
        logger.info(f"Found {len(jobs)} jobs on Lever for {company_name}")
        return jobs
        
    return []
