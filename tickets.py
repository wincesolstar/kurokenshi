"""Forum tickets + DM modmail.

Tickets: /ticketpanel posts the panel — Support or Order menu —
into PANEL_CHANNEL_ID, or the channel you pick, so it can be run
from anywhere. The panel is a normal bot message, so no
"used a command" banner shows.
Support opens a general help form; Order opens a shop/commission form
(Ko-fi, VGen, Draw Market, or things bought with snowflakes, Nitro
or profile decor) with links to Ko-fi, VGen and Draw Market. Either
one creates a post in the ticket forum. Tickets work like
modmail: the post is for staff only (make the forum private so
members can't see it). Staff send a reply to the opener's DMs
by starting the message with the !reply trigger (or !r);
anything else typed in the post stays staff-only chat. The
opener's DM replies are forwarded back into the post. A ✅ reaction on a staff reply confirms it was
sent; ❌ means the member's DMs are closed. DMs to the bot with
no open ticket open a modmail post in the same forum instead.

Which post belongs to who is kept in tickets.json.
"""

import io
import json
import os

import discord

from transcripts import build_transcript, transcript_filename
from waitlist import WaitlistAddButton

# Same log channel as main.py's LOG_CHANNEL_ID — tickets.py only
# receives the forum ID, so the log channel is mirrored here rather
# than changing setup_tickets' signature.
LOG_CHANNEL_ID = 1580964377857757235

