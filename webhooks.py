"""Webhook helper — lets the bot create its own webhook.

/makewebhook creates a webhook in a channel and shows the URL
(ephemeral, only the invoker sees it) so it can be pasted into the
Cloudflare Worker as DISCORD_WEBHOOK_URL for Ko-fi sale alerts.
"""

import discord
from discord import app_commands


def setup_webhooks(bot):
    @bot.tree.command(
        name="makewebhook",
        description="Create a webhook for Ko-fi sale alerts (staff)",
    )
    @app_commands.describe(
        channel="The channel the webhook posts to (default: this one)"
    )
    async def makewebhook(
        interaction: discord.Interaction, channel: discord.TextChannel = None
    ):
        if not interaction.user.guild_permissions.manage_webhooks:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need the Manage Webhooks permission for this.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        channel = channel or interaction.channel
        try:
            hook = await channel.create_webhook(name="kurokenshi ko-fi")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=(
                        "I can't create webhooks here — I need the Manage "
                        "Webhooks permission."
                    ),
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Webhook created",
                description=(
                    "Paste this URL into your Cloudflare Worker as "
                    "`DISCORD_WEBHOOK_URL`. Keep it private — anyone with "
                    f"it can post to {channel.mention}.\n\n{hook.url}"
                ),
                color=0x84A5BF,
            ),
            ephemeral=True,
        )
