"""Forum tickets + DM modmail.

Tickets: /ticketpanel creates a panel thread in the tix forum
channel with a menu — Support or Order. The panel is a normal bot
message in that thread, so no "used a command" banner shows.
Support opens a general help form; Order opens a shop/commission form
(Ko-fi, VGen, Draw Market, or things bought with snowflakes, Nitro
or profile decor) with links to Ko-fi, VGen and Draw Market. Either
one creates a post in the ticket forum. When staff reply in a
ticket post, the opener gets a DM so they know — at most one DM
per ticket every 5 minutes, so a run of staff messages doesn't
spam them. DMs to the bot open a modmail post in the same forum;
staff replies in the post are sent back to the member's DMs.

Which post belongs to who is kept in tickets.json.
"""

import io
import json
import os
import time

import discord

from transcripts import build_transcript, transcript_filename
from waitlist import WaitlistAddButton

# Same log channel as main.py's LOG_CHANNEL_ID — tickets.py only
# receives the forum ID, so the log channel is mirrored here rather
# than changing setup_tickets' signature.
LOG_CHANNEL_ID = 1580964377857757235

DATA_DIR = "/data" if os.path.isdir("/data") else "."
STATE_FILE = os.path.join(DATA_DIR, "tickets.json")

ORDER_LINKS = (
    "[Ko-fi shop](https://ko-fi.com/wincesolstar/shop) · "
    "[Ko-fi commissions](https://ko-fi.com/wincesolstar/commissions) · "
    "[VGen](https://vgen.co/wincesolstar) · "
    "[Draw Market](https://draw.market/wincesolstar)"
)


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)


def note(text, color=0xFF8FAB):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def opener_footer(user):
    """Footer for ticket embeds: the opener's username and ID."""
    return f"Opened by {user.name} • ID: {user.id}"


