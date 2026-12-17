"""
matcher.py - Generalized Job Matching Engine for AI Job Hunter.

Designed for ANY student from ANY academic field, branch, degree, or specialization
(Computer Science, Mechanical, Civil, Biotech, Robotics, Aerospace, MBA Marketing,
B.Com Finance, Graphic Design, Pharmacy, Law, Agriculture, etc.).

Core Principles (modeled after LinkedIn, Naukri, and Indeed):
- Dynamic Domain Feature Extraction: Extracts domain concepts directly from user input (zero hardcoded branch tables).
- Multi-Field Skill Synonyms: Additive expansions across Tech, Design, Core Engineering, and Business/Finance.
- Universal Relevance Anchor Gate: Dynamically prevents cross-domain pollution (e.g. tech students seeing civil jobs).
- Clean Universal Junk Filter: Filters manual physical labor while preserving all student career paths.
- Strict Seniority Filter: Guards freshers/interns against senior/lead/director roles.
- Fair Scoring & Calibration: 0 - 100 score with minimum 30.0 threshold.
"""

import re
import logging
from typing import Optional

logger = logging.getLogger('JobHunter')


# ---------------------------------------------------------------------------
# Multi-Domain Skill Synonyms & Variations (Additive expansions)
# ---------------------------------------------------------------------------
SKILL_SYNONYMS: dict[str, list[str]] = {
    # Tech & Software
    'python': ['django', 'flask', 'fastapi', 'pandas', 'numpy', 'scipy', 'pytorch'],
    'javascript': ['js', 'frontend', 'web development', 'ecmascript'],
    'typescript': ['ts', 'angular', 'frontend'],
    'react': ['frontend', 'ui developer', 'web developer', 'next.js', 'nextjs', 'redux'],
    'vue': ['frontend', 'ui developer', 'web developer', 'nuxt'],
    'angular': ['frontend', 'ui developer', 'web developer', 'typescript'],
    'node.js': ['nodejs', 'backend', 'express', 'server-side', 'api developer'],
    'nodejs': ['node.js', 'backend', 'express', 'server-side', 'api developer'],
    'java': ['spring', 'spring boot', 'j2ee', 'backend', 'microservices', 'hibernate'],
    'c++': ['cpp', 'systems programming', 'embedded'],
    'c#': ['csharp', '.net', 'dotnet', 'unity', 'asp.net'],
    'go': ['golang', 'backend', 'microservices', 'cloud native'],
    'rust': ['systems programming', 'performance', 'low-level'],
    'sql': ['database', 'mysql', 'postgresql', 'oracle', 'sql server', 'data engineer'],
    'postgresql': ['postgres', 'database', 'sql', 'rdbms'],
    'mongodb': ['nosql', 'database', 'document store'],
    'machine learning': ['ml', 'data science', 'ai', 'predictive', 'model'],
    'deep learning': ['neural network', 'cnn', 'rnn', 'transformer', 'ai'],
    'pytorch': ['deep learning', 'machine learning', 'ai', 'neural network'],
    'tensorflow': ['deep learning', 'machine learning', 'ai', 'neural network'],
    'nlp': ['natural language processing', 'text processing', 'language model', 'llm'],
    'generative ai': ['genai', 'llm', 'large language model', 'chatbot', 'ai'],
    'aws': ['cloud', 'amazon web services', 'cloud computing', 'devops'],
    'azure': ['cloud', 'microsoft cloud', 'cloud computing', 'devops'],
    'gcp': ['google cloud', 'cloud', 'cloud computing', 'devops'],
    'docker': ['container', 'devops', 'kubernetes', 'containerization'],
    'kubernetes': ['k8s', 'container orchestration', 'devops', 'cloud native'],
    'ci/cd': ['devops', 'pipeline', 'jenkins', 'github actions', 'automation'],
    'linux': ['unix', 'shell', 'bash', 'sysadmin', 'devops'],
    'git': ['version control', 'github', 'gitlab', 'bitbucket'],
    'flutter': ['mobile', 'cross-platform', 'dart', 'mobile developer'],
    'react native': ['mobile', 'cross-platform', 'mobile developer'],
    'android': ['mobile', 'android developer', 'kotlin', 'java'],
    'kotlin': ['android', 'mobile developer', 'jvm'],
    'ios': ['mobile', 'swift', 'apple', 'iphone developer'],
    'swift': ['ios', 'mobile', 'apple developer'],
    'html/css': ['web developer', 'frontend', 'ui'],
    'tailwind css': ['frontend', 'ui', 'css framework'],
    'fastapi': ['python', 'backend', 'api', 'rest api'],
    'django': ['python', 'backend', 'web framework'],
    'flask': ['python', 'backend', 'microframework'],
    'express': ['node.js', 'nodejs', 'backend', 'api'],
    'spring boot': ['java', 'backend', 'microservices'],
    'dsa': ['data structures', 'algorithms', 'problem solving'],
    'data structures': ['dsa', 'algorithms', 'problem solving'],

    # Design & Creative
    'figma': ['ui', 'ux', 'ui/ux', 'product design', 'wireframing'],
    'ui/ux': ['user interface', 'user experience', 'figma', 'product designer'],
    'photoshop': ['graphic design', 'illustrator', 'adobe', 'creative'],
    'graphic design': ['graphics', 'visual design', 'illustrator', 'photoshop', 'designer'],

    # Core Engineering (Mechanical, Civil, Electrical, etc.)
    'autocad': ['cad', 'drafting', '2d cad', 'design engineer'],
    'solidworks': ['cad', '3d modeling', 'mechanical design'],
    'ansys': ['fea', 'cfd', 'simulation', 'finite element analysis'],
    'catia': ['cad', 'aerospace', 'automotive design'],
    'matlab': ['simulink', 'algorithm', 'signal processing', 'simulation'],
    'plc': ['scada', 'automation', 'industrial automation', 'control systems'],
    'vlsi': ['verilog', 'vhdl', 'asic', 'fpga', 'semiconductor', 'chip design'],
    'embedded systems': ['embedded', 'microcontroller', 'firmware', 'rtos', 'arm', 'iot'],
    'revit': ['bim', 'civil', 'architectural', 'structural design'],

    # Business, Marketing, Finance & Management
    'seo': ['search engine optimization', 'digital marketing', 'sem', 'google ads'],
    'digital marketing': ['social media', 'seo', 'sem', 'content marketing', 'growth marketing'],
    'content marketing': ['copywriting', 'content strategy', 'blogging', 'content writer'],
    'financial modeling': ['valuation', 'corporate finance', 'investment banking', 'excel'],
    'excel': ['spreadsheet', 'advanced excel', 'vba', 'financial analysis'],
    'tally': ['accounting', 'gst', 'bookkeeping', 'taxation'],
    'tableau': ['data visualization', 'bi', 'business intelligence', 'power bi'],
    'power bi': ['powerbi', 'data visualization', 'business intelligence', 'dashboard'],
}

