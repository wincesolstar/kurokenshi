import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

from advent import setup_advent
from afk import setup_afk
from arttrade import setup_arttrade
from automod import setup_automod
from autoresponder import setup_autoresponder
from autorole import setup_autorole
from birthdays import setup_birthdays
from boosts import setup_boosts
from counting import setup_counting
from embedder import setup_embedder
from events import setup_events
from fun import setup_fun
from gift import setup_gift
from giveaways import setup_giveaways
from invites import setup_invites
from layout import setup_layout
from levels import setup_levels
from log import setup_modlog
from moderation import setup_moderation
from modtools import setup_modtools
from monthlyart import setup_monthlyart
from notifier import start_notifier
from partnerships import setup_partnerships
from polls import setup_polls
from profile import setup_profile
from qotd import setup_qotd
from reactionroles import setup_reactionroles
from reminders import setup_reminders
from roles import setup_roles
from servermap import setup_servermap
from starboard import setup_starboard
from sticky import setup_sticky
from suggestions import setup_suggestions
from tempvoice import setup_tempvoice
from tickets import setup_tickets
from transcripts import setup_transcripts
from trivia import setup_trivia
from verification import setup_verification
from voicexp import setup_voicexp
from waitlist import setup_waitlist
from webhooks import setup_webhooks
from welcome import setup_welcome


# Loads your bot token from a .env file (never put the token in this code!)
load_dotenv()

# ---- Settings: fill these in ----
NOTIFY_CHANNEL_ID = 1580914130641231982  # <-- paste your social-update channel ID here
NOTIFY_ROLE_ID = 0  # <-- paste the role ID to ping for social updates (0 = no ping yet)
WELCOME_CHANNEL_ID = 1577826985948749946  # <-- paste your welcome channel ID here
TICKET_FORUM_ID = 1580935823400898651  # ticket + modmail forum
LOG_CHANNEL_ID = 1580964377857757235  # <-- paste your log channel ID here
LEVELUP_CHANNEL_ID = 1581286873521721484  # level-up messages go here
# ---------------------------------


intents = discord.Intents.default()
intents.members = True  # needed for welcome messages
intents.message_content = True  # needed to read DMs and staff replies for modmail
# commands.Bot, not plain discord.Client: plain Client has no .tree
# and no .add_listener in discord.py 2.7.1, and both are needed here.
# The "!" prefix is only a placeholder the library demands — no prefix
# commands exist, everything is a slash command.
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# Start the modules (each runs once, when the file loads)
start_notifier(bot, NOTIFY_CHANNEL_ID, NOTIFY_ROLE_ID)
setup_welcome(bot, WELCOME_CHANNEL_ID)
setup_tickets(bot, TICKET_FORUM_ID)
setup_waitlist(bot)
setup_embedder(bot)
setup_modlog(bot, LOG_CHANNEL_ID)
setup_moderation(bot, LOG_CHANNEL_ID)
setup_levels(bot, LEVELUP_CHANNEL_ID)
setup_giveaways(bot)
setup_polls(bot)
setup_starboard(bot)
setup_suggestions(bot)
setup_reminders(bot)
setup_roles(bot, LOG_CHANNEL_ID)
setup_servermap(bot)
setup_afk(bot)
setup_automod(bot, LOG_CHANNEL_ID)
setup_autoresponder(bot)
setup_counting(bot)
setup_trivia(bot)
setup_birthdays(bot)
setup_qotd(bot)
setup_gift(bot)
setup_modtools(bot, LOG_CHANNEL_ID)
setup_sticky(bot)
setup_tempvoice(bot)
setup_boosts(bot)
setup_transcripts(bot, LOG_CHANNEL_ID)
setup_partnerships(bot)
setup_invites(bot)
setup_webhooks(bot)
setup_advent(bot)
setup_events(bot)
setup_fun(bot)
setup_profile(bot)
setup_reactionroles(bot)
setup_verification(bot)
setup_voicexp(bot)
setup_arttrade(bot, LOG_CHANNEL_ID)
setup_monthlyart(bot, LOG_CHANNEL_ID)
setup_layout(bot)
setup_autorole(bot)


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")
    try:
        synced = await bot.tree.sync()
        print(f"Synced {len(synced)} slash command(s)")
    except Exception as e:
        print(f"Failed to sync commands: {e}")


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
