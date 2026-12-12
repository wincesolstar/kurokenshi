"""Giveaways.

Staff run /giveaway to post a giveaway message with an Enter button.
Members click to enter; a background loop checks every 30 seconds and
draws winners at random when the giveaway ends. Staff can also end a
giveaway early with /giveawayend or pick new winners with
/giveawayreroll (previous winners are excluded).

Data: giveaways.json, keyed by message ID:
  {channel_id, prize, ends_at (unix), winners, entrants: [user_ids],
   ended: bool, winner_ids: [], host_id}
"""

import json
import os
import random
import re
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

DATA_DIR = "/data" if os.path.isdir("/data") else "."
GIVEAWAYS_FILE = os.path.join(DATA_DIR, "giveaways.json")

MAX_DURATION = 7 * 24 * 60 * 60  # 7 days, in seconds
DURATION_RE = re.compile(r"^(\d+)([smhdw])$")
DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
EMBED_COLOR = 0x84A5BF


def load_giveaways():
    try:
        with open(GIVEAWAYS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_giveaways(data):
    with open(GIVEAWAYS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def parse_duration(text):
    """Parse e.g. 10m / 1h / 1d into seconds, or None if invalid."""
    match = DURATION_RE.match((text or "").strip().lower())
    if not match:
        return None
    amount, unit = int(match.group(1)), match.group(2)
    seconds = amount * DURATION_UNITS[unit]
    if seconds <= 0 or seconds > MAX_DURATION:
        return None
    return seconds


def ends_at_text(ends_at):
    return discord.utils.format_dt(
        datetime.fromtimestamp(ends_at, tz=timezone.utc), "R"
    )


def giveaway_embed(giveaway):
    """The live embed shown on the giveaway message."""
    embed = discord.Embed(
        title="🎉 Giveaway!",
        description=f"**{giveaway['prize']}**",
        color=EMBED_COLOR,
    )
    embed.add_field(name="Ends", value=ends_at_text(giveaway["ends_at"]), inline=True)
    embed.add_field(
        name="Winners", value=str(giveaway["winners"]), inline=True
    )
    embed.add_field(
        name="Entries",
        value=f"**{len(giveaway['entrants'])}**",
        inline=True,
    )
    embed.add_field(
        name="How to enter",
        value="Click the **Enter** button below!",
        inline=False,
    )
    host_id = giveaway.get("host_id")
    if host_id:
        embed.set_footer(text=f"Hosted by <@{host_id}>")
    return embed


def ended_embed(giveaway):
    """The embed shown once a giveaway has ended."""
    embed = discord.Embed(
        title="🎉 Giveaway ended",
        description=f"**{giveaway['prize']}**",
        color=EMBED_COLOR,
    )
    if giveaway["winner_ids"]:
        winners = " ".join(f"<@{uid}>" for uid in giveaway["winner_ids"])
        embed.add_field(name="Winner(s)", value=winners, inline=False)
    else:
        embed.add_field(
            name="Winner(s)", value="Nobody entered this giveaway.", inline=False
        )
    embed.add_field(
        name="Entries",
        value=f"**{len(giveaway['entrants'])}**",
        inline=True,
    )
    return embed


def setup_giveaways(bot):
    async def get_message(channel_id, message_id):
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find giveaway channel {channel_id}: {e}")
                return None, None
        try:
            message = await channel.fetch_message(message_id)
        except Exception as e:
            print(f"Couldn't find giveaway message {message_id}: {e}")
            return channel, None
        return channel, message

    async def finish_giveaway(message_id):
        """Pick winners, edit the giveaway message and announce them.

        Returns the list of winner user IDs (empty if nobody entered),
        or None if the giveaway doesn't exist / already ended.
        """
        data = load_giveaways()
        giveaway = data.get(str(message_id))
        if giveaway is None or giveaway["ended"]:
            return None
        entrants = list(giveaway["entrants"])
        winner_ids = (
            random.sample(entrants, min(giveaway["winners"], len(entrants)))
            if entrants
            else []
        )
        giveaway["ended"] = True
        giveaway["winner_ids"] = winner_ids
        save_giveaways(data)

        channel, message = await get_message(
            giveaway["channel_id"], int(message_id)
        )
        if channel is None:
            return winner_ids
        if message is not None:
            try:
                await message.edit(embed=ended_embed(giveaway), view=None)
            except Exception as e:
                print(f"Couldn't edit ended giveaway {message_id}: {e}")
        if winner_ids:
            mentions = " ".join(f"<@{uid}>" for uid in winner_ids)
            text = (
                f"🎉 Congratulations {mentions}! You won "
                f"**{giveaway['prize']}**!"
            )
        else:
            text = (
                f"The giveaway for **{giveaway['prize']}** ended, "
                "but nobody entered."
            )
        try:
            await channel.send(embed=note(text))
        except Exception as e:
            print(f"Couldn't send giveaway announcement: {e}")
        return winner_ids

    class EnterButton(discord.ui.Button):
        def __init__(self, message_id):
            super().__init__(
                label="Enter 🎉",
                style=discord.ButtonStyle.primary,
                custom_id=f"giveaway_enter_{message_id}",
            )
            self.message_id = str(message_id)

        async def callback(self, interaction):
            if interaction.user.bot:
                await interaction.response.send_message(
                    embed=note("Bots can't enter giveaways."),
                    ephemeral=True,
                )
                return
            data = load_giveaways()
            giveaway = data.get(self.message_id)
            if giveaway is None:
                await interaction.response.send_message(
                    embed=note("This giveaway doesn't exist anymore."),
                    ephemeral=True,
                )
                return
            if giveaway["ended"]:
                await interaction.response.send_message(
                    embed=note("This giveaway has already ended."),
                    ephemeral=True,
                )
                return
            if interaction.user.id in giveaway["entrants"]:
                await interaction.response.send_message(
                    embed=note("You're already in this giveaway!"),
                    ephemeral=True,
                )
                return
            giveaway["entrants"].append(interaction.user.id)
            save_giveaways(data)
            # Refresh the entries count on the giveaway message.
            try:
                await interaction.message.edit(
                    embed=giveaway_embed(giveaway),
                    view=GiveawayView(self.message_id),
                )
            except Exception:
                pass
            await interaction.response.send_message(
                embed=note(
                    f"You're in! Good luck — the giveaway for "
                    f"**{giveaway['prize']}** ends "
                    f"{ends_at_text(giveaway['ends_at'])}."
                ),
                ephemeral=True,
            )

    class GiveawayView(discord.ui.View):
        def __init__(self, message_id):
            super().__init__(timeout=None)
            self.add_item(EnterButton(message_id))

    async def require_guild_and_staff(interaction):
        """Guild-only + Manage Messages check. Returns True if OK."""
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."),
                ephemeral=True,
            )
            return False
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Messages permission to do that.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return False
        return True

    @bot.tree.command(
        name="giveaway",
        description="Start a giveaway (staff)",
    )
    @app_commands.describe(
        prize="What the winner(s) get",
        duration="How long it runs, e.g. 10m, 1h, 1d (max 7d)",
        winners="How many winners to pick (default 1)",
    )
    async def giveaway(
        interaction: discord.Interaction,
        prize: str,
        duration: str,
        winners: int = 1,
    ):
        if not await require_guild_and_staff(interaction):
            return
        seconds = parse_duration(duration)
        if seconds is None:
            await interaction.response.send_message(
                embed=note(
                    "That duration doesn't work — use a number plus "
                    "s, m, h, d or w, e.g. `10m`, `1h` or `1d` "
                    "(max 7d).",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if winners < 1:
            await interaction.response.send_message(
                embed=note("There needs to be at least 1 winner.", color=0xED4245),
                ephemeral=True,
            )
            return
        ends_at = int(time.time()) + seconds
        new_giveaway = {
            "channel_id": interaction.channel_id,
            "prize": prize,
            "ends_at": ends_at,
            "winners": winners,
            "entrants": [],
            "ended": False,
            "winner_ids": [],
            "host_id": interaction.user.id,
        }
        await interaction.response.send_message(embed=giveaway_embed(new_giveaway))
        message = await interaction.original_response()
        data = load_giveaways()
        data[str(message.id)] = new_giveaway
        save_giveaways(data)
        try:
            await message.edit(
                embed=giveaway_embed(new_giveaway),
                view=GiveawayView(message.id),
            )
        except Exception as e:
            print(f"Couldn't attach Enter button to giveaway: {e}")

    @bot.tree.command(
        name="giveawayend",
        description="End a giveaway early and pick its winners (staff)",
    )
    @app_commands.describe(message_id="The message ID of the giveaway message")
    async def giveawayend(interaction: discord.Interaction, message_id: str):
        if not await require_guild_and_staff(interaction):
            return
        if not message_id.strip().isdigit():
            await interaction.response.send_message(
                embed=note("That doesn't look like a message ID.", color=0xED4245),
                ephemeral=True,
            )
            return
        data = load_giveaways()
        giveaway = data.get(message_id.strip())
        if giveaway is None:
            await interaction.response.send_message(
                embed=note("I couldn't find a giveaway with that message ID."),
                ephemeral=True,
            )
            return
        if giveaway["ended"]:
            await interaction.response.send_message(
                embed=note("That giveaway has already ended."),
                ephemeral=True,
            )
            return
        winner_ids = await finish_giveaway(message_id.strip())
        if winner_ids:
            mentions = " ".join(f"<@{uid}>" for uid in winner_ids)
            text = f"Giveaway ended early — winner(s): {mentions} 🎉"
        else:
            text = "Giveaway ended early — nobody had entered."
        await interaction.response.send_message(embed=note(text), ephemeral=True)

    @bot.tree.command(
        name="giveawayreroll",
        description="Pick new winner(s) for an ended giveaway (staff)",
    )
    @app_commands.describe(message_id="The message ID of the giveaway message")
    async def giveawayreroll(interaction: discord.Interaction, message_id: str):
        if not await require_guild_and_staff(interaction):
            return
        if not message_id.strip().isdigit():
            await interaction.response.send_message(
                embed=note("That doesn't look like a message ID.", color=0xED4245),
                ephemeral=True,
            )
            return
        data = load_giveaways()
        giveaway = data.get(message_id.strip())
        if giveaway is None:
            await interaction.response.send_message(
                embed=note("I couldn't find a giveaway with that message ID."),
                ephemeral=True,
            )
            return
        if not giveaway["ended"]:
            await interaction.response.send_message(
                embed=note(
                    "That giveaway hasn't ended yet — end it first with "
                    "/giveawayend."
                ),
                ephemeral=True,
            )
            return
        previous = set(giveaway["winner_ids"])
        eligible = [uid for uid in giveaway["entrants"] if uid not in previous]
        if not eligible:
            await interaction.response.send_message(
                embed=note(
                    "There's nobody left to reroll to — every entrant "
                    "has already won.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        new_winners = random.sample(
            eligible, min(giveaway["winners"], len(eligible))
        )
        giveaway["winner_ids"] = list(previous) + new_winners
        save_giveaways(data)
        channel, message = await get_message(
            giveaway["channel_id"], int(message_id.strip())
        )
        mentions = " ".join(f"<@{uid}>" for uid in new_winners)
        if message is not None:
            try:
                await message.edit(embed=ended_embed(giveaway), view=None)
            except Exception as e:
                print(f"Couldn't edit rerolled giveaway: {e}")
        if channel is not None:
            try:
                await channel.send(
                    embed=note(
                        f"🎉 Reroll! New winner(s) for "
                        f"**{giveaway['prize']}**: {mentions}"
                    )
                )
            except Exception as e:
                print(f"Couldn't send reroll announcement: {e}")
        await interaction.response.send_message(
            embed=note(f"Rerolled — new winner(s): {mentions} 🎉"),
            ephemeral=True,
        )

    @tasks.loop(seconds=30)
    async def check_giveaways():
        data = load_giveaways()
        now = int(time.time())
        due = [
            mid
            for mid, g in data.items()
            if not g["ended"] and g["ends_at"] <= now
        ]
        for message_id in due:
            await finish_giveaway(message_id)

    @check_giveaways.before_loop
    async def _before_check_giveaways():
        await bot.wait_until_ready()

    async def on_ready():
        if not check_giveaways.is_running():
            check_giveaways.start()

    bot.add_listener(on_ready, "on_ready")

    # Re-register persistent Enter views after a restart so the buttons
    # on giveaways that haven't ended keep working.
    for message_id, giveaway in load_giveaways().items():
        if not giveaway.get("ended"):
            bot.add_view(GiveawayView(message_id))