# Common Acronym Normalization (Expands abbreviations to standard natural language concepts)
ACRONYM_MAP: dict[str, list[str]] = {
    'cse': ['computer', 'science', 'software', 'developer'],
    'cs': ['computer', 'science', 'software', 'developer'],
    'it': ['information technology', 'software', 'tech', 'developer'],
    'ece': ['electronics', 'communication', 'hardware', 'embedded'],
    'eee': ['electrical', 'electronics', 'power'],
    'ee': ['electrical', 'power'],
    'me': ['mechanical'],
    'ce': ['civil'],
    'aiml': ['artificial intelligence', 'machine learning', 'ai', 'ml'],
    'ai/ml': ['artificial intelligence', 'machine learning', 'ai', 'ml'],
    'ai': ['artificial intelligence', 'machine learning', 'ai'],
    'ml': ['machine learning', 'data science', 'ml'],
    'ds': ['data science', 'analytics'],
    'mca': ['computer', 'software', 'developer', 'it'],
    'bca': ['computer', 'software', 'developer', 'it'],
    'mba': ['management', 'business', 'marketing', 'finance', 'operations', 'analyst'],
    'bba': ['business', 'management', 'marketing', 'operations'],
    'bcom': ['commerce', 'accounting', 'finance', 'accounts'],
    'b.com': ['commerce', 'accounting', 'finance', 'accounts'],
    'mcom': ['commerce', 'accounting', 'finance', 'accounts'],
    'm.com': ['commerce', 'accounting', 'finance', 'accounts'],
    'hr': ['human resources', 'talent', 'recruitment', 'people ops'],
    'pr': ['public relations', 'communications'],
    'fin': ['finance', 'financial', 'accounts'],
    'mkt': ['marketing'],
    'mktg': ['marketing'],
    'vlsi': ['semiconductor', 'chip design', 'verilog', 'fpga'],
    'iot': ['internet of things', 'embedded', 'hardware'],
}

