"""Art trades.

Three ways to trade art:
- Collab board: /trade post puts an open collab request on the
  board channel with a Join button — anyone can take it up.
  Joining opens a thread for the two artists with a deadline; both
  press "My side is done" to complete it.
- Matched pairs: /trade queue joins a waiting list. As soon as two
  people are waiting, the bot pairs them, announces it and opens a
  thread, same as a board trade.
- Art for snowflakes: /trade snowflakes lists art for a snowflake
  price. Buying holds the snowflakes in escrow — the artist only
  gets paid when the buyer presses "Received" (or 7 days after the
  artist marks it sent, if the buyer goes quiet). Cancelling before
  the art is sent refunds the buyer in full.

Staff set the channels with /tradesetup. The board channel is
required; snowflake listings and match announcements can have their
own channels, otherwise they use the board. /tradesetup can also
set an art trade role — only members with that role can post, join
the queue or accept trades (staff always can).

Data: arttrade.json (settings, queue, trades).
"""

import json
import os
import time
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import tasks

from levels import get_user, load_levels, save_levels

DATA_DIR = "/data" if os.path.isdir("/data") else "."
TRADE_FILE = os.path.join(DATA_DIR, "arttrade.json")

DEFAULT_DEADLINE_DAYS = 14
MAX_DEADLINE_DAYS = 60
AUTO_RELEASE_DAYS = 7  # escrow releases this long after art is sent

SWAP_COLOR = 0xFF8FAB
SNOWFLAKE_COLOR = 0xBFE3F0
LOG_COLOR = 0x84A5BF


