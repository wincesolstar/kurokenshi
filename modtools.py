"""Lockdown and slowmode commands.

/lockdown [channel] — stops @everyone sending messages in a channel
/unlock [channel] — lets @everyone send messages again
/slowmode <seconds> [channel] — sets the slowmode delay (0 turns it off)

All three need Manage Channels. Lockdowns and unlocks are logged to
the log channel when one is set.
"""

import discord
from discord import app_commands

LOG_COLOUR = 0x84A5BF


def setup_modtools(bot, log_channel_id=0):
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

    async def _deny(interaction, text):
        await interaction.response.send_message(
            embed=discord.Embed(description=text, color=0xED4245),
            ephemeral=True,
        )

    def _check(interaction):
        """Returns an error string, or None if the command may run."""
        if interaction.guild is None:
            return "This command can only be used in a server, not in DMs."
        if not interaction.user.guild_permissions.manage_channels:
            return "You need the Manage Channels permission for this."
        return None

    @bot.tree.command(name="lockdown", description="Lock a channel so @everyone can't send messages")
    @app_commands.describe(channel="The channel to lock (defaults to this one)")
    async def lockdown(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        err = _check(interaction)
        if err:
            await _deny(interaction, err)
            return
        target = channel or interaction.channel
        try:
            await target.set_permissions(
                interaction.guild.default_role, send_messages=False
            )
        except discord.Forbidden:
            await _deny(
                interaction,
                "I couldn't lock that channel — check my permissions.",
            )
            return
        embed = discord.Embed(
            title="Channel locked",
            description=(
                f"{target.mention} is now locked — @everyone can't send messages."
            ),
            color=0xED4245,
        )
        embed.add_field(name="By", value=interaction.user.mention, inline=True)
        await interaction.response.send_message(embed=embed)
        await _log(
            discord.Embed(
                title="Channel locked",
                description=(
                    f"{interaction.user.mention} locked {target.mention}."
                ),
                color=LOG_COLOUR,
            )
        )

    @bot.tree.command(name="unlock", description="Unlock a channel so @everyone can send messages again")
    @app_commands.describe(channel="The channel to unlock (defaults to this one)")
    async def unlock(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        err = _check(interaction)
        if err:
            await _deny(interaction, err)
            return
        target = channel or interaction.channel
        try:
            await target.set_permissions(
                interaction.guild.default_role, send_messages=None
            )
        except discord.Forbidden:
            await _deny(
                interaction,
                "I couldn't unlock that channel — check my permissions.",
            )
            return
        embed = discord.Embed(
            title="Channel unlocked",
            description=(
                f"{target.mention} is unlocked — @everyone can send messages again."
            ),
            color=0x57F287,
        )
        embed.add_field(name="By", value=interaction.user.mention, inline=True)
        await interaction.response.send_message(embed=embed)
        await _log(
            discord.Embed(
                title="Channel unlocked",
                description=(
                    f"{interaction.user.mention} unlocked {target.mention}."
                ),
                color=LOG_COLOUR,
            )
        )

    @bot.tree.command(name="slowmode", description="Set a channel's slowmode delay (0 turns it off)")
    @app_commands.describe(
        seconds="Delay in seconds between messages (0–21600, 0 turns slowmode off)",
        channel="The channel to change (defaults to this one)",
    )
    async def slowmode(
        interaction: discord.Interaction,
        seconds: int,
        channel: discord.TextChannel = None,
    ):
        err = _check(interaction)
        if err:
            await _deny(interaction, err)
            return
        if seconds < 0 or seconds > 21600:
            await _deny(
                interaction,
                "Slowmode must be between 0 and 21600 seconds (6 hours).",
            )
            return
        target = channel or interaction.channel
        try:
            await target.edit(slowmode_delay=seconds)
        except discord.Forbidden:
            await _deny(
                interaction,
                "I couldn't change slowmode there — check my permissions.",
            )
            return
        if seconds == 0:
            description = f"Slowmode is off in {target.mention}."
        elif seconds == 1:
            description = f"Slowmode is now 1 second in {target.mention}."
        else:
            description = f"Slowmode is now {seconds} seconds in {target.mention}."
        embed = discord.Embed(
            title="Slowmode updated",
            description=description,
            color=0x5865F2,
        )
        embed.add_field(name="By", value=interaction.user.mention, inline=True)
        await interaction.response.send_message(embed=embed)