# Words indicating degree level or formatting that shouldn't be treated as domain keywords
DEGREE_STOPWORDS: set[str] = {
    'btech', 'b.tech', 'mtech', 'm.tech', 'be', 'b.e', 'me', 'm.e',
    'bsc', 'b.sc', 'msc', 'm.sc', 'bba', 'mba', 'bca', 'mca',
    'bcom', 'b.com', 'mcom', 'm.com', 'bpharm', 'b.pharm', 'mpharm', 'm.pharm',
    'bdes', 'b.des', 'mdes', 'm.des', 'llb', 'llm', 'ba', 'ma', 'phd',
    'diploma', 'degree', 'in', 'of', 'and', 'with', 'major', 'minor',
    'specialization', 'honours', 'honors', 'hons', 'department', 'branch', 'course',
    'student', 'engineering', 'technology'
}

# Root concept expansions for specialized branches
ROOT_EXPANSIONS: dict[str, list[str]] = {
    'computer': ['computer', 'software', 'developer', 'tech'],
    'software': ['software', 'developer', 'engineer', 'programmer'],
    'electrical': ['electrical', 'electronics', 'power'],
    'electronics': ['electronics', 'electrical', 'hardware', 'embedded'],
    'biotechnology': ['biotech', 'biotechnology', 'biology', 'bioinformatics', 'life sciences'],
    'biotech': ['biotech', 'biotechnology', 'biology'],
    'bioinformatics': ['bioinformatics', 'computational biology', 'genomics'],
    'pharmacy': ['pharmacy', 'pharma', 'pharmaceutical', 'pharmacology'],
    'pharma': ['pharmacy', 'pharma', 'pharmaceutical'],
    'aeronautical': ['aeronautical', 'aerospace', 'aviation'],
    'aerospace': ['aerospace', 'aeronautical', 'aviation'],
    'automobile': ['automobile', 'automotive'],
    'automotive': ['automotive', 'automobile'],
    'mechatronics': ['mechatronics', 'robotics', 'automation'],
    'robotics': ['robotics', 'mechatronics', 'automation'],
    'designing': ['design', 'designer', 'designing'],
    'design': ['design', 'designer'],
    'mechanical': ['mechanical', 'manufacturing', 'cad'],
    'civil': ['civil', 'structural', 'construction'],
    'chemical': ['chemical', 'process engineer'],
    'accounting': ['accounting', 'accounts', 'accountant', 'bookkeeping'],
    'accounts': ['accounting', 'accounts', 'accountant'],
    'finance': ['finance', 'financial'],
    'marketing': ['marketing', 'growth marketing'],
    'sales': ['sales', 'business development'],
    'operations': ['operations', 'supply chain', 'logistics'],
}

# Universal Junk: only genuine manual physical labor or non-student low-wage spam
# (Notice: Preserves Content, Marketing, Design, Finance, HR, Engineering, Tech, QA)
JUNK_TITLES: list[str] = [
    'labourer', 'dishwasher', 'housekeeper', 'cleaning', 'cleaner',
    'plumber', 'carpenter', 'electrician', 'welder', 'machinist',
    'driver', 'chauffeur', 'warehouse', 'forklift', 'delivery partner',
    'delivery driver', 'courier', 'pest control', 'aircraft painter',
    'telecaller', 'tele-caller', 'data entry operator'
]

# Ambient/Broad skills that frequently appear in generic company blurbs or unrelated job descriptions.
# If ONLY ONE of these matches, and it is ONLY in body text (not in title or tags),
# it cannot serve as a solitary anchor without title/domain confirmation.
AMBIGUOUS_BODY_SKILLS: set[str] = {
    'manufacturing', 'management', 'communication', 'sales', 'operations',
    'excel', 'cloud', 'business', 'valuation', 'marketing', 'design', 'finance',
    'analytics', 'writing', 'content', 'research', 'leadership'
}

# Roles that freshers/interns should never be shown
SENIOR_PATTERNS: list[re.Pattern] = [
    re.compile(r'\b(senior|sr\.?|principal|director|vp|head of|lead|architect|staff)\b', re.IGNORECASE),
    re.compile(r'\b(engineering manager|product manager|project manager|general manager|operations manager|program manager)\b', re.IGNORECASE),
    re.compile(r'\b([3-9]\+|\d{2}\+)\s*years?\b', re.IGNORECASE),
    re.compile(r'\(m/[wf]/d\)', re.IGNORECASE),
    re.compile(r'\(m/w/d\)', re.IGNORECASE),
    re.compile(r'\(d/m/w\)', re.IGNORECASE),
    re.compile(r'\(gn\)', re.IGNORECASE),
]

# Universal career-level indicators for freshers / interns
ENTRY_INDICATORS: list[str] = [
    'intern', 'internship', 'trainee', 'fresher', 'graduate', 'new grad',
    'entry level', 'entry-level', 'junior', 'associate', 'apprentice',
    'apprenticeship', 'fellow', 'campus', 'get', 'det', 'sde 1', 'sde-1', 'engineer 1'
]


