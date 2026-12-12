"""Boost thanks.

When a member starts boosting the server, posts a thank-you embed in
the boost channel, mentioning the member so they get pinged.

Setup: /boostsetup (Manage Channels) picks the boost channel.

Data: boosts.json ({channel_id}).

Detecting a boost this way needs the Server Members intent, which the
bot has (premium_since only updates with members intent).
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
BOOSTS_FILE = os.path.join(DATA_DIR, "boosts.json")

BOOST_COLOR = 0xF47FFF  # Nitro pink


def load_config():
    try:
        with open(BOOSTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"channel_id": None}
    data.setdefault("channel_id", None)
    return data


def save_config(config):
    """Atomic write: temp file + os.replace so a crash can't corrupt it."""
    tmp_path = BOOSTS_FILE + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(config, f)
    os.replace(tmp_path, BOOSTS_FILE)


def note(text, color=BOOST_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def setup_boosts(bot):
    async def on_member_update(before, after):
        # A new boost: premium_since goes from None to set. Ignore
        # boosts ending (set -> None) and boosts that were already
        # active (set -> set, e.g. a nickname change).
        if before.premium_since is not None:
            return
        if after.premium_since is None:
            return
        if after.bot:
            return

        config = load_config()
        channel_id = config.get("channel_id")
        if channel_id is None:
            return

        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find boost channel: {e}")
                return

        guild_name = after.guild.name if after.guild else "the server"
        embed = discord.Embed(
            title="Thank you for boosting!",
            description=(
                f"{after.mention} just boosted **{guild_name}** — "
                "thank you so much! Your support keeps Solstar Lodge "
                "going and unlocks extra perks for everyone."
            ),
            color=BOOST_COLOR,
            timestamp=after.premium_since,
        )
        embed.set_author(
            name=after.display_name,
            icon_url=after.display_avatar.url,
        )
        embed.set_footer(text="Solstar Lodge booster")
        try:
            # The mention is in the message content, not just the
            # embed, so the member actually gets pinged.
            await channel.send(content=after.mention, embed=embed)
        except Exception as e:
            print(f"Couldn't post boost thanks: {e}")

    bot.add_listener(on_member_update, "on_member_update")

    @bot.tree.command(
        name="boostsetup",
        description="Set the channel for boost thank-you messages (staff)",
    )
    @app_commands.describe(
        channel="The channel boost thank-you messages get posted to",
    )
    async def boostsetup(
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Channels permission to set up "
                    "boost thanks.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        config = load_config()
        config["channel_id"] = channel.id
        save_config(config)
        await interaction.response.send_message(
            embed=note(
                "Boost thanks set up: when someone boosts the server, "
                f"a thank-you message will be posted in {channel.mention}."
            ),
            ephemeral=True,
        )