def load_data():
    try:
        with open(TRADE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = {}
    data.setdefault("settings", {})
    data.setdefault("queue", [])
    data.setdefault("trades", {})
    data.setdefault("next_id", 1)
    return data


def save_data(data):
    with open(TRADE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def note(text, color=LOG_COLOR):
    return discord.Embed(description=text, color=color)


def error(text):
    return note(text, color=0xED4245)


def parse_days(text):
    """Deadline days from a modal field -> (days, error)."""
    text = (text or "").strip()
    if not text:
        return DEFAULT_DEADLINE_DAYS, None
    try:
        days = int(text)
    except ValueError:
        return None, "The deadline needs to be a number of days, like 14."
    if days < 1 or days > MAX_DEADLINE_DAYS:
        return None, f"The deadline needs to be between 1 and {MAX_DEADLINE_DAYS} days."
    return days, None


def parse_price(text):
    """Snowflake price from a modal field -> (price, error)."""
    text = (text or "").strip().replace(",", "").replace(" ", "")
    try:
        price = int(text)
    except ValueError:
        return None, "The price needs to be a number of snowflakes, like 500."
    if price < 1:
        return None, "The price needs to be at least 1 snowflake."
    return price, None


def snowflake_balance(user_id):
    return get_user(load_levels(), user_id)["currency"]


def adjust_snowflakes(user_id, delta):
    """Add delta (can be negative) to a balance; returns the new balance."""
    data = load_levels()
    user = get_user(data, user_id)
    user["currency"] += delta
    save_levels(data)
    return user["currency"]


def pop_match(queue, user_id):
    """Take the longest-waiting queue entry that isn't this user."""
    for i, entry in enumerate(queue):
        if entry["user_id"] != user_id:
            return queue.pop(i)
    return None


def has_trade_access(role_id, user_role_ids, staff):
    """Role gate: no role set = open to everyone; staff always pass."""
    if not role_id:
        return True
    if staff:
        return True
    return role_id in (user_role_ids or [])


def deadline_text(trade):
    if not trade.get("deadline"):
        return "no deadline set"
    when = datetime.fromtimestamp(trade["deadline"], tz=timezone.utc)
    return discord.utils.format_dt(when, "R")


def setup_arttrade(bot, log_channel_id=None):
    # ---------- helpers ----------

    def channel_id_for(data, kind):
        """Channel ID for a listing kind, falling back to the board."""
        settings = data["settings"]
        if kind == "snowflakes":
            return settings.get("snowflake_channel_id") or settings.get(
                "board_channel_id"
            )
        if kind == "matched":
            return settings.get("matched_channel_id") or settings.get(
                "board_channel_id"
            )
        return settings.get("board_channel_id")

    async def fetch_channel(channel_id):
        if not channel_id:
            return None
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception:
                channel = None
        return channel

    async def log_trade(text):
        channel = await fetch_channel(log_channel_id)
        if channel is not None:
            try:
                await channel.send(embed=note(text))
            except Exception:
                pass

    def board_embed(trade, status_line=None):
        if trade["type"] == "snowflakes":
            embed = discord.Embed(title="❄ Art for snowflakes", color=SNOWFLAKE_COLOR)
        elif trade["type"] == "matched":
            embed = discord.Embed(title="🎨 Trade match!", color=SWAP_COLOR)
        else:
            embed = discord.Embed(title="🎨 Art collab request", color=SWAP_COLOR)
        if status_line:
            embed.description = status_line
        if trade["type"] == "matched":
            for entry in trade.get("queue_entries", []):
                value = f"Offering: {entry['offering']}\nWanting: {entry['wanting']}"
                if entry.get("examples"):
                    value += f"\nExamples: {entry['examples']}"
                embed.add_field(
                    name=entry["name"], value=value[:1024], inline=False
                )
        else:
            if trade["type"] == "snowflakes":
                embed.add_field(
                    name="Offering", value=trade["offering"][:1024], inline=False
                )
                embed.add_field(
                    name="Price",
                    value=f"❄ **{trade['price']}** snowflakes",
                    inline=True,
                )
            else:
                embed.add_field(
                    name="Collab idea", value=trade["offering"][:1024], inline=False
                )
                embed.add_field(
                    name="Looking for", value=trade["wanting"][:1024], inline=False
                )
            if trade.get("examples"):
                embed.add_field(
                    name="Examples", value=trade["examples"][:1024], inline=False
                )
            embed.add_field(
                name="Deadline",
                value=f"{trade['days']} days after accepting",
                inline=True,
            )
        embed.set_footer(
            text=f"Trade #{trade['id']} · posted by {trade['poster_name']}"
        )
        return embed

    async def update_board_post(trade, status_line):
        """Edit the board/announcement post to show a status, no buttons."""
        channel = await fetch_channel(trade.get("board_channel_id"))
        if channel is None or not trade.get("board_message_id"):
            return None
        try:
            message = await channel.fetch_message(trade["board_message_id"])
            await message.edit(embed=board_embed(trade, status_line), view=None)
            return message
        except Exception:
            return None

    def intro_embed(trade):
        embed = discord.Embed(
            title=f"🎨 Trade #{trade['id']}",
            color=SNOWFLAKE_COLOR if trade["type"] == "snowflakes" else SWAP_COLOR,
        )
        if trade["type"] == "snowflakes":
            embed.description = (
                f"<@{trade['partner_id']}> bought art from "
                f"<@{trade['poster_id']}> for ❄ **{trade['price']}** "
                "snowflakes, held safely until the art is received.\n\n"
                f"**Offering:** {trade['offering']}\n"
                f"**Deadline:** {deadline_text(trade)}\n\n"
                "Artist: post the finished art here, then press "
                "**I've sent the art**. Buyer: press **Received** once "
                "you have it and the snowflakes are released."
            )
        elif trade["type"] == "matched":
            lines = [
                f"<@{trade['poster_id']}> and <@{trade['partner_id']}> "
                "have been paired for an art trade!",
                "",
            ]
            for entry in trade.get("queue_entries", []):
                lines.append(
                    f"**{entry['name']}** — offering: {entry['offering']} · "
                    f"wanting: {entry['wanting']}"
                )
            lines.append("")
            lines.append(f"**Deadline:** {deadline_text(trade)}")
            lines.append(
                "Chat here, swap references, and press **My side is "
                "done** when you've sent your piece. The trade "
                "completes when both of you have."
            )
            embed.description = "\n".join(lines)
        else:
            embed.description = (
                f"<@{trade['partner_id']}> joined "
                f"<@{trade['poster_id']}>'s collab request!\n\n"
                f"**Collab idea:** {trade['offering']}\n"
                f"**Looking for:** {trade['wanting']}\n"
                f"**Deadline:** {deadline_text(trade)}\n\n"
                "Chat here, swap references, and press **My side is "
                "done** when you've sent your piece. The trade "
                "completes when both of you have."
            )
        return embed

    async def start_trade_thread(trade, board_message=None):
        """Open the trade thread and post the intro with buttons."""
        name = f"Trade #{trade['id']} — {trade['poster_name']} & {trade['partner_name']}"
        thread = None
        try:
            if board_message is not None:
                thread = await board_message.create_thread(name=name[:100])
            else:
                channel = await fetch_channel(trade.get("board_channel_id"))
                if channel is not None:
                    thread = await channel.create_thread(
                        name=name[:100], type=discord.ChannelType.public_thread
                    )
        except Exception as e:
            print(f"Couldn't create trade thread: {e}")
        if thread is None:
            return None
        trade["thread_id"] = thread.id
        try:
            await thread.send(
                content=f"<@{trade['poster_id']}> <@{trade['partner_id']}>",
                embed=intro_embed(trade),
                view=ThreadView(trade),
            )
        except Exception as e:
            print(f"Couldn't post trade intro: {e}")
        return thread

    async def thread_note(trade, text):
        thread = await fetch_channel(trade.get("thread_id"))
        if thread is not None:
            try:
                await thread.send(text)
            except Exception:
                pass

    async def complete_trade(data, trade, how):
        trade["status"] = "done"
        paid = 0
        if trade["type"] == "snowflakes" and trade.get("escrow"):
            paid = trade["escrow"]
            trade["escrow"] = 0
            adjust_snowflakes(trade["poster_id"], paid)
        save_data(data)
        await update_board_post(trade, "**Completed ✓**")
        if paid:
            await thread_note(
                trade,
                f"🎉 Trade complete — ❄ **{paid}** snowflakes released to "
                f"<@{trade['poster_id']}>. Thank you both!",
            )
        else:
            await thread_note(trade, "🎉 Trade complete — thank you both!")
        await log_trade(
            f"🎨 Trade #{trade['id']} ({trade['type']}) completed {how}: "
            f"<@{trade['poster_id']}> & <@{trade['partner_id']}>."
        )

    def can_cancel(trade, user_id, is_staff):
        if trade["status"] == "open":
            if user_id == trade["poster_id"] or is_staff:
                return True, None
            return False, "Only the person who posted it (or staff) can cancel that listing."
        if trade["status"] != "active":
            return False, "That trade isn't active anymore."
        if is_staff:
            return True, None
        if user_id not in (trade["poster_id"], trade["partner_id"]):
            return False, "Only the two people in the trade (or staff) can cancel it."
        if trade["type"] == "snowflakes" and trade.get("sent"):
            return False, (
                "The art has been marked as sent, so only staff can cancel "
                "now. Press **Received** if you have it."
            )
        return True, None

    async def cancel_trade(data, trade, by_name):
        refunded = 0
        if trade["type"] == "snowflakes" and trade.get("escrow"):
            refunded = trade["escrow"]
            trade["escrow"] = 0
            adjust_snowflakes(trade["partner_id"], refunded)
        was_open = trade["status"] == "open"
        trade["status"] = "cancelled"
        save_data(data)
        await update_board_post(trade, "**Cancelled**")
        if not was_open:
            text = f"Trade #{trade['id']} was cancelled by {by_name}."
            if refunded:
                text += (
                    f" ❄ **{refunded}** snowflakes refunded to "
                    f"<@{trade['partner_id']}>."
                )
            await thread_note(trade, text)
        await log_trade(
            f"🎨 Trade #{trade['id']} ({trade['type']}) cancelled by {by_name}."
        )
        return refunded

    def is_staff(user):
        perms = getattr(user, "guild_permissions", None)
        return bool(perms and perms.manage_messages)

    async def check_access(interaction):
        """True if the member may use art trades; sends an error if not."""
        role_id = load_data()["settings"].get("role_id")
        if not role_id:
            return True
        member_roles = getattr(interaction.user, "roles", None) or []
        if has_trade_access(
            role_id, [r.id for r in member_roles], is_staff(interaction.user)
        ):
            return True
        await interaction.response.send_message(
            embed=error(
                f"Art trades are for members with the <@&{role_id}> role."
            ),
            ephemeral=True,
        )
        return False

    # ---------- buttons ----------

    class AcceptButton(discord.ui.Button):
        def __init__(self, trade_id):
            super().__init__(
                label="Join collab",
                style=discord.ButtonStyle.success,
                custom_id=f"trade_accept_{trade_id}",
            )
            self.trade_id = trade_id

        async def callback(self, interaction):
            await accept_trade(interaction, self.trade_id)

    class BuyButton(discord.ui.Button):
        def __init__(self, trade):
            super().__init__(
                label=f"Buy for {trade['price']} ❄",
                style=discord.ButtonStyle.success,
                custom_id=f"trade_buy_{trade['id']}",
            )
            self.trade_id = trade["id"]

        async def callback(self, interaction):
            await accept_trade(interaction, self.trade_id)

    class BoardView(discord.ui.View):
        def __init__(self, trade):
            super().__init__(timeout=None)
            if trade["type"] == "snowflakes":
                self.add_item(BuyButton(trade))
            else:
                self.add_item(AcceptButton(trade["id"]))

    class DoneButton(discord.ui.Button):
        def __init__(self, trade_id):
            super().__init__(
                label="My side is done ✓",
                style=discord.ButtonStyle.success,
                custom_id=f"trade_done_{trade_id}",
            )
            self.trade_id = trade_id

        async def callback(self, interaction):
            data = load_data()
            trade = data["trades"].get(str(self.trade_id))
            if trade is None or trade["status"] != "active":
                await interaction.response.send_message(
                    embed=error("That trade isn't active anymore."), ephemeral=True
                )
                return
            if interaction.user.id == trade["poster_id"]:
                side = "poster_done"
            elif interaction.user.id == trade["partner_id"]:
                side = "partner_done"
            else:
                await interaction.response.send_message(
                    embed=error("You're not part of this trade."), ephemeral=True
                )
                return
            if trade.get(side):
                await interaction.response.send_message(
                    embed=note("You've already marked your side done."),
                    ephemeral=True,
                )
                return
            trade[side] = True
            save_data(data)
            await interaction.response.send_message(
                embed=note("Marked done — nice work!"), ephemeral=True
            )
            await thread_note(
                trade, f"✓ <@{interaction.user.id}> has finished their side."
            )
            if trade.get("poster_done") and trade.get("partner_done"):
                await complete_trade(data, trade, "with both sides done")

    class SentButton(discord.ui.Button):
        def __init__(self, trade_id):
            super().__init__(
                label="I've sent the art",
                style=discord.ButtonStyle.primary,
                custom_id=f"trade_sent_{trade_id}",
            )
            self.trade_id = trade_id

        async def callback(self, interaction):
            data = load_data()
            trade = data["trades"].get(str(self.trade_id))
            if trade is None or trade["status"] != "active":
                await interaction.response.send_message(
                    embed=error("That trade isn't active anymore."), ephemeral=True
                )
                return
            if interaction.user.id != trade["poster_id"]:
                await interaction.response.send_message(
                    embed=error("Only the artist can mark the art as sent."),
                    ephemeral=True,
                )
                return
            if trade.get("sent"):
                await interaction.response.send_message(
                    embed=note("Already marked as sent."), ephemeral=True
                )
                return
            trade["sent"] = True
            trade["sent_at"] = time.time()
            save_data(data)
            await interaction.response.send_message(
                embed=note("Marked as sent!"), ephemeral=True
            )
            await thread_note(
                trade,
                f"🎨 <@{trade['poster_id']}> has sent the art. "
                f"<@{trade['partner_id']}>, press **Received** once you "
                "have it so the snowflakes are released. (They release "
                f"automatically in {AUTO_RELEASE_DAYS} days if you "
                "don't.)",
            )

    class ReceivedButton(discord.ui.Button):
        def __init__(self, trade_id):
            super().__init__(
                label="Received ✓",
                style=discord.ButtonStyle.success,
                custom_id=f"trade_received_{trade_id}",
            )
            self.trade_id = trade_id

        async def callback(self, interaction):
            data = load_data()
            trade = data["trades"].get(str(self.trade_id))
            if trade is None or trade["status"] != "active":
                await interaction.response.send_message(
                    embed=error("That trade isn't active anymore."), ephemeral=True
                )
                return
            if interaction.user.id != trade["partner_id"]:
                await interaction.response.send_message(
                    embed=error("Only the buyer can confirm receipt."),
                    ephemeral=True,
                )
                return
            if not trade.get("sent"):
                await interaction.response.send_message(
                    embed=error(
                        "The artist hasn't marked the art as sent yet."
                    ),
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                embed=note("Confirmed — releasing the snowflakes!"),
                ephemeral=True,
            )
            await complete_trade(data, trade, "with the buyer confirming receipt")

    class CancelButton(discord.ui.Button):
        def __init__(self, trade_id):
            super().__init__(
                label="Cancel trade",
                style=discord.ButtonStyle.danger,
                custom_id=f"trade_cancel_{trade_id}",
            )
            self.trade_id = trade_id

        async def callback(self, interaction):
            data = load_data()
            trade = data["trades"].get(str(self.trade_id))
            if trade is None:
                await interaction.response.send_message(
                    embed=error("That trade doesn't exist anymore."),
                    ephemeral=True,
                )
                return
            ok, reason = can_cancel(
                trade, interaction.user.id, is_staff(interaction.user)
            )
            if not ok:
                await interaction.response.send_message(
                    embed=error(reason), ephemeral=True
                )
                return
            refunded = await cancel_trade(
                data, trade, interaction.user.display_name
            )
            text = f"Trade #{trade['id']} cancelled."
            if refunded:
                text += f" ❄ **{refunded}** snowflakes refunded."
            await interaction.response.send_message(
                embed=note(text), ephemeral=True
            )

    class ThreadView(discord.ui.View):
        def __init__(self, trade):
            super().__init__(timeout=None)
            if trade["type"] == "snowflakes":
                self.add_item(SentButton(trade["id"]))
                self.add_item(ReceivedButton(trade["id"]))
            else:
                self.add_item(DoneButton(trade["id"]))
            self.add_item(CancelButton(trade["id"]))

    async def accept_trade(interaction, trade_id):
        """Shared by Join (collab) and Buy (snowflakes) buttons."""
        if not await check_access(interaction):
            return
        data = load_data()
        trade = data["trades"].get(str(trade_id))
        if trade is None or trade["status"] != "open":
            await interaction.response.send_message(
                embed=error("That trade has already been taken."),
                ephemeral=True,
            )
            return
        if interaction.user.id == trade["poster_id"]:
            await interaction.response.send_message(
                embed=error("That's your own listing!"), ephemeral=True
            )
            return
        if trade["type"] == "snowflakes":
            balance = snowflake_balance(interaction.user.id)
            if balance < trade["price"]:
                await interaction.response.send_message(
                    embed=error(
                        f"This costs ❄ **{trade['price']}** snowflakes, "
                        f"but you have **{balance}**. Earn more by "
                        "chatting and levelling up!"
                    ),
                    ephemeral=True,
                )
                return
            # Hold the payment in escrow until the art is received.
            adjust_snowflakes(interaction.user.id, -trade["price"])
            trade["escrow"] = trade["price"]
        await interaction.response.defer(ephemeral=True)
        trade["partner_id"] = interaction.user.id
        trade["partner_name"] = interaction.user.display_name
        trade["status"] = "active"
        trade["deadline"] = time.time() + trade["days"] * 86400
        save_data(data)
        board_message = await update_board_post(
            trade, f"**Taken by <@{interaction.user.id}> — trade in progress**"
        )
        thread = await start_trade_thread(trade, board_message)
        save_data(data)
        if thread is not None:
            text = f"Trade #{trade['id']} started! Head to {thread.mention}."
        else:
            text = (
                f"Trade #{trade['id']} started, but I couldn't open a "
                "thread — please DM each other to arrange it."
            )
            await log_trade(
                f"🎨 Trade #{trade['id']} started but thread creation failed."
            )
        await interaction.followup.send(embed=note(text), ephemeral=True)
        await log_trade(
            f"🎨 Trade #{trade['id']} ({trade['type']}) started: "
            f"<@{trade['poster_id']}> & <@{trade['partner_id']}>."
        )

    # ---------- posting listings ----------

    async def post_listing(interaction, kind, offering, wanting, price, examples, days):
        data = load_data()
        channel = await fetch_channel(channel_id_for(data, kind))
        if channel is None:
            await interaction.response.send_message(
                embed=error(
                    "The trade board isn't set up yet — staff can set it "
                    "with /tradesetup."
                ),
                ephemeral=True,
            )
            return
        trade_id = data["next_id"]
        data["next_id"] += 1
        trade = {
            "id": trade_id,
            "type": kind,
            "status": "open",
            "poster_id": interaction.user.id,
            "poster_name": interaction.user.display_name,
            "partner_id": None,
            "partner_name": None,
            "offering": offering,
            "wanting": wanting,
            "price": price,
            "examples": examples,
            "days": days,
            "escrow": 0,
            "sent": False,
            "poster_done": False,
            "partner_done": False,
            "board_channel_id": channel.id,
            "board_message_id": None,
            "thread_id": None,
            "deadline": None,
            "created_at": time.time(),
        }
        data["trades"][str(trade_id)] = trade
        save_data(data)
        try:
            message = await channel.send(
                embed=board_embed(trade), view=BoardView(trade)
            )
        except Exception as e:
            del data["trades"][str(trade_id)]
            save_data(data)
            await interaction.response.send_message(
                embed=error(f"I couldn't post to the trade board: {e}"),
                ephemeral=True,
            )
            return
        trade["board_message_id"] = message.id
        save_data(data)
        await interaction.response.send_message(
            embed=note(
                f"Posted on the trade board: {message.jump_url}\n"
                f"Trade #{trade_id} — cancel it any time with "
                f"/trade cancel {trade_id}."
            ),
            ephemeral=True,
        )

    class SwapPostModal(discord.ui.Modal, title="Post a collab request"):
        offering = discord.ui.TextInput(
            label="Collab idea",
            placeholder="e.g. let's draw each other's OCs in matching outfits",
            max_length=500,
        )
        wanting = discord.ui.TextInput(
            label="Looking for",
            placeholder="e.g. someone who draws chibis",
            max_length=500,
        )
        examples = discord.ui.TextInput(
            label="Examples link (optional)",
            placeholder="Link to your art examples",
            required=False,
            max_length=300,
        )
        days = discord.ui.TextInput(
            label="Deadline in days (optional)",
            placeholder=f"Default {DEFAULT_DEADLINE_DAYS}",
            required=False,
            max_length=3,
        )

        async def on_submit(self, interaction):
            days, problem = parse_days(self.days.value)
            if problem:
                await interaction.response.send_message(
                    embed=error(problem), ephemeral=True
                )
                return
            await post_listing(
                interaction,
                "swap",
                self.offering.value.strip(),
                self.wanting.value.strip(),
                None,
                self.examples.value.strip(),
                days,
            )

    class SnowflakePostModal(discord.ui.Modal, title="Sell art for snowflakes"):
        offering = discord.ui.TextInput(
            label="What you'll draw",
            placeholder="e.g. a coloured headshot of your OC",
            max_length=500,
        )
        price = discord.ui.TextInput(
            label="Price in snowflakes",
            placeholder="e.g. 500",
            max_length=10,
        )
        examples = discord.ui.TextInput(
            label="Examples link (optional)",
            placeholder="Link to your art examples",
            required=False,
            max_length=300,
        )
        days = discord.ui.TextInput(
            label="Deadline in days (optional)",
            placeholder=f"Default {DEFAULT_DEADLINE_DAYS}",
            required=False,
            max_length=3,
        )

        async def on_submit(self, interaction):
            price, problem = parse_price(self.price.value)
            if problem:
                await interaction.response.send_message(
                    embed=error(problem), ephemeral=True
                )
                return
            days, problem = parse_days(self.days.value)
            if problem:
                await interaction.response.send_message(
                    embed=error(problem), ephemeral=True
                )
                return
            await post_listing(
                interaction,
                "snowflakes",
                self.offering.value.strip(),
                None,
                price,
                self.examples.value.strip(),
                days,
            )

    class QueueModal(discord.ui.Modal, title="Join the trade queue"):
        offering = discord.ui.TextInput(
            label="What you'll draw",
            placeholder="e.g. a chibi fullbody of your OC",
            max_length=500,
        )
        wanting = discord.ui.TextInput(
            label="What you'd like in return",
            placeholder="e.g. a headshot of my character",
            max_length=500,
        )
        examples = discord.ui.TextInput(
            label="Examples link (optional)",
            placeholder="Link to your art examples",
            required=False,
            max_length=300,
        )

        async def on_submit(self, interaction):
            data = load_data()
            channel = await fetch_channel(channel_id_for(data, "matched"))
            if channel is None:
                await interaction.response.send_message(
                    embed=error(
                        "The trade board isn't set up yet — staff can set "
                        "it with /tradesetup."
                    ),
                    ephemeral=True,
                )
                return
            if any(e["user_id"] == interaction.user.id for e in data["queue"]):
                await interaction.response.send_message(
                    embed=error(
                        "You're already in the queue. Leave with "
                        "/trade leave if you change your mind."
                    ),
                    ephemeral=True,
                )
                return
            entry = {
                "user_id": interaction.user.id,
                "name": interaction.user.display_name,
                "offering": self.offering.value.strip(),
                "wanting": self.wanting.value.strip(),
                "examples": self.examples.value.strip(),
                "joined_at": time.time(),
            }
            match = pop_match(data["queue"], interaction.user.id)
            if match is None:
                data["queue"].append(entry)
                save_data(data)
                await interaction.response.send_message(
                    embed=note(
                        "You're in the trade queue! As soon as someone "
                        "else joins, I'll pair you up and open a thread "
                        "for you both."
                    ),
                    ephemeral=True,
                )
                return
            # Pair them up.
            await interaction.response.defer(ephemeral=True)
            trade_id = data["next_id"]
            data["next_id"] += 1
            trade = {
                "id": trade_id,
                "type": "matched",
                "status": "active",
                "poster_id": match["user_id"],
                "poster_name": match["name"],
                "partner_id": interaction.user.id,
                "partner_name": interaction.user.display_name,
                "offering": match["offering"],
                "wanting": match["wanting"],
                "price": None,
                "examples": match.get("examples", ""),
                "queue_entries": [match, entry],
                "days": DEFAULT_DEADLINE_DAYS,
                "escrow": 0,
                "sent": False,
                "poster_done": False,
                "partner_done": False,
                "board_channel_id": channel.id,
                "board_message_id": None,
                "thread_id": None,
                "deadline": time.time() + DEFAULT_DEADLINE_DAYS * 86400,
                "created_at": time.time(),
            }
            data["trades"][str(trade_id)] = trade
            save_data(data)
            announcement = None
            try:
                announcement = await channel.send(
                    content=f"<@{match['user_id']}> <@{interaction.user.id}>",
                    embed=board_embed(
                        trade,
                        f"<@{match['user_id']}> and "
                        f"<@{interaction.user.id}> have been paired!",
                    ),
                )
                trade["board_message_id"] = announcement.id
                save_data(data)
            except Exception as e:
                print(f"Couldn't post match announcement: {e}")
            thread = await start_trade_thread(trade, announcement)
            save_data(data)
            if thread is not None:
                text = (
                    f"You've been matched with {match['name']}! "
                    f"Head to {thread.mention}."
                )
            else:
                text = (
                    f"You've been matched with {match['name']}, but I "
                    "couldn't open a thread — please DM each other."
                )
            await interaction.followup.send(embed=note(text), ephemeral=True)
            await log_trade(
                f"🎨 Trade #{trade_id} (matched) started: "
                f"<@{trade['poster_id']}> & <@{trade['partner_id']}>."
            )

    # ---------- commands ----------

    trade_group = app_commands.Group(
        name="trade", description="Art trades, matches and snowflake art"
    )

    @trade_group.command(
        name="post", description="Post an art collab request on the board"
    )
    async def trade_post(interaction: discord.Interaction):
        if await check_access(interaction):
            await interaction.response.send_modal(SwapPostModal())

    @trade_group.command(
        name="snowflakes", description="List art for sale for snowflakes"
    )
    async def trade_snowflakes(interaction: discord.Interaction):
        if await check_access(interaction):
            await interaction.response.send_modal(SnowflakePostModal())

    @trade_group.command(
        name="queue", description="Join the queue to be matched with a trade partner"
    )
    async def trade_queue(interaction: discord.Interaction):
        if await check_access(interaction):
            await interaction.response.send_modal(QueueModal())

    @trade_group.command(name="leave", description="Leave the trade queue")
    async def trade_leave(interaction: discord.Interaction):
        data = load_data()
        before = len(data["queue"])
        data["queue"] = [
            e for e in data["queue"] if e["user_id"] != interaction.user.id
        ]
        if len(data["queue"]) == before:
            await interaction.response.send_message(
                embed=note("You're not in the trade queue."), ephemeral=True
            )
            return
        save_data(data)
        await interaction.response.send_message(
            embed=note("You've left the trade queue."), ephemeral=True
        )

    @trade_group.command(name="list", description="See your open and active trades")
    async def trade_list(interaction: discord.Interaction):
        data = load_data()
        mine = [
            t
            for t in data["trades"].values()
            if interaction.user.id in (t["poster_id"], t.get("partner_id"))
            and t["status"] in ("open", "active")
        ]
        mine.sort(key=lambda t: t["id"])
        embed = discord.Embed(title="🎨 Your trades", color=SWAP_COLOR)
        if any(e["user_id"] == interaction.user.id for e in data["queue"]):
            embed.description = "You're in the trade queue, waiting for a match."
        if not mine and not embed.description:
            embed.description = (
                "No open or active trades. Post one with /trade post, "
                "sell art with /trade snowflakes, or join /trade queue."
            )
        for trade in mine[:10]:
            if trade["status"] == "open":
                detail = "open on the board, waiting to be taken"
            else:
                other = (
                    trade["partner_name"]
                    if interaction.user.id == trade["poster_id"]
                    else trade["poster_name"]
                )
                detail = f"active with {other} · due {deadline_text(trade)}"
            embed.add_field(
                name=f"Trade #{trade['id']} ({trade['type']})",
                value=detail,
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @trade_group.command(name="cancel", description="Cancel one of your trades")
    @app_commands.describe(trade_id="The trade number, from /trade list")
    async def trade_cancel(interaction: discord.Interaction, trade_id: int):
        data = load_data()
        trade = data["trades"].get(str(trade_id))
        if trade is None:
            await interaction.response.send_message(
                embed=error(f"There's no trade #{trade_id}."), ephemeral=True
            )
            return
        ok, reason = can_cancel(
            trade, interaction.user.id, is_staff(interaction.user)
        )
        if not ok:
            await interaction.response.send_message(
                embed=error(reason), ephemeral=True
            )
            return
        refunded = await cancel_trade(data, trade, interaction.user.display_name)
        text = f"Trade #{trade_id} cancelled."
        if refunded:
            text += f" ❄ **{refunded}** snowflakes refunded."
        await interaction.response.send_message(embed=note(text), ephemeral=True)

    bot.tree.add_command(trade_group)

    @bot.tree.command(
        name="tradesetup",
        description="Set the art trade channels and role (staff)",
    )
    @app_commands.describe(
        board="Channel for the trade board",
        snowflakes="Channel for snowflake art listings (default: board)",
        matched="Channel for match announcements (default: board)",
        role="Only members with this role can use art trades",
        clear_role="Remove the role gate so everyone can trade",
        create="Create any missing trade channels for you",
        category="Category to create channels in (default: this channel's)",
    )
    async def tradesetup(
        interaction: discord.Interaction,
        board: discord.TextChannel = None,
        snowflakes: discord.TextChannel = None,
        matched: discord.TextChannel = None,
        role: discord.Role = None,
        clear_role: bool = False,
        create: bool = False,
        category: discord.CategoryChannel = None,
    ):
        perms = getattr(interaction.user, "guild_permissions", None)
        if not (perms and perms.manage_channels):
            await interaction.response.send_message(
                embed=error(
                    "You need the Manage Channels permission to set the "
                    "trade channels."
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        settings = data["settings"]
        changed = []
        if create:
            # Create any trade channels that aren't set up yet.
            plan = [
                (
                    "board_channel_id",
                    "🔄・art-trades",
                    "Art collab requests — post with /trade post, "
                    "join with the button.",
                    "Trade board",
                ),
                (
                    "snowflake_channel_id",
                    "❄️・snowflake-art",
                    "Art for snowflakes — list with /trade snowflakes.",
                    "Snowflake listings",
                ),
                (
                    "matched_channel_id",
                    "🎨・trade-matches",
                    "Art trade matches from /trade queue.",
                    "Match announcements",
                ),
            ]
            target_category = category or getattr(
                interaction.channel, "category", None
            )
            for key, name, topic, label in plan:
                existing = await fetch_channel(settings.get(key))
                if existing is not None:
                    changed.append(f"{label}: {existing.mention} (already set)")
                    continue
                # Adopt a same-named channel (e.g. made by /layoutsetup)
                # instead of creating a duplicate.
                existing = discord.utils.get(
                    interaction.guild.text_channels, name=name
                )
                if existing is not None:
                    settings[key] = existing.id
                    save_data(data)
                    changed.append(f"{label}: {existing.mention} (found)")
                    continue
                try:
                    channel = await interaction.guild.create_text_channel(
                        name, category=target_category, topic=topic
                    )
                except discord.Forbidden:
                    await interaction.response.send_message(
                        embed=error(
                            "I need the Manage Channels permission to "
                            "create the trade channels."
                        ),
                        ephemeral=True,
                    )
                    return
                except Exception as e:
                    await interaction.response.send_message(
                        embed=error(f"I couldn't create {name}: {e}"),
                        ephemeral=True,
                    )
                    return
                settings[key] = channel.id
                save_data(data)  # save each one, in case a later one fails
                changed.append(f"{label}: {channel.mention} (created)")
        if board is not None:
            settings["board_channel_id"] = board.id
            changed.append(f"Trade board: {board.mention}")
        if snowflakes is not None:
            settings["snowflake_channel_id"] = snowflakes.id
            changed.append(f"Snowflake listings: {snowflakes.mention}")
        if matched is not None:
            settings["matched_channel_id"] = matched.id
            changed.append(f"Match announcements: {matched.mention}")
        if clear_role:
            settings.pop("role_id", None)
            changed.append("Art trade role: cleared — open to everyone")
        elif role is not None:
            settings["role_id"] = role.id
            changed.append(f"Art trade role: {role.mention}")
        if changed:
            save_data(data)
            await interaction.response.send_message(
                embed=note("Saved!\n" + "\n".join(changed)), ephemeral=True
            )
            return

        def show(key, fallback="not set — run /tradesetup to choose"):
            channel_id = settings.get(key)
            return f"<#{channel_id}>" if channel_id else fallback

        board_id = settings.get("board_channel_id")
        snow_fallback = (
            f"<#{board_id}> (same as board)" if board_id else "not set"
        )
        role_id = settings.get("role_id")
        role_line = (
            f"<@&{role_id}>" if role_id else "not set — open to everyone"
        )
        await interaction.response.send_message(
            embed=note(
                f"Trade board: {show('board_channel_id')}\n"
                f"Snowflake listings: {show('snowflake_channel_id', snow_fallback)}\n"
                f"Match announcements: {show('matched_channel_id', snow_fallback)}\n"
                f"Art trade role: {role_line}"
            ),
            ephemeral=True,
        )

    # ---------- deadline reminders + escrow auto-release ----------

    @tasks.loop(hours=1)
    async def check_trades():
        data = load_data()
        now = time.time()
        changed = False
        for trade in list(data["trades"].values()):
            if trade["status"] != "active":
                continue
            # Buyer went quiet after the art was sent: release escrow.
            if (
                trade["type"] == "snowflakes"
                and trade.get("sent")
                and trade.get("sent_at")
                and now - trade["sent_at"] > AUTO_RELEASE_DAYS * 86400
            ):
                await thread_note(
                    trade,
                    f"It's been {AUTO_RELEASE_DAYS} days since the art "
                    "was sent with no confirmation, so the snowflakes "
                    "are being released to the artist.",
                )
                await complete_trade(data, trade, "by auto-release")
                changed = True
                continue
            deadline = trade.get("deadline")
            if not deadline:
                continue
            if now > deadline and not trade.get("reminded_overdue"):
                trade["reminded_overdue"] = True
                changed = True
                text = (
                    f"⏰ <@{trade['poster_id']}> <@{trade['partner_id']}> "
                    f"this trade's deadline has passed. Please finish up "
                    "or cancel the trade if it's not going ahead."
                )
                if trade["type"] == "snowflakes" and not trade.get("sent"):
                    text += (
                        " Buyer: you can cancel for a full snowflake "
                        "refund since the art hasn't been sent."
                    )
                await thread_note(trade, text)
            elif (
                deadline - now < 86400
                and now < deadline
                and not trade.get("reminded_soon")
            ):
                trade["reminded_soon"] = True
                changed = True
                await thread_note(
                    trade,
                    f"⏰ <@{trade['poster_id']}> <@{trade['partner_id']}> "
                    f"friendly reminder: this trade is due "
                    f"{deadline_text(trade)}.",
                )
        if changed:
            save_data(data)

    @check_trades.before_loop
    async def before_check_trades():
        await bot.wait_until_ready()

    async def _start_on_ready():
        if not check_trades.is_running():
            check_trades.start()

    bot.add_listener(_start_on_ready, "on_ready")

    # Keep board/thread buttons working after a restart.
    for trade in load_data()["trades"].values():
        if trade["status"] == "open":
            bot.add_view(BoardView(trade))
        elif trade["status"] == "active":
            bot.add_view(ThreadView(trade))
