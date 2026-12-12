import asyncio
import logging
import os
import secrets

import discord
from discord.ext import commands
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
OPENCODE_API_KEY = os.getenv("OPENCODE_API_KEY")
OPENCODE_BASE_URL = os.getenv("OPENCODE_BASE_URL")
OPENCODE_MODEL = os.getenv("OPENCODE_MODEL", "deepseek-v4.1-flash")
OPENCODE_SESSION_ID = os.getenv("OPENCODE_SESSION_ID") or secrets.token_urlsafe(16)
DATABASE_URL = os.getenv("DATABASE_URL")

EXTENSIONS = ["cogs.translation_cog", "cogs.guild_cog"]


def missing_environment() -> list[str]:
    required = {
        "DISCORD_TOKEN": DISCORD_TOKEN,
        "OPENCODE_API_KEY": OPENCODE_API_KEY,
        "OPENCODE_BASE_URL": OPENCODE_BASE_URL,
        "DATABASE_URL": DATABASE_URL,
    }
    return [name for name, value in required.items() if not value]


intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


@bot.event
async def on_ready():
    synced = await bot.tree.sync()
    logging.info("Synced %d command(s). Logged in as %s", len(synced), bot.user)


async def main():
    bot.openai_client = AsyncOpenAI(
        api_key=OPENCODE_API_KEY,
        base_url=OPENCODE_BASE_URL,
        default_headers={
            "x-opencode-session": OPENCODE_SESSION_ID,
            "User-Agent": "namunara-translation-bot/1.0",
        },
    )
    bot.opencode_model = OPENCODE_MODEL
    bot.opencode_session = OPENCODE_SESSION_ID

    for ext in EXTENSIONS:
        await bot.load_extension(ext)
        logging.info("Loaded extension %s", ext)

    await bot.start(DISCORD_TOKEN)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    missing = missing_environment()
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}")
    asyncio.run(main())