class JobMatcher:
    """Universal job matching and scoring engine for AI Job Hunter.

    Works dynamically for ANY candidate from ANY academic discipline, branch,
    or specialization without requiring hardcoded branch lookup tables.
    """

    @staticmethod
    def _clean_tokens(raw_list: Optional[list]) -> list[str]:
        """Split strings containing newlines, commas, or slashes into clean lowercase tokens."""
        if not raw_list:
            return []
        tokens: list[str] = []
        for item in raw_list:
            if not item:
                continue
            # Split by comma, newline, semicolon, or slash
            parts = re.split(r'[\n,;/]+', str(item))
            for part in parts:
                cleaned = part.lower().strip()
                if cleaned and cleaned not in tokens:
                    tokens.append(cleaned)
        return tokens

    def __init__(
        self,
        skills: list,
        keywords: Optional[list] = None,
        location_preferences: Optional[list] = None,
        job_type: str = "fresher",
        industries: Optional[list] = None,
        branch: str = "",
    ) -> None:
        self.raw_branch = branch.strip()
        # Cleanly split and normalize all lists (handles comma/newline separated user inputs)
        self.skills = self._clean_tokens(skills)
        self.keywords = self._clean_tokens(keywords or [])
        self.location_preferences = self._clean_tokens(location_preferences or [])
        self.industries = self._clean_tokens(industries or [])
        self.job_type = job_type.lower().strip()

        # 1. Dynamically extract domain terms from branch
        self.domain_terms: set[str] = self._extract_domain_terms()

        # 2. Build expanded skill set (original + synonyms)
        self.expanded_skills: set[str] = set(self.skills)
        for skill in self.skills:
            if skill in SKILL_SYNONYMS:
                self.expanded_skills.update(s.lower() for s in SKILL_SYNONYMS[skill])

        # 3. Pre-compile regex for original skills (word-boundary)
        self.skill_patterns: list[tuple[str, re.Pattern]] = [
            (s, re.compile(rf'\b{re.escape(s)}\b', re.IGNORECASE))
            for s in self.skills
        ]

        # 4. Pre-compile regex for domain terms (word-boundary to prevent
        #    substring false positives like 'ai' matching inside 'fundraising')
        self.domain_patterns: list[tuple[str, re.Pattern]] = [
            (dt, re.compile(rf'\b{re.escape(dt)}\b', re.IGNORECASE))
            for dt in self.domain_terms
        ]

    def _extract_domain_terms(self) -> set[str]:
        """Extract core domain and subject keywords from user's branch string."""
        if not self.raw_branch:
            return set()

        cleaned = self.raw_branch.lower()
        terms: set[str] = set()

        # Tokenize words
        words = re.findall(r'[a-zA-Z0-9\+\#\.\/]+', cleaned)

        for w in words:
            cw = w.strip('.')
            # Check acronym expansion
            if cw in ACRONYM_MAP:
                terms.update(ACRONYM_MAP[cw])
            elif w in ACRONYM_MAP:
                terms.update(ACRONYM_MAP[w])
            elif cw not in DEGREE_STOPWORDS and len(cw) >= 3:
                terms.add(cw)
                # Check root expansion
                if cw in ROOT_EXPANSIONS:
                    terms.update(ROOT_EXPANSIONS[cw])

        # Check multi-word compound phrases in branch string
        compound_phrases = {
            'computer science': ['computer', 'science', 'software', 'developer'],
            'data science': ['data science', 'data', 'analytics'],
            'artificial intelligence': ['artificial intelligence', 'machine learning', 'ai', 'ml'],
            'machine learning': ['machine learning', 'data science', 'ai', 'ml'],
            'mechanical engineering': ['mechanical', 'cad', 'manufacturing'],
            'civil engineering': ['civil', 'structural', 'construction'],
            'electrical engineering': ['electrical', 'electronics', 'power'],
            'digital marketing': ['digital marketing', 'marketing', 'growth marketing', 'seo'],
            'human resources': ['human resources', 'talent', 'recruitment', 'people ops'],
            'information technology': ['information technology', 'software', 'tech', 'developer'],
            'graphic design': ['graphic design', 'design', 'designer', 'ui/ux'],
        }
        for phrase, phrase_terms in compound_phrases.items():
            if phrase in cleaned:
                terms.update(phrase_terms)

        return terms

    def score_job(self, job: dict) -> tuple[float, list]:
        """Scores a job against user profile. Returns (total_score, matched_skills)."""
        title = job.get('title', '')
        description = job.get('description', '')
        tags = job.get('tags', '')
        location = job.get('location', '')

        title_lower = title.lower()
        loc_lower = location.lower()
        tags_lower = tags.lower() if tags else ''
        searchable_text = f'{title} {description} {tags}'.lower()

        # --- 0. Universal Hard Negative Filter ---
        if any(junk in title_lower for junk in JUNK_TITLES):
            return 0.0, []

        is_fresher = any(t in self.job_type for t in ['intern', 'fresher', 'entry', 'graduate', 'student'])

        # Reject senior/lead/management roles for freshers/interns
        if is_fresher:
            if any(pat.search(title_lower) for pat in SENIOR_PATTERNS):
                return 0.0, []
            # Standalone manager without trainee/assistant/intern/associate
            if re.search(r'\bmanager\b', title_lower):
                if not any(ok in title_lower for ok in ['assistant', 'trainee', 'associate', 'intern']):
                    return 0.0, []

        # --- 1. Skill Matching (up to 35 points) ---
        SHORT_SKILLS = {'c', 'r', 'go', 'ai', 'ml', 'cv', 'ui', 'ux', 'qa'}
        matched_skills: list[str] = []

        for skill_name, pattern in self.skill_patterns:
            if pattern.search(searchable_text):
                # Ambiguous short acronyms require appearance in title or tags
                if skill_name in SHORT_SKILLS:
                    if pattern.search(title_lower) or pattern.search(tags_lower):
                        matched_skills.append(skill_name)
                else:
                    matched_skills.append(skill_name)

        if self.skills:
            skill_ratio = len(matched_skills) / len(self.skills)
            skill_score = skill_ratio * 25.0

            # Direct hit depth guarantees
            if len(matched_skills) >= 3:
                skill_score = max(skill_score, 28.0)
            elif len(matched_skills) >= 2:
                skill_score = max(skill_score, 20.0)
            elif len(matched_skills) == 1:
                skill_score = max(skill_score, 12.0)
        else:
            # If user hasn't specified any skills, provide neutral baseline
            skill_score = 15.0

        skill_score = min(skill_score, 35.0)

        # --- 2. Title Relevance (up to 35 points) ---
        title_domain_score = 0.0

        # Skill in title is the strongest signal (+20 pts)
        for s in matched_skills:
            if s not in SHORT_SKILLS and s in title_lower:
                title_domain_score = max(title_domain_score, 20.0)
                break

        # Domain/Branch word in title (+18 pts) — use word-boundary regex
        if title_domain_score < 20.0 and self.domain_patterns:
            for dt, dt_pattern in self.domain_patterns:
                if dt_pattern.search(title_lower):
                    title_domain_score = max(title_domain_score, 18.0)
                    break

        # Industry in title (+12 pts)
        if title_domain_score < 15.0 and self.industries:
            for ind in self.industries:
                if re.search(rf'\b{re.escape(ind)}\b', title_lower):
                    title_domain_score = max(title_domain_score, 12.0)
                    break

        # Role career-level indicator in title (+10 pts)
        role_level_score = 0.0
        if any(term in title_lower for term in ENTRY_INDICATORS):
            role_level_score = 10.0

        title_score = min(title_domain_score + role_level_score, 35.0)

        # --- 3. Domain & Industry Alignment in Body (up to 15 points) ---
        body_score = 0.0
        domain_hits = sum(1 for dt, dt_pat in self.domain_patterns if dt_pat.search(searchable_text))
        industry_hits = sum(1 for ind in self.industries if re.search(rf'\b{re.escape(ind)}\b', searchable_text))
        total_content_hits = domain_hits + industry_hits

        if total_content_hits >= 2:
            body_score = 15.0
        elif total_content_hits == 1:
            body_score = 8.0

        # --- 4. Career Level Fit Boost (up to 10 points) ---
        fresher_boost = 0.0
        if is_fresher:
            if any(term in title_lower or term in tags_lower for term in ENTRY_INDICATORS):
                fresher_boost = 10.0

        # --- 5. Location Fit (up to 10 points) ---
        # This is the STRICTEST filter. We reject anything that doesn't match.
        #
        # Logic:
        #   1. Build a list of foreign countries/cities to block.
        #   2. If the LOCATION FIELD contains a foreign country → REJECT (even if title says "Remote").
        #      Reason: "Remote Full-time" + location "Germany" = geo-restricted to Germany residents.
        #   3. If the location says "Remote" / "Worldwide" / "Anywhere" WITHOUT a foreign country → PASS.
        #   4. If the location matches a user-preferred city/country (e.g. Bengaluru, India) → PASS.
        #   5. Everything else → REJECT.

        # Countries/cities that Indian users CANNOT work from (on-site or geo-restricted remote)
        FOREIGN_LOCATIONS = [
            # Europe
            'germany', 'berlin', 'munich', 'hamburg', 'frankfurt',
            'france', 'paris', 'lyon', 'marseille',
            'spain', 'madrid', 'barcelona',
            'italy', 'milan', 'rome',
            'netherlands', 'amsterdam', 'rotterdam',
            'belgium', 'brussels',
            'switzerland', 'zurich', 'geneva',
            'sweden', 'stockholm',
            'denmark', 'copenhagen',
            'norway', 'oslo',
            'finland', 'helsinki',
            'portugal', 'lisbon',
            'ireland', 'dublin',
            'austria', 'vienna',
            'poland', 'warsaw', 'krakow',
            'czech', 'prague',
            'romania', 'bucharest',
            'greece', 'athens',
            'ukraine', 'kyiv',
            # UK
            'united kingdom', 'london', 'manchester', 'birmingham', 'edinburgh', 'bristol', 'leeds',
            # North America
            'united states', 'new york', 'san francisco', 'los angeles', 'chicago', 'seattle',
            'boston', 'austin', 'denver', 'dallas', 'houston', 'atlanta', 'miami',
            'california', 'texas', 'washington', 'colorado', 'massachusetts', 'virginia',
            'canada', 'toronto', 'vancouver', 'montreal', 'ottawa', 'calgary',
            'mexico', 'mexico city',
            # Asia-Pacific (non-India)
            'australia', 'sydney', 'melbourne', 'brisbane', 'perth',
            'japan', 'tokyo', 'osaka',
            'singapore',
            'hong kong',
            'south korea', 'seoul',
            'china', 'beijing', 'shanghai', 'shenzhen',
            'taiwan', 'taipei',
            'philippines', 'manila',
            'vietnam', 'ho chi minh',
            'thailand', 'bangkok',
            'malaysia', 'kuala lumpur',
            'indonesia', 'jakarta',
            'new zealand', 'auckland', 'wellington',
            # Middle East & Africa
            'uae', 'dubai', 'abu dhabi',
            'saudi arabia', 'riyadh',
            'qatar', 'doha',
            'israel', 'tel aviv',
            'south africa', 'cape town', 'johannesburg',
            'nigeria', 'lagos',
            'kenya', 'nairobi',
            'egypt', 'cairo',
            # South America
            'brazil', 'sao paulo', 'rio',
            'argentina', 'buenos aires',
            'chile', 'santiago',
            'colombia', 'bogota',
        ]

        # Region restrictions that mean you can't work from India
        RESTRICTED_REGIONS = [
            'us only', 'u.s. only', 'usa only', 'united states only',
            'uk only', 'europe only', 'eu only', 'emea', 'latam',
            'north america', 'apac', 'americas only',
            'remote - us', 'remote (us)', 'remote us',
            'remote - uk', 'remote (uk)', 'remote uk',
            'remote - europe', 'remote (europe)', 'remote europe',
            'remote - canada', 'remote (canada)',
        ]

        # Indian locations that should always pass
        INDIA_INDICATORS = [
            'india', 'bengaluru', 'bangalore', 'mumbai', 'delhi', 'ncr',
            'hyderabad', 'pune', 'chennai', 'kolkata', 'noida', 'gurgaon',
            'gurugram', 'ahmedabad', 'jaipur', 'lucknow', 'chandigarh',
            'kochi', 'thiruvananthapuram', 'indore', 'bhopal', 'nagpur',
            'coimbatore', 'vizag', 'visakhapatnam', 'mysore', 'mysuru',
        ]

        # Terms that indicate truly global/anywhere remote
        GLOBAL_REMOTE_TERMS = [
            'worldwide', 'anywhere', 'global', 'work from anywhere', 'wfa',
        ]

        location_score = 10.0  # default, will be adjusted

        if self.location_preferences:
            loc_combined = f"{loc_lower} {title_lower}"

            # Step 1: Check for region restrictions first — instant reject
            if any(r in loc_combined for r in RESTRICTED_REGIONS):
                # Allow only if user explicitly asked for that region
                user_wants_us = any(p in ['us', 'usa', 'united states'] for p in self.location_preferences)
                user_wants_uk = any(p in ['uk', 'united kingdom', 'london'] for p in self.location_preferences)
                user_wants_eu = any(p in ['europe', 'eu'] for p in self.location_preferences)
                if not (user_wants_us or user_wants_uk or user_wants_eu):
                    return 0.0, []

            # Step 2: Check if location field contains a foreign country/city
            loc_has_foreign = any(fc in loc_lower for fc in FOREIGN_LOCATIONS)
            loc_has_india = any(ic in loc_lower for ic in INDIA_INDICATORS)

            # Step 3: Check if it's a truly global remote job
            is_global_remote = any(gt in loc_combined for gt in GLOBAL_REMOTE_TERMS)
            is_remote_mentioned = 'remote' in loc_combined

            # Step 4: Check if user's specific city/country matches
            user_city_match = False
            for pref in self.location_preferences:
                if pref == 'remote':
                    continue
                if pref in loc_lower:
                    user_city_match = True
                    break

            # Decision tree:
            if loc_has_foreign and not loc_has_india:
                # Location says a foreign place (Germany, Paris, etc.)
                # Even if title says "Remote", this is geo-restricted → REJECT
                if is_global_remote:
                    # Exception: "Remote - Worldwide" or "Anywhere" with a HQ mention
                    # Still risky, let's give it a small chance but low score
                    location_score = 3.0
                else:
                    return 0.0, []
            elif user_city_match:
                # User's exact city/country matches → full score
                location_score = 10.0
            elif loc_has_india:
                # It's an Indian job
                location_score = 10.0
            elif is_global_remote:
                # Truly global remote (worldwide / anywhere / wfa)
                location_score = 10.0
            elif is_remote_mentioned and not loc_has_foreign:
                # Says "Remote" and no foreign location mentioned → likely OK
                # But if location field is just "Remote" with nothing else, it's fine
                if not loc_lower or loc_lower.strip() in ['remote', 'remote / hybrid', 'fully remote', 'remote job']:
                    location_score = 10.0
                else:
                    # "Remote" is mentioned but location has some unknown place
                    location_score = 5.0
            elif not loc_lower:
                # No location info at all — give benefit of doubt but penalize
                location_score = 3.0
            else:
                # Location exists, no match, no remote → REJECT
                return 0.0, []
        else:
            location_score = 8.0  # Neutral if user set no preference

        # --- 6. Universal Relevance Anchor Gate ---
        # PRIMARY RULE: If the user has specified skills, at least 1 must match.
        # Domain-only matches (no skill overlap) produce "random" irrelevant jobs
        # like "Software Testing Internship" for a Java/React developer.
        #
        # FALLBACK: If user has NO skills, use domain terms + industry as anchors.
        has_skill_match = len(matched_skills) > 0

        if self.skills:
            # User has skills listed → REQUIRE at least 1 skill match
            # This is how LinkedIn/Naukri/Indeed work: your skills drive matching
            if not has_skill_match:
                return 0.0, []

            # ANTI-LEAK COHERENCE FILTER:
            # Prevent accidental body mentions of generic words (e.g. 'manufacturing', 'excel', 'valuation')
            # from pulling in totally unrelated jobs (e.g. 'AI agent engineer' for mechanical).
            # A valid match MUST satisfy at least ONE of:
            # 1. At least 1 skill in title or tags
            # 2. At least 1 domain term in title or tags
            # 3. At least 1 industry in title or tags
            # 4. At least 2 candidate skills matched in the job
            # 5. The matched skill is a core specialized skill (NOT in AMBIGUOUS_BODY_SKILLS)
            has_skill_in_title_or_tags = any(
                pat.search(title_lower) or pat.search(tags_lower)
                for s, pat in self.skill_patterns
            )
            has_domain_in_title_or_tags = any(
                dt_pat.search(title_lower) or dt_pat.search(tags_lower)
                for dt, dt_pat in self.domain_patterns
            )
            has_industry_in_title_or_tags = any(
                re.search(rf'\b{re.escape(ind)}\b', title_lower) or
                re.search(rf'\b{re.escape(ind)}\b', tags_lower)
                for ind in self.industries
            )

            # If only 1 skill matched and it's an ambiguous/ambient skill word in body text only:
            if len(matched_skills) == 1 and matched_skills[0].lower() in AMBIGUOUS_BODY_SKILLS:
                if not (has_skill_in_title_or_tags or has_domain_in_title_or_tags or has_industry_in_title_or_tags):
                    return 0.0, []
        else:
            # User has NO skills → fall back to domain/industry anchors
            has_branch_in_title = any(dt_pat.search(title_lower) for dt, dt_pat in self.domain_patterns)
            has_branch_in_body = domain_hits >= 2
            has_industry_match = any(
                re.search(rf'\b{re.escape(ind)}\b', title_lower) or
                re.search(rf'\b{re.escape(ind)}\b', tags_lower)
                for ind in self.industries
            )

            has_anchor = has_branch_in_title or has_branch_in_body or has_industry_match
            if not has_anchor:
                return 0.0, []

        # --- Total Score ---
        total_score = round(
            skill_score + title_score + body_score + fresher_boost + location_score,
            1,
        )
        total_score = min(total_score, 100.0)

        return total_score, matched_skills

    def filter_jobs(self, jobs: list, min_score: float = 30.0) -> list:
        """Filter and rank candidate jobs with match_score >= min_score."""
        scored_jobs: list = []

        for job in jobs:
            score, matched_skills = self.score_job(job)
            if score >= min_score:
                job_copy = dict(job)
                job_copy['match_score'] = score
                job_copy['skills_matched'] = ', '.join(matched_skills) if matched_skills else 'Domain Match'
                scored_jobs.append(job_copy)

        scored_jobs.sort(key=lambda j: j.get('match_score', 0), reverse=True)

        logger.info(
            f'JobMatcher: {len(scored_jobs)}/{len(jobs)} jobs passed min_score={min_score}%'
        )
        return scored_jobs


