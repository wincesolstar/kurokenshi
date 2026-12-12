"""Question of the day.

Posts a question every day at 09:00 in a configured channel, so the
Snowdrops always have something to chat about. Staff can also post
today's question on demand with /qotd.

Setup: /qotdsetup (Manage Channels) picks the channel.
On demand: /qotd (Manage Messages) posts today's question in the
configured channel, or in the channel where the command ran if none
is set.

The 36 built-in questions are used once each, in order. Once they've
all been used, the bot makes up fresh ones from question templates
and word banks, so the list never just repeats. Every post gets an
answers thread so replies stay tidy.

Data: qotd.json ({channel_id, last_posted as "YYYY-MM-DD",
used: [indices of built-in questions already posted]}).
"""

import json
import os
import random
import re
import tempfile
from datetime import date, datetime

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
QOTD_FILE = os.path.join(DATA_DIR, "qotd.json")

POST_HOUR = 9  # 09:00 local time

QUESTIONS = [
    # Favourites
    "What's your favourite comfort food, and why?",
    "What's your favourite song right now?",
    "What's your favourite movie you've watched more than once?",
    "What's your favourite season, and what do you love most about it?",
    "What's your favourite thing to do on a lazy day?",
    "What's your favourite book or story, and what makes it special to you?",
    "What's your favourite smell?",
    "What's your favourite place you've ever been?",
    "What's your favourite winter tradition or memory?",
    "What's your favourite snack to have while watching something?",
    "What's your favourite thing about this server so far?",
    "What's your favourite way to spend a snowy day?",
    # Would you rather
    "Would you rather be able to fly or be invisible?",
    "Would you rather always be too hot or always be too cold?",
    "Would you rather live in a cosy cabin in the mountains or a flat by the sea?",
    "Would you rather have unlimited money or unlimited free time?",
    "Would you rather be able to talk to animals or speak every human language?",
    "Would you rather relive your favourite day or see one day of your future?",
    "Would you rather never have to sleep or never have to eat?",
    "Would you rather have a personal chef or a personal driver?",
    "Would you rather explore space or explore the deep ocean?",
    "Would you rather be famous for something silly or unknown for something brilliant?",
    "Would you rather give up your phone for a month or give up your favourite food for a year?",
    "Would you rather live without music or live without films and TV?",
    # Art / creative
    "If you could make art in any medium you've never tried, what would you pick?",
    "What's a character (from anything) you'd love to draw or write about?",
    "What's the best piece of art you've seen recently, online or in real life?",
    "If your life had a colour palette, what colours would be in it?",
    "What's a song that feels like a painting to you?",
    "If you could design your dream room, what would be in it?",
    "What's something small and ordinary that you find beautiful?",
    "If you could illustrate a book cover, which book would you choose?",
    "What's a creative project you'd love to start if time and money weren't an issue?",
    "Do you prefer drawing, writing, music, or something else creative — and why?",
    "What's a fictional world you'd love to visit and sketch?",
    "If you could turn one of your dreams into a piece of art, what would it look like?",
]

# Word banks for generated questions, used once every built-in
# question has been posted. The generator is seeded by the date, so
# the same day always gives the same question.
GEN_TEMPLATES = [
    "What's your favourite {food}?",
    "Would you rather {wyr_a} or {wyr_b}?",
    "If you could {power}, what would you do first?",
    "What's the best {thing} you've ever {verb}?",
    "What's your favourite thing about {season}?",
    "If you could learn any {skill} instantly, what would you pick?",
    "What's a {thing} you couldn't live without?",
    "If you could have dinner with any {person}, who would it be?",
    "If you could visit any {place}, where would you go?",
    "Would you rather always {always_a} or always {always_b}?",
    "What's the most {adjective} {thing} you've ever seen?",
    "If you could turn any {thing} into a {thing2}, what would it be?",
]

GEN_BANKS = {
    "food": ["pizza", "pasta", "ice cream", "chocolate", "sushi", "pancakes", "ramen", "tacos", "cake", "dumplings", "boba tea", "curry"],
    "wyr_a": ["be able to fly", "be invisible", "read minds", "time travel", "talk to animals", "teleport", "never have to sleep", "never have to eat"],
    "wyr_b": ["speak every language", "have unlimited money", "have unlimited free time", "explore space", "explore the deep ocean", "live without music", "live without films", "be famous for something silly"],
    "power": ["fly", "turn invisible", "read minds", "travel through time", "talk to animals", "teleport anywhere", "stop time"],
    "thing": ["song", "film", "book", "game", "snack", "smell", "sound", "memory", "outfit", "drink", "artwork"],
    "thing2": ["song", "painting", "story", "film", "game", "meme", "plushie"],
    "verb": ["watched", "read", "listened to", "tasted", "tried", "seen"],
    "season": ["spring", "summer", "autumn", "winter"],
    "skill": ["instrument", "language", "drawing", "dancing", "coding", "photography", "singing", "cooking"],
    "person": ["fictional character", "musician", "artist", "author", "historical figure", "cartoon character"],
    "place": ["beach", "mountains", "cosy café", "library", "forest", "city", "snowy village", "art gallery", "theme park"],
    "always_a": ["be too hot", "be too cold", "whisper", "shout", "walk everywhere", "sing everything you say"],
    "always_b": ["be too cold", "be too hot", "speak in rhyme", "dance everywhere you go", "wear a costume", "talk like a pirate"],
    "adjective": ["beautiful", "funny", "strange", "colourful", "peaceful", "impressive"],
}


