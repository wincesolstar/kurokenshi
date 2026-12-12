"""December advent calendar.

/adventsetup (needs Manage Channels) picks the channel advent
posts go in.
/advent opens today's door. Only works December 1-25 (host
machine's local date). One claim per user per day — missed days
can't be claimed later, there's no backfill.

Rewards are in snowflakes (the currency from levels.py):
random 50-150 each day, except December 25 which gives 500.
The advent channel setting is only used for future daily posts —
claiming works even before /adventsetup has been run.

Data: advent.json
  {guild_id: {"channel_id": int | null,
              "claims": {user_id: {"YYYY-MM-DD": reward}}}}
"""

import json
import os
import random
import tempfile
from datetime import date

import discord
from discord import app_commands

from levels import (
    CURRENCY_EMOJI,
    CURRENCY_NAME,
    get_user,
    load_levels,
    save_levels,
)

DATA_DIR = "/data" if os.path.isdir("/data") else "."
ADVENT_FILE = os.path.join(DATA_DIR, "advent.json")

EMBED_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245

REWARD_MIN = 50
REWARD_MAX = 150
CHRISTMAS_REWARD = 500
ADVENT_START_DAY = 1
ADVENT_END_DAY = 25


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_data():
    try:
        with open(ADVENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    """Atomic write: temp file in the same directory + os.replace."""
    directory = os.path.dirname(os.path.abspath(ADVENT_FILE))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".advent-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, ADVENT_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_guild_data(data, guild_id):
    entry = data.setdefault(str(guild_id), {})
    entry.setdefault("channel_id", None)
    entry.setdefault("claims", {})
    return entry


def get_user_claims(entry, user_id):
    """The {date: reward} claims for one user (creates the entry)."""
    return entry["claims"].setdefault(str(user_id), {})


def advent_reward(today):
    """Snowflakes for opening today's door: 500 on Dec 25, else 50-150."""
    if today.day == 25:
        return CHRISTMAS_REWARD
    return random.randint(REWARD_MIN, REWARD_MAX)


def setup_advent(bot):
    @bot.tree.command(name="adventsetup", description="Set the channel for advent calendar posts")
    @app_commands.describe(channel="The channel advent posts go in")
    async def adventsetup(
        interaction: discord.Interaction, channel: discord.TextChannel
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Channels permission to do that.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        entry = get_guild_data(data, interaction.guild_id)
        entry["channel_id"] = channel.id
        save_data(data)
        await interaction.response.send_message(
            embed=note(
                f"Advent calendar posts will go in {channel.mention}. 🎄"
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="advent", description="Open today's advent calendar door")
    async def advent(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        today = date.today()
        if today.month != 12 or not (ADVENT_START_DAY <= today.day <= ADVENT_END_DAY):
            await interaction.response.send_message(
                embed=note(
                    "The advent calendar is closed — it runs "
                    "December 1–25. Come back next December! 🎄",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        today_str = today.isoformat()
        data = load_data()
        entry = get_guild_data(data, interaction.guild_id)
        claims = get_user_claims(entry, interaction.user.id)
        if today_str in claims:
            await interaction.response.send_message(
                embed=note(
                    f"You've already opened today's door "
                    f"(December {today.day}) — come back tomorrow for "
                    "the next one! 🎄"
                ),
                ephemeral=True,
            )
            return
        reward = advent_reward(today)
        claims[today_str] = reward
        save_data(data)
        levels = load_levels()
        user = get_user(levels, interaction.user.id)
        user["currency"] += reward
        save_levels(levels)
        if today.day == 25:
            title = "🎄 Merry Christmas!"
            description = (
                f"{interaction.user.mention} opened the final door — "
                f"**December 25**!\n"
                f"**+{reward}** {CURRENCY_EMOJI} {CURRENCY_NAME} "
                f"(Christmas Day bonus!)\n"
                f"Balance: **{user['currency']}**."
            )
        else:
            title = f"🎄 Advent — December {today.day}"
            description = (
                f"{interaction.user.mention} opened today's door — "
                f"**December {today.day}**!\n"
                f"**+{reward}** {CURRENCY_EMOJI} {CURRENCY_NAME}\n"
                f"Balance: **{user['currency']}**."
            )
        await interaction.response.send_message(
            embed=discord.Embed(
                title=title,
                description=description,
                color=EMBED_COLOR,
            ),
        )
