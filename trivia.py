"""Trivia.

/trivia fetches one multiple-choice question from the Open Trivia DB
API and posts it with four answer buttons (A-D). Each user gets one
answer — the first click counts. After 20 seconds the buttons disable,
the embed edits to show the correct answer and who got it right, and
each correct user gets +1 point. If the API fails, a built-in bank of
questions is used instead.

/trivialeaderboard shows the top 10 scorers in this server.

/triviasetup (Manage Channels) picks the channel trivia runs in.
Once set, /trivia only works in that channel. If no channel has
ever been set, /trivia works anywhere.

Only one active round per channel: starting /trivia while a round is
running in that channel replies that a round is already in progress.

Data: trivia.json {guild_id: {user_id: points}} plus a top-level
"channels" section {guild_id: channel_id} for /triviasetup.
Rounds themselves are kept in memory only — a restart mid-round
leaves that round's buttons dead (no points are awarded for it).
"""

import asyncio
import html
import json
import os
import random
import tempfile
import urllib.request

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
TRIVIA_FILE = os.path.join(DATA_DIR, "trivia.json")

API_URL = "https://opentdb.com/api.php?amount=1&type=multiple"
ROUND_SECONDS = 20
LETTERS = ["A", "B", "C", "D"]

# Built-in fallback bank, used when the Open Trivia DB API fails.
# Each entry: question, correct answer, three wrong answers.
FALLBACK_QUESTIONS = [
    {
        "question": "What is the capital of France?",
        "correct_answer": "Paris",
        "incorrect_answers": ["London", "Berlin", "Madrid"],
    },
    {
        "question": "Which planet is known as the Red Planet?",
        "correct_answer": "Mars",
        "incorrect_answers": ["Venus", "Jupiter", "Saturn"],
    },
    {
        "question": "How many sides does a hexagon have?",
        "correct_answer": "6",
        "incorrect_answers": ["5", "7", "8"],
    },
    {
        "question": "What is the largest ocean on Earth?",
        "correct_answer": "Pacific Ocean",
        "incorrect_answers": ["Atlantic Ocean", "Indian Ocean", "Arctic Ocean"],
    },
    {
        "question": "Which animal is known as man's best friend?",
        "correct_answer": "Dog",
        "incorrect_answers": ["Cat", "Horse", "Parrot"],
    },
    {
        "question": "What colour do you get by mixing blue and yellow paint?",
        "correct_answer": "Green",
        "incorrect_answers": ["Purple", "Orange", "Brown"],
    },
    {
        "question": "In which season does snow most commonly fall in the northern hemisphere?",
        "correct_answer": "Winter",
        "incorrect_answers": ["Summer", "Spring", "Autumn"],
    },
    {
        "question": "How many minutes are in one hour?",
        "correct_answer": "60",
        "incorrect_answers": ["30", "90", "100"],
    },
    {
        "question": "What is the chemical symbol for water?",
        "correct_answer": "H2O",
        "incorrect_answers": ["CO2", "O2", "NaCl"],
    },
    {
        "question": "Which instrument has 88 keys?",
        "correct_answer": "Piano",
        "incorrect_answers": ["Guitar", "Violin", "Flute"],
    },
    {
        "question": "What is the first month of the year?",
        "correct_answer": "January",
        "incorrect_answers": ["February", "March", "December"],
    },
    {
        "question": "Which bird is a symbol of peace?",
        "correct_answer": "Dove",
        "incorrect_answers": ["Eagle", "Crow", "Owl"],
    },
]


