"""Sticky message.

/stickysetup posts a message in a channel and keeps it at the
bottom: every time someone sends a message in that channel, the bot
deletes the old sticky and re-posts it underneath. /stickyremove
takes it down.

The sticky text can include a saved embed's variable, like
{{rules}} — the sticky then posts that saved embed (looked up fresh
each time, so editing the saved embed updates the sticky). Any text
around the variable is posted above the embed. One variable per
sticky. Variables are set on saved embeds in /embeds.

Data: sticky.json {channel_id: {"text": str, "message_id": int}}.
"""

import json
import os
import re
import tempfile
import time

import discord
from discord import app_commands

from embedder import build_saved_message, find_saved_by_variable, list_variables

DATA_DIR = "/data" if os.path.isdir("/data") else "."
STICKY_FILE = os.path.join(DATA_DIR, "sticky.json")

MAX_TEXT_LENGTH = 2000
RESTICK_COOLDOWN = 3  # seconds between re-posts in the same channel


def load_stickies():
    try:
        with open(STICKY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_stickies(data):
    """Atomic write: temp file in the same directory, then os.replace."""
    fd, tmp_path = tempfile.mkstemp(
        dir=DATA_DIR, prefix="sticky-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, STICKY_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def error(text):
    return note(text, color=0xED4245)


VARIABLE_TOKEN_RE = re.compile(r"\{\{\s*([A-Za-z0-9_-]+)\s*\}\}")


def parse_sticky_text(text):
    """Split sticky text into (variable, content, error).

    variable is the saved-embed variable from a {{name}} token, or
    None for a plain-text sticky. content is the text with the token
    removed. error is set if more than one variable is used.
    """
    tokens = VARIABLE_TOKEN_RE.findall(text)
    if not tokens:
        return None, text, None
    if len({t.lower() for t in tokens}) > 1:
        return None, text, (
            "A sticky can only use one saved embed variable — "
            "keep just one {{...}} in the text."
        )
    variable = tokens[0].lower()
    content = VARIABLE_TOKEN_RE.sub("", text).strip()
    return variable, content, None


def build_sticky_payload(text):
    """Build (content, embeds, view) for a sticky, or None if empty.

    If the text names a saved embed variable, the current version of
    that embed is attached (buttons and menus included). If the
    variable's embed has been deleted since setup, the sticky falls
    back to just its text.
    """
    variable, content, _ = parse_sticky_text(text)
    embeds, view = [], None
    if variable:
        entry_id, entry = find_saved_by_variable(variable)
        if entry is not None:
            # Fixed uid: the same store entries are reused on every
            # re-post instead of piling up dead ones.
            embeds, view = build_saved_message(entry, f"sticky_{entry_id}")
    if not content and not embeds:
        return None
    return content or None, embeds, view


async def delete_sticky_message(channel, message_id):
    """Delete a sticky message; returns True if deleted, False if gone/failed."""
    try:
        message = await channel.fetch_message(int(message_id))
    except Exception:
        # Already deleted (or can't be fetched) — nothing to delete.
        return False
    try:
        await message.delete()
    except Exception as e:
        print(f"Couldn't delete sticky message {message_id}: {e}")
        return False
    return True


def setup_sticky(bot):
    last_restick = {}  # channel id -> unix time of last re-post

    async def on_message(message):
        # Ignore the bot's own messages (including the sticky itself).
        if bot.user is not None and message.author.id == bot.user.id:
            return
        if message.guild is None:
            return
        data = load_stickies()
        entry = data.get(str(message.channel.id))
        if entry is None:
            return
        now = time.time()
        if now - last_restick.get(message.channel.id, 0) < RESTICK_COOLDOWN:
            return
        try:
            text = entry.get("text", "")
            payload = build_sticky_payload(text)
            if payload is None:
                # Nothing to post (e.g. its saved embed was deleted) —
                # leave the current sticky where it is.
                return
            content, embeds, view = payload
            message_id = entry.get("message_id")
            if message_id is not None:
                await delete_sticky_message(message.channel, message_id)
            try:
                new_message = await message.channel.send(
                    content=content, embeds=embeds, view=view
                )
            except Exception as e:
                print(
                    f"Couldn't re-post sticky in channel "
                    f"{message.channel.id}: {e}"
                )
                return
            entry["message_id"] = new_message.id
            data[str(message.channel.id)] = entry
            save_stickies(data)
            last_restick[message.channel.id] = time.time()
        except Exception as e:
            print(f"Sticky listener failed in channel {message.channel.id}: {e}")

    bot.add_listener(on_message, "on_message")

    @bot.tree.command(
        name="stickysetup",
        description="Post a sticky message that stays at the bottom of a channel",
    )
    @app_commands.describe(
        channel="The channel for the sticky (defaults to this channel)",
        text="The sticky text — include {{variable}} to post a saved embed",
    )
    async def stickysetup(
        interaction: discord.Interaction,
        text: str,
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Messages permission to set up a sticky."
                ),
                ephemeral=True,
            )
            return
        if len(text) > MAX_TEXT_LENGTH:
            await interaction.response.send_message(
                embed=error(
                    f"That text is {len(text)} characters — "
                    f"a sticky can be at most {MAX_TEXT_LENGTH}."
                ),
                ephemeral=True,
            )
            return
        variable, _, parse_error = parse_sticky_text(text)
        if parse_error:
            await interaction.response.send_message(
                embed=error(parse_error), ephemeral=True
            )
            return
        if variable and find_saved_by_variable(variable)[1] is None:
            available = list_variables()
            if available:
                names = ", ".join("{{" + v + "}}" for v, _ in available)
                hint = f"Variables you can use: {names}."
            else:
                hint = (
                    "No saved embeds have a variable yet — set one in "
                    "/embeds with the Set variable button."
                )
            await interaction.response.send_message(
                embed=error(
                    "{{" + variable + "}} doesn't match a saved embed. " + hint
                ),
                ephemeral=True,
            )
            return
        target = channel or interaction.channel
        data = load_stickies()
        old = data.get(str(target.id))
        if old is not None and old.get("message_id") is not None:
            await delete_sticky_message(target, old["message_id"])
        payload = build_sticky_payload(text)
        if payload is None:
            await interaction.response.send_message(
                embed=error("There's nothing to post — the sticky is empty."),
                ephemeral=True,
            )
            return
        content, embeds, view = payload
        try:
            sticky_message = await target.send(
                content=content, embeds=embeds, view=view
            )
        except Exception as e:
            print(f"Couldn't post sticky in channel {target.id}: {e}")
            await interaction.response.send_message(
                embed=error(
                    f"I couldn't post the sticky in {target.mention} — "
                    "check I can send messages there."
                ),
                ephemeral=True,
            )
            return
        data[str(target.id)] = {
            "text": text,
            "message_id": sticky_message.id,
        }
        save_stickies(data)
        if variable:
            done = (
                f"Sticky set in {target.mention} with the "
                "{{" + variable + "}} embed — I'll keep it at the bottom."
            )
        else:
            done = f"Sticky set in {target.mention} — I'll keep it at the bottom."
        await interaction.response.send_message(
            embed=note(done),
            ephemeral=True,
        )

    @bot.tree.command(
        name="stickyremove", description="Remove the sticky message from a channel"
    )
    @app_commands.describe(
        channel="The channel to remove the sticky from (defaults to this channel)"
    )
    async def stickyremove(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Messages permission to remove a sticky."
                ),
                ephemeral=True,
            )
            return
        target = channel or interaction.channel
        data = load_stickies()
        entry = data.pop(str(target.id), None)
        if entry is None:
            await interaction.response.send_message(
                embed=error(f"There's no sticky in {target.mention}."),
                ephemeral=True,
            )
            return
        if entry.get("message_id") is not None:
            await delete_sticky_message(target, entry["message_id"])
        save_stickies(data)
        await interaction.response.send_message(
            embed=note(f"Sticky removed from {target.mention}."),
            ephemeral=True,
        )
