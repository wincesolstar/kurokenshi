"""Staff role commands — give a role to a member or take it away.

/roleadd member role [reason] — gives the role
/roleremove member role [reason] — takes the role away

Both need Manage Roles. Actions are logged to the log channel.
"""

import discord
from discord import app_commands

LOG_COLOUR = 0x84A5BF


def setup_roles(bot, log_channel_id=0):
    async def _log(embed):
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

    def _guard(interaction, role):
        """Returns an error string, or None if the role can be managed."""
        if role.is_default():
            return "You can't add or remove @everyone."
        if role.managed:
            return f"{role.mention} is managed by an integration — I can't change it."
        me = interaction.guild.me
        if role >= me.top_role:
            return (
                f"{role.mention} is above my highest role, so I can't change it. "
                "Move my role higher in the role list."
            )
        if not interaction.user.guild_permissions.administrator and (
            interaction.user != interaction.guild.owner
            and role >= interaction.user.top_role
        ):
            return (
                f"{role.mention} is above your highest role, "
                "so you can't give or take it."
            )
        return None

    @bot.tree.command(name="roleadd", description="Give a role to a member (staff)")
    @app_commands.describe(
        member="The member to give the role to",
        role="The role to give",
        reason="Why (optional, shown in the audit log)",
    )
    async def roleadd(
        interaction: discord.Interaction,
        member: discord.Member,
        role: discord.Role,
        reason: str = None,
    ):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Roles permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        error = _guard(interaction, role)
        if error:
            await interaction.response.send_message(
                embed=discord.Embed(description=error, color=0xED4245),
                ephemeral=True,
            )
            return
        if role in member.roles:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"{member.mention} already has {role.mention}.",
                    color=0xFEE75C,
                ),
                ephemeral=True,
            )
            return
        try:
            await member.add_roles(role, reason=reason)
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="I couldn't add that role — check my permissions.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="Role added",
            description=f"{member.mention} was given {role.mention}.",
            color=0x57F287,
        )
        embed.add_field(name="By", value=interaction.user.mention, inline=True)
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        await interaction.response.send_message(embed=embed)
        await _log(embed)

    @bot.tree.command(
        name="roleremove", description="Take a role away from a member (staff)"
    )
    @app_commands.describe(
        member="The member to take the role from",
        role="The role to take away",
        reason="Why (optional, shown in the audit log)",
    )
    async def roleremove(
        interaction: discord.Interaction,
        member: discord.Member,
        role: discord.Role,
        reason: str = None,
    ):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Roles permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        error = _guard(interaction, role)
        if error:
            await interaction.response.send_message(
                embed=discord.Embed(description=error, color=0xED4245),
                ephemeral=True,
            )
            return
        if role not in member.roles:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=f"{member.mention} doesn't have {role.mention}.",
                    color=0xFEE75C,
                ),
                ephemeral=True,
            )
            return
        try:
            await member.remove_roles(role, reason=reason)
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="I couldn't remove that role — check my permissions.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="Role removed",
            description=f"{role.mention} was taken away from {member.mention}.",
            color=0xED4245,
        )
        embed.add_field(name="By", value=interaction.user.mention, inline=True)
        if reason:
            embed.add_field(name="Reason", value=reason, inline=False)
        await interaction.response.send_message(embed=embed)
        await _log(embed)