# Default channel the ticket panel posts to when /ticketpanel is
# run with no channel picked. 0 = panel thread in the tix forum.
PANEL_CHANNEL_ID = 1581345988767916122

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
        order_number = None
        if ticket_kind == "order":
            # Order tickets are numbered in order, forever — the
            # counter lives in tickets.json so restarts keep counting.
            meta = state.setdefault(
                "_meta", {"type": "meta", "order_counter": 0}
            )
            meta["order_counter"] += 1
            order_number = meta["order_counter"]
            title = f"[Order #{order_number}] {title}"
            first_embed.title = title
        view = CloseTicketView()
        # Only order tickets get the waitlist button.
        if ticket_kind == "order":
            view.add_item(WaitlistAddButton())
        # create_thread returns a ThreadWithMessage wrapper — the
        # actual thread is .thread. Using the wrapper directly
        # crashed here, so tickets were never saved to tickets.json
        # and replies had nowhere to forward to.
        created = await forum.create_thread(
            name=title,
            content=f"{opener.mention} — {kind}",
            embed=first_embed,
            view=view,
        )
        thread = created.thread
        entry = {"type": kind, "user_id": opener.id}
        # Order tickets also remember their kind and order ref, so the
        # waitlist button can read them from tickets.json after a restart.
        # Old entries without these keys keep working (read with .get).
        if ticket_kind is not None:
            entry["kind"] = ticket_kind
        if order_ref is not None:
            entry["order_ref"] = order_ref
        if order_number is not None:
            entry["order_number"] = order_number
        state[str(thread.id)] = entry
        save_state(state)
        return thread

    def member_embed(user, message, title, color):
        """A member's DM, formatted for the ticket/modmail post."""
        text = message.content or ""
        if message.attachments:
            text += "\n" + "\n".join(a.url for a in message.attachments)
        embed = discord.Embed(
            title=title,
            description=text or "(no text — attachment only)",
            color=color,
        )
        embed.set_author(name=user.name, icon_url=user.display_avatar.url)
        embed.set_footer(text=opener_footer(user))
        return embed

    def modmail_embed(user, message):
        return member_embed(
            user, message, f"Modmail from {user.name}", 0x1185FE
        )

    def staff_reply_text(message):
        """The reply text if a staff message uses the !reply trigger,
        else None — untriggered messages are staff-only chat and are
        never sent to the member."""
        content = message.content or ""
        lowered = content.lower()
        for trigger in ("!reply ", "!r "):
            if lowered.startswith(trigger):
                return content[len(trigger):].strip()
        if lowered in ("!reply", "!r"):
            return ""
        return None

    async def confirm(message, ok):
        """React ✅/❌ so staff can see the reply reached the member."""
        try:
            await message.add_reaction("✅" if ok else "❌")
        except Exception as e:
            print(f"Couldn't add confirmation reaction: {e}")

    async def finish_ticket(interaction, thread, kind, first_embed):
        if thread is None:
            await interaction.response.send_message(
                embed=note("Couldn't create the ticket — the forum channel wasn't found."),
                ephemeral=True,
            )
            return
        await thread.send(
            embed=discord.Embed(
                description="Send a reply to the member with **!reply your message** (or !r). Anything else typed here stays staff-only. Use the Close ticket button on the first message when resolved.",
                color=0xFF8FAB,
            )
        )
        # The member can't see the post, so confirm by DM with a copy
        # of their ticket; staff replies will land in the same DMs.
        try:
            await interaction.user.send(
                embed=note(
                    "Your ticket is open — staff will reply here in "
                    "your DMs. Just message me back to reply."
                )
            )
            await interaction.user.send(embed=first_embed)
        except Exception:
            pass
        await interaction.response.send_message(
            embed=note("Ticket opened — staff will reply in your DMs."),
            ephemeral=True,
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
            await finish_ticket(interaction, thread, "support", embed)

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
                title=self.order_title.value,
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
                self.order_title.value,
                interaction.user,
                "ticket",
                embed,
                ticket_kind="order",
                order_ref=self.order_ref.value or "",
            )
            await finish_ticket(interaction, thread, "order", embed)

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

    async def do_close(interaction, thread, info, reason):
        """Close a ticket/modmail post: transcript to logs, DM the
        opener, delete the post. Reason is optional."""
        await interaction.response.send_message(
            embed=note("Closing and deleting this ticket…"),
            ephemeral=True,
        )
        # Transcript first — once the post is deleted the messages
        # are gone. Wrapped so a transcript failure never stops
        # the close.
        try:
            log_channel = bot.get_channel(LOG_CHANNEL_ID)
            if log_channel is None:
                log_channel = await bot.fetch_channel(LOG_CHANNEL_ID)
            text = await build_transcript(thread)
            file = discord.File(
                io.BytesIO(text.encode("utf-8")),
                filename=transcript_filename(thread.name),
            )
            embed = discord.Embed(
                description=f"Transcript for ticket **{thread.name}**",
                color=0xFF8FAB,
            )
            embed.add_field(
                name="Closed by",
                value=interaction.user.mention,
                inline=True,
            )
            if reason:
                embed.add_field(name="Reason", value=reason, inline=True)
            await log_channel.send(embed=embed, file=file)
        except Exception as e:
            print(f"Couldn't send ticket transcript: {e}")
        # Tell the opener their ticket is closed (they can't see the
        # post), with the reason if one was given. Modmail closes
        # only DM when a reason was given.
        if info is not None and (info["type"] == "ticket" or reason):
            try:
                opener = await bot.fetch_user(info["user_id"])
                text = (
                    f"Your ticket **{thread.name}** has been closed."
                )
                if reason:
                    text += f"\nReason: {reason}"
                text += (
                    "\nOpen a new one any time if you need "
                    "anything else."
                )
                await opener.send(embed=note(text))
            except Exception:
                pass
        # Close means delete: remove the post and forget it.
        state.pop(str(thread.id), None)
        save_state(state)
        try:
            await thread.delete()
        except Exception as e:
            print(f"Couldn't delete ticket post: {e}")

    class CloseReasonModal(discord.ui.Modal, title="Close ticket"):
        reason = discord.ui.TextInput(
            label="Reason (optional)",
            placeholder="Why is this ticket being closed?",
            style=discord.TextStyle.paragraph,
            max_length=500,
            required=False,
        )

        def __init__(self, thread, info):
            super().__init__()
            self.thread = thread
            self.info = info

        async def on_submit(self, interaction):
            await do_close(
                interaction,
                self.thread,
                self.info,
                self.reason.value.strip(),
            )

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
            await interaction.response.send_modal(
                CloseReasonModal(thread, info)
            )

    @bot.tree.command(
        name="ticketpanel",
        description="Post the ticket panel in the panel channel (staff)",
    )
    @discord.app_commands.describe(
        channel="Panel channel to post in (default: the set panel channel)",
    )
    async def ticketpanel(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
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
        embed = discord.Embed(
            title="Need help? Open a ticket",
            description=(
                "Pick what you need help with:\n"
                "**Support** — general help or a question.\n"
                "**Order** — a shop or commission order from Ko-fi, VGen or Draw Market, "
                "or something bought with snowflakes, Nitro or profile decor.\n\n"
                "Staff will reply in your DMs."
            ),
            color=0xFF8FAB,
        )
        # Where the panel goes: the channel picked, else the set panel
        # channel, else a thread in the tix forum.
        target = channel
        if target is None and PANEL_CHANNEL_ID:
            target = bot.get_channel(PANEL_CHANNEL_ID)
            if target is None:
                try:
                    target = await bot.fetch_channel(PANEL_CHANNEL_ID)
                except Exception:
                    target = None
            if target is None:
                await interaction.response.send_message(
                    embed=note("Couldn't find the panel channel."),
                    ephemeral=True,
                )
                return
        # The panel posts as a normal bot message, so Discord doesn't
        # show that a command was used.
        if isinstance(target, discord.ForumChannel):
            try:
                panel = await target.create_thread(
                    name="🎟️ Open a ticket",
                    embed=embed,
                    view=TicketPanelView(),
                )
            except Exception as e:
                print(f"Couldn't create ticket panel thread: {e}")
                await interaction.response.send_message(
                    embed=note(
                        "Couldn't create the panel thread — check I can "
                        "create posts in that forum."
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
            return
        if target is not None:
            try:
                message = await target.send(
                    embed=embed, view=TicketPanelView()
                )
            except Exception as e:
                print(f"Couldn't post ticket panel: {e}")
                await interaction.response.send_message(
                    embed=note(
                        "Couldn't post the panel there — check I can "
                        "send messages and embed links in that channel."
                    ),
                    ephemeral=True,
                )
                return
            pinned = False
            try:
                await message.pin()
                pinned = True
            except Exception:
                pass
            text = f"Ticket panel posted in {target.mention}."
            if pinned:
                text += " I pinned it for you."
            await interaction.response.send_message(
                embed=note(text), ephemeral=True
            )
            return
        forum = await get_forum()
        if forum is None:
            await interaction.response.send_message(
                embed=note("Couldn't find the tix forum channel."),
                ephemeral=True,
            )
            return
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
        # A DM to the bot -> their open ticket if they have one,
        # otherwise modmail.
        if message.guild is None:
            user = message.author
            ticket_thread = None
            for tid, info in state.items():
                if info["type"] == "ticket" and info["user_id"] == user.id:
                    try:
                        candidate = await bot.fetch_channel(int(tid))
                    except Exception:
                        candidate = None
                    if candidate is not None and not candidate.archived:
                        ticket_thread = candidate
            if ticket_thread is not None:
                print(
                    f"DM from {user.id} forwarded to open ticket "
                    f"{ticket_thread.id}."
                )
                await ticket_thread.send(
                    embed=member_embed(
                        user,
                        message,
                        f"Message from {user.name}",
                        0xFF8FAB,
                    )
                )
                await confirm(message, True)
                return
            print(f"DM from {user.id} — no open ticket, using modmail.")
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
                        description="Send a reply to the member with **!reply your message** (or !r). Anything else typed here stays staff-only. Use the Close ticket button on the first message when done.",
                        color=0x1185FE,
                    )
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
        if info is None and isinstance(message.channel, discord.Thread):
            if message.channel.parent_id == forum_id:
                print(
                    "Message in ticket forum thread "
                    f"{message.channel.id} not in tickets.json — "
                    "not forwarding."
                )
        if (
            info is not None
            and info["type"] == "modmail"
            and (
                message.author.id != info["user_id"]
                or message.author.guild_permissions.manage_threads
            )
        ):
            text = staff_reply_text(message)
            if text is None:
                return  # staff-only chat, not a reply
            try:
                user = await bot.fetch_user(info["user_id"])
            except Exception:
                await confirm(message, False)
                return
            if message.attachments:
                text += "\n" + "\n".join(a.url for a in message.attachments)
            if text.strip():
                try:
                    # Staff stay anonymous: the member only ever sees "Staff".
                    reply = discord.Embed(
                        title="Staff", description=text, color=0x1185FE
                    )
                    await user.send(embed=reply)
                    await confirm(message, True)
                except Exception:
                    await confirm(message, False)
            return
        # A staff reply inside a ticket post -> sent to the opener's
        # DMs in full, like modmail. The opener can't see the post,
        # so everything they need goes through DMs.
        if (
            info is not None
            and info["type"] == "ticket"
            and (
                message.author.id != info["user_id"]
                or message.author.guild_permissions.manage_threads
            )
        ):
            text = staff_reply_text(message)
            if text is None:
                return  # staff-only chat, not a reply
            try:
                user = await bot.fetch_user(info["user_id"])
            except Exception:
                await confirm(message, False)
                return
            if message.attachments:
                text += "\n" + "\n".join(a.url for a in message.attachments)
            if text.strip():
                # Staff stay anonymous: the member only ever sees "Staff".
                reply = discord.Embed(
                    title="Staff", description=text, color=0xFF8FAB
                )
                reply.set_footer(
                    text=f"Ticket: {message.channel.name}"
                )
                try:
                    await user.send(embed=reply)
                    print(
                        f"Staff reply in ticket {message.channel.id} "
                        f"sent to {user.id}'s DMs."
                    )
                    await confirm(message, True)
                except Exception as e:
                    print(f"Couldn't DM staff ticket reply: {e}")
                    await confirm(message, False)
            else:
                await confirm(message, False)

    # Re-register the panel and buttons after a restart so they keep working.
    bot.add_view(TicketPanelView())
    bot.add_view(CloseTicketView())
