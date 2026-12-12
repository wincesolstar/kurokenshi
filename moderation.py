"""Moderation commands (Wick-style).

/kick, /ban, /hackban, /unban, /timeout, /untimeout, /warn, /warnings.
All replies are embeds. Kicks, bans and timeouts try to DM the member
first with the reason. Actions are also logged to the log channel
when one is set (bans/unbans appear there twice over via the modlog
module — once from here, once from the ban listener — so this module
only logs kick, timeout, untimeout and warn).

Hackban bans someone by their user ID even if they aren't in the
server — handy for banning raiders before they join.
"""

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
WARNS_FILE = os.path.join(DATA_DIR, "warnings.json")

MAX_TIMEOUT = timedelta(days=28)
DURATION_RE = re.compile(r"^(\d+)([smhdw])$")
UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def load_warns():
    try:
        with open(WARNS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_warns(warns):
    with open(WARNS_FILE, "w", encoding="utf-8") as f:
        json.dump(warns, f)


def parse_duration(text):
    """'10m', '1h', '1d', '1w' -> timedelta, or None if it doesn't parse."""
    match = DURATION_RE.match((text or "").strip().lower())
    if not match:
        return None
    total = timedelta(seconds=int(match.group(1)) * UNIT_SECONDS[match.group(2)])
    if total <= timedelta(0) or total > MAX_TIMEOUT:
        return None
    return total


def note(text, color=0x5865F2):
    """A small embed for short replies."""
    return discord.Embed(description=text, color=color)


def setup_moderation(bot, log_channel_id=0):
    async def log(embed):
        if not log_channel_id:
            return
        channel = bot.get_channel(log_channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(log_channel_id)
            except Exception:
                return
        try:
            await channel.send(embed=embed)
        except Exception:
            pass

    def action_embed(title, target_display, moderator, reason, color):
        embed = discord.Embed(
            title=title, color=color, timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="User", value=target_display, inline=False)
        embed.add_field(
            name="Moderator",
            value=f"{moderator} ({moderator.id})",
            inline=False,
        )
        embed.add_field(
            name="Reason", value=reason or "No reason given", inline=False
        )
        return embed

    def member_display(member):
        return f"{member} ({member.id})"

    async def dm_user(target, action, reason, guild_name):
        try:
            await target.send(
                embed=discord.Embed(
                    title=f"You were {action} in {guild_name}",
                    description=f"Reason: {reason or 'No reason given'}",
                    color=0xED4245,
                )
            )
        except Exception:
            pass

    async def deny(interaction, text):
        await interaction.response.send_message(
            embed=note(text, color=0xED4245), ephemeral=True
        )

    def check(interaction, target):
        """Returns an error string, or None if the invoker may act."""
        if interaction.guild is None:
            return "Use this in a server."
        if target.id == interaction.user.id:
            return "You can't moderate yourself."
        if interaction.guild.me is not None and target.id == interaction.guild.me.id:
            return "I can't moderate myself."
        if (
            interaction.user.id != interaction.guild.owner_id
            and isinstance(target, discord.Member)
            and target.top_role >= interaction.user.top_role
        ):
            return "That member's role is higher than or equal to yours."
        return None

    def need_permission(interaction, perm, label):
        if not getattr(interaction.user.guild_permissions, perm, False):
            return f"You need the {label} permission to use this."
        return None

    @bot.tree.command(name="kick", description="Kick a member from the server")
    @app_commands.describe(member="The member to kick", reason="Why they're being kicked")
    async def kick(interaction: discord.Interaction, member: discord.Member, reason: str = ""):
        err = need_permission(interaction, "kick_members", "Kick Members") or check(
            interaction, member
        )
        if err:
            await deny(interaction, err)
            return
        await dm_user(member, "kicked", reason, interaction.guild.name)
        try:
            await member.kick(reason=reason or None)
        except discord.Forbidden:
            await deny(
                interaction,
                "I can't kick them — my role needs to be higher than theirs.",
            )
            return
        embed = action_embed(
            "Member kicked", member_display(member), interaction.user, reason, 0xED4245
        )
        await interaction.response.send_message(embed=embed)
        await log(embed)

    @bot.tree.command(name="ban", description="Ban a member from the server")
    @app_commands.describe(
        member="The member to ban",
        reason="Why they're being banned",
        delete_days="Delete their messages from the last N days (0–7)",
    )
    async def ban(
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = "",
        delete_days: int = 0,
    ):
        err = need_permission(interaction, "ban_members", "Ban Members") or check(
            interaction, member
        )
        if err:
            await deny(interaction, err)
            return
        delete_days = max(0, min(7, delete_days))
        await dm_user(member, "banned", reason, interaction.guild.name)
        try:
            await member.ban(reason=reason or None, delete_message_days=delete_days)
        except discord.Forbidden:
            await deny(
                interaction,
                "I can't ban them — my role needs to be higher than theirs.",
            )
            return
        embed = action_embed(
            "Member banned", member_display(member), interaction.user, reason, 0xED4245
        )
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(
        name="hackban",
        description="Ban someone by user ID, even if they aren't in the server",
    )
    @app_commands.describe(user_id="The user's ID (right-click them → Copy User ID)", reason="Why they're being banned")
    async def hackban(interaction: discord.Interaction, user_id: str, reason: str = ""):
        err = need_permission(interaction, "ban_members", "Ban Members")
        if err:
            await deny(interaction, err)
            return
        if not user_id.strip().isdigit():
            await deny(interaction, "That doesn't look like a user ID — it's just numbers.")
            return
        target_id = int(user_id.strip())
        if target_id == interaction.user.id:
            await deny(interaction, "You can't ban yourself.")
            return
        if interaction.guild.me is not None and target_id == interaction.guild.me.id:
            await deny(interaction, "I can't ban myself.")
            return
        try:
            await interaction.guild.ban(
                discord.Object(id=target_id), reason=reason or None
            )
        except discord.NotFound:
            await deny(interaction, "No user with that ID exists.")
            return
        except discord.Forbidden:
            await deny(interaction, "I don't have permission to ban.")
            return
        embed = action_embed(
            "User hackbanned",
            f"<@{target_id}> ({target_id})",
            interaction.user,
            reason,
            0xED4245,
        )
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="unban", description="Unban someone by user ID")
    @app_commands.describe(user_id="The user's ID", reason="Why they're being unbanned")
    async def unban(interaction: discord.Interaction, user_id: str, reason: str = ""):
        err = need_permission(interaction, "ban_members", "Ban Members")
        if err:
            await deny(interaction, err)
            return
        if not user_id.strip().isdigit():
            await deny(interaction, "That doesn't look like a user ID — it's just numbers.")
            return
        target_id = int(user_id.strip())
        try:
            await interaction.guild.unban(
                discord.Object(id=target_id), reason=reason or None
            )
        except discord.NotFound:
            await deny(interaction, "That user isn't banned.")
            return
        except discord.Forbidden:
            await deny(interaction, "I don't have permission to unban.")
            return
        embed = discord.Embed(
            title="User unbanned", color=0x57F287, timestamp=discord.utils.utcnow()
        )
        embed.add_field(name="User", value=f"<@{target_id}> ({target_id})", inline=False)
        embed.add_field(
            name="Moderator",
            value=f"{interaction.user} ({interaction.user.id})",
            inline=False,
        )
        embed.add_field(name="Reason", value=reason or "No reason given", inline=False)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="timeout", description="Timeout a member (mute them for a while)")
    @app_commands.describe(
        member="The member to timeout",
        duration="How long — e.g. 10m, 1h, 1d (max 28d)",
        reason="Why they're being timed out",
    )
    async def timeout(
        interaction: discord.Interaction,
        member: discord.Member,
        duration: str,
        reason: str = "",
    ):
        err = need_permission(
            interaction, "moderate_members", "Timeout Members"
        ) or check(interaction, member)
        if err:
            await deny(interaction, err)
            return
        length = parse_duration(duration)
        if length is None:
            await deny(
                interaction,
                "That duration doesn't work — use something like 10m, 1h or 1d (max 28d).",
            )
            return
        await dm_user(
            member,
            f"timed out for {duration}",
            reason,
            interaction.guild.name,
        )
        try:
            await member.timeout(length, reason=reason or None)
        except discord.Forbidden:
            await deny(
                interaction,
                "I can't timeout them — my role needs to be higher than theirs.",
            )
            return
        embed = action_embed(
            f"Member timed out ({duration})",
            member_display(member),
            interaction.user,
            reason,
            0xFEE75C,
        )
        await interaction.response.send_message(embed=embed)
        await log(embed)

    @bot.tree.command(name="untimeout", description="Remove a member's timeout")
    @app_commands.describe(member="The member to untimeout", reason="Why the timeout is being removed")
    async def untimeout(
        interaction: discord.Interaction, member: discord.Member, reason: str = ""
    ):
        err = need_permission(
            interaction, "moderate_members", "Timeout Members"
        ) or check(interaction, member)
        if err:
            await deny(interaction, err)
            return
        try:
            await member.timeout(None)
        except discord.Forbidden:
            await deny(interaction, "I don't have permission to do that.")
            return
        embed = action_embed(
            "Timeout removed", member_display(member), interaction.user, reason, 0x57F287
        )
        await interaction.response.send_message(embed=embed)
        await log(embed)

    @bot.tree.command(name="warn", description="Warn a member")
    @app_commands.describe(member="The member to warn", reason="What the warning is for")
    async def warn(interaction: discord.Interaction, member: discord.Member, reason: str):
        err = need_permission(interaction, "kick_members", "Kick Members") or check(
            interaction, member
        )
        if err:
            await deny(interaction, err)
            return
        warns = load_warns()
        entries = warns.setdefault(str(member.id), [])
        entries.append(
            {
                "reason": reason,
                "by": interaction.user.id,
                "at": int(time.time()),
            }
        )
        save_warns(warns)
        await dm_user(member, "warned", reason, interaction.guild.name)
        embed = action_embed(
            f"Member warned (warning #{len(entries)})",
            member_display(member),
            interaction.user,
            reason,
            0xFEE75C,
        )
        await interaction.response.send_message(embed=embed)
        await log(embed)

    @bot.tree.command(name="warnings", description="List a member's warnings")
    @app_commands.describe(member="The member to check")
    async def warnings(interaction: discord.Interaction, member: discord.Member):
        err = need_permission(interaction, "kick_members", "Kick Members")
        if err:
            await deny(interaction, err)
            return
        entries = load_warns().get(str(member.id), [])
        if not entries:
            await interaction.response.send_message(
                embed=note(f"{member} has no warnings."), ephemeral=True
            )
            return
        embed = discord.Embed(
            title=f"Warnings for {member} ({len(entries)})", color=0xFEE75C
        )
        for i, entry in enumerate(entries[-10:], start=max(1, len(entries) - 9)):
            when = discord.utils.format_dt(
                datetime.fromtimestamp(entry["at"], tz=timezone.utc), "R"
            )
            embed.add_field(
                name=f"#{i} — {when}",
                value=f"{entry['reason']}\nby <@{entry['by']}>",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)
