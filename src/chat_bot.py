"""
chat_bot.py - Multi-User AI Job Hunter Bot Platform.
"""
import asyncio
import logging
import sqlite3
import yaml
from pathlib import Path
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters,
    ContextTypes, ConversationHandler
)
import google.generativeai as genai

from database import JobDatabase
from advanced_scrapers.ats_scraper import scrape_ats_for_company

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

# Admin check
def is_admin(chat_id: str) -> bool:
    return chat_id == str(config['telegram'].get('chat_id', ''))

# Conversation states
NAME, BRANCH, YEAR, SKILLS, JOB_TYPE, INDUSTRIES, LOCATIONS = range(7)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if user:
        await update.message.reply_text(
            f"Welcome back, {user['name']}! 👋\n\n"
            "Here are your commands:\n"
            "/hunt - Find jobs matching your profile\n"
            "/company <name> - Scrape a specific company's jobs\n"
            "/prepare <job_url> - Generate a cover letter & resume tips\n"
            "/track <job_url> - Mark a job as applied\n"
            "/mystatus - View your application tracker\n"
            "/profile - View your profile\n"
            "/delete - Delete your profile and data"
        )
        return ConversationHandler.END

    await update.message.reply_text(
        "Welcome to the AI Job Hunter! 🤖\n"
        "Let's set up your personalized job hunting profile.\n\n"
        "First, what's your name?"
    )
    return NAME

async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['name'] = update.message.text
    await update.message.reply_text("Great! Which branch or course are you in? (e.g., CSE, ECE, MBA, BTech)")
    return BRANCH

async def get_branch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['branch'] = update.message.text
    reply_keyboard = [['1st Year', '2nd Year', '3rd Year', 'Final Year', 'Graduated']]
    await update.message.reply_text(
        "Which year are you in?",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True)
    )
    return YEAR

