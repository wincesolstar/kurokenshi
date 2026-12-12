"""Reaction role panels (select-menu role panels).

Four panels, one per role group:
- member   — 🎨 artist, ☕ hot cocoa club
             (❄️ snowdrop, 🏆 golden snowflake and 💎 lodge supporter
             are deliberately NOT on any panel)
- colour   — the six colour roles; picking one removes the others
- ping     — social / giveaway / event / art pings
- pronouns — she/her, he/him, they/them

/rolepanels builds all four from the role names above and posts them
to the channel you pick. /rolepanel re-posts one panel. Staff can
still add/remove roles by hand with /panelroleadd and
/panelroleremove. Members pick from a select menu on each panel to
give/remove roles for themselves; panels are persistent views, so
they keep working after restarts.

Data: reactionroles.json
{panels: {<panel>: {channel_id, message_id, roles: [{role_id, label}]}}}.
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

PANELS = {
    "member": {
        "title": "🌸 member roles",
        "description": (
            "Pick the member roles that fit you. Use the menu to give "
            "yourself a role, or pick it again to remove it."
        ),
        "role_names": ["🎨 artist", "☕ hot cocoa club"],
    },
    "colour": {
        "title": "🎨 colour roles",
        "description": (
            "Pick a colour for your name. Choosing a new colour "
            "replaces your old one; pick your current colour again "
            "to remove it."
        ),
        "role_names": [
            "🩵 frost blue",
            "🩷 blush pink",
            "💜 lavender",
            "🧡 peach sorbet",
            "💚 mint",
            "🤍 snow cream",
        ],
    },
    "ping": {
        "title": "🔔 ping roles",
        "description": (
            "Pick what you'd like to be pinged for. Use the menu to "
            "add a ping role, or pick it again to remove it."
        ),
        "role_names": [
            "🌙 social pings",
            "🎁 giveaway pings",
            "🎉 event pings",
            "🎨 art pings",
        ],
    },
    "pronouns": {
        "title": "💬 pronoun roles",
        "description": (
            "Pick your pronouns. Use the menu to add a role, or pick "
            "it again to remove it."
        ),
        "role_names": ["🌸 she/her", "☃️ he/him", "🌙 they/them"],
    },
}


def load_data():
    try:
        with open(ROLES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    panels = data.setdefault("panels", {})
    for key in PANELS:
        panel = panels.setdefault(key, {})
        panel.setdefault("channel_id", None)
        panel.setdefault("message_id", None)
        panel.setdefault("roles", [])
    return data


def save_data(data):
    with open(ROLES_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=PANEL_COLOR):
    return discord.Embed(description=text, color=color)


def guild_only_embed():
    return note("Please use this command in a server channel.")


def find_role(guild, name):
    """Find a role by its exact decorated name, falling back to the
    plain words so a changed emoji doesn't break the lookup."""
    for role in guild.roles:
        if role.name == name:
            return role
    fragment = name.split(" ", 1)[-1].lower()
    for role in guild.roles:
        if role.name.lower().endswith(fragment):
            return role
    return None


def panel_embed(guild, key, roles):
    embed = discord.Embed(
        title=PANELS[key]["title"],
        description=PANELS[key]["description"],
        color=PANEL_COLOR,
    )
    if not roles:
        embed.description = (
            "No roles on this panel yet — staff can add some with "
            "/panelroleadd, or run /rolepanels to rebuild it."
        )
        return embed
    for entry in roles:
        role = guild.get_role(entry["role_id"])
        if role is None:
            continue
        embed.add_field(name=entry["label"], value=role.mention, inline=False)
    return embed


