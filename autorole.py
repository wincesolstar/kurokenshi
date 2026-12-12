"""Autoroles.

Roles given automatically when a member joins. Staff manage the
list with /autorole add, /autorole remove and /autorole list
(Manage Roles). Several roles can be set for human members; bots
get their own single role, set with /autorole bots, so a joining
bot never receives the member roles.

Note: autoroles are given the moment someone joins, before any
password verification. If the server uses /verify, keep the
verified role out of the autorole list or verification means
nothing.

Data: autorole.json {"roles": [role ids], "bot_role_id": id or null}
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
AUTOROLE_FILE = os.path.join(DATA_DIR, "autorole.json")
MAX_AUTOROLES = 10


def load_data():
    try:
        with open(AUTOROLE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("roles", [])
    data.setdefault("bot_role_id", None)
    return data


def save_data(data):
    with open(AUTOROLE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=0x84A5BF):
    return discord.Embed(description=text, color=color)


def error(text):
    return note(text, color=0xED4245)


def setup_autorole(bot):
    async def on_member_join(member):
        data = load_data()
        if member.bot:
            role_ids = [data["bot_role_id"]] if data["bot_role_id"] else []
        else:
            role_ids = data["roles"]
        roles = []
        for role_id in role_ids:
            role = member.guild.get_role(role_id)
            if role is not None and not role.managed and not role.is_default():
                roles.append(role)
        if not roles:
            return
        try:
            await member.add_roles(*roles, reason="Autorole on join")
        except discord.Forbidden:
            print(
                "Autorole: couldn't give roles to "
                f"{member} — my role needs to be above the autoroles."
            )
        except Exception as e:
            print(f"Autorole failed for {member}: {e}")

    bot.add_listener(on_member_join, "on_member_join")

    def staff_check(interaction):
        perms = getattr(interaction.user, "guild_permissions", None)
        return bool(perms and perms.manage_roles)

    def role_problem(interaction, role):
        """Why this role can't be an autorole, or None if it's fine."""
        if role.is_default():
            return "@everyone can't be an autorole — everyone already has it."
        if role.managed:
            return (
                f"{role.mention} is managed by an integration, so I "
                "can't hand it out."
            )
        me = interaction.guild.me
        if me is not None and role >= me.top_role:
            return (
                f"{role.mention} is above my own role, so I can't give "
                "it out. Move my role above it first."
            )
        return None

    group = app_commands.Group(
        name="autorole", description="Roles given automatically on join"
    )

    @group.command(name="add", description="Give a role automatically on join (staff)")
    @app_commands.describe(role="The role new members get when they join")
    async def autorole_add(interaction: discord.Interaction, role: discord.Role):
        if not staff_check(interaction):
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Roles permission to set autoroles."
                ),
                ephemeral=True,
            )
            return
        problem = role_problem(interaction, role)
        if problem:
            await interaction.response.send_message(
                embed=error(problem), ephemeral=True
            )
            return
        data = load_data()
        if role.id in data["roles"]:
            await interaction.response.send_message(
                embed=note(f"{role.mention} is already an autorole."),
                ephemeral=True,
            )
            return
        if len(data["roles"]) >= MAX_AUTOROLES:
            await interaction.response.send_message(
                embed=error(
                    f"You can have at most {MAX_AUTOROLES} autoroles. "
                    "Remove one first with /autorole remove."
                ),
                ephemeral=True,
            )
            return
        data["roles"].append(role.id)
        save_data(data)
        await interaction.response.send_message(
            embed=note(
                f"New members will now get {role.mention} when they join."
            ),
            ephemeral=True,
        )

    @group.command(
        name="remove", description="Stop giving a role on join (staff)"
    )
    @app_commands.describe(role="The autorole to remove")
    async def autorole_remove(
        interaction: discord.Interaction, role: discord.Role
    ):
        if not staff_check(interaction):
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Roles permission to set autoroles."
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        if role.id not in data["roles"]:
            await interaction.response.send_message(
                embed=note(f"{role.mention} isn't an autorole."),
                ephemeral=True,
            )
            return
        data["roles"].remove(role.id)
        save_data(data)
        await interaction.response.send_message(
            embed=note(
                f"New members will no longer get {role.mention} on join. "
                "Members who already have it keep it."
            ),
            ephemeral=True,
        )

    @group.command(name="list", description="See the current autoroles (staff)")
    async def autorole_list(interaction: discord.Interaction):
        if not staff_check(interaction):
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Roles permission to see autoroles."
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        if data["roles"]:
            human = "\n".join(f"• <@&{role_id}>" for role_id in data["roles"])
        else:
            human = "None set — add one with /autorole add."
        bot_role = (
            f"<@&{data['bot_role_id']}>"
            if data["bot_role_id"]
            else "None set — set one with /autorole bots."
        )
        await interaction.response.send_message(
            embed=note(
                f"**Given to new members on join:**\n{human}\n\n"
                f"**Given to bots on join:**\n{bot_role}"
            ),
            ephemeral=True,
        )

    @group.command(
        name="bots", description="Set the role bots get on join (staff)"
    )
    @app_commands.describe(
        role="The role joining bots get",
        clear="Remove the bot autorole",
    )
    async def autorole_bots(
        interaction: discord.Interaction,
        role: discord.Role = None,
        clear: bool = False,
    ):
        if not staff_check(interaction):
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Roles permission to set autoroles."
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        if clear:
            data["bot_role_id"] = None
            save_data(data)
            await interaction.response.send_message(
                embed=note("Bots won't get a role on join anymore."),
                ephemeral=True,
            )
            return
        if role is None:
            current = data["bot_role_id"]
            text = (
                f"Bots currently get <@&{current}> on join."
                if current
                else "Bots don't get a role on join right now."
            )
            await interaction.response.send_message(
                embed=note(text), ephemeral=True
            )
            return
        problem = role_problem(interaction, role)
        if problem:
            await interaction.response.send_message(
                embed=error(problem), ephemeral=True
            )
            return
        data["bot_role_id"] = role.id
        save_data(data)
        await interaction.response.send_message(
            embed=note(f"Bots will now get {role.mention} when they join."),
            ephemeral=True,
        )

    bot.tree.add_command(group)