def load_scores():
    try:
        with open(TRIVIA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_scores(data):
    """Atomic write: temp file in the same directory, then os.replace."""
    directory = os.path.dirname(TRIVIA_FILE) or "."
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".trivia-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, TRIVIA_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_trivia_channel(guild_id):
    """Channel ID set by /triviasetup for this server, or None if unset."""
    data = load_scores()
    channels = data.get("channels")
    if not isinstance(channels, dict):
        return None
    channel_id = channels.get(str(guild_id))
    return channel_id if isinstance(channel_id, int) else None


def save_trivia_channel(guild_id, channel_id):
    """Save the trivia channel for this server in trivia.json."""
    data = load_scores()
    channels = data.get("channels")
    if not isinstance(channels, dict):
        channels = {}
        data["channels"] = channels
    channels[str(guild_id)] = channel_id
    save_scores(data)


def fetch_question():
    """Fetch one multiple-choice question from Open Trivia DB.

    Returns {"question", "correct_answer", "incorrect_answers"} with
    HTML entities unescaped, or None if the API fails. Blocking
    (urllib) — callers run it in a thread with asyncio.to_thread.
    """
    try:
        request = urllib.request.Request(API_URL, headers={"User-Agent": "kurokenshi/1.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.load(response)
        if payload.get("response_code") != 0:
            return None
        results = payload.get("results") or []
        if not results:
            return None
        item = results[0]
        incorrect = item.get("incorrect_answers") or []
        if len(incorrect) != 3 or not item.get("correct_answer"):
            return None
        return {
            "question": html.unescape(item.get("question", "")),
            "correct_answer": html.unescape(item["correct_answer"]),
            "incorrect_answers": [html.unescape(a) for a in incorrect],
        }
    except Exception:
        return None


def get_question():
    """One question: live from the API, or a random fallback question."""
    question = fetch_question()
    if question is not None:
        return question
    return random.choice(FALLBACK_QUESTIONS)


def setup_trivia(bot):
    # channel_id -> round state. A round is "active" from when its
    # message is sent until the 20-second timer finishes.
    active_rounds = {}

    class TriviaButton(discord.ui.Button):
        def __init__(self, channel_id, index, label):
            super().__init__(
                label=label[:80],
                style=discord.ButtonStyle.primary,
                custom_id=f"trivia_{channel_id}_{index}",
            )
            self.channel_id = channel_id
            self.index = index

        async def callback(self, interaction):
            round_state = active_rounds.get(self.channel_id)
            if round_state is None or round_state.get("ended"):
                await interaction.response.send_message(
                    embed=note("Time's up — this round has ended."),
                    ephemeral=True,
                )
                return
            user_id = interaction.user.id
            if user_id in round_state["answered"]:
                await interaction.response.send_message(
                    embed=note("You already answered — your first answer counts."),
                    ephemeral=True,
                )
                return
            round_state["answered"][user_id] = self.index
            letter = LETTERS[self.index]
            await interaction.response.send_message(
                embed=note(f"Locked in: **{letter}** — good luck!"),
                ephemeral=True,
            )

    class TriviaView(discord.ui.View):
        def __init__(self, channel_id, options, disabled=False):
            # timeout=None: the 20-second timer is handled by the
            # command with asyncio.sleep, not by the view timing out.
            super().__init__(timeout=None)
            for i, option in enumerate(options):
                self.add_item(
                    TriviaButton(
                        channel_id,
                        i,
                        f"{LETTERS[i]}. {option}",
                    )
                )
            if disabled:
                for item in self.children:
                    item.disabled = True

    def build_question_embed(question, options, category=None):
        lines = [
            f"**{LETTERS[i]}.** {option}"
            for i, option in enumerate(options)
        ]
        embed = discord.Embed(
            title="❄ Trivia",
            description=f"**{question}**\n\n" + "\n".join(lines),
            color=0x84A5BF,
        )
        if category:
            embed.add_field(name="Category", value=category, inline=False)
        embed.set_footer(
            text=f"You have {ROUND_SECONDS} seconds — your first answer counts! "
            "1 point for a correct answer."
        )
        return embed

    def build_results_embed(question, options, correct_index, winners):
        correct = options[correct_index]
        lines = [
            f"**{LETTERS[i]}.** {option}"
            + (" ✅" if i == correct_index else "")
            for i, option in enumerate(options)
        ]
        embed = discord.Embed(
            title="❄ Trivia — Time's up!",
            description=f"**{question}**\n\n" + "\n".join(lines),
            color=0x84A5BF,
        )
        embed.add_field(
            name="Correct answer",
            value=f"**{LETTERS[correct_index]}. {correct}**",
            inline=False,
        )
        if winners:
            mentions = ", ".join(f"<@{user_id}>" for user_id in winners)
            embed.add_field(
                name=f"Got it right ({len(winners)})",
                value=f"{mentions}\n+1 point each!",
                inline=False,
            )
        else:
            embed.add_field(
                name="Got it right",
                value="Nobody got it right this time.",
                inline=False,
            )
        return embed

    @bot.tree.command(name="trivia", description="Start a trivia round — 20 seconds, 1 point for a correct answer")
    async def trivia(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."),
                ephemeral=True,
            )
            return
        channel_id = interaction.channel_id
        trivia_channel_id = load_trivia_channel(interaction.guild_id)
        if trivia_channel_id is not None and channel_id != trivia_channel_id:
            await interaction.response.send_message(
                embed=note(
                    f"Trivia only runs in <#{trivia_channel_id}> in this server.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if channel_id in active_rounds:
            await interaction.response.send_message(
                embed=note(
                    "A trivia round is already running in this channel — "
                    "wait for it to finish before starting another one.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return

        question_data = await asyncio.to_thread(get_question)
        options = question_data["incorrect_answers"] + [question_data["correct_answer"]]
        random.shuffle(options)
        correct_index = options.index(question_data["correct_answer"])
        category = question_data.get("category")

        round_state = {
            "answered": {},
            "correct_index": correct_index,
            "ended": False,
        }
        active_rounds[channel_id] = round_state

        await interaction.response.send_message(
            embed=build_question_embed(question_data["question"], options, category),
            view=TriviaView(channel_id, options),
        )
        try:
            message = await interaction.original_response()
        except Exception:
            active_rounds.pop(channel_id, None)
            return

        try:
            await asyncio.sleep(ROUND_SECONDS)
            round_state["ended"] = True
            winners = [
                user_id
                for user_id, chosen in round_state["answered"].items()
                if chosen == correct_index
            ]
            if winners:
                scores = load_scores()
                guild_scores = scores.setdefault(str(interaction.guild_id), {})
                for user_id in winners:
                    key = str(user_id)
                    guild_scores[key] = int(guild_scores.get(key, 0)) + 1
                save_scores(scores)
            try:
                await message.edit(
                    embed=build_results_embed(
                        question_data["question"], options, correct_index, winners
                    ),
                    view=TriviaView(channel_id, options, disabled=True),
                )
            except Exception as e:
                print(f"Couldn't edit trivia message {message.id}: {e}")
        finally:
            active_rounds.pop(channel_id, None)

    @bot.tree.command(name="triviasetup", description="Set the channel trivia runs in")
    @app_commands.describe(channel="The channel trivia runs in.")
    @app_commands.checks.has_permissions(manage_channels=True)
    async def triviasetup(interaction: discord.Interaction, channel: discord.TextChannel):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."),
                ephemeral=True,
            )
            return
        save_trivia_channel(interaction.guild_id, channel.id)
        await interaction.response.send_message(
            embed=note(
                f"Trivia will now only run in {channel.mention}. "
                "Use /trivia there to start a round!"
            ),
        )

    @bot.tree.command(name="trivialeaderboard", description="Show the top 10 trivia scorers in this server")
    async def trivialeaderboard(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."),
                ephemeral=True,
            )
            return
        scores = load_scores()
        guild_scores = scores.get(str(interaction.guild_id), {})
        ranked = sorted(
            guild_scores.items(), key=lambda item: item[1], reverse=True
        )[:10]
        if not ranked:
            await interaction.response.send_message(
                embed=note(
                    "No trivia points yet in this server — "
                    "use /trivia to start a round!"
                ),
                ephemeral=True,
            )
            return
        lines = []
        for rank, (user_id, points) in enumerate(ranked, start=1):
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"{rank}.")
            lines.append(
                f"{medal} <@{user_id}> — **{points}** "
                f"point{'s' if points != 1 else ''}"
            )
        embed = discord.Embed(
            title="❄ Trivia Leaderboard",
            description="\n".join(lines),
            color=0x84A5BF,
        )
        await interaction.response.send_message(embed=embed)


# Alias matching the generic `setup(bot)` name some loaders expect.
setup = setup_trivia
