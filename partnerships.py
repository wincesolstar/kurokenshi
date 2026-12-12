"""Partnerships (like Fae's partnership module).

Partner servers are listed with /partner list; there is no public
apply command and no Partner role. Each partnership counts as
1 point for its representative. A daily check pauses partners whose
invite link has broken.

Partnership Managers (/pm): /pm add gives someone the Partnership
Manager role, which gives them access to the partner channel and the
pm chat. /pm remove takes it away. /pm role picks which role counts
as the Partnership Manager role (the /partner setup pm_role option
does the same); without one, the role named "Partnership Manager"
is used and created if needed. /hpm role does the same for the
Head Partnership Manager role (also settable in /partner setup);
it gets access to the partner channel and pm chat too. /pm welcome sets a custom welcome
message that is sent to the pm chat whenever someone becomes a
Partnership Manager; it can use {member} and {channel} placeholders,
and {channel} tags the channel picked with the tag_channel option.
/pm show shows the current one.

Commands (all under /partner):
  setup   - pick the partner channel, our ad text, min members, pm role
  list    - list active partners
  ourad   - show our ad, or post it to a channel of your choice
  remove  - remove a partner (staff)
  points  - see someone's partnership points
  leaderboard - top partnership point earners

Data: partnerships.json
  {partner_channel_id, our_ad, min_members,
   partners: [{server_name, invite, description, representative_id,
               ad_message_id, added_at, paused}],
   partner_points: {user_id: points},
   pm_channel_id, pm_message, pm_tag_channel_id, pm_role_id,
   hpm_role_id}
"""

import json
import os

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
PARTNERSHIPS_FILE = os.path.join(DATA_DIR, "partnerships.json")

EMBED_COLOR = 0x84A5BF  # same icy blue as the log embeds
PM_ROLE_NAME = "Partnership Manager"
PM_ROLE_COLOR = 0x84A5BF
GUILD_ONLY_TITLE = "Use this in a server"
GUILD_ONLY_TEXT = "This command only works in a server channel, not in DMs."


def _load_data():
    """Return the stored partnerships data, or a fresh structure."""
    if os.path.isfile(PARTNERSHIPS_FILE):
        try:
            with open(PARTNERSHIPS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("partner_channel_id", None)
                data.setdefault("our_ad", "")
                data.setdefault("requirements", "")
                data.setdefault("min_members", 0)
                data.setdefault("partners", [])
                data.setdefault("partner_points", {})
                data.setdefault("pm_channel_id", None)
                data.setdefault("pm_message", "")
                data.setdefault("pm_tag_channel_id", None)
                data.setdefault("pm_role_id", None)
                data.setdefault("hpm_role_id", None)
                return data
        except (OSError, ValueError):
            pass
    return {
        "partner_channel_id": None,
        "our_ad": "",
        "requirements": "",
        "min_members": 0,
        "partners": [],
        "partner_points": {},
        "pm_channel_id": None,
        "pm_message": "",
        "pm_tag_channel_id": None,
        "pm_role_id": None,
        "hpm_role_id": None,
    }


def _save_data(data):
    tmp = PARTNERSHIPS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, PARTNERSHIPS_FILE)


def _requirements_embed(data):
    """The partnership requirements embed posted under our ad, or
    None if no requirements are set."""
    requirements = (data.get("requirements") or "").strip()
    if not requirements:
        return None
    return discord.Embed(
        title="🤝 partnership requirements",
        description=requirements,
        color=EMBED_COLOR,
    )


def _note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def _guild_only_embed():
    return discord.Embed(
        title=GUILD_ONLY_TITLE,
        description=GUILD_ONLY_TEXT,
        color=EMBED_COLOR,
    )


def _find_partner(data, server_name):
    name = (server_name or "").strip().lower()
    for partner in data["partners"]:
        if partner["server_name"].strip().lower() == name:
            return partner
    return None


