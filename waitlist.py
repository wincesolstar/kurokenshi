"""Waitlist for shop/commission orders.

Staff run /waitlistsetup to pick the waitlist channel and the active
orders queue channel. Order tickets (only order tickets — not support
tickets or modmail) get an "Add to waitlist" button: the ticket opener
or staff can add the order to the waitlist, where it gets the next
queue number. Staff then /waitlistaccept or /waitlistdeny a number,
or /waitlistlist to see who's waiting.

State lives in waitlist.json: the two channel IDs, a persistent
next_number counter (numbers are never reused or renumbered), and
every entry (waiting, accepted and denied — accepted/denied stay
in the file as history; /waitlistlist only shows waiting ones).

The button reads the ticket's opener and order ref from tickets.json
at click time, so it still works after a restart — nothing about the
ticket is stored on the view itself. This module does NOT import
tickets.py; tickets.py imports the button from here (one-way).
"""

import json
import os
import tempfile

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
WAITLIST_FILE = os.path.join(DATA_DIR, "waitlist.json")
TICKETS_FILE = os.path.join(DATA_DIR, "tickets.json")

EMBED_COLOR = 0xFF8FAB  # same pink as the ticket embeds

WAITLIST_BUTTON_ID = "waitlist_add"


def default_data():
    return {
        "next_number": 1,
        "waitlist_channel_id": None,
        "queue_channel_id": None,
        "entries": {},
    }


