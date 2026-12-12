"""Fun commands.

/8ball — ask the Magic 8-Ball a question.
/coinflip — flip a coin.
/dice — roll a die with a chosen number of sides.
/avatar — show a member's avatar large.

No data files, no listeners, no loops.
"""

import random

import discord
from discord import app_commands

EMBED_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245

# Classic Magic 8-Ball answers.
POSITIVE_ANSWERS = [
    "It is certain",
    "It is decidedly so",
    "Without a doubt",
    "Yes definitely",
    "You may rely on it",
    "As I see it, yes",
    "Most likely",
    "Outlook good",
    "Yes",
    "Signs point to yes",
]

NEUTRAL_ANSWERS = [
    "Reply hazy, try again",
    "Ask again later",
    "Better not tell you now",
    "Cannot predict now",
    "Concentrate and ask again",
]

NEGATIVE_ANSWERS = [
    "Don't count on it",
    "My reply is no",
    "My sources say no",
    "Outlook not so good",
    "Very doubtful",
]

EIGHT_BALL_ANSWERS = POSITIVE_ANSWERS + NEUTRAL_ANSWERS + NEGATIVE_ANSWERS


def setup_fun(bot):
    @bot.tree.command(name="8ball", description="Ask the Magic 8-Ball a question")
    @app_commands.describe(question="The question to ask the Magic 8-Ball")
    async def eight_ball(interaction: discord.Interaction, question: str):
        answer = random.choice(EIGHT_BALL_ANSWERS)
        embed = discord.Embed(
            title="🎱 Magic 8-Ball",
            color=EMBED_COLOR,
        )
        embed.add_field(name="Question", value=question, inline=False)
        embed.add_field(name="Answer", value=f"**{answer}**", inline=False)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="coinflip", description="Flip a coin — heads or tails?")
    async def coinflip(interaction: discord.Interaction):
        result = random.choice(["Heads", "Tails"])
        embed = discord.Embed(
            title="🪙 Coin Flip",
            description=f"The coin landed on **{result}**!",
            color=EMBED_COLOR,
        )
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="dice", description="Roll a die")
    @app_commands.describe(sides="How many sides the die has (2–100, default 6)")
    async def dice(
        interaction: discord.Interaction,
        sides: int = 6,
    ):
        if sides < 2 or sides > 100:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="❌ Invalid die size",
                    description="The die needs between **2** and **100** sides.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        roll = random.randint(1, sides)
        embed = discord.Embed(
            title="🎲 Dice Roll",
            description=f"You rolled a **{roll}** on a d{sides}!",
            color=EMBED_COLOR,
        )
        embed.add_field(name="Roll", value=f"**{roll}**", inline=True)
        embed.add_field(name="Die", value=f"d{sides}", inline=True)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="avatar", description="Show a member's avatar")
    @app_commands.describe(user="Whose avatar to show (defaults to yourself)")
    async def avatar(
        interaction: discord.Interaction,
        user: discord.Member | None = None,
    ):
        # In DMs there is no guild member to show, so always show the caller.
        target = interaction.user if interaction.guild is None else (user or interaction.user)
        embed = discord.Embed(
            title=f"{target.display_name}'s avatar",
            color=EMBED_COLOR,
        )
        embed.set_image(url=target.display_avatar.url)
        await interaction.response.send_message(embed=embed)


# Generic alias, so a test harness calling setup(bot) works too.
setup = setup_fun