def setup_tickets(bot, forum_id):
    state = load_state()
    last_staff_dm = {}  # thread id -> when the opener was last DMd

    async def get_forum():
        forum = bot.get_channel(forum_id)
        if forum is None:
            try:
                forum = await bot.fetch_channel(forum_id)
            except Exception as e:
                print(f"Couldn't find ticket forum: {e}")
                return None
        return forum

    async def create_post(title, opener, kind, first_embed, ticket_kind=None, order_ref=None):
        forum = await get_forum()
        if forum is None:
            return None
        thread = await forum.create_thread(
            name=title,
            content=f"{opener.mention} — {kind}",
            embed=first_embed,
        )
        entry = {"type": kind, "user_id": opener.id}
        # Order tickets also remember their kind and order ref, so the
        # waitlist button can read them from tickets.json after a restart.
        # Old entries without these keys keep working (read with .get).
        if ticket_kind is not None:
            entry["kind"] = ticket_kind
        if order_ref is not None:
            entry["order_ref"] = order_ref
        state[str(thread.id)] = entry
        save_state(state)
        return thread

    def modmail_embed(user, message):
        text = message.content or ""
        if message.attachments:
            text += "\n" + "\n".join(a.url for a in message.attachments)
        embed = discord.Embed(
            title=f"Modmail from {user.name}",
            description=text or "(no text — attachment only)",
            color=0x1185FE,
        )
        embed.set_author(name=user.name, icon_url=user.display_avatar.url)
        embed.set_footer(text=opener_footer(user))
        return embed

    async def finish_ticket(interaction, thread, kind):
        if thread is None:
            await interaction.response.send_message(
                embed=note("Couldn't create the ticket — the forum channel wasn't found."),
                ephemeral=True,
            )
            return
        view = CloseTicketView()
        # Only order tickets get the waitlist button (kind is "order"
        # for order tickets, "support" for support tickets).
        if kind == "order":
            view.add_item(WaitlistAddButton())
        await thread.send(
            embed=discord.Embed(
                description="Staff will be with you shortly. Click below to close this ticket when it's resolved.",
                color=0xFF8FAB,
            ),
            view=view,
        )
        await interaction.response.send_message(
            embed=note(f"Ticket created: {thread.mention}"), ephemeral=True
        )

    class SupportTicketModal(discord.ui.Modal, title="Open a support ticket"):
        ticket_title = discord.ui.TextInput(
            label="Title", placeholder="What's this about?", max_length=100
        )
        details = discord.ui.TextInput(
            label="Details",
            placeholder="Tell us what you need help with.",
            style=discord.TextStyle.paragraph,
            max_length=1000,
        )

        async def on_submit(self, interaction):
            embed = discord.Embed(
                title=self.ticket_title.value,
                description=self.details.value,
                color=0xFF8FAB,
            )
            embed.set_author(
                name=interaction.user.name,
                icon_url=interaction.user.display_avatar.url,
            )
            embed.set_footer(text=opener_footer(interaction.user))
            thread = await create_post(
                self.ticket_title.value, interaction.user, "ticket", embed,
                ticket_kind="support",
            )
            await finish_ticket(interaction, thread, "support")

    class OrderTicketModal(discord.ui.Modal, title="Open an order ticket"):
        order_title = discord.ui.TextInput(
            label="Title",
            placeholder="e.g. Missing emote pack",
            max_length=100,
        )
        platform = discord.ui.TextInput(
            label="Where did you order?",
            placeholder="Ko-fi, VGen, Draw Market, snowflakes, Nitro, profile decor",
            max_length=50,
        )
        order_ref = discord.ui.TextInput(
            label="Order ID or link (optional)",
            placeholder="e.g. Ko-fi order number, listing link, or item name",
            max_length=200,
            required=False,
        )
        details = discord.ui.TextInput(
            label="What happened?",
            placeholder="Tell us about the order — what's missing, wrong or late?",
            style=discord.TextStyle.paragraph,
            max_length=1000,
        )

        async def on_submit(self, interaction):
            embed = discord.Embed(
                title=f"[Order] {self.order_title.value}",
                description=self.details.value,
                color=0xFF8FAB,
            )
            embed.set_author(
                name=interaction.user.name,
                icon_url=interaction.user.display_avatar.url,
            )
            embed.set_footer(text=opener_footer(interaction.user))
            embed.add_field(
                name="Ordered from", value=self.platform.value, inline=True
            )
            embed.add_field(
                name="Order ref",
                value=self.order_ref.value or "—",
                inline=True,
            )
            embed.add_field(
                name="Shop & commission links", value=ORDER_LINKS, inline=False
            )
            thread = await create_post(
                f"[Order] {self.order_title.value}",
                interaction.user,
                "ticket",
                embed,
                ticket_kind="order",
                order_ref=self.order_ref.value or "",
            )
            await finish_ticket(interaction, thread, "order")

    class TicketTypeSelect(discord.ui.Select):
        def __init__(self):
            options = [
                discord.SelectOption(
                    label="Support",
                    value="support",
                    description="General help or a question",
                ),
                discord.SelectOption(
                    label="Order",
                    value="order",
                    description="Shop or commission order — Ko-fi, VGen, Draw Market, snowflakes, Nitro, profile decor",
                ),
            ]
            super().__init__(
                placeholder="What do you need help with?",
                min_values=1,
                max_values=1,
                options=options,
                custom_id="ticket_type_select",
            )

        async def callback(self, interaction):
            if self.values[0] == "order":
                await interaction.response.send_modal(OrderTicketModal())
            else:
                await interaction.response.send_modal(SupportTicketModal())

    class TicketPanelView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=None)
            self.add_item(TicketTypeSelect())

    class CloseTicketView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=None)

        @discord.ui.button(
            label="Close ticket",
            style=discord.ButtonStyle.danger,
            custom_id="ticket_close",
        )
        async def close_ticket(self, interaction, button):
            thread = interaction.channel
            info = state.get(str(thread.id))
            is_owner = info is not None and interaction.user.id == info["user_id"]
            is_staff = interaction.user.guild_permissions.manage_threads
            if not (is_owner or is_staff):
                await interaction.response.send_message(
                    embed=note("Only the ticket opener or staff can close this ticket."),
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                embed=note("Closing this ticket…"), ephemeral=True
            )
            try:
                await thread.edit(archived=True, locked=True)
            except Exception as e:
                print(f"Couldn't close ticket: {e}")
            # Send a transcript of the ticket to the log channel.
            # Wrapped so a transcript failure never stops the close.
            try:
                log_channel = bot.get_channel(LOG_CHANNEL_ID)
                if log_channel is None:
                    log_channel = await bot.fetch_channel(LOG_CHANNEL_ID)
                text = await build_transcript(thread)
                file = discord.File(
                    io.BytesIO(text.encode("utf-8")),
                    filename=transcript_filename(thread.name),
                )
                await log_channel.send(
                    embed=discord.Embed(
                        description=f"Transcript for ticket **{thread.name}**",
                        color=0xFF8FAB,
                    ),
                    file=file,
                )
            except Exception as e:
                print(f"Couldn't send ticket transcript: {e}")

    @bot.tree.command(
        name="ticketpanel",
        description="Create the ticket panel thread in the tix forum channel",
    )
    async def ticketpanel(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note("You need Manage Channels to post the ticket panel."),
                ephemeral=True,
            )
            return
        forum = await get_forum()
        if forum is None:
            await interaction.response.send_message(
                embed=note("Couldn't find the tix forum channel."),
                ephemeral=True,
            )
            return
        embed = discord.Embed(
            title="Need help? Open a ticket",
            description=(
                "Pick what you need help with:\n"
                "**Support** — general help or a question.\n"
                "**Order** — a shop or commission order from Ko-fi, VGen or Draw Market, "
                "or something bought with snowflakes, Nitro or profile decor.\n\n"
                "Staff will reply in your ticket post."
            ),
            color=0xFF8FAB,
        )
        # The panel goes in its own thread in the tix forum as a normal
        # bot message, so Discord doesn't show that a command was used.
        try:
            panel = await forum.create_thread(
                name="🎟️ Open a ticket",
                embed=embed,
                view=TicketPanelView(),
            )
        except Exception as e:
            print(f"Couldn't create ticket panel thread: {e}")
            await interaction.response.send_message(
                embed=note(
                    "Couldn't create the panel thread in the tix forum — "
                    "check I can create posts there."
                ),
                ephemeral=True,
            )
            return
        thread = panel.thread
        try:
            await thread.pin()
        except Exception:
            pass
        await interaction.response.send_message(
            embed=note(f"Ticket panel posted: {thread.mention}"),
            ephemeral=True,
        )

    @bot.event
    async def on_message(message):
        if message.author.bot:
            return
        # A DM to the bot -> modmail
        if message.guild is None:
            user = message.author
            thread = None
            for tid, info in state.items():
                if info["type"] == "modmail" and info["user_id"] == user.id:
                    try:
                        thread = await bot.fetch_channel(int(tid))
                    except Exception:
                        thread = None
                    break
            if thread is not None and not thread.archived:
                await thread.send(embed=modmail_embed(user, message))
                return
            thread = await create_post(
                f"Modmail — {user.name}", user, "modmail", modmail_embed(user, message)
            )
            if thread is not None:
                await thread.send(
                    embed=discord.Embed(
                        description="Reply in this post and it will be sent back to the member's DMs. Click below to close when done.",
                        color=0x1185FE,
                    ),
                    view=CloseTicketView(),
                )
                try:
                    await user.send(
                        embed=note(
                            "Thanks! Your message has been sent to the mods — we'll reply here in DMs.",
                            color=0x1185FE,
                        )
                    )
                except Exception:
                    pass
            return
        # A staff reply inside a modmail post -> send it back to the member's DMs
        info = state.get(str(message.channel.id))
        if (
            info is not None
            and info["type"] == "modmail"
            and message.author.id != info["user_id"]
        ):
            try:
                user = await bot.fetch_user(info["user_id"])
            except Exception:
                return
            text = message.content or ""
            if message.attachments:
                text += "\n" + "\n".join(a.url for a in message.attachments)
            if text.strip():
                try:
                    # Staff stay anonymous: the member only ever sees "Staff".
                    reply = discord.Embed(
                        title="Staff", description=text, color=0x1185FE
                    )
                    await user.send(embed=reply)
                except Exception:
                    pass
            return
        # A staff reply inside a ticket post -> DM the opener so they
        # know, even if they can't see the forum or aren't watching
        # the thread. One DM per ticket every 5 minutes at most.
        if (
            info is not None
            and info["type"] == "ticket"
            and message.author.id != info["user_id"]
        ):
            now = time.time()
            if now - last_staff_dm.get(message.channel.id, 0) < 300:
                return
            last_staff_dm[message.channel.id] = now
            try:
                user = await bot.fetch_user(info["user_id"])
            except Exception:
                return
            text = message.content or ""
            if message.attachments:
                text += "\n" + "\n".join(a.url for a in message.attachments)
            if len(text) > 500:
                text = text[:500] + "…"
            embed = discord.Embed(
                title=f"{message.author.display_name} replied to your ticket",
                description=text or "(attachment)",
                color=0xFF8FAB,
            )
            embed.add_field(
                name="Ticket",
                value=f"[{message.channel.name}]({message.jump_url})",
                inline=False,
            )
            try:
                await user.send(embed=embed)
            except Exception:
                pass

    # Re-register the panel and buttons after a restart so they keep working.
    bot.add_view(TicketPanelView())
    bot.add_view(CloseTicketView())
