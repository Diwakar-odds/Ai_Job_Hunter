"""
chat_bot.py - Multi-User AI Job Hunter Bot Platform with Rich Interactive UI.
"""
import asyncio
import hashlib
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Optional

import google.generativeai as genai
import yaml
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQueryResultArticle,
    InputTextMessageContent,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
    WebAppInfo,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    InlineQueryHandler,
    MessageHandler,
    filters,
)

from advanced_scrapers.ats_scraper import scrape_ats_for_company
from database import JobDatabase
from matcher import JobMatcher, apply_watchlist_boost, match_alert_keywords

# Setup logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent.parent.resolve()
DB_PATH = ROOT / 'data' / 'jobs.db'
db = JobDatabase(str(DB_PATH))


# Load config
def load_config() -> dict:
    with open(ROOT / 'config.yaml', 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


config = load_config()
bot_token = config['telegram'].get('bot_token', '')
gemini_api_key = config.get('ai', {}).get('gemini_api_key', '')

if gemini_api_key and gemini_api_key != "YOUR_GEMINI_API_KEY_HERE":
    genai.configure(api_key=gemini_api_key)
else:
    logger.error("Gemini API key not found in config.")


def get_gemini_model():
    """Returns a supported Gemini model."""
    for model_name in ['gemini-2.5-flash', 'gemini-flash-latest']:
        try:
            return genai.GenerativeModel(model_name)
        except Exception:
            continue
    return genai.GenerativeModel('gemini-2.5-flash')


def is_admin(chat_id: str) -> bool:
    return chat_id == str(config['telegram'].get('chat_id', ''))


# ---------------------------------------------------------------------------
# Catalogs & Presets
# ---------------------------------------------------------------------------
SKILL_CATEGORIES = {
    "💻 Languages": ["Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust", "SQL"],
    "🌐 Frontend": ["React", "Next.js", "Vue", "Angular", "HTML/CSS", "Tailwind CSS", "Redux"],
    "⚙️ Backend": ["Node.js", "FastAPI", "Django", "Express", "Spring Boot", "Flask", "PostgreSQL", "MongoDB"],
    "🤖 AI & Data": ["Machine Learning", "Deep Learning", "PyTorch", "TensorFlow", "Generative AI", "NLP", "Pandas"],
    "☁️ Cloud & DevOps": ["AWS", "Docker", "Kubernetes", "Azure", "GCP", "CI/CD", "Linux", "Git"],
    "📱 Mobile": ["Flutter", "React Native", "Android", "Kotlin", "iOS", "Swift"]
}
ALL_PRESET_SKILLS = sorted(list({s for skills in SKILL_CATEGORIES.values() for s in skills}))

POPULAR_LOCATIONS = [
    "Remote", "Bengaluru", "Hyderabad", "Pune",
    "Delhi / NCR", "Mumbai", "Chennai", "Overseas / USA"
]

INTERN_SALARY_OPTIONS = [
    "< ₹15,000/mo", "₹15k - 30k/mo", "₹30k - 50k/mo", "₹50k+/mo", "Any / Negotiable"
]
FULLTIME_SALARY_OPTIONS = [
    "< 4 LPA", "4 - 7 LPA", "7 - 12 LPA", "12 - 20 LPA", "20+ LPA", "Any / Negotiable"
]

# In-memory job token cache for 1-click action buttons
JOB_CACHE: dict[str, dict] = {}


def get_job_token(url: str, title: str = "", company: str = "") -> str:
    token = hashlib.md5(url.encode('utf-8')).hexdigest()[:10]
    JOB_CACHE[token] = {'url': url, 'title': title, 'company': company}
    return token


# ---------------------------------------------------------------------------
# Keyboard Builders
# ---------------------------------------------------------------------------
def build_skills_keyboard(selected_skills: list, active_cat: str = "💻 Languages") -> InlineKeyboardMarkup:
    cat_keys = list(SKILL_CATEGORIES.keys())
    buttons = []

    # Category Switcher Rows (2 rows of 3)
    row1 = []
    for cat in cat_keys[:3]:
        label = f"• {cat.split(' ')[-1]} •" if cat == active_cat else cat.split(' ')[-1]
        row1.append(InlineKeyboardButton(label, callback_data=f"sklcat:{cat}"))
    buttons.append(row1)

    row2 = []
    for cat in cat_keys[3:]:
        label = f"• {cat.split(' ')[-1]} •" if cat == active_cat else cat.split(' ')[-1]
        row2.append(InlineKeyboardButton(label, callback_data=f"sklcat:{cat}"))
    buttons.append(row2)

    # Skill chips in active category (2 columns)
    skills = SKILL_CATEGORIES.get(active_cat, [])
    selected_lower = [s.lower() for s in selected_skills]
    curr_row = []
    for skill in skills:
        is_sel = skill.lower() in selected_lower
        prefix = "✅ " if is_sel else ""
        curr_row.append(InlineKeyboardButton(f"{prefix}{skill}", callback_data=f"skltog:{skill}"))
        if len(curr_row) == 2:
            buttons.append(curr_row)
            curr_row = []
    if curr_row:
        buttons.append(curr_row)

    # Save button
    count = len(selected_skills)
    buttons.append([
        InlineKeyboardButton(f"✅ Save Skills ({count} selected)", callback_data="skldone")
    ])
    return InlineKeyboardMarkup(buttons)


def build_locations_keyboard(selected_locations: list) -> InlineKeyboardMarkup:
    buttons = []
    curr_row = []
    selected_lower = [l.lower() for l in selected_locations]

    for loc in POPULAR_LOCATIONS:
        is_sel = loc.lower() in selected_lower
        prefix = "✅ " if is_sel else ""
        curr_row.append(InlineKeyboardButton(f"{prefix}{loc}", callback_data=f"loctog:{loc}"))
        if len(curr_row) == 2:
            buttons.append(curr_row)
            curr_row = []
    if curr_row:
        buttons.append(curr_row)

    count = len(selected_locations)
    buttons.append([
        InlineKeyboardButton(f"✅ Save Locations ({count} selected)", callback_data="locdone")
    ])
    return InlineKeyboardMarkup(buttons)


def build_salary_keyboard(job_type: str = "fresher") -> InlineKeyboardMarkup:
    options = INTERN_SALARY_OPTIONS if "intern" in job_type.lower() else FULLTIME_SALARY_OPTIONS
    buttons = []
    curr_row = []
    for opt in options:
        curr_row.append(InlineKeyboardButton(opt, callback_data=f"salset:{opt}"))
        if len(curr_row) == 2:
            buttons.append(curr_row)
            curr_row = []
    if curr_row:
        buttons.append(curr_row)
    return InlineKeyboardMarkup(buttons)


def build_job_action_keyboard(job_url: str, title: str, company: str, job_id: int = 0) -> InlineKeyboardMarkup:
    token = get_job_token(job_url, title, company)
    cov_cb = f"act_cov:{job_id}" if job_id else f"act_cov:{token}"
    trk_cb = f"act_trk:{job_id}" if job_id else f"act_trk:{token}"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🚀 Apply", url=job_url),
            InlineKeyboardButton("📝 Cover Letter", callback_data=cov_cb),
            InlineKeyboardButton("📌 Track", callback_data=trk_cb)
        ]
    ])


