"""Profile card.

/profile [user] shows a member's winter level, XP progress,
snowflakes, server rank, saved birthday and server join date in
one embed card.

Data is read-only: levels.json (via levels.py helpers) and
birthdays.json (read directly with json.load). No new data file.
"""

import json
import os

import discord
from discord import app_commands

from levels import (
    get_user,
    level_color,
    level_name,
    load_levels,
    xp_needed,
)

DATA_DIR = "/data" if os.path.isdir("/data") else "."
BIRTHDAYS_FILE = os.path.join(DATA_DIR, "birthdays.json")

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
EMBED_COLOR = 0x84A5BF


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_birthdays():
    """Read birthdays.json, tolerating a missing or corrupt file."""
    try:
        with open(BIRTHDAYS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def setup_profile(bot):
    @bot.tree.command(name="profile", description="Show your (or someone's) profile card")
    @app_commands.describe(member="Whose profile to show (default: you)")
    async def profile(interaction: discord.Interaction, member: discord.Member = None):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        member = member or interaction.user

        data = load_levels()
        user = get_user(data, member.id)
        level = user["level"]
        xp = user["xp"]
        needed = xp_needed(level)
        progress = xp / needed if needed else 0
        filled = int(progress * 10)
        bar = "█" * filled + "░" * (10 - filled)

        # Server rank by level then XP, counting only members still
        # in the server — same ranking as /leaderboard.
        rows = []
        for user_id, entry in data.items():
            guild_member = interaction.guild.get_member(int(user_id))
            if guild_member is None:
                continue
            rows.append((entry["level"], entry["xp"], guild_member))
        if not any(m.id == member.id for _, _, m in rows):
            rows.append((level, xp, member))
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        rank = next(
            i for i, (_, _, m) in enumerate(rows, start=1) if m.id == member.id
        )

        # Birthday, if one is saved for this server.
        birthday = None
        birthdays = load_birthdays()
        entry = birthdays.get(str(interaction.guild_id), {})
        saved = entry.get("birthdays", {}).get(str(member.id))
        if saved:
            try:
                day, month = int(saved["day"]), int(saved["month"])
                if 1 <= month <= 12 and 1 <= day <= 31:
                    birthday = f"{day} {MONTH_NAMES[month - 1]}"
            except (KeyError, TypeError, ValueError):
                birthday = None

        embed = discord.Embed(
            title=f"{member.display_name}'s profile",
            color=level_color(level),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(
            name="Level",
            value=f"**{level}** — {level_name(level)}",
            inline=True,
        )
        embed.add_field(
            name="Server rank",
            value=f"**#{rank}**",
            inline=True,
        )
        embed.add_field(
            name="Snowflakes",
            value=f"❄ **{user['currency']}**",
            inline=True,
        )
        embed.add_field(
            name="Progress",
            value=f"{bar}\n{xp} / {needed} XP",
            inline=False,
        )
        if birthday is not None:
            embed.add_field(
                name="Birthday",
                value=birthday,
                inline=True,
            )
        if member.joined_at is not None:
            embed.add_field(
                name="Joined server",
                value=discord.utils.format_dt(member.joined_at, "D"),
                inline=True,
            )
        await interaction.response.send_message(embed=embed)