async def _get_channel(bot, guild, channel_id):
    """Fetch a text channel by id, from cache first, then the API."""
    if not channel_id:
        return None
    channel = None
    if guild is not None:
        channel = guild.get_channel(channel_id)
    if channel is None:
        channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except Exception:
            channel = None
    return channel


def _get_pm_role(guild, data):
    """The Partnership Manager role: the one picked with /pm role (or
    the /partner setup pm_role option) if set, otherwise the role
    named "Partnership Manager"."""
    role_id = data.get("pm_role_id")
    if role_id:
        role = guild.get_role(role_id)
        if role is not None:
            return role
    return discord.utils.get(guild.roles, name=PM_ROLE_NAME)


def _get_hpm_role(guild, data):
    """The Head Partnership Manager role: the one picked with
    /hpm role (or the /partner setup hpm_role option) if set,
    otherwise a role with "head pm" in its name, if there is one."""
    role_id = data.get("hpm_role_id")
    if role_id:
        role = guild.get_role(role_id)
        if role is not None:
            return role
    for role in guild.roles:
        if "head pm" in role.name.lower():
            return role
    return None


async def _ensure_pm_access(bot, guild, data):
    """Make sure the Partnership Manager and Head PM roles can see
    and post in the partner channel and the pm chat. Returns the
    Partnership Manager role, or None."""
    role = _get_pm_role(guild, data)
    roles = [r for r in (role, _get_hpm_role(guild, data)) if r is not None]
    if not roles:
        return None
    for channel_id in (
        data.get("partner_channel_id"),
        data.get("pm_channel_id"),
    ):
        channel = await _get_channel(bot, guild, channel_id)
        if channel is None:
            continue
        for r in roles:
            try:
                await channel.set_permissions(
                    r, view_channel=True, send_messages=True
                )
            except Exception:
                pass
    return role


