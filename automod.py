"""Auto-mod: banned words + spam protection.

- /badwordadd, /badwordremove, /badwordlist manage the banned-word list
  (staff only — needs Manage Messages).
- Any message containing a banned word (case-insensitive, whole-word
  match) is deleted, the sender gets a short warning that disappears
  after 10 seconds, and the incident is logged.
- Spam: 5+ messages within 5 seconds gets the newest message deleted
  and the sender timed out for 5 minutes, and the incident is logged.

Bots, DMs, and members with Manage Messages are ignored by the listener.

Data: automod.json ({bad_words: [...]}).
"""

import json
import os
import re
import time
from collections import deque
from datetime import timedelta

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
AUTOMOD_FILE = os.path.join(DATA_DIR, "automod.json")

SPAM_WINDOW = 5  # seconds
SPAM_THRESHOLD = 5  # messages within the window
SPAM_TIMEOUT = timedelta(minutes=5)
WARNING_DELETE_AFTER = 10  # seconds
SNIPPET_MAX = 200  # characters of message content shown in the log


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_data():
    try:
        with open(AUTOMOD_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"bad_words": []}
    if not isinstance(data, dict):
        return {"bad_words": []}
    words = data.get("bad_words", [])
    if not isinstance(words, list):
        words = []
    return {"bad_words": [str(w) for w in words]}


def save_data(data):
    with open(AUTOMOD_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def find_bad_word(content, bad_words):
    """Return the first banned word found as a whole word (case-insensitive)."""
    for word in bad_words:
        pattern = r"(?<!\w)" + re.escape(word) + r"(?!\w)"
        if re.search(pattern, content, re.IGNORECASE):
            return word
    return None


def snippet(content):
    text = content or "(no text — attachment only)"
    if len(text) > SNIPPET_MAX:
        return text[:SNIPPET_MAX] + "…"
    return text


def setup_automod(bot, log_channel_id=0):
    recent_messages = {}  # user_id -> deque of message timestamps
    timed_out_until = {}  # user_id -> timestamp when the spam timeout ends

    async def get_log_channel():
        if not log_channel_id:
            return None
        channel = bot.get_channel(log_channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(log_channel_id)
            except Exception as e:
                print(f"Couldn't find automod log channel: {e}")
                return None
        return channel

    async def log_embed(embed):
        channel = await get_log_channel()
        if channel is None:
            return
        try:
            await channel.send(embed=embed)
        except Exception as e:
            print(f"Couldn't send automod log: {e}")

    async def on_message(message):
        if message.author.bot or message.guild is None:
            return
        if message.author.guild_permissions.manage_messages:
            return

        # (a) Banned words — whole-word, case-insensitive.
        bad_word = find_bad_word(message.content, load_data()["bad_words"])
        if bad_word is not None:
            try:
                await message.delete()
            except discord.Forbidden:
                print("Couldn't delete message with banned word — missing Manage Messages.")
                return
            except Exception as e:
                print(f"Couldn't delete message with banned word: {e}")
                return
            try:
                await message.channel.send(
                    embed=note(
                        f"{message.author.mention}, that word isn't allowed here.",
                        color=0xED4245,
                    ),
                    delete_after=WARNING_DELETE_AFTER,
                )
            except Exception:
                pass
            embed = discord.Embed(
                title="Banned word used",
                color=0xED4245,
            )
            embed.add_field(name="User", value=f"{message.author.mention} ({message.author.id})", inline=False)
            embed.add_field(name="Channel", value=message.channel.mention, inline=False)
            embed.add_field(name="Word matched", value=bad_word, inline=False)
            embed.add_field(name="Message", value=snippet(message.content), inline=False)
            await log_embed(embed)
            return

        # (b) Spam — 5+ messages within 5 seconds.
        now = time.time()
        times = recent_messages.setdefault(message.author.id, deque())
        times.append(now)
        while times and now - times[0] > SPAM_WINDOW:
            times.popleft()
        if len(times) >= SPAM_THRESHOLD:
            if timed_out_until.get(message.author.id, 0) > now:
                return  # already timed out for this burst
            timed_out_until[message.author.id] = now + SPAM_TIMEOUT.total_seconds()
            times.clear()
            try:
                await message.delete()
            except Exception as e:
                print(f"Couldn't delete spam message: {e}")
            try:
                await message.author.timeout(SPAM_TIMEOUT, reason="Spam: 5+ messages in 5 seconds")
            except discord.Forbidden:
                print("Couldn't time out spammer — missing Moderate Members permission.")
                return
            except Exception as e:
                print(f"Couldn't time out spammer: {e}")
                return
            embed = discord.Embed(
                title="Spam detected",
                description=(
                    f"{message.author.mention} sent {SPAM_THRESHOLD}+ messages "
                    f"within {SPAM_WINDOW} seconds and was timed out for 5 minutes."
                ),
                color=0xED4245,
            )
            embed.add_field(name="User", value=f"{message.author.mention} ({message.author.id})", inline=False)
            embed.add_field(name="Channel", value=message.channel.mention, inline=False)
            embed.add_field(name="Message", value=snippet(message.content), inline=False)
            await log_embed(embed)

    # add_listener, NOT @bot.event — other modules already use on_message.
    bot.add_listener(on_message, "on_message")

    async def require_staff(interaction):
        """Guild-only + Manage Messages check. Returns True if allowed."""
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return False
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Messages permission to manage banned words.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return False
        return True

    @bot.tree.command(name="badwordadd", description="Add a word to the banned-word list (staff)")
    @app_commands.describe(word="The word to ban")
    async def badwordadd(interaction: discord.Interaction, word: str):
        if not await require_staff(interaction):
            return
        word = word.strip().lower()
        if not word:
            await interaction.response.send_message(
                embed=note("Give me a word to ban.", color=0xED4245),
                ephemeral=True,
            )
            return
        data = load_data()
        if word in data["bad_words"]:
            await interaction.response.send_message(
                embed=note(f"`{word}` is already on the banned-word list."),
                ephemeral=True,
            )
            return
        data["bad_words"].append(word)
        save_data(data)
        await interaction.response.send_message(
            embed=note(f"Added `{word}` to the banned-word list."),
            ephemeral=True,
        )

    @bot.tree.command(name="badwordremove", description="Remove a word from the banned-word list (staff)")
    @app_commands.describe(word="The word to unban")
    async def badwordremove(interaction: discord.Interaction, word: str):
        if not await require_staff(interaction):
            return
        word = word.strip().lower()
        data = load_data()
        if word not in data["bad_words"]:
            await interaction.response.send_message(
                embed=note(f"`{word}` isn't on the banned-word list."),
                ephemeral=True,
            )
            return
        data["bad_words"].remove(word)
        save_data(data)
        await interaction.response.send_message(
            embed=note(f"Removed `{word}` from the banned-word list."),
            ephemeral=True,
        )

    @bot.tree.command(name="badwordlist", description="Show the banned-word list (staff)")
    async def badwordlist(interaction: discord.Interaction):
        if not await require_staff(interaction):
            return
        words = load_data()["bad_words"]
        embed = discord.Embed(title="Banned words", color=0x84A5BF)
        if not words:
            embed.description = "The banned-word list is empty."
        else:
            embed.description = "\n".join(f"• `{word}`" for word in sorted(words))
        await interaction.response.send_message(embed=embed, ephemeral=True)