def load_data():
    try:
        with open(WAITLIST_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                return default_data()
            data.setdefault("next_number", 1)
            data.setdefault("waitlist_channel_id", None)
            data.setdefault("queue_channel_id", None)
            data.setdefault("entries", {})
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        return default_data()


def save_data(data):
    """Atomic write: temp file in the same directory + os.replace."""
    directory = os.path.dirname(os.path.abspath(WAITLIST_FILE))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".waitlist-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, WAITLIST_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def load_ticket_state():
    """Read tickets.json directly (no import of tickets.py)."""
    try:
        with open(TICKETS_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)
            return state if isinstance(state, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def entry_embed(entry):
    """The shared waitlist / queue-channel embed format.

    Same helper for both channels, so the two embeds are identical:
    user mention, order ID, queue number, ticket thread mention.
    """
    number = entry["queue_number"]
    embed = discord.Embed(
        title=f"Waitlist — #{number}",
        description=f"<@{entry['user_id']}>",
        color=EMBED_COLOR,
    )
    embed.add_field(name="Customer", value=f"<@{entry['user_id']}>", inline=True)
    embed.add_field(
        name="Order ID", value=entry.get("order_ref") or "—", inline=True
    )
    embed.add_field(name="Queue number", value=str(number), inline=True)
    embed.add_field(
        name="Ticket",
        value=f"<#{entry['ticket_thread_id']}>",
        inline=False,
    )
    return embed


async def get_channel(bot, channel_id):
    if channel_id is None:
        return None
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except Exception as e:
            print(f"Couldn't find channel {channel_id}: {e}")
            return None
    return channel


def waiting_entry_by_number(data, number):
    for entry in data["entries"].values():
        if entry.get("queue_number") == number and entry.get("status") == "waiting":
            return entry
    return None


def waiting_entry_by_thread(data, thread_id):
    for entry in data["entries"].values():
        if (
            entry.get("ticket_thread_id") == thread_id
            and entry.get("status") == "waiting"
        ):
            return entry
    return None


async def delete_waitlist_message(bot, data, entry):
    """Delete the entry's waitlist-channel embed; tolerate it already being gone."""
    message_id = entry.get("waitlist_message_id")
    channel_id = data.get("waitlist_channel_id")
    if not message_id or not channel_id:
        return
    try:
        channel = await get_channel(bot, channel_id)
        if channel is None:
            return
        message = await channel.fetch_message(message_id)
        await message.delete()
    except Exception as e:
        print(f"Couldn't delete waitlist message {message_id}: {e}")


class WaitlistAddButton(discord.ui.Button):
    """The "Add to waitlist" button on order ticket posts.

    Fixed custom_id so the persistent view can handle clicks after a
    restart. The ticket's opener and order ref come from tickets.json
    at click time, not from the view.
    """

    def __init__(self):
        super().__init__(
            label="Add to waitlist",
            style=discord.ButtonStyle.primary,
            custom_id=WAITLIST_BUTTON_ID,
        )

    async def callback(self, interaction: discord.Interaction):
        thread = interaction.channel
        ticket_state = load_ticket_state()
        info = ticket_state.get(str(thread.id)) if thread is not None else None
        if info is None:
            await interaction.response.send_message(
                embed=note("Couldn't find this ticket."),
                ephemeral=True,
            )
            return
        opener_id = info.get("user_id")
        order_ref = info.get("order_ref") or ""
        is_owner = interaction.user.id == opener_id
        is_staff = bool(
            interaction.guild is not None
            and interaction.user.guild_permissions.manage_threads
        )
        if not (is_owner or is_staff):
            await interaction.response.send_message(
                embed=note("Only the ticket opener or staff can add this order to the waitlist."),
                ephemeral=True,
            )
            return

        data = load_data()
        if data.get("waitlist_channel_id") is None:
            await interaction.response.send_message(
                embed=note("The waitlist isn't set up yet — ask staff to run /waitlistsetup first."),
                ephemeral=True,
            )
            return
        existing = waiting_entry_by_thread(data, thread.id)
        if existing is not None:
            await interaction.response.send_message(
                embed=note(
                    f"This order is already on the waitlist — it's number {existing['queue_number']}."
                ),
                ephemeral=True,
            )
            return

        waitlist_channel = await get_channel(interaction.client, data["waitlist_channel_id"])
        if waitlist_channel is None:
            await interaction.response.send_message(
                embed=note("Couldn't find the waitlist channel — ask staff to check /waitlistsetup."),
                ephemeral=True,
            )
            return

        number = data["next_number"]
        entry = {
            "queue_number": number,
            "user_id": opener_id,
            "order_ref": order_ref,
            "ticket_thread_id": thread.id,
            "status": "waiting",
            "waitlist_message_id": None,
        }
        data["entries"][str(number)] = entry
        data["next_number"] = number + 1
        save_data(data)
        try:
            message = await waitlist_channel.send(embed=entry_embed(entry))
        except Exception as e:
            print(f"Couldn't post to the waitlist channel: {e}")
            del data["entries"][str(number)]
            data["next_number"] = number
            save_data(data)
            await interaction.response.send_message(
                embed=note("Couldn't post to the waitlist channel — ask staff to check /waitlistsetup."),
                ephemeral=True,
            )
            return
        entry["waitlist_message_id"] = message.id
        save_data(data)

        await interaction.response.send_message(
            content=f"<@{opener_id}>",
            embed=note(
                f"You've joined the waitlist — you're number {number}."
            ),
        )


class WaitlistAddView(discord.ui.View):
    """Persistent view holding the waitlist button (timeout=None)."""

    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(WaitlistAddButton())


def setup_waitlist(bot):
    async def post_to_thread(entry, text, color=EMBED_COLOR):
        """Send an embed reply in the ticket thread, tagging the user."""
        try:
            thread = await get_channel(bot, entry["ticket_thread_id"])
            if thread is None:
                print(f"Couldn't find ticket thread {entry['ticket_thread_id']}")
                return
            await thread.send(
                content=f"<@{entry['user_id']}>",
                embed=note(text, color=color),
            )
        except Exception as e:
            print(f"Couldn't post to ticket thread: {e}")

    def need_staff(interaction):
        if interaction.guild is None:
            return "Use this in a server channel."
        if not interaction.user.guild_permissions.manage_threads:
            return "You need Manage Threads to do that."
        return None

    @bot.tree.command(
        name="waitlistsetup",
        description="Set the waitlist channel and the active orders queue channel",
    )
    @app_commands.describe(
        waitlist_channel="Channel where waitlist entries are posted",
        queue_channel="Channel where accepted orders go (the active orders queue)",
    )
    async def waitlistsetup(
        interaction: discord.Interaction,
        waitlist_channel: discord.TextChannel,
        queue_channel: discord.TextChannel,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note("You need Manage Channels to set up the waitlist."),
                ephemeral=True,
            )
            return
        data = load_data()
        data["waitlist_channel_id"] = waitlist_channel.id
        data["queue_channel_id"] = queue_channel.id
        save_data(data)
        await interaction.response.send_message(
            embed=note(
                f"Waitlist set up — new orders will be posted in {waitlist_channel.mention} "
                f"and accepted orders will go to {queue_channel.mention}."
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="waitlistaccept",
        description="Accept a waiting order and move it to the active orders queue",
    )
    @app_commands.describe(
        queue_number="Queue number to accept",
        reason="Optional reason to include in the message to the customer",
    )
    async def waitlistaccept(
        interaction: discord.Interaction,
        queue_number: int,
        reason: str = None,
    ):
        problem = need_staff(interaction)
        if problem:
            await interaction.response.send_message(
                embed=note(problem), ephemeral=True
            )
            return
        data = load_data()
        entry = waiting_entry_by_number(data, queue_number)
        if entry is None:
            await interaction.response.send_message(
                embed=note(f"There's no waiting order with queue number {queue_number}."),
                ephemeral=True,
            )
            return
        queue_channel = await get_channel(bot, data.get("queue_channel_id"))
        if queue_channel is None:
            await interaction.response.send_message(
                embed=note("Couldn't find the queue channel — ask staff to check /waitlistsetup."),
                ephemeral=True,
            )
            return
        await delete_waitlist_message(bot, data, entry)
        try:
            await queue_channel.send(embed=entry_embed(entry))
        except Exception as e:
            print(f"Couldn't post to the queue channel: {e}")
            await interaction.response.send_message(
                embed=note("Couldn't post to the queue channel — ask staff to check /waitlistsetup."),
                ephemeral=True,
            )
            return
        entry["status"] = "accepted"
        save_data(data)
        text = "Good news — I'm working on your order now!"
        if reason:
            text += f"\n\nReason: {reason}"
        await post_to_thread(entry, text)
        await interaction.response.send_message(
            embed=note(
                f"Accepted #{queue_number} — posted to {queue_channel.mention} and the ticket thread."
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="waitlistdeny",
        description="Decline a waiting order",
    )
    @app_commands.describe(
        queue_number="Queue number to decline",
        reason="Reason for declining — shown to the customer",
    )
    async def waitlistdeny(
        interaction: discord.Interaction,
        queue_number: int,
        reason: str,
    ):
        problem = need_staff(interaction)
        if problem:
            await interaction.response.send_message(
                embed=note(problem), ephemeral=True
            )
            return
        data = load_data()
        entry = waiting_entry_by_number(data, queue_number)
        if entry is None:
            await interaction.response.send_message(
                embed=note(f"There's no waiting order with queue number {queue_number}."),
                ephemeral=True,
            )
            return
        await delete_waitlist_message(bot, data, entry)
        entry["status"] = "denied"
        save_data(data)
        text = "Sorry — I've had to decline this request."
        if reason:
            text += f"\n\nReason: {reason}"
        await post_to_thread(entry, text)
        await interaction.response.send_message(
            embed=note(f"Declined #{queue_number} — the customer has been told in the ticket thread."),
            ephemeral=True,
        )

    @bot.tree.command(
        name="waitlistlist",
        description="List the orders currently waiting on the waitlist",
    )
    async def waitlistlist(interaction: discord.Interaction):
        problem = need_staff(interaction)
        if problem:
            await interaction.response.send_message(
                embed=note(problem), ephemeral=True
            )
            return
        data = load_data()
        waiting = [
            entry
            for entry in data["entries"].values()
            if entry.get("status") == "waiting"
        ]
        waiting.sort(key=lambda e: e.get("queue_number", 0))
        if not waiting:
            await interaction.response.send_message(
                embed=note("The waitlist is empty."), ephemeral=True
            )
            return
        lines = []
        for entry in waiting:
            lines.append(
                f"**#{entry['queue_number']}** — <@{entry['user_id']}> — "
                f"Order ID: {entry.get('order_ref') or '—'} — "
                f"<#{entry['ticket_thread_id']}>"
            )
        embed = discord.Embed(
            title="Waitlist",
            description="\n".join(lines),
            color=EMBED_COLOR,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # Re-register the waitlist button after a restart so it keeps working.
    bot.add_view(WaitlistAddView())
