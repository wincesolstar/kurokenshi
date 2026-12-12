"""Reaction roles (select-menu role panel).

One role panel per server: staff add roles with /panelroleadd (and
remove them with /panelroleremove), members pick
from a select menu on the panel message to give/remove roles for
themselves. The panel is a persistent view, so it keeps working after
restarts.

Data: reactionroles.json {channel_id, message_id, roles: [{role_id, label}]}.
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
ROLES_FILE = os.path.join(DATA_DIR, "reactionroles.json")

MAX_ROLES = 25  # Discord allows 25 options per select menu

PANEL_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245


def load_panel():
    try:
        with open(ROLES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"channel_id": None, "message_id": None, "roles": []}
    data.setdefault("channel_id", None)
    data.setdefault("message_id", None)
    data.setdefault("roles", [])
    return data


def save_panel(data):
    with open(ROLES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=PANEL_COLOR):
    return discord.Embed(description=text, color=color)


def guild_only_embed():
    return note("Please use this command in a server channel.")


def panel_embed(guild, roles):
    """The panel message embed, listing the roles members can pick."""
    embed = discord.Embed(
        title="Pick your roles",
        description=(
            "Use the menu below to give yourself a role — or remove one "
            "you already have. You can pick more than one at a time."
        ),
        color=PANEL_COLOR,
    )
    if not roles:
        embed.description = (
            "No roles on the panel yet — staff can add some with /panelroleadd."
        )
        return embed
    for entry in roles:
        role = guild.get_role(entry["role_id"])
        if role is None:
            continue
        embed.add_field(
            name=entry["label"],
            value=role.mention,
            inline=False,
        )
    return embed


def setup_reactionroles(bot):
    class RoleSelect(discord.ui.Select):
        def __init__(self, roles):
            options = [
                discord.SelectOption(
                    label=entry["label"][:100],
                    value=str(entry["role_id"]),
                )
                for entry in roles[:MAX_ROLES]
            ]
            super().__init__(
                placeholder="Choose your roles…",
                min_values=1,
                max_values=len(options),
                options=options,
                custom_id="reactionroles_select",
            )

        async def callback(self, interaction):
            guild = interaction.guild
            if guild is None:
                await interaction.response.send_message(
                    embed=guild_only_embed(), ephemeral=True
                )
                return
            member = interaction.user
            given = []
            removed = []
            failed = []
            for value in self.values:
                role = guild.get_role(int(value))
                if role is None:
                    failed.append("a role that no longer exists")
                    continue
                try:
                    if role in member.roles:
                        await member.remove_roles(
                            role, reason="Reaction roles panel"
                        )
                        removed.append(role.mention)
                    else:
                        await member.add_roles(
                            role, reason="Reaction roles panel"
                        )
                        given.append(role.mention)
                except discord.Forbidden:
                    failed.append(role.mention)
                except Exception:
                    failed.append(role.mention)
            parts = []
            if given:
                parts.append(f"Added: {', '.join(given)}")
            if removed:
                parts.append(f"Removed: {', '.join(removed)}")
            if failed:
                parts.append(
                    "Couldn't change: " + ", ".join(failed) + " — my role "
                    "needs to be higher than those roles."
                )
            await interaction.response.send_message(
                embed=note(
                    "\n".join(parts) if parts else "Nothing changed.",
                    color=ERROR_COLOR if failed and not (given or removed) else PANEL_COLOR,
                ),
                ephemeral=True,
            )

    class RolePanelView(discord.ui.View):
        """One shared persistent view; its options are rebuilt whenever
        the panel's roles change."""

        def __init__(self):
            super().__init__(timeout=None)
            self.refresh()

        def refresh(self):
            self.clear_items()
            roles = load_panel()["roles"]
            if roles:
                self.add_item(RoleSelect(roles))

    panel_view = RolePanelView()

    # Keep the panel working after a restart.
    bot.add_view(panel_view)

    async def refresh_panel_message(guild):
        """Rebuild the panel embed + menu on the stored message.

        Returns True if the message was updated, False if there is no
        stored message or it was deleted (storage is cleared so
        /rolepanel can recreate it).
        """
        data = load_panel()
        if not data["channel_id"] or not data["message_id"]:
            return False
        channel = guild.get_channel(data["channel_id"])
        if channel is None:
            data["channel_id"] = None
            data["message_id"] = None
            save_panel(data)
            return False
        try:
            message = await channel.fetch_message(data["message_id"])
        except (discord.NotFound, discord.Forbidden):
            data["channel_id"] = None
            data["message_id"] = None
            save_panel(data)
            return False
        # Drop entries for roles that no longer exist.
        data["roles"] = [
            e for e in data["roles"] if guild.get_role(e["role_id"]) is not None
        ]
        save_panel(data)
        panel_view.refresh()
        view = panel_view if data["roles"] else None
        try:
            await message.edit(embed=panel_embed(guild, data["roles"]), view=view)
        except (discord.NotFound, discord.Forbidden):
            data["channel_id"] = None
            data["message_id"] = None
            save_panel(data)
            return False
        return True

    def needs_manage_roles(interaction):
        return interaction.user.guild_permissions.manage_roles

    @bot.tree.command(name="rolepanel", description="Post the role panel in this channel (staff)")
    async def rolepanel(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=guild_only_embed(), ephemeral=True
            )
            return
        if not needs_manage_roles(interaction):
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to post the role panel.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_panel()
        # Panel already exists somewhere: refresh it in place.
        if data["channel_id"] and data["message_id"]:
            if await refresh_panel_message(interaction.guild):
                channel = interaction.guild.get_channel(data["channel_id"])
                await interaction.response.send_message(
                    embed=note(
                        f"The role panel already exists in {channel.mention} — "
                        "I've refreshed it there."
                    ),
                    ephemeral=True,
                )
                return
        # No panel (or it was deleted): post a fresh one here.
        panel_view.refresh()
        view = panel_view if data["roles"] else None
        await interaction.response.send_message(
            embed=panel_embed(interaction.guild, data["roles"]),
            view=view,
        )
        message = await interaction.original_response()
        data["channel_id"] = message.channel.id
        data["message_id"] = message.id
        save_panel(data)

    @bot.tree.command(name="panelroleadd", description="Add a role to the role panel (staff)")
    @app_commands.describe(
        role="The role members can pick up from the panel",
        label="The label shown for this role on the panel",
    )
    async def panelroleadd(
        interaction: discord.Interaction, role: discord.Role, label: str
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=guild_only_embed(), ephemeral=True
            )
            return
        if not needs_manage_roles(interaction):
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to add panel roles.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                embed=note(
                    "That role can't be given out from a panel.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        label = label.strip()
        if not label:
            await interaction.response.send_message(
                embed=note("Give the role a label.", color=ERROR_COLOR),
                ephemeral=True,
            )
            return
        data = load_panel()
        if any(e["role_id"] == role.id for e in data["roles"]):
            await interaction.response.send_message(
                embed=note(f"{role.mention} is already on the panel."),
                ephemeral=True,
            )
            return
        if len(data["roles"]) >= MAX_ROLES:
            await interaction.response.send_message(
                embed=note(
                    f"The panel is full ({MAX_ROLES} roles max). Remove one "
                    "with /panelroleremove first.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data["roles"].append({"role_id": role.id, "label": label[:100]})
        save_panel(data)
        warning = ""
        if (
            interaction.guild.me is not None
            and role.position >= interaction.guild.me.top_role.position
        ):
            warning = (
                "\nWarning: that role is higher than my top role, so I won't "
                "be able to give it out — move my role above it."
            )
        panel_ok = await refresh_panel_message(interaction.guild)
        if not panel_ok:
            warning += (
                "\nThere's no panel message yet — run /rolepanel to post one."
            )
        await interaction.response.send_message(
            embed=note(f"Added {role.mention} to the panel as **{label}**.{warning}"),
            ephemeral=True,
        )

    @bot.tree.command(name="panelroleremove", description="Remove a role from the role panel (staff)")
    @app_commands.describe(role="The role to remove from the panel")
    async def panelroleremove(interaction: discord.Interaction, role: discord.Role):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=guild_only_embed(), ephemeral=True
            )
            return
        if not needs_manage_roles(interaction):
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to remove panel roles.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_panel()
        new_roles = [e for e in data["roles"] if e["role_id"] != role.id]
        if len(new_roles) == len(data["roles"]):
            await interaction.response.send_message(
                embed=note(f"{role.mention} isn't on the panel."),
                ephemeral=True,
            )
            return
        data["roles"] = new_roles
        save_panel(data)
        await refresh_panel_message(interaction.guild)
        await interaction.response.send_message(
            embed=note(
                f"Removed {role.mention} from the panel. Members who "
                "already have it keep the role."
            ),
            ephemeral=True,
        )
