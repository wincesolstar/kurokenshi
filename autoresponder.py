"""Autoresponder — like Mimu / Dolls / Fae.

Unlimited trigger → response pairs. When a message matches a trigger
the bot can reply with text, react with an emote (unicode or custom
emoji), or both.

Placeholders you can use in a response:
  {user}     — pings the person who sent the message
  {username} — their name, no ping
  {server}   — the server name
  {channel}  — the channel name

Match types: exact, contains, starts with, ends with.
"""

import json
import os
import re
import uuid

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
DATA_FILE = os.path.join(DATA_DIR, "autoresponder.json")

# One response per user per 5 seconds, so a trigger can't be spammed.
COOLDOWN_SECONDS = 5

MATCH_CHOICES = ["exact", "contains", "starts with", "ends with"]


def _load():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {"responders": []}
    data.setdefault("responders", [])
    return data


def _save(data):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, DATA_FILE)


def _new_id():
    return uuid.uuid4().hex[:6]


def _matches(match_type, trigger, content, case_sensitive):
    if not case_sensitive:
        trigger = trigger.lower()
        content = content.lower()
    if match_type == "exact":
        return content == trigger
    if match_type == "contains":
        return trigger in content
    if match_type == "starts with":
        return content.startswith(trigger)
    if match_type == "ends with":
        return content.endswith(trigger)
    return False


def _fill(text, message):
    return (
        text.replace("{user}", message.author.mention)
        .replace("{username}", message.author.display_name)
        .replace("{server}", message.guild.name if message.guild else "")
        .replace("{channel}", message.channel.name if hasattr(message.channel, "name") else "")
    )


def _summary(responder):
    bits = [f"`{responder['id']}`", f"**{responder['trigger']}**", responder["match"]]
    if responder.get("response"):
        preview = responder["response"][:60].replace("\n", " ")
        bits.append(f"→ {preview}")
    if responder.get("reaction"):
        bits.append(f"reacts {responder['reaction']}")
    if not responder.get("enabled", True):
        bits.append("*(off)*")
    return " ".join(bits)


