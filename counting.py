"""Counting game module for kurokenshi.

/countsetup sets up a counting channel. Members then count up one at a
time, taking turns — the same person can't count twice in a row.
A wrong number (or the same person twice) breaks the run and counting
restarts at the start number.
"""

import json
import os

import discord
from discord import app_commands
from discord.ext import commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
DATA_FILE = os.path.join(DATA_DIR, "counting.json")


def _load():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return {}


def _save(data):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, DATA_FILE)


def _embed(title, description, colour=discord.Colour.blue()):
    return discord.Embed(title=title, description=description, colour=colour)


def setup_counting(bot):
    @app_commands.command(name="countsetup", description="Set up the counting game in a channel.")
    @app_commands.describe(
        channel="Channel for the counting game (defaults to this channel).",
        start="Number to start counting from (default 1).",
    )
    @app_commands.checks.has_permissions(manage_channels=True)
    async def countsetup(
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        start: int = 1,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_embed(
                    "Counting",
                    "This command can only be used in a server, not in DMs.",
                    discord.Colour.red(),
                ),
                ephemeral=True,
            )
            return

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(
                embed=_embed(
                    "Counting",
                    "Please pick a text channel for the counting game.",
                    discord.Colour.red(),
                ),
                ephemeral=True,
            )
            return

        data = _load()
        data[str(interaction.guild.id)] = {
            "channel_id": target.id,
            "start": start,
            "current": start - 1,
            "last_user_id": 0,
            "best": 0,
        }
        _save(data)

        await interaction.response.send_message(
            embed=_embed(
                "Counting set up",
                f"Counting starts in {target.mention} at **{start}**.\n"
                "Take turns — the same person can't count twice in a row.\n"
                "A wrong number breaks the run and counting restarts.",
                discord.Colour.green(),
            )
        )

    async def on_message(message: discord.Message):
        if message.author.bot:
            return
        if message.guild is None:
            return

        data = _load()
        cfg = data.get(str(message.guild.id))
        if not cfg:
            return
        if message.channel.id != cfg.get("channel_id"):
            return

        text = message.content.strip()
        try:
            number = int(text)
        except ValueError:
            # Not a number — ignore it, don't delete it.
            return

        current = cfg.get("current", cfg.get("start", 1) - 1)
        start = cfg.get("start", 1)
        last_user_id = cfg.get("last_user_id", 0)
        best = cfg.get("best", 0)

        if number == current + 1 and message.author.id != last_user_id:
            cfg["current"] = number
            cfg["last_user_id"] = message.author.id
            new_best = False
            if number > best:
                cfg["best"] = number
                new_best = True
            data[str(message.guild.id)] = cfg
            _save(data)
            try:
                await message.add_reaction("✅")
            except discord.HTTPException:
                pass
            if new_best:
                await message.channel.send(
                    embed=_embed(
                        "🎉 New best streak!",
                        f"{message.author.mention} reached **{number}** — "
                        "a new best for this server!",
                        discord.Colour.gold(),
                    )
                )
            return

        # Wrong number, or same person twice in a row.
        if message.author.id == last_user_id and number == current + 1:
            reason = "counted twice in a row"
        else:
            reason = f"counted **{number}** instead of **{current + 1}**"

        cfg["current"] = start - 1
        cfg["last_user_id"] = 0
        data[str(message.guild.id)] = cfg
        _save(data)
        try:
            await message.add_reaction("❌")
        except discord.HTTPException:
            pass
        await message.channel.send(
            embed=_embed(
                "Counting broken!",
                f"{message.author.mention} {reason} — counting restarts at **{start}**.",
                discord.Colour.red(),
            )
        )

    bot.add_listener(on_message, "on_message")
    bot.tree.add_command(countsetup)
