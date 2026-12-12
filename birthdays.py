"""Birthdays.

/birthdayset saves your birthday (day + month) for this server.
/birthdayremove removes it.
/birthdays lists birthdays in the next 30 days, soonest first.
/birthdaysetup (needs Manage Channels) picks the channel birthday
announcements go in.

An hourly loop checks whether today is anyone's birthday and, if it
hasn't already announced today, posts a "Happy birthday @user!" embed
in the birthday channel (the member is mentioned in the message
content so they get pinged). Members who left the server are skipped.

Data: birthdays.json
  {guild_id: {"birthdays": {user_id: {"day": int, "month": int}},
              "channel_id": int | null,
              "last_announced": "YYYY-MM-DD" | null}}

Feb 29 birthdays are celebrated on Feb 28 in non-leap years.
"""

import calendar
import json
import os
import tempfile
from datetime import date, timedelta

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
BIRTHDAYS_FILE = os.path.join(DATA_DIR, "birthdays.json")

DAYS_IN_MONTH = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
EMBED_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_data():
    try:
        with open(BIRTHDAYS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    """Atomic write: temp file in the same directory + os.replace."""
    directory = os.path.dirname(os.path.abspath(BIRTHDAYS_FILE))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".birthdays-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, BIRTHDAYS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_guild_data(data, guild_id):
    entry = data.setdefault(str(guild_id), {})
    entry.setdefault("birthdays", {})
    entry.setdefault("channel_id", None)
    entry.setdefault("last_announced", None)
    return entry


def valid_date(day, month):
    """True if day/month is a real calendar date (Feb max 29)."""
    return (
        isinstance(day, int)
        and isinstance(month, int)
        and 1 <= month <= 12
        and 1 <= day <= DAYS_IN_MONTH[month - 1]
    )


def format_birthday(day, month):
    return f"{day} {MONTH_NAMES[month - 1]}"


def birthday_date(year, day, month):
    """The date of this birthday in `year`; Feb 29 falls on Feb 28 in
    non-leap years."""
    if month == 2 and day == 29 and not calendar.isleap(year):
        return date(year, 2, 28)
    return date(year, month, day)


def is_birthday_today(day, month, today):
    return birthday_date(today.year, day, month) == today


def next_birthday(day, month, today):
    """Date of the next occurrence of this birthday, on or after today."""
    candidate = birthday_date(today.year, day, month)
    if candidate < today:
        candidate = birthday_date(today.year + 1, day, month)
    return candidate


def setup_birthdays(bot):
    @tasks.loop(hours=1)
    async def birthday_loop():
        today = date.today()
        today_str = today.isoformat()
        data = load_data()
        changed = False
        for guild_id_str, entry in data.items():
            channel_id = entry.get("channel_id")
            if not channel_id:
                continue
            if entry.get("last_announced") == today_str:
                continue
            guild = bot.get_guild(int(guild_id_str))
            if guild is None:
                continue
            channel = guild.get_channel(channel_id)
            if channel is None:
                continue
            todays = []
            for user_id_str, bday in entry.get("birthdays", {}).items():
                try:
                    day, month = int(bday["day"]), int(bday["month"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not is_birthday_today(day, month, today):
                    continue
                member = guild.get_member(int(user_id_str))
                if member is None or member.bot:
                    continue  # skip members who left the server
                todays.append(member)
            if not todays:
                continue
            for member in todays:
                try:
                    await channel.send(
                        content=member.mention,
                        embed=discord.Embed(
                            title="🎂 Happy birthday!",
                            description=(
                                f"Happy birthday {member.mention}! "
                                "Hope you have a wonderful day! 🎉"
                            ),
                            color=EMBED_COLOR,
                        ),
                    )
                except Exception:
                    pass
            entry["last_announced"] = today_str
            changed = True
        if changed:
            save_data(data)

    # Start the loop once the bot is ready: setup_birthdays() is called
    # at module level (no event loop running yet), so the loop can't be
    # started here. The is_running() guard covers on_ready re-firing
    # after a reconnect.
    async def _start_loop():
        if not birthday_loop.is_running():
            birthday_loop.start()

    bot.add_listener(_start_loop, "on_ready")

    @bot.tree.command(name="birthdayset", description="Save your birthday for this server")
    @app_commands.describe(
        day="Day of the month (1–31)",
        month="Month (1–12)",
    )
    async def birthdayset(interaction: discord.Interaction, day: int, month: int):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not valid_date(day, month):
            await interaction.response.send_message(
                embed=note(
                    "That date doesn't look right — check the day and "
                    "month (e.g. February has at most 29 days).",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        entry = get_guild_data(data, interaction.guild_id)
        entry["birthdays"][str(interaction.user.id)] = {"day": day, "month": month}
        save_data(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="🎂 Birthday saved",
                description=(
                    f"Got it, {interaction.user.mention} — your birthday "
                    f"is saved as **{format_birthday(day, month)}**."
                ),
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="birthdayremove", description="Remove your saved birthday")
    async def birthdayremove(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        data = load_data()
        entry = get_guild_data(data, interaction.guild_id)
        if str(interaction.user.id) not in entry["birthdays"]:
            await interaction.response.send_message(
                embed=note(
                    "You don't have a birthday saved in this server.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        del entry["birthdays"][str(interaction.user.id)]
        save_data(data)
        await interaction.response.send_message(
            embed=note("Your birthday has been removed."),
            ephemeral=True,
        )

    @bot.tree.command(name="birthdays", description="Birthdays coming up in the next 30 days")
    async def birthdays(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        today = date.today()
        horizon = today + timedelta(days=30)
        data = load_data()
        entry = get_guild_data(data, interaction.guild_id)
        upcoming = []
        for user_id_str, bday in entry.get("birthdays", {}).items():
            try:
                day, month = int(bday["day"]), int(bday["month"])
            except (KeyError, TypeError, ValueError):
                continue
            nxt = next_birthday(day, month, today)
            if nxt <= horizon:
                upcoming.append((nxt, int(user_id_str), day, month))
        upcoming.sort()
        embed = discord.Embed(title="🎂 Upcoming birthdays", color=EMBED_COLOR)
        if not upcoming:
            embed.description = "No birthdays in the next 30 days."
        else:
            lines = []
            for nxt, user_id, day, month in upcoming:
                member = interaction.guild.get_member(user_id)
                name = member.mention if member is not None else f"<@{user_id}>"
                if nxt == today:
                    when = "Today!"
                elif nxt == today + timedelta(days=1):
                    when = "Tomorrow"
                else:
                    when = f"in {(nxt - today).days} days"
                lines.append(f"**{format_birthday(day, month)}** — {name} ({when})")
            embed.description = "\n".join(lines)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="birthdaysetup", description="Set the channel for birthday announcements")
    @app_commands.describe(channel="The channel birthday messages go in")
    async def birthdaysetup(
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
                f"Birthday announcements will go in {channel.mention}. 🎂"
            ),
            ephemeral=True,
        )
