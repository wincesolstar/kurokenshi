"""AFK status.

/afk marks you away with an optional reason; /unafk clears it.
Sending any message also clears your AFK (the bot says welcome back).
If someone mentions an AFK member, the bot replies in-channel with
their reason and how long they've been away — at most once per AFK
member per 60 seconds, so a busy channel doesn't spam.

Data: afk.json {user_id: {"reason": str, "since": unix timestamp}}.
"""

import json
import os
import time
from datetime import datetime, timezone

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
AFK_FILE = os.path.join(DATA_DIR, "afk.json")

MENTION_COOLDOWN = 60  # seconds between AFK mention replies per AFK user
MAX_REASON_LENGTH = 200


def load_afk():
    try:
        with open(AFK_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_afk(data):
    with open(AFK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def afk_line(name, entry):
    """One-line AFK notice, e.g. 'Bethia is AFK: lunch (since 5 minutes ago)'."""
    since = discord.utils.format_dt(
        datetime.fromtimestamp(entry["since"], tz=timezone.utc), "R"
    )
    reason = (entry.get("reason") or "").strip()
    if reason:
        return f"{name} is AFK: {reason} (since {since})"
    return f"{name} is AFK (since {since})"


def setup_afk(bot):
    mention_cooldowns = {}  # afk user id -> last mention-reply time

    async def on_message(message):
        if message.author.bot or message.guild is None:
            return
        data = load_afk()
        now = time.time()
        changed = False

        # Mention replies: tell the author about AFK members they pinged.
        # Skip the author themselves; rate-limit to once per AFK user
        # per 60 seconds so a busy channel doesn't spam.
        notices = []
        for user in message.mentions:
            if user.id == message.author.id or user.bot:
                continue
            entry = data.get(str(user.id))
            if entry is None:
                continue
            if now - mention_cooldowns.get(user.id, 0) < MENTION_COOLDOWN:
                continue
            mention_cooldowns[user.id] = now
            notices.append(afk_line(user.display_name, entry))

        # Sending any message clears your own AFK.
        welcome_back = False
        if str(message.author.id) in data:
            del data[str(message.author.id)]
            changed = True
            welcome_back = True

        if changed:
            save_afk(data)

        for line in notices:
            try:
                await message.channel.send(embed=note(line))
            except Exception:
                pass
        if welcome_back:
            try:
                await message.channel.send(
                    embed=note(f"Welcome back, {message.author.mention}! You're no longer AFK.")
                )
            except Exception:
                pass

    bot.add_listener(on_message, "on_message")

    @bot.tree.command(name="afk", description="Mark yourself AFK with an optional reason")
    @app_commands.describe(reason="Why you're away (optional)")
    async def afk(interaction: discord.Interaction, reason: str = None):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        data = load_afk()
        already = str(interaction.user.id) in data
        entry = {
            "reason": (reason or "").strip()[:MAX_REASON_LENGTH],
            "since": int(time.time()),
        }
        data[str(interaction.user.id)] = entry
        save_afk(data)
        if already:
            text = f"Updated your AFK status — {afk_line(interaction.user.display_name, entry)}"
        else:
            text = f"You're now AFK — {afk_line(interaction.user.display_name, entry)}"
        await interaction.response.send_message(embed=note(text), ephemeral=True)

    @bot.tree.command(name="unafk", description="Clear your AFK status")
    async def unafk(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        data = load_afk()
        if str(interaction.user.id) not in data:
            await interaction.response.send_message(
                embed=note("You're not AFK."), ephemeral=True
            )
            return
        del data[str(interaction.user.id)]
        save_afk(data)
        await interaction.response.send_message(
            embed=note("Welcome back — you're no longer AFK."), ephemeral=True
        )
