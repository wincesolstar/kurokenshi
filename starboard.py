"""Starboard.

Messages that collect enough ⭐ reactions get reposted to a starboard
channel as an embed (author, content, jump link, first image if any,
star count). The embed's star count is kept up to date as reactions
change, and the post is removed if the count drops below the threshold.

Setup: /starboardsetup (Manage Channels) picks the channel and the
star threshold (default 3).

Data: starboard.json ({channel_id, threshold, posted}).
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
STARBOARD_FILE = os.path.join(DATA_DIR, "starboard.json")

STAR = "\U00002B50"  # ⭐
DEFAULT_THRESHOLD = 1


def load_config():
    try:
        with open(STARBOARD_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"channel_id": None, "threshold": DEFAULT_THRESHOLD, "posted": {}}
    data.setdefault("channel_id", None)
    data.setdefault("threshold", DEFAULT_THRESHOLD)
    data.setdefault("posted", {})
    return data


def save_config(config):
    with open(STARBOARD_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f)


def note(text, color=0xFFD700):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def starboard_embed(message, star_count):
    """Embed for a starred message: author, content, jump link, image, count."""
    embed = discord.Embed(
        title=f"{STAR} {star_count}",
        description=message.content or "(no text — attachment only)",
        color=0xFFD700,
        timestamp=message.created_at,
    )
    embed.set_author(
        name=message.author.display_name,
        icon_url=message.author.display_avatar.url,
    )
    embed.add_field(
        name="Original message",
        value=f"[Jump to message]({message.jump_url}) in {message.channel.mention}",
        inline=False,
    )
    embed.set_footer(text=f"Message ID: {message.id}")
    for attachment in message.attachments:
        if attachment.content_type and attachment.content_type.startswith("image/"):
            embed.set_image(url=attachment.url)
            break
        if attachment.url.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")):
            embed.set_image(url=attachment.url)
            break
    return embed


def setup_starboard(bot):
    async def get_starboard_channel(config):
        channel_id = config.get("channel_id")
        if channel_id is None:
            return None
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find starboard channel: {e}")
                return None
        return channel

    async def sync_starboard(payload):
        """Re-check one message's star count and post/edit/delete as needed."""
        if str(payload.emoji) != STAR:
            return
        config = load_config()
        if config.get("channel_id") is None:
            return
        # Ignore reactions on messages already in the starboard channel.
        if payload.channel_id == config["channel_id"]:
            return
        # Ignore reactions from bots.
        reactor = bot.get_user(payload.user_id)
        if reactor is None:
            try:
                reactor = await bot.fetch_user(payload.user_id)
            except Exception:
                reactor = None
        if reactor is not None and reactor.bot:
            return

        channel = bot.get_channel(payload.channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(payload.channel_id)
            except Exception:
                return
        try:
            message = await channel.fetch_message(payload.message_id)
        except Exception:
            return
        # Ignore messages from bots.
        if message.author.bot:
            return

        star_count = 0
        for reaction in message.reactions:
            if str(reaction.emoji) == STAR:
                star_count = reaction.count
                break

        threshold = config.get("threshold", DEFAULT_THRESHOLD)
        posted = config.get("posted", {})
        starboard_id = posted.get(str(message.id))

        if star_count >= threshold:
            starboard_channel = await get_starboard_channel(config)
            if starboard_channel is None:
                return
            embed = starboard_embed(message, star_count)
            if starboard_id is not None:
                try:
                    starboard_message = await starboard_channel.fetch_message(
                        int(starboard_id)
                    )
                    await starboard_message.edit(embed=embed)
                    return
                except Exception:
                    # Starboard post is gone — fall through and post a fresh one.
                    posted.pop(str(message.id), None)
            try:
                starboard_message = await starboard_channel.send(embed=embed)
            except Exception as e:
                print(f"Couldn't post to starboard: {e}")
                return
            posted[str(message.id)] = starboard_message.id
            config["posted"] = posted
            save_config(config)
        elif starboard_id is not None:
            starboard_channel = await get_starboard_channel(config)
            if starboard_channel is not None:
                try:
                    starboard_message = await starboard_channel.fetch_message(
                        int(starboard_id)
                    )
                    await starboard_message.delete()
                except Exception:
                    pass
            posted.pop(str(message.id), None)
            config["posted"] = posted
            save_config(config)

    async def on_raw_reaction_add(payload):
        await sync_starboard(payload)

    async def on_raw_reaction_remove(payload):
        await sync_starboard(payload)

    bot.add_listener(on_raw_reaction_add, "on_raw_reaction_add")
    bot.add_listener(on_raw_reaction_remove, "on_raw_reaction_remove")

    @bot.tree.command(
        name="starboardsetup",
        description="Set the starboard channel and star threshold (staff)",
    )
    @app_commands.describe(
        channel="The channel starred messages get posted to",
        threshold="How many ⭐ reactions a message needs (default 3)",
    )
    async def starboardsetup(
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        threshold: int = DEFAULT_THRESHOLD,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Channels permission to set up the starboard.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if threshold < 1:
            await interaction.response.send_message(
                embed=note(
                    "The threshold needs to be at least 1.", color=0xED4245
                ),
                ephemeral=True,
            )
            return
        config = load_config()
        config["channel_id"] = channel.id
        config["threshold"] = threshold
        config.setdefault("posted", {})
        save_config(config)
        await interaction.response.send_message(
            embed=note(
                f"Starboard set up: messages with **{threshold}** or more "
                f"{STAR} reactions will be posted to {channel.mention}."
            ),
            ephemeral=True,
        )
