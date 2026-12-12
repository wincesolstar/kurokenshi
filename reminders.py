"""Reminders.

Set a reminder with /remind and the bot pings you in the original
channel when it's due (or by DM if that channel is gone).
/reminders lists your pending reminders, /remindcancel removes one.

Data: reminders.json (one entry per reminder:
  id, user_id, channel_id, text, due_at as a unix timestamp).
"""

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
REMINDERS_FILE = os.path.join(DATA_DIR, "reminders.json")

MAX_DURATION = 30 * 24 * 60 * 60  # 30 days, in seconds
DURATION_RE = re.compile(r"^(\d+)([smhdw])$")
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def note(text, color=0x84A5BF):
    return discord.Embed(description=text, color=color)


def load_reminders():
    try:
        with open(REMINDERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_reminders(reminders):
    with open(REMINDERS_FILE, "w", encoding="utf-8") as f:
        json.dump(reminders, f)


def parse_duration(raw):
    """Parse "10m" / "1h" / "1d" into seconds, or None if invalid."""
    match = DURATION_RE.match(raw.strip())
    if match is None:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    if amount < 1:
        return None
    return amount * UNIT_SECONDS[unit]


def setup_reminders(bot):
    @tasks.loop(seconds=30)
    async def reminder_loop():
        now = int(time.time())
        reminders = load_reminders()
        due = [r for r in reminders if r["due_at"] <= now]
        if not due:
            return
        save_reminders([r for r in reminders if r["due_at"] > now])
        for reminder in due:
            embed = discord.Embed(
                title="⏰ Reminder",
                description=reminder["text"],
                color=0x84A5BF,
            )
            user = bot.get_user(reminder["user_id"])
            if user is None:
                try:
                    user = await bot.fetch_user(reminder["user_id"])
                except Exception:
                    user = None
            content = user.mention if user is not None else None
            sent = False
            channel = bot.get_channel(reminder["channel_id"])
            if channel is not None:
                try:
                    await channel.send(content=content, embed=embed)
                    sent = True
                except Exception:
                    sent = False
            if not sent and user is not None:
                try:
                    await user.send(embed=embed)
                except Exception:
                    print(
                        f"Couldn't deliver reminder {reminder['id']} "
                        f"to user {reminder['user_id']}."
                    )

    # Start the loop once the bot is ready: setup_reminders() is called at
    # module level (no event loop running yet), so the loop can't be
    # started here. The is_running() guard covers on_ready re-firing
    # after a reconnect.
    async def _start_loop():
        if not reminder_loop.is_running():
            reminder_loop.start()

    bot.add_listener(_start_loop, "on_ready")

    @bot.tree.command(name="remind", description="Set a reminder — e.g. /remind 10m feed Nikko")
    @app_commands.describe(
        duration="How long until the reminder (like 10m, 1h, 1d, max 30d)",
        text="What to remind you about",
    )
    async def remind(interaction: discord.Interaction, duration: str, text: str):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        seconds = parse_duration(duration)
        if seconds is None:
            await interaction.response.send_message(
                embed=note(
                    "That duration doesn't look right — use a number plus "
                    "s, m, h, d or w, like `10m` or `1h`.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if seconds > MAX_DURATION:
            await interaction.response.send_message(
                embed=note(
                    "Reminders can be at most 30 days away.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        reminder_id = uuid.uuid4().hex[:6]
        due_at = int(time.time()) + seconds
        reminders = load_reminders()
        while any(r["id"] == reminder_id for r in reminders):
            reminder_id = uuid.uuid4().hex[:6]
        reminders.append(
            {
                "id": reminder_id,
                "user_id": interaction.user.id,
                "channel_id": interaction.channel_id,
                "text": text,
                "due_at": due_at,
            }
        )
        save_reminders(reminders)
        due_dt = datetime.fromtimestamp(due_at, tz=timezone.utc)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="⏰ Reminder set",
                description=(
                    f"I'll remind you {discord.utils.format_dt(due_dt, 'R')} "
                    f"({discord.utils.format_dt(due_dt, 'f')}):\n\n{text}"
                ),
                color=0x84A5BF,
            ).set_footer(text=f"ID: {reminder_id} — cancel with /remindcancel"),
            ephemeral=True,
        )

    @bot.tree.command(name="reminders", description="List your pending reminders")
    async def reminders(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        mine = [
            r for r in load_reminders() if r["user_id"] == interaction.user.id
        ]
        mine.sort(key=lambda r: r["due_at"])
        embed = discord.Embed(title="⏰ Your reminders", color=0x84A5BF)
        if not mine:
            embed.description = "You have no pending reminders."
        for reminder in mine:
            due_dt = datetime.fromtimestamp(reminder["due_at"], tz=timezone.utc)
            embed.add_field(
                name=f"ID: {reminder['id']}",
                value=(
                    f"{discord.utils.format_dt(due_dt, 'R')} "
                    f"({discord.utils.format_dt(due_dt, 'f')})\n"
                    f"{reminder['text']}"
                ),
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="remindcancel", description="Cancel one of your reminders")
    @app_commands.describe(id="The short ID from /reminders")
    async def remindcancel(interaction: discord.Interaction, id: str):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        reminders = load_reminders()
        target = next(
            (
                r
                for r in reminders
                if r["id"] == id.strip().lower()
                and r["user_id"] == interaction.user.id
            ),
            None,
        )
        if target is None:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't find a reminder with that ID — check "
                    "your IDs with /reminders.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        save_reminders([r for r in reminders if r is not target])
        await interaction.response.send_message(
            embed=note(
                f"Cancelled reminder **{target['id']}**: {target['text']}"
            ),
            ephemeral=True,
        )
