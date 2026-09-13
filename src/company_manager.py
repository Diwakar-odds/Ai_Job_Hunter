"""
company_manager.py - Manages the list of target companies.
"""
import json
import logging
from pathlib import Path

logger = logging.getLogger('JobHunter')

ROOT = Path(__file__).parent.parent.resolve()
TARGETS_FILE = ROOT / 'data' / 'target_companies.json'

def get_target_companies() -> list:
    """Reads the target companies from JSON."""
    if not TARGETS_FILE.exists():
        logger.warning(f"Target companies file not found: {TARGETS_FILE}")
        return []
        
    try:
        with open(TARGETS_FILE, 'r', encoding='utf-8') as f:
            companies = json.load(f)
            return companies
    except Exception as e:
        logger.error(f"Error reading target companies: {e}")
        return []

def add_target_company(name: str) -> bool:
    """Adds a new company to the target list."""
    companies = get_target_companies()
    if name not in companies:
        companies.append(name)
        try:
            with open(TARGETS_FILE, 'w', encoding='utf-8') as f:
                json.dump(companies, f, indent=4)
            return True
        except Exception as e:
            logger.error(f"Error saving target company: {e}")
            return False
    return False
