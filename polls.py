"""Polls.

/poll posts a question with one button per option. One vote per user:
tapping a different option moves their vote, tapping their current
option removes it. Buttons show live vote counts; the embed shows a
percentage bar per option. An optional duration (e.g. 1h, 1d) closes
voting at expiry — a background loop checks every 30 seconds, then
disables the buttons and marks the results final.

Data: polls.json, keyed by message id.
"""

import json
import os
import re
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
POLLS_FILE = os.path.join(DATA_DIR, "polls.json")

DURATION_RE = re.compile(r"^(\d+)([smhdw])$")
DURATION_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
MAX_OPTIONS = 5
MIN_OPTIONS = 2
BAR_LENGTH = 10


def load_polls():
    try:
        with open(POLLS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_polls(data):
    with open(POLLS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def parse_duration(text):
    """Parse e.g. '30m', '1h', '1d' into seconds, or None if invalid."""
    if text is None:
        return None
    match = DURATION_RE.match(text.strip())
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    if amount <= 0:
        return None
    return amount * DURATION_SECONDS[unit]


def parse_options(text):
    """One option per line; returns a list of labels or None if invalid."""
    labels = [line.strip() for line in text.splitlines() if line.strip()]
    if len(labels) < MIN_OPTIONS or len(labels) > MAX_OPTIONS:
        return None
    if any(len(label) > 80 for label in labels):
        return None
    if len({label.lower() for label in labels}) != len(labels):
        return None
    return labels


def total_votes(poll):
    return sum(len(opt["voters"]) for opt in poll["options"])


def bar_for(pct):
    filled = int(round(pct / 100 * BAR_LENGTH))
    return "█" * filled + "░" * (BAR_LENGTH - filled)


def build_embed(poll):
    total = total_votes(poll)
    lines = []
    for i, opt in enumerate(poll["options"], start=1):
        count = len(opt["voters"])
        pct = (count / total * 100) if total else 0
        lines.append(
            f"**{i}. {opt['label']}** — {count} vote{'s' if count != 1 else ''} "
            f"({pct:.0f}%)\n{bar_for(pct)}"
        )
    embed = discord.Embed(
        title=poll["question"],
        description="\n\n".join(lines),
        color=0x84A5BF,
    )
    if poll["closed"]:
        embed.set_footer(text=f"Poll closed • {total} total vote{'s' if total != 1 else ''} • Results are final")
    elif poll["ends_at"] is not None:
        ends = datetime.fromtimestamp(poll["ends_at"], tz=timezone.utc)
        embed.set_footer(
            text=f"{total} total vote{'s' if total != 1 else ''} • Voting closes "
            f"{discord.utils.format_dt(ends, 'R')}"
        )
    else:
        embed.set_footer(text=f"{total} total vote{'s' if total != 1 else ''} • No time limit")
    return embed


def setup_polls(bot):
    class PollButton(discord.ui.Button):
        def __init__(self, message_id, index, label, count, total, disabled=False):
            pct = (count / total * 100) if total else 0
            button_label = f"{label} — {count} ({pct:.0f}%)"[:80]
            super().__init__(
                label=button_label,
                style=discord.ButtonStyle.primary,
                custom_id=f"poll_{message_id}_{index}",
                disabled=disabled,
            )
            self.message_id = message_id
            self.index = index

        async def callback(self, interaction):
            polls = load_polls()
            poll = polls.get(str(self.message_id))
            if poll is None:
                await interaction.response.send_message(
                    embed=note("This poll no longer exists."),
                    ephemeral=True,
                )
                return
            if poll["closed"] or (
                poll["ends_at"] is not None and time.time() >= poll["ends_at"]
            ):
                await interaction.response.send_message(
                    embed=note("This poll is closed — voting has ended."),
                    ephemeral=True,
                )
                return
            user_id = interaction.user.id
            current = None
            for i, opt in enumerate(poll["options"]):
                if user_id in opt["voters"]:
                    current = i
                    break
            if current == self.index:
                # Tapping your current option removes your vote.
                poll["options"][self.index]["voters"].remove(user_id)
                message = "Your vote was removed."
            else:
                if current is not None:
                    poll["options"][current]["voters"].remove(user_id)
                poll["options"][self.index]["voters"].append(user_id)
                message = f"Your vote for **{poll['options'][self.index]['label']}** was counted."
            save_polls(polls)
            await interaction.response.edit_message(
                embed=build_embed(poll),
                view=PollView(self.message_id),
            )
            # Confirm quietly without overwriting the poll message.
            try:
                await interaction.followup.send(embed=note(message), ephemeral=True)
            except Exception:
                pass

    class PollView(discord.ui.View):
        def __init__(self, message_id):
            super().__init__(timeout=None)
            self.message_id = message_id
            polls = load_polls()
            poll = polls.get(str(message_id))
            if poll is None:
                return
            total = total_votes(poll)
            for i, opt in enumerate(poll["options"]):
                self.add_item(
                    PollButton(
                        message_id,
                        i,
                        opt["label"],
                        len(opt["voters"]),
                        total,
                        disabled=poll["closed"],
                    )
                )

    async def close_poll(message_id):
        """Mark a poll closed and update its message (buttons disabled)."""
        polls = load_polls()
        poll = polls.get(str(message_id))
        if poll is None or poll["closed"]:
            return False
        poll["closed"] = True
        save_polls(polls)
        try:
            channel = bot.get_channel(poll["channel_id"]) or await bot.fetch_channel(
                poll["channel_id"]
            )
            message = await channel.fetch_message(int(message_id))
        except Exception as e:
            print(f"Couldn't find poll message {message_id} to close it: {e}")
            return False
        try:
            await message.edit(embed=build_embed(poll), view=PollView(int(message_id)))
        except Exception as e:
            print(f"Couldn't edit poll message {message_id} to close it: {e}")
        return True

    @tasks.loop(seconds=30)
    async def check_expiry():
        now = time.time()
        polls = load_polls()
        for message_id, poll in list(polls.items()):
            if not poll["closed"] and poll["ends_at"] is not None and now >= poll["ends_at"]:
                await close_poll(int(message_id))

    @check_expiry.before_loop
    async def _before_expiry():
        await bot.wait_until_ready()

    # Re-register persistent views for open polls so votes keep working
    # after a restart.
    for message_id, poll in load_polls().items():
        if not poll.get("closed", False):
            bot.add_view(PollView(int(message_id)))

    @bot.tree.command(name="poll", description="Start a poll with 2–5 options")
    @app_commands.describe(
        question="The question to ask",
        options="One option per line (2–5 options)",
        duration="Optional time limit, e.g. 30m, 1h, 1d",
    )
    async def poll(
        interaction: discord.Interaction,
        question: str,
        options: str,
        duration: str = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        labels = parse_options(options)
        if labels is None:
            await interaction.response.send_message(
                embed=note(
                    "Give 2–5 options, one per line, each no longer than 80 "
                    "characters and different from the others.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        ends_at = None
        if duration is not None:
            seconds = parse_duration(duration)
            if seconds is None:
                await interaction.response.send_message(
                    embed=note(
                        "That duration doesn't look right — use a number plus "
                        "s, m, h, d or w, e.g. 30m, 1h, 1d.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return
            ends_at = int(time.time()) + seconds
        new_poll = {
            "channel_id": interaction.channel_id,
            "question": question.strip()[:256],
            "options": [{"label": label, "voters": []} for label in labels],
            "ends_at": ends_at,
            "closed": False,
        }
        # Send the embed first, then attach the view once we know the
        # message id (the buttons' custom ids include it).
        await interaction.response.send_message(embed=build_embed(new_poll))
        message = await interaction.original_response()
        polls = load_polls()
        polls[str(message.id)] = new_poll
        save_polls(polls)
        try:
            await message.edit(embed=build_embed(new_poll), view=PollView(message.id))
        except Exception as e:
            print(f"Couldn't attach poll buttons to {message.id}: {e}")

    async def _start_expiry_loop():
        # Started on_ready, not here: tasks.loop.start() needs a running
        # event loop, which does not exist yet when setup runs.
        if not check_expiry.is_running():
            check_expiry.start()

    bot.add_listener(_start_expiry_loop, "on_ready")