# ---------------------------------------------------------------------------
# Conversation States for /start
# ---------------------------------------------------------------------------
NAME, BRANCH, YEAR, SKILLS, JOB_TYPE, SALARY, INDUSTRIES, LOCATIONS = range(8)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if user:
        salary_text = user.get('expected_salary', 'Any')
        skills_text = ', '.join(user.get('skills', [])) or 'None'
        locs_text = ', '.join(user.get('locations', [])) or 'Remote'

        await update.message.reply_text(
            f"Welcome back, **{user['name']}**! 👋\n\n"
            f"🎯 **Target:** {user.get('job_type', 'Tech')}\n"
            f"💰 **Expected Salary:** {salary_text}\n"
            f"📍 **Locations:** {locs_text}\n"
            f"💻 **Skills:** {skills_text}\n\n"
            "⚡ **Quick Commands:**\n"
            "• /hunt — 🎯 Find all fresh matching jobs\n"
            "• /internships — 🎓 Find **internships only**\n"
            "• /jobs — 💼 Find **full-time & fresher jobs only**\n"
            "• /remote — 🌍 Find **100% remote / WFH roles**\n"
            "• /top — ⭐ Find your **highest-matched dream roles**\n"
            "• /search <keyword> — 🔍 Search by keyword (e.g. `/search React`)\n"
            "• /settings — ⚙️ Edit skills, locations, salary & targets\n"
            "• /watchlist — 📋 Manage dream companies\n"
            "• /mystatus — 📊 View your application tracker\n"
            "• /help — ❓ Full command dashboard\n\n"
            "💡 *Tip: You can drop your Resume PDF anytime to automatically update your profile!*",
            parse_mode='Markdown'
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "🤖 **Welcome to AI Job Hunter!**\n\n"
        "Let's set up your personalized job hunting profile in minutes.\n\n"
        "💡 *Pro-Tip: You can upload your **Resume (PDF/DOCX)** directly into this chat anytime, "
        "and AI will auto-fill your entire profile!* \n\n"
        "Otherwise, let's start: **What's your name?**",
        parse_mode='Markdown'
    )
    return NAME


async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['name'] = update.message.text.strip()
    await update.message.reply_text("Great! Which branch or course are you in? (e.g., CSE, IT, ECE, MCA, MBA)")
    return BRANCH


async def get_branch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['branch'] = update.message.text.strip()
    reply_keyboard = [['1st Year', '2nd Year', '3rd Year', 'Final Year', 'Graduated']]
    await update.message.reply_text(
        "Which year are you in?",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True)
    )
    return YEAR


