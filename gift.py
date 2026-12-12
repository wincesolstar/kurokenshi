"""Gift snowflakes.

/gift moves snowflakes (the levels.py currency) from the giver to
another member. No cooldown — gift as often as you like, as long as
you can afford it.

Data: levels.json, via levels.py (load_levels / save_levels / get_user).
"""

import discord
from discord import app_commands

from levels import get_user, load_levels, save_levels

CURRENCY_NAME = "snowflakes"
CURRENCY_EMOJI = "❄"


def note(text, color=0x84A5BF):
    return discord.Embed(description=text, color=color)


def setup_gift(bot):
    @bot.tree.command(name="gift", description="Gift snowflakes to another member")
    @app_commands.describe(
        member="Who to gift snowflakes to",
        amount="How many snowflakes to gift (minimum 1)",
    )
    async def gift(
        interaction: discord.Interaction,
        member: discord.Member,
        amount: app_commands.Range[int, 1, None],
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note(
                    "This command only works in a server, not in DMs.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message(
                embed=note(
                    "You can't gift snowflakes to yourself.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if member.bot:
            await interaction.response.send_message(
                embed=note(
                    "You can't gift snowflakes to a bot.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if amount < 1:
            await interaction.response.send_message(
                embed=note(
                    "The amount needs to be at least 1 snowflake.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return

        data = load_levels()
        giver = get_user(data, interaction.user.id)
        receiver = get_user(data, member.id)
        if giver["currency"] < amount:
            await interaction.response.send_message(
                embed=note(
                    f"You only have **{giver['currency']}** {CURRENCY_EMOJI} "
                    f"{CURRENCY_NAME}, so you can't gift **{amount}**. "
                    "Keep chatting to level up and earn more!",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return

        giver["currency"] -= amount
        receiver["currency"] += amount
        save_levels(data)

        embed = discord.Embed(
            title=f"{CURRENCY_EMOJI} Gift sent!",
            description=(
                f"{interaction.user.mention} gave {member.mention} "
                f"**{amount}** {CURRENCY_EMOJI} {CURRENCY_NAME}!"
            ),
            color=0x84A5BF,
        )
        embed.add_field(
            name=interaction.user.display_name,
            value=f"**{giver['currency']}** {CURRENCY_EMOJI}",
            inline=True,
        )
        embed.add_field(
            name=member.display_name,
            value=f"**{receiver['currency']}** {CURRENCY_EMOJI}",
            inline=True,
        )
        await interaction.response.send_message(embed=embed)


# Generic alias, so a test harness calling setup(bot) works too.
setup = setup_gift
