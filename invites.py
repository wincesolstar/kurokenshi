"""Invite tracking — who invited whom.

The bot keeps a copy of each server's invites. When someone joins, it
works out which invite's use count went up and credits the person who
made that invite.

Commands:
  /invites [user]       — how many people someone invited
  /inviteleaderboard    — top inviters

Needs the Manage Server permission so the bot can read the invite list.
Without it, joins can't be matched to an invite and nothing is tracked.
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
INVITES_FILE = os.path.join(DATA_DIR, "invites.json")


def _load():
    try:
        with open(INVITES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    return data


def _save(data):
    tmp = INVITES_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, INVITES_FILE)


def _guild_only():
    return discord.Embed(
        title="Use this in a server",
        description="This command only works in a server channel, not in DMs.",
        color=0x84A5BF,
    )


def setup_invites(bot):
    cache = {}  # guild_id -> {invite code: uses}, seeded on ready

    async def _refresh_cache(guild):
        try:
            invites = await guild.invites()
        except Exception:
            return {}
        return {inv.code: inv.uses for inv in invites}

    async def _on_ready():
        for guild in bot.guilds:
            cache[str(guild.id)] = await _refresh_cache(guild)

    bot.add_listener(_on_ready, "on_ready")

    async def _on_invite_create(invite):
        cache.setdefault(str(invite.guild.id), {})[invite.code] = invite.uses

    bot.add_listener(_on_invite_create, "on_invite_create")

    async def _on_invite_delete(invite):
        cache.get(str(invite.guild.id), {}).pop(invite.code, None)

    bot.add_listener(_on_invite_delete, "on_invite_delete")

    async def _on_member_join(member):
        guild = member.guild
        gid = str(guild.id)
        before = cache.get(gid, {})
        after = await _refresh_cache(guild)
        if not after:
            return
        # Find the invite whose use count went up the most.
        used_code = None
        best_gain = 0
        for code, uses in after.items():
            gain = uses - before.get(code, 0)
            if gain > best_gain:
                best_gain = gain
                used_code = code
        cache[gid] = after
        if not used_code:
            return
        try:
            invites = await guild.invites()
        except Exception:
            return
        inv = next((i for i in invites if i.code == used_code), None)
        # No inviter means a vanity URL or an invite the bot can't see.
        if inv is None or inv.inviter is None or inv.inviter.id == member.id:
            return
        data = _load()
        g = data.setdefault(gid, {"users": {}})
        u = g["users"].setdefault(
            str(inv.inviter.id), {"count": 0, "invited": []}
        )
        u["count"] += 1
        if member.id not in u["invited"]:
            u["invited"].append(member.id)
        _save(data)

    bot.add_listener(_on_member_join, "on_member_join")

    @bot.tree.command(
        name="invites", description="See how many people someone invited"
    )
    @app_commands.describe(user="Whose invites to check (default: you)")
    async def invites(
        interaction: discord.Interaction, user: discord.Member = None
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only(), ephemeral=True
            )
            return
        user = user or interaction.user
        data = _load()
        g = data.get(str(interaction.guild.id), {})
        u = g.get("users", {}).get(str(user.id), {"count": 0, "invited": []})
        count = u["count"]
        embed = discord.Embed(
            title=f"Invites — {user.display_name}",
            description=f"{user.mention} has invited **{count}** "
            f"{'person' if count == 1 else 'people'}.",
            color=0x84A5BF,
        )
        invited = u.get("invited", [])[:10]
        if invited:
            names = []
            for uid in invited:
                m = interaction.guild.get_member(uid)
                names.append(m.display_name if m else f"<@{uid}>")
            embed.add_field(name="Invited", value="\n".join(names), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(
        name="inviteleaderboard", description="Top inviters in this server"
    )
    async def inviteleaderboard(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only(), ephemeral=True
            )
            return
        data = _load()
        g = data.get(str(interaction.guild.id), {})
        users = g.get("users", {})
        ranked = sorted(
            users.items(), key=lambda kv: kv[1].get("count", 0), reverse=True
        )[:10]
        embed = discord.Embed(title="Top inviters", color=0x84A5BF)
        if not ranked:
            embed.description = "No invites tracked yet."
        else:
            for i, (user_id, u) in enumerate(ranked, start=1):
                embed.add_field(
                    name=f"{i}. <@{user_id}>",
                    value=f"{u.get('count', 0)} invites",
                    inline=False,
                )
        await interaction.response.send_message(embed=embed)
