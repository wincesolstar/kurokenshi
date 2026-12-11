import os

import discord
from dotenv import load_dotenv

from notifier import start_notifier

# Loads your bot token from a .env file (never put the token in this code!)
load_dotenv()

# ---- Settings: fill these in ----
NOTIFY_CHANNEL_ID = 0  # <-- paste your Discord channel ID here
# ---------------------------------

intents = discord.Intents.default()
bot = discord.Client(intents=intents)


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s)")
    except Exception as e:
        print(f"Failed to sync commands: {e}")
    start_notifier(bot, NOTIFY_CHANNEL_ID)


@bot.tree.command(name="ping", description="Check if the bot is awake")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(
        f"Pong! Latency: {round(bot.latency * 1000)}ms"
    )


@bot.tree.command(name="shop", description="Visit snowstormsys's Ko-fi shop and commissions")
async def shop(interaction: discord.Interaction):
    embed = discord.Embed(
        title="snowstormsys's Ko-fi Shop",
        url="https://ko-fi.com/wincesolstar/shop",
        description="Emotes, colouring pages, gfx, pfps, art, album/playlist covers and more!",
        color=0xFF5E5B,
    )
    embed.add_field(
        name="Shop",
        value="[Browse the shop](https://ko-fi.com/wincesolstar/shop)",
        inline=True,
    )
    embed.add_field(
        name="Commissions",
        value="[Request a commission](https://ko-fi.com/wincesolstar/commissions)",
        inline=True,
    )
    embed.add_field(
        name="Ko-fi page",
        value="[ko-fi.com/wincesolstar](https://ko-fi.com/wincesolstar)",
        inline=False,
    )
    embed.set_footer(text="Commissions are also open on VGen and Draw Market.")
    await interaction.response.send_message(embed=embed)


bot.run(os.getenv("DISCORD_TOKEN"))