def setup_partnerships(bot):
    partner = app_commands.Group(
        name="partner", description="Manage server partnerships"
    )

    @partner.command(name="setup", description="Set up partnerships (staff)")
    @app_commands.describe(
        partner_channel="The channel where partner ads are posted",
        our_ad="The ad text partners should copy when they advertise our server",
        min_members="Minimum member count a server needs to partner (default 0)",
        pm_channel="The private chat for Partnership Managers (optional)",
        pm_role="The role Partnership Managers get (optional)",
        hpm_role="The Head Partnership Manager role (optional)",
        requirements="Partnership requirements, shown in an embed under our ad (optional)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def partner_setup(
        interaction: discord.Interaction,
        partner_channel: discord.TextChannel,
        our_ad: str,
        min_members: int = 0,
        pm_channel: discord.TextChannel = None,
        pm_role: discord.Role = None,
        hpm_role: discord.Role = None,
        requirements: str = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Server permission to set up partnerships."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        data["partner_channel_id"] = partner_channel.id
        data["our_ad"] = our_ad.strip()
        if requirements is not None:
            data["requirements"] = requirements.strip()
        data["min_members"] = max(0, min_members)
        if pm_channel is not None:
            data["pm_channel_id"] = pm_channel.id
        if pm_role is not None:
            data["pm_role_id"] = pm_role.id
        if hpm_role is not None:
            data["hpm_role_id"] = hpm_role.id
        _save_data(data)
        await _ensure_pm_access(bot, interaction.guild, data)
        description = (
            f"Partner ads will go in {partner_channel.mention}.\n"
            f"Minimum members: {data['min_members']}."
        )
        if pm_channel is not None:
            description += f"\nPM chat: {pm_channel.mention}."
        if pm_role is not None:
            description += f"\nPM role: {pm_role.mention}."
        if hpm_role is not None:
            description += f"\nHead PM role: {hpm_role.mention}."
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Partnerships set up",
                description=description,
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )

    @partner.command(name="list", description="List our active partners")
    async def partner_list(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        data = _load_data()
        active = [p for p in data["partners"] if not p.get("paused")]
        if not active:
            await interaction.response.send_message(
                embed=_note("We don't have any partners yet."),
            )
            return
        embed = discord.Embed(
            title="🤝 Our partners",
            description="Check out the lovely servers we're partnered with!",
            color=EMBED_COLOR,
        )
        for p in active:
            value = (p.get("description") or "—") + f"\n{p['invite']}"
            embed.add_field(name=p["server_name"], value=value, inline=False)
        await interaction.response.send_message(embed=embed)

    @partner.command(
        name="ourad",
        description="Show our ad, or post it to a channel of your choice",
    )
    @app_commands.describe(
        channel="Post the ad in this channel instead of just showing it (staff)",
    )
    async def partner_ourad(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        data = _load_data()
        our_ad = (data.get("our_ad") or "").strip()
        if not our_ad:
            await interaction.response.send_message(
                embed=_note(
                    "Partnerships aren't set up yet — ask a staff member "
                    "to run /partner setup first."
                ),
                ephemeral=True,
            )
            return
        if channel is not None:
            if not interaction.user.guild_permissions.manage_messages:
                await interaction.response.send_message(
                    embed=_note(
                        "You need Manage Messages to post the ad "
                        "to a channel."
                    ),
                    ephemeral=True,
                )
                return
            try:
                # Plain message, not an embed, so the ad keeps its
                # formatting and partners can copy it as-is. The
                # requirements embed follows as its own message
                # underneath. No command banner, just a private
                # confirmation.
                await channel.send(our_ad)
                requirements_embed = _requirements_embed(data)
                if requirements_embed is not None:
                    await channel.send(embed=requirements_embed)
            except Exception as e:
                print(f"Couldn't post our ad: {e}")
                await interaction.response.send_message(
                    embed=_note(
                        "Couldn't post the ad there — check I can "
                        "send messages in that channel."
                    ),
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                embed=_note(f"Our ad posted in {channel.mention}."),
                ephemeral=True,
            )
            return
        # The ad itself is plain text, never an embed; the
        # requirements embed follows as its own message below it.
        await interaction.response.send_message(our_ad, ephemeral=True)
        requirements_embed = _requirements_embed(data)
        if requirements_embed is not None:
            await interaction.followup.send(
                embed=requirements_embed, ephemeral=True
            )

    @partner.command(
        name="requirements",
        description="Show or set the partnership requirements (staff to set)",
    )
    @app_commands.describe(
        text="The requirements text — blank clears it. Leave out to just view.",
    )
    async def partner_requirements(
        interaction: discord.Interaction, text: str = None
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        data = _load_data()
        if text is None:
            embed = _requirements_embed(data)
            if embed is None:
                await interaction.response.send_message(
                    embed=_note(
                        "No partnership requirements set yet — staff "
                        "can add them with /partner requirements or "
                        "the requirements option in /partner setup."
                    ),
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    embed=embed, ephemeral=True
                )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Server permission to set "
                    "the partnership requirements."
                ),
                ephemeral=True,
            )
            return
        data["requirements"] = text.strip()
        _save_data(data)
        if data["requirements"]:
            await interaction.response.send_message(
                content="Partnership requirements set — they'll show "
                "in an embed under our ad:",
                embed=_requirements_embed(data),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=_note("Partnership requirements cleared."),
                ephemeral=True,
            )

    @partner.command(name="remove", description="Remove a partner (staff)")
    @app_commands.describe(server_name="The name of the partner server to remove")
    @app_commands.default_permissions(manage_guild=True)
    async def partner_remove(
        interaction: discord.Interaction, server_name: str
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Server permission to remove partners."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        partner_entry = _find_partner(data, server_name)
        if partner_entry is None:
            await interaction.response.send_message(
                embed=_note(
                    f"I couldn't find a partner called **{server_name}**."
                ),
                ephemeral=True,
            )
            return
        # Delete their ad message from the partner channel if it is
        # still there.
        if partner_entry.get("ad_message_id"):
            partner_channel = await _get_channel(
                bot, interaction.guild, data.get("partner_channel_id")
            )
            if partner_channel is not None:
                try:
                    ad_message = await partner_channel.fetch_message(
                        partner_entry["ad_message_id"]
                    )
                    await ad_message.delete()
                except Exception:
                    pass
        data["partners"] = [
            p for p in data["partners"] if p is not partner_entry
        ]
        _save_data(data)
        await interaction.response.send_message(
            embed=_note(
                f"Removed **{partner_entry['server_name']}** as a partner."
            ),
            ephemeral=True,
        )

    @partner.command(name="points", description="See someone's partnership points")
    @app_commands.describe(user="Whose points to check (default: you)")
    async def partner_points(
        interaction: discord.Interaction, user: discord.Member = None
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        user = user or interaction.user
        data = _load_data()
        points = data.get("partner_points", {}).get(str(user.id), 0)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="🤝 Partnership points",
                description=f"{user.mention} has **{points}** partnership "
                f"point{'s' if points != 1 else ''}.",
                color=EMBED_COLOR,
            )
        )

    @partner.command(
        name="leaderboard", description="Top partnership point earners"
    )
    async def partner_leaderboard(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        data = _load_data()
        points = data.get("partner_points", {})
        ranked = sorted(points.items(), key=lambda kv: kv[1], reverse=True)[:10]
        embed = discord.Embed(
            title="🤝 Partnership leaderboard", color=EMBED_COLOR
        )
        if not ranked:
            embed.description = "No one has earned partnership points yet."
        else:
            for i, (user_id, pts) in enumerate(ranked, start=1):
                embed.add_field(
                    name=f"{i}. <@{user_id}>",
                    value=f"{pts} point{'s' if pts != 1 else ''}",
                    inline=False,
                )
        await interaction.response.send_message(embed=embed)

    bot.tree.add_command(partner)

    pm = app_commands.Group(
        name="pm", description="Partnership managers"
    )

    @pm.command(name="add", description="Give someone the Partnership Manager role (staff)")
    @app_commands.describe(member="The member to make a Partnership Manager")
    @app_commands.default_permissions(manage_roles=True)
    async def pm_add(
        interaction: discord.Interaction, member: discord.Member
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Roles permission to add a "
                    "Partnership Manager."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        role = _get_pm_role(interaction.guild, data)
        if role is None:
            try:
                role = await interaction.guild.create_role(
                    name=PM_ROLE_NAME,
                    color=discord.Color(PM_ROLE_COLOR),
                    reason="Partnership Manager role",
                )
            except discord.Forbidden:
                await interaction.response.send_message(
                    embed=_note(
                        "I couldn't create the Partnership Manager role — "
                        "check my permissions.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return
        if role in member.roles:
            await interaction.response.send_message(
                embed=_note(
                    f"{member.mention} is already a Partnership Manager."
                ),
                ephemeral=True,
            )
            return
        try:
            await member.add_roles(role, reason="Made Partnership Manager")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=_note(
                    "I couldn't give them that role — my role needs to "
                    "be higher than the Partnership Manager role.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await _ensure_pm_access(bot, interaction.guild, data)
        # Welcome them in the pm chat, if a welcome message is set.
        pm_channel_id = data.get("pm_channel_id")
        pm_message = (data.get("pm_message") or "").strip()
        if pm_channel_id and pm_message:
            pm_channel = await _get_channel(
                bot, interaction.guild, pm_channel_id
            )
            if pm_channel is not None:
                tag_channel_id = data.get("pm_tag_channel_id")
                if tag_channel_id:
                    tag_mention = f"<#{tag_channel_id}>"
                else:
                    tag_mention = pm_channel.mention
                welcome = (
                    pm_message.replace("{member}", member.mention)
                    .replace("{channel}", tag_mention)
                )
                try:
                    await pm_channel.send(welcome)
                except Exception:
                    pass
        notes = []
        if not data.get("partner_channel_id"):
            notes.append("the partner channel isn't set up yet")
        if not data.get("pm_channel_id"):
            notes.append(
                "the pm chat isn't set up yet (run /partner setup with it)"
            )
        reply = f"{member.mention} is now a Partnership Manager."
        if notes:
            reply += " Note: " + " and ".join(notes) + "."
        await interaction.response.send_message(
            embed=_note(reply), ephemeral=True
        )

    @pm.command(name="remove", description="Take the Partnership Manager role away (staff)")
    @app_commands.describe(member="The member to remove as a Partnership Manager")
    @app_commands.default_permissions(manage_roles=True)
    async def pm_remove(
        interaction: discord.Interaction, member: discord.Member
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Roles permission to remove a "
                    "Partnership Manager."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        role = _get_pm_role(interaction.guild, data)
        if role is None or role not in member.roles:
            await interaction.response.send_message(
                embed=_note(
                    f"{member.mention} isn't a Partnership Manager."
                ),
                ephemeral=True,
            )
            return
        try:
            await member.remove_roles(
                role, reason="Removed Partnership Manager"
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=_note(
                    "I couldn't take that role away — check my permissions.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=_note(
                f"{member.mention} is no longer a Partnership Manager."
            ),
            ephemeral=True,
        )

    @pm.command(name="welcome", description="Set the Partnership Manager welcome message (staff)")
    @app_commands.describe(
        message="The welcome message sent to the pm chat when someone becomes a Partnership Manager. Use {member} and {channel} as placeholders.",
        tag_channel="A channel to tag in the message, used for {channel} (optional)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def pm_welcome(
        interaction: discord.Interaction,
        message: str,
        tag_channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Server permission to set the "
                    "welcome message."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        data["pm_message"] = message.strip()
        data["pm_tag_channel_id"] = tag_channel.id if tag_channel else None
        _save_data(data)
        description = (
            "When someone becomes a Partnership Manager, this will be "
            f"sent to the pm chat:\n\n{message.strip()}"
        )
        if tag_channel:
            description += f"\n\n{{channel}} will tag {tag_channel.mention}."
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Partnership Manager welcome message set",
                description=description,
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )

    @pm.command(name="show", description="Show the partner welcome message (staff)")
    async def pm_show(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Server permission to see the "
                    "partner welcome message."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        pm_message = (data.get("pm_message") or "").strip()
        pm_channel_id = data.get("pm_channel_id")
        if not pm_message or not pm_channel_id:
            await interaction.response.send_message(
                embed=_note(
                    "No welcome message is set yet — use /pm welcome "
                    "to make one."
                ),
                ephemeral=True,
            )
            return
        tag_channel_id = data.get("pm_tag_channel_id")
        description = f"Goes to <#{pm_channel_id}>:\n\n{pm_message}"
        if tag_channel_id:
            description += f"\n\n{{channel}} tags <#{tag_channel_id}>."
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Partnership Manager welcome message",
                description=description,
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )

    @pm.command(name="role", description="Choose which role is the Partnership Manager role (staff)")
    @app_commands.describe(
        role="The role Partnership Managers get",
        clear="Go back to the default 'Partnership Manager' role",
    )
    @app_commands.default_permissions(manage_roles=True)
    async def pm_role(
        interaction: discord.Interaction,
        role: discord.Role = None,
        clear: bool = False,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Roles permission to set the "
                    "Partnership Manager role."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        if clear:
            data["pm_role_id"] = None
            _save_data(data)
            await interaction.response.send_message(
                embed=_note(
                    "PM role reset — the role named "
                    f"**{PM_ROLE_NAME}** will be used."
                ),
                ephemeral=True,
            )
            return
        if role is None:
            current = _get_pm_role(interaction.guild, data)
            if current is not None:
                text = (
                    f"The Partnership Manager role is {current.mention}. "
                    "Pick a different one with /pm role, or clear it to "
                    f"go back to **{PM_ROLE_NAME}**."
                )
            else:
                text = (
                    "No Partnership Manager role is set yet — /pm add "
                    f"will create **{PM_ROLE_NAME}**, or pick an "
                    "existing role with /pm role."
                )
            await interaction.response.send_message(
                embed=_note(text), ephemeral=True
            )
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                embed=_note(
                    "That role can't be given to members, so it can't "
                    "be the Partnership Manager role."
                ),
                ephemeral=True,
            )
            return
        data["pm_role_id"] = role.id
        _save_data(data)
        await _ensure_pm_access(bot, interaction.guild, data)
        await interaction.response.send_message(
            embed=_note(
                f"{role.mention} is now the Partnership Manager role. "
                "/pm add will give this role, and it can see the "
                "partner channel and pm chat."
            ),
            ephemeral=True,
        )

    bot.tree.add_command(pm)

    hpm = app_commands.Group(
        name="hpm", description="Head partnership manager"
    )

    @hpm.command(name="role", description="Choose which role is the Head Partnership Manager role (staff)")
    @app_commands.describe(
        role="The Head Partnership Manager role",
        clear="Forget the picked role and look for a 'head pm' role instead",
    )
    @app_commands.default_permissions(manage_roles=True)
    async def hpm_role(
        interaction: discord.Interaction,
        role: discord.Role = None,
        clear: bool = False,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=_note(
                    "You need the Manage Roles permission to set the "
                    "Head Partnership Manager role."
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        if clear:
            data["hpm_role_id"] = None
            _save_data(data)
            await interaction.response.send_message(
                embed=_note(
                    "Head PM role cleared — a role with **head pm** "
                    "in its name will be used if there is one."
                ),
                ephemeral=True,
            )
            return
        if role is None:
            current = _get_hpm_role(interaction.guild, data)
            if current is not None:
                text = (
                    f"The Head Partnership Manager role is "
                    f"{current.mention}. Pick a different one with "
                    "/hpm role."
                )
            else:
                text = (
                    "No Head Partnership Manager role is set yet — "
                    "pick one with /hpm role."
                )
            await interaction.response.send_message(
                embed=_note(text), ephemeral=True
            )
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                embed=_note(
                    "That role can't be given to members, so it can't "
                    "be the Head Partnership Manager role."
                ),
                ephemeral=True,
            )
            return
        data["hpm_role_id"] = role.id
        _save_data(data)
        await _ensure_pm_access(bot, interaction.guild, data)
        await interaction.response.send_message(
            embed=_note(
                f"{role.mention} is now the Head Partnership Manager "
                "role. It can see the partner channel and pm chat."
            ),
            ephemeral=True,
        )

    bot.tree.add_command(hpm)

    @tasks.loop(hours=24)
    async def check_partner_invites():
        data = _load_data()
        partner_channel_id = data.get("partner_channel_id")
        for p in list(data["partners"]):
            if p.get("paused"):
                continue
            try:
                invite = await bot.fetch_invite(
                    p["invite"], with_counts=True
                )
                if invite.approximate_member_count is not None:
                    p["member_count"] = invite.approximate_member_count
            except Exception:
                p["paused"] = True
                _save_data(data)
                if partner_channel_id:
                    channel = await _get_channel(
                        bot, None, partner_channel_id
                    )
                    if channel is not None:
                        try:
                            await channel.send(
                                embed=_note(
                                    f"⚠️ **{p['server_name']}**'s invite "
                                    "link no longer works, so the "
                                    "partnership has been paused."
                                )
                            )
                        except Exception:
                            pass
        _save_data(data)

    @check_partner_invites.before_loop
    async def _before_check_partner_invites():
        await bot.wait_until_ready()

    async def on_ready():
        if not check_partner_invites.is_running():
            check_partner_invites.start()

    bot.add_listener(on_ready, "on_ready")