async def get_year(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['year'] = update.message.text
    await update.message.reply_text(
        "Got it. List your top skills (comma-separated, e.g., Python, React, AWS):",
        reply_markup=ReplyKeyboardRemove()
    )
    return SKILLS

async def get_skills(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    skills = [s.strip() for s in update.message.text.split(',')]
    context.user_data['skills'] = skills
    reply_keyboard = [['Internship', 'Fresher / Entry-Level', '1-3 Years Exp', 'Senior (3+ Years)']]
    await update.message.reply_text(
        "What type of jobs are you looking for?",
        reply_markup=ReplyKeyboardMarkup(reply_keyboard, one_time_keyboard=True)
    )
    return JOB_TYPE

async def get_job_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data['job_type'] = update.message.text
    await update.message.reply_text(
        "Which industries interest you? (comma-separated, e.g., AI, Fintech, SaaS, Healthcare)",
        reply_markup=ReplyKeyboardRemove()
    )
    return INDUSTRIES

async def get_industries(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    industries = [s.strip() for s in update.message.text.split(',')]
    context.user_data['industries'] = industries
    await update.message.reply_text(
        "Finally, what are your preferred locations? (comma-separated, e.g., Remote, Bangalore, London)"
    )
    return LOCATIONS

async def get_locations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    locations = [s.strip() for s in update.message.text.split(',')]
    context.user_data['locations'] = locations
    
    # Save to database
    chat_id = str(update.message.chat_id)
    user_data = {
        'chat_id': chat_id,
        'name': context.user_data['name'],
        'branch': context.user_data['branch'],
        'year': context.user_data['year'],
        'skills': context.user_data['skills'],
        'job_type': context.user_data['job_type'],
        'industries': context.user_data['industries'],
        'locations': context.user_data['locations']
    }
    db.save_user(user_data)
    
    await update.message.reply_text(
        "✅ Profile created successfully!\n\n"
        "You're all set! Use /hunt to find jobs matching your profile, or /company <name> to instantly scrape a specific company."
    )
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Setup cancelled.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END

async def profile_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("You haven't set up a profile yet. Send /start to begin.")
        return
        
    prof_text = (
        f"👤 **{user['name']}'s Profile**\n"
        f"- Branch: {user['branch']}\n"
        f"- Year: {user['year']}\n"
        f"- Skills: {', '.join(user['skills'])}\n"
        f"- Looking for: {user['job_type']}\n"
        f"- Industries: {', '.join(user['industries'])}\n"
        f"- Locations: {', '.join(user['locations'])}\n"
    )
    await update.message.reply_text(prof_text, parse_mode='Markdown')

async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    if db.delete_user(chat_id):
        await update.message.reply_text("🗑️ Your profile and application tracking data have been completely deleted.")
    else:
        await update.message.reply_text("Failed to delete profile or you don't have one.")

async def company_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.message.reply_text("Usage: /company <Company Name>\nExample: /company HeyGen")
        return
        
    company_name = " ".join(context.args)
    await update.message.reply_text(f"🔍 Instantly querying ATS systems for `{company_name}`... Please wait.")
    
    # Run scraper
    jobs = scrape_ats_for_company(company_name, [])
    
    if not jobs:
        await update.message.reply_text(f"No jobs found for {company_name} on supported ATS systems (Greenhouse/Lever), or the company name couldn't be resolved.")
        return
        
    msg = f"✅ Found {len(jobs)} open roles at {company_name}:\n\n"
    for i, job in enumerate(jobs[:15]):
        msg += f"{i+1}. **{job['title']}** ({job['location']})\n🔗 {job['url']}\n\n"
    
    if len(jobs) > 15:
        msg += f"...and {len(jobs) - 15} more."
        
    await update.message.reply_text(msg, parse_mode='Markdown', disable_web_page_preview=True)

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
        await update.message.reply_text("You haven't tracked any jobs yet. Use /track <url> to mark a job as applied.")
        return
        
    msg = "📊 **Your Application Tracker**\n"
    for status, count in stats.items():
        msg += f"- {status.capitalize()}: {count}\n"
    await update.message.reply_text(msg, parse_mode='Markdown')

async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    if not is_admin(chat_id):
        await update.message.reply_text("Unauthorized.")
        return
        
    users = db.get_all_users()
    msg = f"👑 **Admin Dashboard**\nTotal Users: {len(users)}\n\n"
    for u in users[:10]:
        msg += f"- {u['name']} ({u['job_type']}) - {len(u['skills'])} skills\n"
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
    await update.message.reply_text("📝 Generating cover letter and analyzing resume... This might take 10-20 seconds.")
    
    if not gemini_api_key or gemini_api_key == "YOUR_GEMINI_API_KEY_HERE":
        await update.message.reply_text("Gemini API key is missing. Cannot generate AI cover letter.")
        return
        
    try:
        model = genai.GenerativeModel('gemini-1.5-flash-latest')
        prompt = f"""
You are an expert career coach. The user wants to apply for the job at this URL: {url}
(Assume standard requirements if you cannot access it, but use the URL structure to infer the company/role if possible).

User Profile:
Name: {user['name']}
Branch: {user['branch']} (Year: {user['year']})
Skills: {', '.join(user['skills'])}
Interests: {', '.join(user['industries'])}

Provide 2 things:
1. 🔹 Resume Tips: 2-3 specific suggestions on what to highlight in their resume for this kind of role based on their skills.
2. 🔹 Cover Letter Draft: A professional, concise cover letter tailored for a student/new grad applying to this company.
"""
        response = model.generate_content(prompt)
        await update.message.reply_text(response.text)
    except Exception as e:
        await update.message.reply_text(f"Error generating content: {e}")

async def hunt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = str(update.message.chat_id)
    user = db.get_user(chat_id)
    if not user:
        await update.message.reply_text("Please /start to set up your profile first.")
        return
        
    await update.message.reply_text("🚀 Starting personalized job hunt for you... This runs in the background. I'll notify you soon!")
    
    # Run user-specific hunt as background process
    try:
        import sys
        process = await asyncio.create_subprocess_exec(
            sys.executable, 'main.py', '--user', chat_id,
            cwd=str(ROOT / 'src')
        )
    except Exception as e:
        await update.message.reply_text(f"Failed to start hunt: {e}")


def main() -> None:
    if not bot_token or bot_token == "YOUR_TELEGRAM_BOT_TOKEN_HERE":
        print("Bot token not found in config.yaml. Please add it.")
        return

    application = Application.builder().token(bot_token).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            BRANCH: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_branch)],
            YEAR: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_year)],
            SKILLS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_skills)],
            JOB_TYPE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_job_type)],
            INDUSTRIES: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_industries)],
            LOCATIONS: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_locations)],
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    )

    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("profile", profile_cmd))
    application.add_handler(CommandHandler("delete", delete_cmd))
    application.add_handler(CommandHandler("company", company_cmd))
    application.add_handler(CommandHandler("track", track_cmd))
    application.add_handler(CommandHandler("mystatus", mystatus_cmd))
    application.add_handler(CommandHandler("admin", admin_cmd))
    application.add_handler(CommandHandler("prepare", prepare_cmd))
    application.add_handler(CommandHandler("hunt", hunt_cmd))

    print("Multi-User AI Job Hunter Bot is running...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