def setup_autoresponder(bot):
    cooldowns = {}  # user_id -> last response time (seconds)

    @bot.tree.command(
        name="aradd", description="Add an autoresponder (staff)"
    )
    @app_commands.describe(
        trigger="The word or phrase to watch for",
        response="The reply to send (leave empty for reaction-only)",
        match="How the message has to match the trigger",
        reaction="An emote to react with, e.g. ❄️ or <:name:id>",
        delete_trigger="Delete the message that triggered it",
        case_sensitive="Match the trigger's capitalisation exactly",
    )
    @app_commands.choices(
        match=[app_commands.Choice(name=m, value=m) for m in MATCH_CHOICES]
    )
    async def aradd(
        interaction: discord.Interaction,
        trigger: str,
        response: str = None,
        match: str = "contains",
        reaction: str = None,
        delete_trigger: bool = False,
        case_sensitive: bool = False,
    ):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Messages permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        trigger = trigger.strip()
        if not trigger:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="The trigger can't be empty.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if response is not None and len(response) > 2000:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="The response is too long — keep it under 2000 characters.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if not response and not reaction:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Give it a response, a reaction, or both.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        data = _load()
        responder = {
            "id": _new_id(),
            "trigger": trigger,
            "response": response,
            "match": match,
            "reaction": reaction.strip() if reaction else None,
            "delete_trigger": delete_trigger,
            "case_sensitive": case_sensitive,
            "enabled": True,
        }
        data["responders"].append(responder)
        _save(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Autoresponder added",
                description=_summary(responder),
                color=0x57F287,
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="arlist", description="List all autoresponders (staff)")
    async def arlist(interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Messages permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        data = _load()
        responders = data["responders"]
        embed = discord.Embed(
            title=f"Autoresponders ({len(responders)})",
            color=0x84A5BF,
        )
        if not responders:
            embed.description = "None yet — use /aradd to make one."
        else:
            for responder in responders[:25]:
                embed.add_field(
                    name=responder["id"],
                    value=_summary(responder),
                    inline=False,
                )
            if len(responders) > 25:
                embed.set_footer(
                    text=f"Showing 25 of {len(responders)} — use /arremove with an ID to clean up."
                )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(
        name="arremove", description="Delete an autoresponder by its ID (staff)"
    )
    @app_commands.describe(id="The ID shown in /arlist")
    async def arremove(interaction: discord.Interaction, id: str):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Messages permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        data = _load()
        before = len(data["responders"])
        data["responders"] = [r for r in data["responders"] if r["id"] != id]
        if len(data["responders"]) == before:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"No autoresponder with ID `{id}`.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        _save(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"Autoresponder `{id}` deleted.",
                color=0x57F287,
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="aredit", description="Edit an autoresponder by its ID (staff)"
    )
    @app_commands.describe(
        id="The ID shown in /arlist",
        trigger="New trigger (leave empty to keep it)",
        response="New reply (leave empty to keep it)",
        match="New match type (leave empty to keep it)",
        reaction="New emote to react with (leave empty to keep it)",
    )
    @app_commands.choices(
        match=[app_commands.Choice(name=m, value=m) for m in MATCH_CHOICES]
    )
    async def aredit(
        interaction: discord.Interaction,
        id: str,
        trigger: str = None,
        response: str = None,
        match: str = None,
        reaction: str = None,
    ):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Messages permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        data = _load()
        responder = next((r for r in data["responders"] if r["id"] == id), None)
        if responder is None:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"No autoresponder with ID `{id}`.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if trigger is not None and trigger.strip():
            responder["trigger"] = trigger.strip()
        if response is not None and response.strip():
            if len(response) > 2000:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="The response is too long — keep it under 2000 characters.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return
            responder["response"] = response
        if match is not None:
            responder["match"] = match
        if reaction is not None and reaction.strip():
            responder["reaction"] = reaction.strip()
        _save(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Autoresponder updated",
                description=_summary(responder),
                color=0x57F287,
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="artoggle", description="Turn an autoresponder on or off by its ID (staff)"
    )
    @app_commands.describe(id="The ID shown in /arlist")
    async def artoggle(interaction: discord.Interaction, id: str):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Messages permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        data = _load()
        responder = next((r for r in data["responders"] if r["id"] == id), None)
        if responder is None:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"No autoresponder with ID `{id}`.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        responder["enabled"] = not responder.get("enabled", True)
        _save(data)
        state = "on" if responder["enabled"] else "off"
        await interaction.response.send_message(
            embed=discord.Embed(
                description=f"Autoresponder `{id}` is now **{state}**.",
                color=0x57F287 if responder["enabled"] else 0xFEE75C,
            ),
            ephemeral=True,
        )

    async def _on_message(message):
        if message.author.bot or message.guild is None:
            return
        if not message.content:
            return
        import time

        now = time.time()
        last = cooldowns.get(message.author.id, 0)
        if now - last < COOLDOWN_SECONDS:
            return
        data = _load()
        for responder in data["responders"]:
            if not responder.get("enabled", True):
                continue
            if _matches(
                responder["match"],
                responder["trigger"],
                message.content,
                responder.get("case_sensitive", False),
            ):
                if responder.get("reaction"):
                    try:
                        await message.add_reaction(responder["reaction"])
                    except Exception as e:
                        print(f"Autoresponder reaction failed: {e}")
                if responder.get("response"):
                    try:
                        await message.channel.send(_fill(responder["response"], message))
                    except Exception as e:
                        print(f"Autoresponder reply failed: {e}")
                if responder.get("delete_trigger"):
                    try:
                        await message.delete()
                    except Exception:
                        pass
                cooldowns[message.author.id] = now
                break  # first match only, so one message gets one reply

    bot.add_listener(_on_message, "on_message")