def generated_question(day):
    """Make up a fresh question, seeded by the date so it is stable all day."""
    rng = random.Random(day.toordinal())
    template = rng.choice(GEN_TEMPLATES)
    slots = {}
    for key in re.findall(r"\{(\w+)\}", template):
        slots[key] = rng.choice(GEN_BANKS[key])
    return template.format(**slots)


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_config():
    try:
        with open(QOTD_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"channel_id": None, "last_posted": None}
    data.setdefault("channel_id", None)
    data.setdefault("last_posted", None)
    data.setdefault("used", [])
    return data


def save_config(config):
    """Atomic write: temp file in the same directory, then os.replace."""
    directory = os.path.dirname(QOTD_FILE) or "."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix="qotd.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f)
        os.replace(tmp_path, QOTD_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def question_for_day(day, config):
    """Next unused built-in question, or a generated one once the list is done."""
    used = config.get("used", [])
    for i, q in enumerate(QUESTIONS):
        if i not in used:
            return q, i
    return generated_question(day), None


def qotd_embed(day, question):
    return discord.Embed(
        title="❓ Question of the Day",
        description=question,
        color=0x84A5BF,
    ).set_footer(text=day.strftime("%A, %d %B %Y"))


def setup_qotd(bot):
    async def get_qotd_channel(config):
        channel_id = config.get("channel_id")
        if channel_id is None:
            return None
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception:
                return None
        return channel

    async def post_question(channel, day, config):
        """Post the day's question, start its answers thread, record it."""
        question, index = question_for_day(day, config)
        try:
            message = await channel.send(embed=qotd_embed(day, question))
        except Exception as e:
            print(f"Couldn't post question of the day: {e}")
            return False
        try:
            await message.create_thread(
                name=f"Answers — {day.strftime('%d %B')}",
                auto_archive_duration=1440,
            )
        except Exception as e:
            print(f"Couldn't create QOTD thread: {e}")
        if index is not None:
            used = config.setdefault("used", [])
            if index not in used:
                used.append(index)
        config["last_posted"] = day.isoformat()
        save_config(config)
        return True

    @tasks.loop(hours=1)
    async def qotd_loop():
        now = datetime.now()
        if now.hour != POST_HOUR:
            return
        config = load_config()
        if config.get("channel_id") is None:
            return
        today = now.date()
        if config.get("last_posted") == today.isoformat():
            return
        channel = await get_qotd_channel(config)
        if channel is None:
            return
        await post_question(channel, today, config)

    # Start the loop once the bot is ready: setup_qotd() is called at
    # module level (no event loop running yet), so the loop can't be
    # started here. The is_running() guard covers on_ready re-firing
    # after a reconnect.
    async def _start_loop():
        if not qotd_loop.is_running():
            qotd_loop.start()

    bot.add_listener(_start_loop, "on_ready")

    @bot.tree.command(
        name="qotdsetup",
        description="Set the channel for the daily question (staff)",
    )
    @app_commands.describe(channel="The channel the question of the day gets posted in")
    async def qotdsetup(
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Channels permission to set up "
                    "the question of the day.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        config = load_config()
        config["channel_id"] = channel.id
        save_config(config)
        await interaction.response.send_message(
            embed=note(
                f"Question of the day set up: a new question will be "
                f"posted in {channel.mention} every day at 09:00."
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="qotd",
        description="Post today's question of the day now (staff)",
    )
    async def qotd(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Messages permission to post "
                    "the question of the day.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        config = load_config()
        today = date.today()
        channel = await get_qotd_channel(config)
        if channel is None:
            channel = interaction.channel
        if channel is None:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't work out which channel to post in.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if not await post_question(channel, today, config):
            await interaction.response.send_message(
                embed=note(
                    "I couldn't post the question in that channel — "
                    "check I can see it and send messages there.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=note(f"Today's question is posted in {channel.mention}."),
            ephemeral=True,
        )