_NON_CS_GOVT_PATTERN = re.compile(
    r'\b(civil|mechanical|electronics|electrical|metallurgy|mining|chemical|textile|agriculture|veterinary|nursing|pharmacist|mbbs|iti|trade apprentice)\b',
    re.IGNORECASE,
)
_CS_GOVT_PATTERN = re.compile(
    r'\b(computer|cse|cs/it|cs|it|software|full stack|fullstack|data engineer|data scientist|ai|ml|machine learning|developer|programmer|mca|bca|scientist|information technology)\b',
    re.IGNORECASE,
)


def match_alert_keywords(job: dict, alert_keywords: list[str], branch: str = '') -> Optional[str]:
    """Check if a job matches any company name or custom alert keyword in user's watchlist.

    Applies word-boundary matching and rejects purely unrelated Govt engineering branches
    (e.g., Civil/Mechanical/Electrical/Electronics-only) for Computer Science / IT candidates.
    """
    if not alert_keywords:
        return None

    company = (job.get('company') or '').lower()
    title = (job.get('title') or '').lower()
    tags = (job.get('tags') or '').lower()
    desc = (job.get('description') or '').lower()
    haystack = f'{company} {title} {tags} {desc}'

    # Guard against unrelated core/medical Govt jobs leaking via broad keywords
    branch_l = (branch or '').lower()
    user_is_cs = any(k in branch_l for k in ('cs', 'cse', 'computer', 'it', 'software', 'ai', 'ml'))
    if user_is_cs:
        title_tags_desc = f'{title} {tags} {desc}'
        has_non_cs = bool(_NON_CS_GOVT_PATTERN.search(title_tags_desc))
        has_cs = bool(_CS_GOVT_PATTERN.search(title_tags_desc))
        # Also skip Diploma-only / Trade-only Govt postings for B.Tech CSE candidates
        is_diploma_only = 'diploma' in tags and 'b.tech' not in tags and 'b.e' not in tags and 'mca' not in tags and not has_cs
        if (has_non_cs and not has_cs) or is_diploma_only:
            return None

    for kw in alert_keywords:
        clean_kw = (kw or '').strip().lower()
        if not clean_kw:
            continue
        pattern = re.compile(rf'\b{re.escape(clean_kw)}\b', re.IGNORECASE)
        if pattern.search(haystack):
            return kw.strip()
    return None


def apply_watchlist_boost(
    candidate_jobs: list,
    matched_jobs: list,
    watchlist: list[str],
    branch: str = '',
) -> list:
    """Promote jobs matching user's dream companies or alert keywords to top priority."""
    if not watchlist:
        return matched_jobs

    matched_urls = {j.get('url') for j in matched_jobs if j.get('url')}
    boosted: list = []

    for job in candidate_jobs:
        hit = match_alert_keywords(job, watchlist, branch=branch)
        if not hit:
            continue
        url = job.get('url')
        if url and url in matched_urls:
            for existing in matched_jobs:
                if existing.get('url') == url:
                    existing['match_score'] = max(existing.get('match_score', 0), 95.0)
                    prev = existing.get('skills_matched', '')
                    badge = f'🔔 Keyword Alert: {hit}'
                    if badge not in prev:
                        existing['skills_matched'] = f'{badge} | {prev}' if prev else badge
            continue
        job_copy = dict(job)
        job_copy['match_score'] = 95.0
        job_copy['skills_matched'] = f'🔔 Alert Match: {hit}'
        boosted.append(job_copy)
        if url:
            matched_urls.add(url)

    return boosted + matched_jobs