def setup_reactionroles(bot):
    class RoleSelect(discord.ui.Select):
        def __init__(self, key, roles):
            self.panel_key = key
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
                custom_id=f"reactionroles_select_{key}",
            )

        async def callback(self, interaction):
            try:
                await self._handle(interaction)
            except Exception as e:
                print(f"Reaction role panel {self.panel_key} failed: {e!r}")
                try:
                    await interaction.response.send_message(
                        embed=note(
                            "Something went wrong giving that role — "
                            "staff can check the bot console.",
                            color=ERROR_COLOR,
                        ),
                        ephemeral=True,
                    )
                except Exception:
                    pass

        async def _handle(self, interaction):
            print(
                f"Reaction role panel {self.panel_key} picked by "
                f"{interaction.user.id}: {self.values}"
            )
            await interaction.response.defer(ephemeral=True)
            guild = interaction.guild
            if guild is None:
                await interaction.followup.send(
                    embed=guild_only_embed(), ephemeral=True
                )
                return
            member = interaction.user
            given = []
            removed = []
            failed = []
            panel_role_ids = {
                e["role_id"]
                for e in load_data()["panels"][self.panel_key]["roles"]
            }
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
                        # Colour panel: one colour at a time.
                        if self.panel_key == "colour":
                            for other in list(member.roles):
                                if (
                                    other.id in panel_role_ids
                                    and other.id != role.id
                                ):
                                    await member.remove_roles(
                                        other,
                                        reason="Reaction roles panel",
                                    )
                                    removed.append(other.mention)
                        await member.add_roles(
                            role, reason="Reaction roles panel"
                        )
                        given.append(role.mention)
                except discord.Forbidden:
                    failed.append(role.mention)
                except Exception:
                    failed.append(role.mention)
            parts = []
            if given or removed:
                parts.append("✅ Success!")
            if given:
                parts.append(f"Added: {', '.join(given)}")
            if removed:
                parts.append(f"Removed: {', '.join(removed)}")
            if failed:
                parts.append(
                    "Couldn't change: " + ", ".join(failed) + " — my role "
                    "needs to be higher than those roles."
                )
            await interaction.followup.send(
                embed=note(
                    "\n".join(parts) if parts else "Nothing changed.",
                    color=ERROR_COLOR if failed and not (given or removed) else PANEL_COLOR,
                ),
                ephemeral=True,
            )

    class RolePanelView(discord.ui.View):
        def __init__(self, key):
            super().__init__(timeout=None)
            self.panel_key = key
            self.refresh()

        def refresh(self):
            self.clear_items()
            roles = load_data()["panels"][self.panel_key]["roles"]
            if roles:
                self.add_item(RoleSelect(self.panel_key, roles))

    views = {key: RolePanelView(key) for key in PANELS}
    for view in views.values():
        bot.add_view(view)

    async def refresh_panel_message(guild, key):
        """Rebuild one panel's embed + menu on its stored message."""
        data = load_data()
        panel = data["panels"][key]
        if not panel["channel_id"] or not panel["message_id"]:
            return False
        channel = guild.get_channel(panel["channel_id"])
        if channel is None:
            panel["channel_id"] = None
            panel["message_id"] = None
            save_data(data)
            return False
        try:
            message = await channel.fetch_message(panel["message_id"])
        except (discord.NotFound, discord.Forbidden):
            panel["channel_id"] = None
            panel["message_id"] = None
            save_data(data)
            return False
        panel["roles"] = [
            e for e in panel["roles"] if guild.get_role(e["role_id"]) is not None
        ]
        save_data(data)
        views[key].refresh()
        bot.add_view(views[key])
        view = views[key] if panel["roles"] else None
        try:
            await message.edit(
                embed=panel_embed(guild, key, panel["roles"]), view=view
            )
        except (discord.NotFound, discord.Forbidden):
            panel["channel_id"] = None
            panel["message_id"] = None
            save_data(data)
            return False
        return True

    async def post_panel(guild, key, channel):
        """Post a fresh panel message, deleting the old one if any."""
        data = load_data()
        panel = data["panels"][key]
        if panel["channel_id"] and panel["message_id"]:
            old_channel = guild.get_channel(panel["channel_id"])
            if old_channel is not None:
                try:
                    old = await old_channel.fetch_message(panel["message_id"])
                    await old.delete()
                except Exception:
                    pass
        panel["roles"] = [
            e for e in panel["roles"] if guild.get_role(e["role_id"]) is not None
        ]
        views[key].refresh()
        bot.add_view(views[key])
        view = views[key] if panel["roles"] else None
        message = await channel.send(
            embed=panel_embed(guild, key, panel["roles"]), view=view
        )
        panel["channel_id"] = message.channel.id
        panel["message_id"] = message.id
        save_data(data)
        return message

    def needs_manage_roles(interaction):
        return interaction.user.guild_permissions.manage_roles

    panel_choices = [
        app_commands.Choice(name=PANELS[key]["title"], value=key)
        for key in PANELS
    ]

    @bot.tree.command(
        name="rolepanels",
        description="Build and post all four role panels (staff)",
    )
    @app_commands.describe(
        channel="Where to post the panels (default: this channel)",
    )
    async def rolepanels(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=guild_only_embed(), ephemeral=True
            )
            return
        if not needs_manage_roles(interaction):
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to post role panels.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        guild = interaction.guild
        target = channel or interaction.channel
        data = load_data()
        missing = []
        for key, spec in PANELS.items():
            roles = []
            for name in spec["role_names"]:
                role = find_role(guild, name)
                if role is None:
                    missing.append(name)
                else:
                    roles.append({"role_id": role.id, "label": role.name})
            data["panels"][key]["roles"] = roles
        save_data(data)
        for key in PANELS:
            await post_panel(guild, key, target)
        text = f"Role panels posted in {target.mention}."
        if missing:
            text += (
                "\nCouldn't find these roles, so they're not on the "
                "panels: " + ", ".join(missing) + ". Check the names "
                "match, then run /rolepanels again."
            )
        await interaction.response.send_message(
            embed=note(text), ephemeral=True
        )

    @bot.tree.command(
        name="rolepanel",
        description="Post or refresh one role panel (staff)",
    )
    @app_commands.describe(
        panel="Which panel",
        channel="Where to post it (default: where it already is, else here)",
    )
    @app_commands.choices(panel=panel_choices)
    async def rolepanel(
        interaction: discord.Interaction,
        panel: app_commands.Choice[str],
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=guild_only_embed(), ephemeral=True
            )
            return
        if not needs_manage_roles(interaction):
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to post role panels.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        key = panel.value
        if channel is None and await refresh_panel_message(
            interaction.guild, key
        ):
            data = load_data()
            existing = interaction.guild.get_channel(
                data["panels"][key]["channel_id"]
            )
            await interaction.response.send_message(
                embed=note(
                    f"The {PANELS[key]['title']} panel already exists "
                    f"in {existing.mention} — I've refreshed it there."
                ),
                ephemeral=True,
            )
            return
        target = channel or interaction.channel
        await post_panel(interaction.guild, key, target)
        await interaction.response.send_message(
            embed=note(
                f"{PANELS[key]['title']} panel posted in {target.mention}."
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="panelroleadd",
        description="Add a role to a role panel (staff)",
    )
    @app_commands.describe(
        panel="Which panel",
        role="The role members can pick up from the panel",
        label="The label shown for this role on the panel",
    )
    @app_commands.choices(panel=panel_choices)
    async def panelroleadd(
        interaction: discord.Interaction,
        panel: app_commands.Choice[str],
        role: discord.Role,
        label: str,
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
        key = panel.value
        data = load_data()
        roles = data["panels"][key]["roles"]
        if any(e["role_id"] == role.id for e in roles):
            await interaction.response.send_message(
                embed=note(f"{role.mention} is already on that panel."),
                ephemeral=True,
            )
            return
        if len(roles) >= MAX_ROLES:
            await interaction.response.send_message(
                embed=note(
                    f"That panel is full ({MAX_ROLES} roles max). Remove "
                    "one with /panelroleremove first.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        roles.append({"role_id": role.id, "label": label[:100]})
        save_data(data)
        warning = ""
        if (
            interaction.guild.me is not None
            and role.position >= interaction.guild.me.top_role.position
        ):
            warning = (
                "\nWarning: that role is higher than my top role, so I "
                "won't be able to give it out — move my role above it."
            )
        if not await refresh_panel_message(interaction.guild, key):
            warning += (
                "\nThere's no panel message yet — run /rolepanels to "
                "post the panels."
            )
        await interaction.response.send_message(
            embed=note(
                f"Added {role.mention} to the {PANELS[key]['title']} "
                f"panel as **{label}**.{warning}"
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="panelroleremove",
        description="Remove a role from a role panel (staff)",
    )
    @app_commands.describe(
        panel="Which panel",
        role="The role to remove from the panel",
    )
    @app_commands.choices(panel=panel_choices)
    async def panelroleremove(
        interaction: discord.Interaction,
        panel: app_commands.Choice[str],
        role: discord.Role,
    ):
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
        key = panel.value
        data = load_data()
        roles = data["panels"][key]["roles"]
        new_roles = [e for e in roles if e["role_id"] != role.id]
        if len(new_roles) == len(roles):
            await interaction.response.send_message(
                embed=note(f"{role.mention} isn't on that panel."),
                ephemeral=True,
            )
            return
        data["panels"][key]["roles"] = new_roles
        save_data(data)
        await refresh_panel_message(interaction.guild, key)
        await interaction.response.send_message(
            embed=note(
                f"Removed {role.mention} from the {PANELS[key]['title']} "
                "panel. Members who already have it keep the role."
            ),
            ephemeral=True,
        )