async def get_year(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['year'] = update.message.text.strip()
    context.user_data['skills'] = []
    context.user_data['skill_cat'] = "💻 Languages"

    keyboard = build_skills_keyboard([], "💻 Languages")
    await update.message.reply_text(
        "Select your **Technical Skills**:\n\n"
        "• Tap any skill button below to toggle it (✅).\n"
        "• Switch categories using the top tabs.\n"
        "• Or **type any custom skills** directly in chat (comma-separated).\n"
        "• Click **✅ Save Skills** when done!",
        reply_markup=keyboard,
        parse_mode='Markdown'
    )
    return SKILLS


async def skills_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """Allows user to type custom skills directly as text during onboarding."""
    text = update.message.text.strip()
    new_skills = [s.strip() for s in text.split(',') if s.strip()]

    current_skills = context.user_data.get('skills', [])
    for skill in new_skills:
        if skill.lower() not in [s.lower() for s in current_skills]:
            current_skills.append(skill)
    context.user_data['skills'] = current_skills

    active_cat = context.user_data.get('skill_cat', "💻 Languages")
    keyboard = build_skills_keyboard(current_skills, active_cat)
    await update.message.reply_text(
        f"Added! Selected Skills ({len(current_skills)}):\n"
        f"**{', '.join(current_skills)}**\n\n"
        f"Select more below, type more, or click **Save Skills**:",
        reply_markup=keyboard,
        parse_mode='Markdown'
    )
    return SKILLS


async def get_job_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['job_type'] = update.message.text.strip()
    keyboard = build_salary_keyboard(context.user_data['job_type'])
    await update.message.reply_text(
        "What is your **Expected Package / Salary**?\n(Choose a range below or type your preference):",
        reply_markup=keyboard,
        parse_mode='Markdown'
    )
    return SALARY


async def salary_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['expected_salary'] = update.message.text.strip()
    await update.message.reply_text(
        "Which industries interest you? (e.g., AI / ML, Fintech, SaaS, E-Commerce, EdTech):",
        reply_markup=ReplyKeyboardRemove()
    )
    return INDUSTRIES


async def get_industries(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    industries = [s.strip() for s in update.message.text.split(',') if s.strip()]
    context.user_data['industries'] = industries
    context.user_data['locations'] = ["Remote"]

    keyboard = build_locations_keyboard(["Remote"])
    await update.message.reply_text(
        "Preferred **Job Locations**:\n\n"
        "• Tap city buttons below to toggle (✅).\n"
        "• Or type custom cities directly (comma-separated).\n"
        "• Click **✅ Save Locations** when done!",
        reply_markup=keyboard,
        parse_mode='Markdown'
    )
    return LOCATIONS


async def locations_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    text = update.message.text.strip()
    new_locs = [s.strip() for s in text.split(',') if s.strip()]

    current_locs = context.user_data.get('locations', [])
    for loc in new_locs:
        if loc.lower() not in [l.lower() for l in current_locs]:
            current_locs.append(loc)
    context.user_data['locations'] = current_locs

    keyboard = build_locations_keyboard(current_locs)
    await update.message.reply_text(
        f"Updated locations ({len(current_locs)}):\n"
        f"**{', '.join(current_locs)}**\n\n"
        f"Select more or click **Save Locations**:",
        reply_markup=keyboard,
        parse_mode='Markdown'
    )
    return LOCATIONS


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Setup cancelled. Send /start to begin anytime.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END


# ---------------------------------------------------------------------------
# Global Callback Query Router
# ---------------------------------------------------------------------------
async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Optional[int]:
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = str(query.message.chat_id)

    # 1. Skill Category Switch
    if data.startswith("sklcat:"):
        cat = data.split(":", 1)[1]
        context.user_data['skill_cat'] = cat
        selected = context.user_data.get('skills', [])
        keyboard = build_skills_keyboard(selected, cat)
        await query.edit_message_reply_markup(reply_markup=keyboard)
        return None

    # 2. Skill Toggle
    if data.startswith("skltog:"):
        skill = data.split(":", 1)[1]
        selected = context.user_data.get('skills', [])
        selected_lower = [s.lower() for s in selected]

        if skill.lower() in selected_lower:
            selected = [s for s in selected if s.lower() != skill.lower()]
        else:
            selected.append(skill)
        context.user_data['skills'] = selected

        cat = context.user_data.get('skill_cat', "💻 Languages")
        keyboard = build_skills_keyboard(selected, cat)
        await query.edit_message_reply_markup(reply_markup=keyboard)
        return None

    # 3. Skill Done
    if data == "skldone":
        selected = context.user_data.get('skills', [])
        if not selected:
            selected = ["Python"]
            context.user_data['skills'] = selected

        # If in settings mode, save and return to settings
        if context.user_data.get('in_settings'):
            db.update_user_field(chat_id, 'skills', selected)
            context.user_data.pop('in_settings', None)
            await query.edit_message_text(f"✅ Skills updated successfully!\n\n**Current Skills:** {', '.join(selected)}", parse_mode='Markdown')
            await show_settings(query.message, chat_id)
            return None

        # Onboarding flow: Move to Job Type
        reply_keyboard = [
            ['High Stipend Internship', 'Fresher / Entry-Level (6-12 LPA)'],
            ['Apprenticeship / Trainee', 'Diploma / GET / DET', 'MBA / Management Trainee'],
            ['1-3 Years Exp', 'Senior (3+ Years)']
        ]
        await query.message.reply_text(
            f"✅ Skills saved: **{', '.join(selected)}**\n\nWhat type of jobs are you looking for?",
            reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True, resize_keyboard=True),
            parse_mode='Markdown'
        )
        return JOB_TYPE

    # 4. Salary Selection
    if data.startswith("salset:"):
        salary = data.split(":", 1)[1]
        context.user_data['expected_salary'] = salary

        # If in settings mode
        if context.user_data.get('in_settings'):
            db.update_user_field(chat_id, 'expected_salary', salary)
            context.user_data.pop('in_settings', None)
            await query.edit_message_text(f"✅ Expected Salary updated to: **{salary}**", parse_mode='Markdown')
            await show_settings(query.message, chat_id)
            return None

        # Onboarding flow: Move to Industries
        await query.edit_message_text(f"💰 Selected Package: **{salary}**", parse_mode='Markdown')
        await query.message.reply_text(
            "Which industries interest you? (e.g., AI / ML, Fintech, SaaS, Web Development, HealthTech):",
            reply_markup=ReplyKeyboardRemove()
        )
        return INDUSTRIES

    # 5. Location Toggle
    if data.startswith("loctog:"):
        loc = data.split(":", 1)[1]
        selected = context.user_data.get('locations', [])
        selected_lower = [l.lower() for l in selected]

        if loc.lower() in selected_lower:
            selected = [l for l in selected if l.lower() != loc.lower()]
        else:
            selected.append(loc)
        context.user_data['locations'] = selected

        keyboard = build_locations_keyboard(selected)
        await query.edit_message_reply_markup(reply_markup=keyboard)
        return None

    # 6. Location Done
    if data == "locdone":
        selected = context.user_data.get('locations', [])
        if not selected:
            selected = ["Remote"]
            context.user_data['locations'] = selected

        # If in settings mode
        if context.user_data.get('in_settings'):
            db.update_user_field(chat_id, 'locations', selected)
            context.user_data.pop('in_settings', None)
            await query.edit_message_text(f"✅ Locations updated successfully!\n\n**Preferred:** {', '.join(selected)}", parse_mode='Markdown')
            await show_settings(query.message, chat_id)
            return None

        # Onboarding flow: Finalize and save
        user_data = {
            'chat_id': chat_id,
            'name': context.user_data.get('name', 'Job Hunter'),
            'branch': context.user_data.get('branch', 'Engineering'),
            'year': context.user_data.get('year', 'Final Year'),
            'skills': context.user_data.get('skills', ['Python']),
            'job_type': context.user_data.get('job_type', 'Fresher / Entry-Level'),
            'expected_salary': context.user_data.get('expected_salary', 'Any'),
            'industries': context.user_data.get('industries', ['Software']),
            'locations': selected,
            'watchlist': []
        }
        db.save_user(user_data)

        await query.edit_message_text(
            "🎉 **Profile Created Successfully!**\n\n"
            f"👤 **Name:** {user_data['name']}\n"
            f"💻 **Skills:** {', '.join(user_data['skills'])}\n"
            f"🎯 **Role:** {user_data['job_type']}\n"
            f"💰 **Expected:** {user_data['expected_salary']}\n"
            f"📍 **Locations:** {', '.join(user_data['locations'])}\n\n"
            "Ready to roll! Use /hunt to find instant matches, or /settings to tweak anytime.",
            parse_mode='Markdown'
        )
        return ConversationHandler.END

    # 7. Action Buttons on Job Cards
    if data.startswith("act_cov:"):
        token = data.split(":", 1)[1]
        job = JOB_CACHE.get(token)
        if not job and token.isdigit():
            job = db.get_job_by_id(int(token))
        if not job:
            await query.message.reply_text("Job details not found. Please use /prepare <job_url> directly.")
            return None

        await query.message.reply_text(f"📝 Generating tailored cover letter for **{job['title']}** at **{job['company']}**... ⏳", parse_mode='Markdown')
        user = db.get_user(chat_id) or {
            'name': 'Job Applicant',
            'branch': 'Computer Science',
            'year': 'Recent Graduate',
            'skills': ['Python', 'Software Engineering'],
            'job_type': 'Developer'
        }

        try:
            model = get_gemini_model()
            prompt = f"""
You are an expert career coach. Write a tailored, concise cover letter and 3 resume bullet tips for this position:
Role: {job['title']}
Company: {job['company']}
Job URL: {job['url']}

Candidate Profile:
Name: {user['name']}
Branch/Education: {user.get('branch', '')} ({user.get('year', '')})
Skills: {', '.join(user.get('skills', []))}
Target Role: {user.get('job_type', '')}

Format output cleanly:
🎯 **Resume Highlights:** (2-3 punchy bullet points on what to emphasize)
📝 **Cover Letter:** (Concise, professional, ready to send)
"""
            res = model.generate_content(prompt)
            await query.message.reply_text(res.text, parse_mode='Markdown')
        except Exception as e:
            logger.error(f"Error generating cover letter: {e}")
            await query.message.reply_text(f"⚠️ Failed to generate cover letter: {e}")
        return None

    if data.startswith("act_trk:"):
        token = data.split(":", 1)[1]
        job = JOB_CACHE.get(token)
        if not job and token.isdigit():
            job = db.get_job_by_id(int(token))
        if not job:
            await query.message.reply_text("Job details not found.")
            return None

        if db.track_job(chat_id, job['url'], 'applied'):
            await query.message.reply_text(f"✅ Awesome! Marked as Applied:\n**{job['title']}** ({job['company']})\n\nView stats with /mystatus", parse_mode='Markdown')
        else:
            await query.message.reply_text("Failed to track job.")
        return None

    # 8. Resume Preview Confirmation
    if data == "res_save":
        parsed = context.user_data.get('pending_resume')
        if not parsed:
            await query.edit_message_text("No pending resume data found.")
            return None

        user_data = {
            'chat_id': chat_id,
            'name': parsed.get('name', 'Job Hunter'),
            'branch': parsed.get('branch', 'Computer Science'),
            'year': parsed.get('year', 'Final Year'),
            'skills': parsed.get('skills', ['Python']),
            'job_type': parsed.get('job_type', 'Fresher / Entry-Level'),
            'expected_salary': parsed.get('expected_salary', 'Any'),
            'industries': parsed.get('industries', ['Software']),
            'locations': parsed.get('locations', ['Remote']),
            'watchlist': []
        }
        db.save_user(user_data)
        context.user_data.pop('pending_resume', None)
        await query.edit_message_text(
            f"🎉 **Profile successfully created from Resume!**\n\n"
            f"👤 **{user_data['name']}**\n"
            f"💻 **Skills:** {', '.join(user_data['skills'][:10])}\n"
            f"🎯 **Looking for:** {user_data['job_type']}\n"
            f"💰 **Expected:** {user_data['expected_salary']}\n"
            f"📍 **Locations:** {', '.join(user_data['locations'])}\n\n"
            f"Use /hunt to search for jobs matching your resume!",
            parse_mode='Markdown'
        )
        return None

    if data == "res_cancel":
        context.user_data.pop('pending_resume', None)
        await query.edit_message_text("Resume profile creation cancelled.")
        return None

    # 9. Settings Menu Navigation
    if data == "sett_menu":
        await show_settings(query.message, chat_id, is_edit=True)
        return None

    if data == "sett_skills":
        user = db.get_user(chat_id) or {}
        context.user_data['in_settings'] = True
        context.user_data['skills'] = user.get('skills', [])
        context.user_data['skill_cat'] = "💻 Languages"
        keyboard = build_skills_keyboard(user.get('skills', []), "💻 Languages")
        await query.edit_message_text(
            f"🛠️ **Edit Skills**\nCurrent: **{', '.join(user.get('skills', []))}**\n\n"
            "Toggle skills below, switch tabs, or type custom skills in chat:",
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
        return None

    if data == "sett_loc":
        user = db.get_user(chat_id) or {}
        context.user_data['in_settings'] = True
        context.user_data['locations'] = user.get('locations', ["Remote"])
        keyboard = build_locations_keyboard(user.get('locations', ["Remote"]))
        await query.edit_message_text(
            f"📍 **Edit Locations**\nCurrent: **{', '.join(user.get('locations', []))}**\n\n"
            "Toggle locations below or type custom cities in chat:",
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
        return None

    if data == "sett_sal":
        user = db.get_user(chat_id) or {}
        context.user_data['in_settings'] = True
        keyboard = build_salary_keyboard(user.get('job_type', 'fresher'))
        await query.edit_message_text(
            f"💰 **Edit Expected Package / Salary**\nCurrent: **{user.get('expected_salary', 'Any')}**\n\n"
            "Select your new range:",
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
        return None

    if data == "sett_jobtype":
        user = db.get_user(chat_id) or {}
        types = [
            'High Stipend Internship', 'Fresher / Entry-Level (6-12 LPA)',
            'Apprenticeship / Trainee', 'Diploma / GET / DET', 
            'MBA / Management Trainee', '1-3 Years Exp', 'Senior (3+ Years)'
        ]
        buttons = [[InlineKeyboardButton(t, callback_data=f"setjt:{t}")] for t in types]
        buttons.append([InlineKeyboardButton("🔙 Back to Settings", callback_data="sett_menu")])
        await query.edit_message_text(
            f"🎯 **Change Job Target**\nCurrent: **{user.get('job_type', 'N/A')}**\n\nSelect new target:",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode='Markdown'
        )
        return None

    if data.startswith("setjt:"):
        new_jt = data.split(":", 1)[1]
        db.update_user_field(chat_id, 'job_type', new_jt)
        await query.edit_message_text(f"✅ Job target updated to: **{new_jt}**", parse_mode='Markdown')
        await show_settings(query.message, chat_id)
        return None

    if data == "sett_watch":
        watchlist = db.get_user_watchlist(chat_id)
        buttons = []
        for comp in watchlist:
            buttons.append([
                InlineKeyboardButton(f"🏢 {comp}", callback_data="noop"),
                InlineKeyboardButton("❌ Remove", callback_data=f"wldel:{comp}")
            ])
        buttons.append([InlineKeyboardButton("🔙 Back to Settings", callback_data="sett_menu")])
        msg = "🏢 **Your Dream Company Watchlist**\n\n"
        if not watchlist:
            msg += "No companies added yet! Use `/watch <Company Name>` to add."
        else:
            msg += "You will get priority alerts when these companies post new roles:"
        await query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(buttons), parse_mode='Markdown')
        return None

    if data.startswith("wldel:"):
        comp = data.split(":", 1)[1]
        db.remove_from_watchlist(chat_id, comp)
        await query.answer(f"Removed {comp} from watchlist.")
        # Refresh watchlist view
        watchlist = db.get_user_watchlist(chat_id)
        buttons = []
        for c in watchlist:
            buttons.append([
                InlineKeyboardButton(f"🏢 {c}", callback_data="noop"),
                InlineKeyboardButton("❌ Remove", callback_data=f"wldel:{c}")
            ])
        buttons.append([InlineKeyboardButton("🔙 Back to Settings", callback_data="sett_menu")])
        await query.edit_message_text(
            f"🏢 **Your Dream Company Watchlist**\n\nUpdated list:",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode='Markdown'
        )
        return None

    if data == "sett_resume":
        await query.edit_message_text(
            "📄 **Upload New Resume**\n\n"
            "Drop your Resume (PDF or DOCX file) directly into this chat anytime, "
            "and AI will automatically extract and update your profile!",
            parse_mode='Markdown'
        )
        return None

    if data == "sett_close":
        await query.edit_message_text("Settings closed. Use /hunt to find jobs or /settings to open again.")
        return None

    if data.startswith("btn_cmd:"):
        cmd = data.split(":", 1)[1]
        await query.answer()
        if cmd == "internships":
            await run_hunt(update, context, filter_mode="internship")
        elif cmd == "jobs":
            await run_hunt(update, context, filter_mode="jobs")
        elif cmd == "remote":
            await run_hunt(update, context, filter_mode="remote")
        elif cmd == "top":
            await run_hunt(update, context, filter_mode="top")
        elif cmd == "hunt":
            await run_hunt(update, context, filter_mode="all")
        elif cmd == "profile":
            await profile_cmd(update, context)
        elif cmd == "settings":
            await settings_cmd(update, context)
        elif cmd == "help":
            await help_cmd(update, context)
        return None

    return None


# ---------------------------------------------------------------------------
# Settings & Profile Commands
# ---------------------------------------------------------------------------
async def show_settings(message, chat_id: str, is_edit: bool = False):
    user = db.get_user(chat_id)
    if not user:
        await message.reply_text("You haven't set up a profile yet. Send /start to begin.")
        return

    skills = ', '.join(user.get('skills', [])) or "None"
    locations = ', '.join(user.get('locations', [])) or "Remote"
    watchlist = ', '.join(user.get('watchlist', [])) or "None"

    text = (
        f"⚙️ **Your Profile & Search Settings**\n\n"
        f"👤 **Name:** {user['name']} ({user.get('branch', '')} - {user.get('year', '')})\n"
        f"🎯 **Looking for:** {user.get('job_type', 'Fresher')}\n"
        f"💰 **Expected Salary:** {user.get('expected_salary', 'Any')}\n"
        f"📍 **Locations:** {locations}\n"
        f"💻 **Skills:** {skills}\n"
        f"🏢 **Dream Watchlist:** {watchlist}\n\n"
        "What would you like to update?"
    )

    web_url = config.get('telegram', {}).get('web_app_url', '')
    btn_rows = []
    if web_url:
        btn_rows.append([InlineKeyboardButton("📱 Open Job Hunter Mini App", web_app=WebAppInfo(url=web_url))])

    btn_rows.extend([
        [
            InlineKeyboardButton("💻 Edit Skills", callback_data="sett_skills"),
            InlineKeyboardButton("📍 Edit Locations", callback_data="sett_loc"),
        ],
        [
            InlineKeyboardButton("💰 Edit Salary", callback_data="sett_sal"),
            InlineKeyboardButton("🎯 Change Role", callback_data="sett_jobtype"),
        ],
        [
            InlineKeyboardButton("🏢 Dream Watchlist", callback_data="sett_watch"),
            InlineKeyboardButton("📄 Upload Resume", callback_data="sett_resume"),
        ],
        [
            InlineKeyboardButton("❌ Close", callback_data="sett_close")
        ]
    ])
    keyboard = InlineKeyboardMarkup(btn_rows)

    if is_edit:
        await message.edit_text(text, reply_markup=keyboard, parse_mode='Markdown')
    else:
        await message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')


async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    await show_settings(update.message, chat_id)


async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("You haven't set up a profile yet. Send /start to begin.")
        return

    prof_text = (
        f"👤 **{user['name']}'s Profile**\n"
        f"🎓 **Education:** {user.get('branch', 'N/A')} ({user.get('year', 'N/A')})\n"
        f"💻 **Skills:** {', '.join(user.get('skills', []))}\n"
        f"🎯 **Looking for:** {user.get('job_type', 'N/A')}\n"
        f"💰 **Expected Package:** {user.get('expected_salary', 'Any')}\n"
        f"📍 **Locations:** {', '.join(user.get('locations', []))}\n"
        f"🏢 **Dream Watchlist:** {', '.join(user.get('watchlist', [])) or 'None'}\n\n"
        "💡 *Use /settings to modify your skills, locations, or salary with 1 tap!*"
    )
    await update.message.reply_text(prof_text, parse_mode='Markdown')


async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    if db.delete_user(chat_id):
        await update.message.reply_text("🗑️ Your profile and application tracking data have been completely deleted.")
    else:
        await update.message.reply_text("Failed to delete profile or you don't have one.")


# ---------------------------------------------------------------------------
# Watchlist Commands
# ---------------------------------------------------------------------------
async def watch_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("Please /start to set up your profile first.")
        return

    if not context.args:
        watchlist = db.get_user_watchlist(chat_id)
        if not watchlist:
            await update.message.reply_text(
                "Usage: `/watch <Company or Keyword>`\nExample: `/watch Google, BARC, ISRO, DRDO, BHEL, NICSI, AI Intern`",
                parse_mode='Markdown'
            )
        else:
            await update.message.reply_text(
                f"🔔 **Your Active Watchlist & Alert Keywords:** {', '.join(watchlist)}\n\n"
                "Add more: `/watch <Company or Keyword>`",
                parse_mode='Markdown'
            )
        return

    raw_input = " ".join(context.args)
    companies = [c.strip() for c in raw_input.split(',') if c.strip()]

    for comp in companies:
        db.add_to_watchlist(chat_id, comp)

    updated_watchlist = db.get_user_watchlist(chat_id)
    await update.message.reply_text(
        f"✅ Added to your priority alert watchlist!\n\n"
        f"🔔 **Active Keywords & Companies:** {', '.join(updated_watchlist)}\n\n"
        "Whenever a new job or Govt/PSU notification matches these, you'll get a priority alert!",
        parse_mode='Markdown'
    )


async def watchlist_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    watchlist = db.get_user_watchlist(chat_id)
    if not watchlist:
        await update.message.reply_text(
            "🏢 You don't have any dream companies in your watchlist yet.\n\n"
            "Add some using: `/watch Google, Razorpay, Swiggy`",
            parse_mode='Markdown'
        )
        return

    buttons = []
    for comp in watchlist:
        buttons.append([
            InlineKeyboardButton(f"🏢 {comp}", callback_data="noop"),
            InlineKeyboardButton("❌ Remove", callback_data=f"wldel:{comp}")
        ])
    await update.message.reply_text(
        "🏢 **Your Dream Company Watchlist**\nTap ❌ to remove any company:",
        reply_markup=InlineKeyboardMarkup(buttons),
        parse_mode='Markdown'
    )


# ---------------------------------------------------------------------------
# Resume Document Auto-Profile Handler (0% Typing)
# ---------------------------------------------------------------------------
async def handle_resume_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    document = update.message.document
    if not document:
        return

    file_name = document.file_name or ""
    mime_type = document.mime_type or ""

    if not (file_name.lower().endswith(('.pdf', '.docx', '.doc', '.txt')) or 'pdf' in mime_type or 'word' in mime_type or 'text' in mime_type):
        return

    status_msg = await update.message.reply_text("📄 Analyzing your resume with Gemini AI... Please wait 5-10 seconds ⏳")

    try:
        tg_file = await document.get_file()
        file_bytes = await tg_file.download_as_bytearray()

        model = get_gemini_model()
        doc_mime = 'application/pdf' if 'pdf' in file_name.lower() or 'pdf' in mime_type else 'text/plain'

        prompt = """
Extract candidate's profile from this resume for a software job hunter platform in JSON format:
{
  "name": "Full Name",
  "branch": "Degree and Branch (e.g. B.Tech Computer Science)",
  "year": "1st Year / 2nd Year / 3rd Year / Final Year / Graduated",
  "skills": ["Skill1", "Skill2", "Skill3", ...],
  "job_type": "Internship or Fresher / Entry-Level or 1-3 Years Exp or Senior (3+ Years)",
  "industries": ["Software", "AI", "Fintech"],
  "locations": ["Remote", "Preferred City"],
  "expected_salary": "e.g. 6 - 10 LPA or Any"
}
Return ONLY valid raw JSON without markdown backticks or explanations.
"""
        response = model.generate_content([
            {'mime_type': doc_mime, 'data': bytes(file_bytes)},
            prompt
        ])

        resp_text = response.text.strip()
        resp_text = re.sub(r'^```json\s*', '', resp_text)
        resp_text = re.sub(r'^```\s*', '', resp_text)
        resp_text = re.sub(r'\s*```$', '', resp_text)

        parsed = json.loads(resp_text)
        context.user_data['pending_resume'] = parsed

        preview = (
            f"✨ **Resume Analyzed Successfully!**\n\n"
            f"👤 **Name:** {parsed.get('name', 'Applicant')}\n"
            f"🎓 **Education:** {parsed.get('branch', 'N/A')} ({parsed.get('year', 'N/A')})\n"
            f"💻 **Skills ({len(parsed.get('skills', []))}):** {', '.join(parsed.get('skills', [])[:12])}\n"
            f"🎯 **Target Role:** {parsed.get('job_type', 'Fresher / Entry-Level')}\n"
            f"💰 **Expected Salary:** {parsed.get('expected_salary', 'Any')}\n"
            f"📍 **Preferred Locations:** {', '.join(parsed.get('locations', ['Remote']))}\n\n"
            "Would you like to save this as your Job Hunter profile?"
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Confirm & Save", callback_data="res_save"),
                InlineKeyboardButton("❌ Cancel", callback_data="res_cancel")
            ]
        ])
        await status_msg.edit_text(preview, reply_markup=keyboard, parse_mode='Markdown')

    except Exception as e:
        logger.error(f"Error analyzing resume: {e}", exc_info=True)
        await status_msg.edit_text(
            f"⚠️ Could not automatically parse this file: {e}\n"
            "You can always use /start to configure with quick buttons!"
        )


# ---------------------------------------------------------------------------
# Inline Autocomplete Search (@bot py)
# ---------------------------------------------------------------------------
async def handle_inline_query(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.inline_query.query.strip().lower()
    results = []

    matching_skills = [
        s for s in ALL_PRESET_SKILLS
        if query in s.lower()
    ] if query else ALL_PRESET_SKILLS[:15]

    for i, skill in enumerate(matching_skills[:20]):
        results.append(
            InlineQueryResultArticle(
                id=str(i),
                title=f"💻 {skill}",
                description=f"Add {skill} to your Job Hunter profile",
                input_message_content=InputTextMessageContent(f"I specialize in {skill}")
            )
        )

    await update.inline_query.answer(results, cache_time=300)


# ---------------------------------------------------------------------------
# Job Hunt & Scrape Commands (with 1-Click Action Buttons)
# ---------------------------------------------------------------------------
async def company_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Usage: /company <Company Name>\nExample: /company HeyGen")
        return

    company_name = " ".join(context.args)
    status_msg = await update.message.reply_text(f"🔍 Querying ATS systems for `{company_name}`... Please wait.")

    jobs = scrape_ats_for_company(company_name, [])

    if not jobs:
        await status_msg.edit_text(f"No jobs found for {company_name} on Greenhouse/Lever ATS, or company slug could not be resolved.")
        return

    await status_msg.edit_text(f"✅ Found {len(jobs)} open roles at **{company_name}**! Here are the top picks:", parse_mode='Markdown')

    for job in jobs[:6]:
        keyboard = build_job_action_keyboard(job['url'], job['title'], company_name)
        text = (
            f"💼 **{job['title']}**\n"
            f"📍 {job.get('location', 'Remote')}\n"
            f"🏢 {company_name}"
        )
        await update.message.reply_text(text, reply_markup=keyboard, parse_mode='Markdown')


def is_internship_job(job: dict) -> bool:
    """Identify if a job posting is an internship, trainee, or apprentice role."""
    title = job.get('title', '').lower()
    intern_tokens = ['intern', 'internship', 'summer trainee', 'winter trainee', 'fellow', 'apprentic', 'trainee']
    return any(k in title for k in intern_tokens)


async def run_hunt(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    filter_mode: str = "all",
    search_query: Optional[str] = None
) -> None:
    """Unified hunting engine supporting all roles, internships-only, jobs-only, remote-only, and custom search."""
    message = update.message if update.message else update.callback_query.message
    chat_id = str(update.effective_chat.id)
    user = db.get_user(chat_id)
    if not user:
        await message.reply_text("Please /start to set up your profile first.")
        return

    # User-friendly progress indicator
    if search_query:
        await message.reply_text(f"🔍 Searching jobs matching **'{search_query}'** & your profile... ⏳", parse_mode='Markdown')
    elif filter_mode == "internship":
        await message.reply_text("🎓 Searching fresh **Internships & Trainee Roles** matching your skills... ⏳", parse_mode='Markdown')
    elif filter_mode == "jobs":
        await message.reply_text("💼 Searching fresh **Full-Time & Fresher Jobs** matching your skills... ⏳", parse_mode='Markdown')
    elif filter_mode == "remote":
        await message.reply_text("🌍 Searching **100% Remote Roles** matching your skills... ⏳", parse_mode='Markdown')
    elif filter_mode == "top":
        await message.reply_text("⭐ Searching your **Top Highest-Matched Roles** (>60% match)... ⏳", parse_mode='Markdown')
    else:
        await message.reply_text("🚀 Searching fresh jobs matching your skills & locations... ⏳")

    user_skills = user.get('skills', [])
    user_job_type = user.get('job_type', '').lower()
    user_branch = user.get('branch', '').lower()

    keywords = list(user_skills)
    effective_job_type = user.get('job_type', '')
    if filter_mode == "internship":
        effective_job_type = "Internship"
        keywords.extend(["Intern", "Internship", "Trainee"])
    elif filter_mode == "jobs":
        effective_job_type = "Fresher / Entry-Level"
        keywords.extend(["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "Associate", "Trainee"])
    elif 'intern' in user_job_type:
        keywords.extend(["Intern", "Internship", "Trainee"])
    elif 'fresher' in user_job_type or 'entry' in user_job_type:
        keywords.extend(["Junior", "Entry Level", "Graduate", "New Grad", "Fresher", "Associate", "Trainee"])

    matcher = JobMatcher(
        skills=user_skills,
        keywords=keywords,
        location_preferences=user.get('locations', []),
        job_type=effective_job_type,
        industries=user.get('industries', []),
        branch=user.get('branch', ''),
    )

    # 1. First fetch fresh jobs (<20 days old) not yet seen by this user
    raw_candidates = db.get_unsent_jobs_for_user(chat_id, max_age_days=20, limit=5000)

    # Filtering predicate based on mode
    def matches_criteria(j: dict) -> bool:
        if filter_mode == "internship" and not is_internship_job(j):
            return False
        if filter_mode == "jobs" and is_internship_job(j):
            return False
        if filter_mode == "remote":
            loc = (j.get('location') or '').lower()
            if loc and 'remote' not in loc and 'worldwide' not in loc and 'anywhere' not in loc and 'wfa' not in loc:
                return False
        if search_query:
            q = search_query.lower()
            searchable = f"{j.get('title', '')} {j.get('tags', '')} {j.get('company', '')} {j.get('description', '')}".lower()
            if q not in searchable:
                return False
        return True

    candidate_jobs = [j for j in raw_candidates if matches_criteria(j)]
    min_score = 60.0 if filter_mode == "top" else (35.0 if search_query else 40.0)
    matched = matcher.filter_jobs(candidate_jobs, min_score=min_score)

    watchlist = user.get('watchlist', [])
    matched = apply_watchlist_boost(candidate_jobs, matched, watchlist, branch=user.get('branch', ''))

    is_repeat = False
    # 2. Fallback: if user already saw all fresh matches, show top recent fresh matches
    if not matched:
        all_fresh = db.get_fresh_jobs(max_age_days=20, limit=5000)
        candidate_fresh = [j for j in all_fresh if matches_criteria(j)]
        matched = matcher.filter_jobs(candidate_fresh, min_score=min_score)
        matched = apply_watchlist_boost(candidate_fresh, matched, watchlist, branch=user.get('branch', ''))
        is_repeat = True

    if not matched:
        if search_query:
            msg = f"No open jobs found matching **'{search_query}'**. Try a different keyword like `/search Python` or `/hunt`!"
        elif filter_mode == "internship":
            msg = (
                "🎓 No new internships matching your active profile right now.\n\n"
                "• Try `/jobs` to view full-time & fresher positions!\n"
                "• Or run `/settings` to add more skills or preferred locations."
            )
        elif filter_mode == "jobs":
            msg = (
                "💼 No new full-time jobs matching your active profile right now.\n\n"
                "• Try `/internships` to view internship opportunities!\n"
                "• Or run `/settings` to add more skills or preferred locations."
            )
        elif filter_mode == "remote":
            msg = "🌍 No new 100% remote roles found matching your active profile. Check `/hunt` for all opportunities!"
        elif filter_mode == "top":
            msg = "⭐ No roles with >60% match score found right now. Check `/hunt` for all relevant matches (40%+ score)!"
        else:
            msg = (
                "I've shown you all the highly relevant jobs (Match Score > 40%). 🎯\n\n"
                "The remaining jobs don't match your profile closely enough right now. "
                "Our scrapers run continuously, so check back shortly or run /settings to add more skills!"
            )
        await message.reply_text(msg, parse_mode='Markdown')
        return

    label_map = {
        "internship": "Internships",
        "jobs": "Full-Time & Fresher Jobs",
        "remote": "Remote Roles",
        "top": "Top Highest-Matched Roles",
        "all": "fresh matching jobs"
    }
    label = f"jobs matching '{search_query}'" if search_query else label_map.get(filter_mode, "fresh matching jobs")
    header = f"🎯 Found **{len(matched)} {label}**! Top recommendations:" if not is_repeat else f"🔄 You've seen all latest {label}! Here are top recent matches:"
    await message.reply_text(header, parse_mode='Markdown')

    import re as _re
    import html as _html

    top_jobs = matched[:10]
    for job in top_jobs:
        is_wl = bool(match_alert_keywords(job, watchlist, branch=user.get('branch', '')))
        wl_badge = " ⭐ **Priority Alert!**" if is_wl else ""
        keyboard = build_job_action_keyboard(job['url'], job['title'], job.get('company', ''), job_id=job.get('id', 0))
        matched_str = f"✨ **Skills:** {job.get('skills_matched')}\n" if job.get('skills_matched') else ""

        # Clean description snippet
        raw_desc = job.get('description', '')
        unescaped_desc = _html.unescape(raw_desc)
        clean_desc = _re.sub(r'<[^>]+>', '', unescaped_desc).strip()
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

        # Posted date
        posted = job.get('posted_date', job.get('found_date', ''))
        if str(posted).isdigit() and len(str(posted)) >= 10:
            import datetime
            posted = datetime.datetime.fromtimestamp(int(str(posted)[:10])).strftime('%Y-%m-%d')
        posted_line = f"📅 **Posted:** {str(posted)[:10]}\n" if posted else ""

        # Salary extraction
        salary_info = ""
        salary_patterns = _re.findall(r'(?:₹|INR|Rs\.?)\s*[\d,]+(?:\s*-\s*[\d,]+)?(?:\s*(?:LPA|lpa|per\s*(?:month|annum|year)))?', clean_desc)
        if not salary_patterns:
            salary_patterns = _re.findall(r'(?:\$|USD)\s*[\d,]+(?:\s*-\s*[\d,]+)?(?:\s*/\s*(?:hr|hour|month|year))?', clean_desc)
        if salary_patterns:
            salary_info = f"💰 **Salary:** {salary_patterns[0]}\n"

        source_badge = f"🏷 **Source:** {job.get('source', 'Unknown')}"

        card = (
            f"{'━' * 28}\n"
            f"{type_tag} {wl_badge}\n"
            f"**{job['title']}**\n"
            f"🏢 **{job.get('company', 'Company')}**\n"
            f"{loc_display}\n"
            f"\n"
            f"💯 **Match:** {job.get('match_score', 0)}%\n"
            f"{matched_str}"
            f"{salary_info}"
            f"{posted_line}"
            f"{source_badge}\n"
            f"\n"
            f"📝 _{desc_snippet}_\n"
            f"\n"
            f"🔗 [Click to Apply]({job['url']})"
        )
        await message.reply_text(card, reply_markup=keyboard, parse_mode='Markdown')

    # Record sent jobs so subsequent calls show the next batch
    if not is_repeat and not search_query:
        db.record_notification(chat_id, [j['id'] for j in top_jobs])


async def hunt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Find all matching jobs based on user profile."""
    await run_hunt(update, context, filter_mode="all")


async def internships_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Find internships and trainee roles only."""
    await run_hunt(update, context, filter_mode="internship")


async def jobs_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Find full-time and fresher jobs only."""
    await run_hunt(update, context, filter_mode="jobs")


async def remote_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Find 100% remote / work-from-home roles."""
    await run_hunt(update, context, filter_mode="remote")


async def top_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Find highest scoring dream matches (>60% match score)."""
    await run_hunt(update, context, filter_mode="top")


async def search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Search jobs by custom keyword or role."""
    if not context.args:
        await update.message.reply_text(
            "🔍 **Custom Job Search**\n\n"
            "Please provide a search term. Examples:\n"
            "• `/search Python`\n"
            "• `/search React Developer`\n"
            "• `/search Data Analyst`\n"
            "• `/search Android`\n"
            "• `/search Bangalore`",
            parse_mode='Markdown'
        )
        return
    query = " ".join(context.args)
    await run_hunt(update, context, filter_mode="all", search_query=query)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Interactive command dashboard and guide."""
    message = update.message if update.message else update.callback_query.message
    text = (
        "🤖 **AI Job Hunter — Command Center**\n\n"
        "Here are all the commands to supercharge your job hunt:\n\n"
        "🎯 **Job Finding & Filtering:**\n"
        "• `/hunt` — 🚀 Find all fresh jobs matching your profile\n"
        "• `/internships` — 🎓 Find **internships & trainees only**\n"
        "• `/jobs` — 💼 Find **full-time & fresher jobs only**\n"
        "• `/remote` — 🌍 Find **100% remote / WFH roles**\n"
        "• `/top` — ⭐ Find your **highest-matched dream roles**\n"
        "• `/search <keyword>` — 🔍 Custom keyword search (e.g. `/search React`)\n\n"
        "👤 **Profile & Watchlist:**\n"
        "• `/profile` — 👤 View your active skills, branch & preferences\n"
        "• `/settings` — ⚙️ Edit skills, locations, salary & targets\n"
        "• `/watchlist` — 📋 Manage your dream companies\n"
        "• `/watch <company>` — ⭐ Get priority alerts for a company\n"
        "• `/company <name>` — 🏢 Scrape a company's direct ATS careers\n\n"
        "📊 **Tracker & Tools:**\n"
        "• `/prepare <job_url>` — 📝 Generate AI-tailored cover letter\n"
        "• `/track <job_url>` — 📌 Mark a job as Applied\n"
        "• `/mystatus` — 📈 View your job application pipeline\n"
        "• `/app` — 📱 Open the Telegram Mini App\n\n"
        "💡 *Tip: Drop your Resume (PDF/DOCX) in this chat anytime to auto-update your profile!*"
    )
    buttons = [
        [
            InlineKeyboardButton("🎓 Internships", callback_data="btn_cmd:internships"),
            InlineKeyboardButton("💼 Full-Time Jobs", callback_data="btn_cmd:jobs"),
        ],
        [
            InlineKeyboardButton("🌍 Remote Roles", callback_data="btn_cmd:remote"),
            InlineKeyboardButton("⭐ Top Matches", callback_data="btn_cmd:top"),
        ],
        [
            InlineKeyboardButton("🎯 Hunt All", callback_data="btn_cmd:hunt"),
            InlineKeyboardButton("👤 My Profile", callback_data="btn_cmd:profile"),
        ],
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="btn_cmd:settings"),
        ]
    ]
    await message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons), parse_mode='Markdown')


async def track_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("Please /start to set up your profile first.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /track <job_url>\nExample: /track https://example.com/job")
        return

    job_url = context.args[0]
    if db.track_job(chat_id, job_url, 'applied'):
        await update.message.reply_text(f"✅ Awesome! Tracked as Applied: {job_url}")
    else:
        await update.message.reply_text("Failed to track job.")


async def mystatus_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    stats = db.get_user_tracked_jobs(chat_id)
    if not stats:
        await update.message.reply_text(
            "📊 You haven't tracked any jobs yet!\n\n"
            "Use the **📌 Track Job** button under any job alert or type `/track <url>`.",
            parse_mode='Markdown'
        )
        return

    msg = "📊 **Your Application Tracker**\n\n"
    for status, count in stats.items():
        msg += f"• **{status.capitalize()}:** {count} jobs\n"
    await update.message.reply_text(msg, parse_mode='Markdown')


async def prepare_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("Please /start to set up your profile first.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /prepare <job_url>")
        return

    url = context.args[0]
    await update.message.reply_text("📝 Generating cover letter and resume tips... ⏳")

    try:
        model = get_gemini_model()
        prompt = f"""
You are an expert career coach. Candidate wants to apply for the job at: {url}
Profile:
Name: {user['name']}
Education: {user.get('branch', '')} ({user.get('year', '')})
Skills: {', '.join(user.get('skills', []))}
Interests: {', '.join(user.get('industries', []))}

Provide:
1. 🎯 **Resume Highlights:** 2-3 specific suggestions on what to highlight.
2. 📝 **Cover Letter:** Professional, ready-to-use cover letter tailored for a tech graduate/student.
"""
        response = model.generate_content(prompt)
        await update.message.reply_text(response.text, parse_mode='Markdown')
    except Exception as e:
        await update.message.reply_text(f"Error generating content: {e}")


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    if not is_admin(chat_id):
        await update.message.reply_text("Unauthorized.")
        return

    users = db.get_all_users()
    msg = f"👑 **Admin Dashboard**\nTotal Users: {len(users)}\n\n"
    for u in users[:10]:
        msg += f"- {u['name']} ({u.get('job_type', 'N/A')}) - {len(u.get('skills', []))} skills\n"
    await update.message.reply_text(msg, parse_mode='Markdown')


async def handle_web_app_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Receives profile data submitted directly from the Telegram Mini App."""
    if not update.message or not update.message.web_app_data:
        return

    data_str = update.message.web_app_data.data
    chat_id = str(update.message.chat_id)

    try:
        payload = json.loads(data_str)
        user_data = {
            'chat_id': chat_id,
            'name': payload.get('name', 'Job Hunter'),
            'branch': payload.get('branch', 'Computer Science'),
            'year': payload.get('year', 'Final Year'),
            'skills': payload.get('skills', ['Python']),
            'job_type': payload.get('job_type', 'Fresher / Entry-Level'),
            'expected_salary': payload.get('expected_salary', 'Any'),
            'industries': payload.get('industries', ['Software']),
            'locations': payload.get('locations', ['Remote']),
            'watchlist': payload.get('watchlist', [])
        }
        db.save_user(user_data)

        msg = (
            f"🎉 **Profile Synced from Telegram Mini App!**\n\n"
            f"👤 **Name:** {user_data['name']}\n"
            f"🎓 **Education:** {user_data['branch']} ({user_data['year']})\n"
            f"💻 **Skills ({len(user_data['skills'])}):** {', '.join(user_data['skills'][:10])}\n"
            f"🎯 **Looking for:** {user_data['job_type']}\n"
            f"💰 **Expected Salary:** {user_data['expected_salary']}\n"
            f"📍 **Preferred Locations:** {', '.join(user_data['locations'])}\n"
            f"🏢 **Dream Watchlist:** {', '.join(user_data['watchlist']) or 'None'}\n\n"
            "You're all set! Use /hunt to find instant job matches or open the Mini App anytime."
        )
        await update.message.reply_text(msg, parse_mode='Markdown')
    except Exception as e:
        logger.error(f"Error saving WebApp data: {e}", exc_info=True)
        await update.message.reply_text(f"⚠️ Error saving profile from Mini App: {e}")


async def app_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Command /app to open or get info about the Telegram Mini App."""
    url = config.get('telegram', {}).get('web_app_url', '')
    if url:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📱 Open Job Hunter Mini App", web_app=WebAppInfo(url=url))]
        ])
        await update.message.reply_text(
            "🚀 Tap the button below to launch the **AI Job Hunter Mini App** right inside Telegram:",
            reply_markup=keyboard,
            parse_mode='Markdown'
        )
    else:
        await update.message.reply_text(
            "📱 **AI Job Hunter Mini App**\n\n"
            "The Mini App is built and ready in the `mini_app/` folder!\n\n"
            "To launch it inside Telegram:\n"
            "1. Run `python src/server.py` to start the local server (or test at http://localhost:8080).\n"
            "2. Expose it via HTTPS (e.g. using Cloudflare Tunnel, ngrok, or hosting on Vercel/GitHub Pages).\n"
            "3. Add your URL to `config.yaml` under `telegram.web_app_url: 'https://...'`.\n"
            "4. You can also configure it as the Menu Button in @BotFather via `/setmenubutton`!\n\n"
            "*(You can also test it locally right now in your browser at http://localhost:8080)*",
            parse_mode='Markdown'
        )


# ---------------------------------------------------------------------------
# Main App Initialization
# ---------------------------------------------------------------------------
def main() -> None:
    if not bot_token or bot_token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        print("Bot token not found in config.yaml. Please add it.")
        return

    # Post-init hook to configure the Telegram Bot Command Menu automatically
    async def post_init(app: Application) -> None:
        from telegram import BotCommand
        bot_cmds = [
            BotCommand("hunt", "🎯 Search fresh matching jobs"),
            BotCommand("internships", "🎓 Find internships & trainees only"),
            BotCommand("jobs", "💼 Find full-time & fresher jobs only"),
            BotCommand("remote", "🌍 100% remote / WFH roles"),
            BotCommand("top", "⭐ Top highest-matched dream roles"),
            BotCommand("search", "🔍 Search by keyword (/search <term>)"),
            BotCommand("profile", "👤 View your saved profile"),
            BotCommand("settings", "⚙️ Edit skills, branch, locations"),
            BotCommand("watchlist", "📋 Manage dream companies"),
            BotCommand("mystatus", "📊 View tracked applications"),
            BotCommand("help", "❓ Command dashboard & shortcuts"),
        ]
        try:
            await app.bot.set_my_commands(bot_cmds)
        except Exception as e:
            logger.warning(f"Could not register Telegram bot commands: {e}")

    application = Application.builder().token(bot_token).post_init(post_init).build()

    # Onboarding Conversation Handler
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            BRANCH: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_branch)],
            YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_year)],
            SKILLS: [
                CallbackQueryHandler(callback_router),
                MessageHandler(filters.TEXT & ~filters.COMMAND, skills_text_input)
            ],
            JOB_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_job_type)],
            SALARY: [
                CallbackQueryHandler(callback_router),
                MessageHandler(filters.TEXT & ~filters.COMMAND, salary_text_input)
            ],
            INDUSTRIES: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_industries)],
            LOCATIONS: [
                CallbackQueryHandler(callback_router),
                MessageHandler(filters.TEXT & ~filters.COMMAND, locations_text_input)
            ],
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    )

    # Register Handlers
    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("profile", profile_cmd))
    application.add_handler(CommandHandler("settings", settings_cmd))
    application.add_handler(CommandHandler("edit", settings_cmd))
    application.add_handler(CommandHandler("app", app_cmd))
    application.add_handler(CommandHandler("watch", watch_cmd))
    application.add_handler(CommandHandler("watchlist", watchlist_cmd))
    application.add_handler(CommandHandler("delete", delete_cmd))
    application.add_handler(CommandHandler("company", company_cmd))
    application.add_handler(CommandHandler("track", track_cmd))
    application.add_handler(CommandHandler("mystatus", mystatus_cmd))
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(CommandHandler("prepare", prepare_cmd))
    application.add_handler(CommandHandler("hunt", hunt_cmd))
    application.add_handler(CommandHandler("internships", internships_cmd))
    application.add_handler(CommandHandler("internship", internships_cmd))
    application.add_handler(CommandHandler("jobs", jobs_cmd))
    application.add_handler(CommandHandler("job", jobs_cmd))
    application.add_handler(CommandHandler("remote", remote_cmd))
    application.add_handler(CommandHandler("top", top_cmd))
    application.add_handler(CommandHandler("search", search_cmd))
    application.add_handler(CommandHandler("help", help_cmd))

    # Telegram Mini App data submission handler
    application.add_handler(MessageHandler(filters.StatusUpdate.WEB_APP_DATA, handle_web_app_data))

    # Document upload for automatic Resume parsing
    application.add_handler(MessageHandler(filters.Document.ALL, handle_resume_document))

    # Inline query autocomplete (@bot query)
    application.add_handler(InlineQueryHandler(handle_inline_query))

    # Global Callback Queries for settings, job actions, watchlist, resume save
    application.add_handler(CallbackQueryHandler(callback_router))

    print("Multi-User AI Job Hunter Bot with Interactive UI is running...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
