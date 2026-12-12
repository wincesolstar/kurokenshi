"""Events with RSVPs.

/event (needs Manage Messages) posts an event embed with three RSVP
buttons: "Going ✅", "Maybe 🤔" and "Can't make it ❌". Clicking a
button records your RSVP; clicking another button moves you to that
option, and clicking the same button again removes your RSVP. The
embed's counts update live after every click.
/eventlist lists the upcoming (not cancelled) events in this server.
/eventcancel (needs Manage Messages) cancels an event by its message
ID and disables its buttons.

Data: events.json
  {message_id: {"guild_id": int, "channel_id": int, "title": str,
                "when": str, "description": str, "cancelled": bool,
                "rsvps": {"going": [user_id, ...],
                          "maybe": [user_id, ...],
                          "cant": [user_id, ...]}}}

RSVP views are persistent: each event's view is re-registered with
bot.add_view(...) at setup time, and every click reloads the RSVP
state from events.json, so buttons keep working after a restart and
never rely on in-memory state. A user who left the server keeps
their RSVP in storage and still counts towards the totals.
"""

import json
import os
import tempfile

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
EVENTS_FILE = os.path.join(DATA_DIR, "events.json")

EMBED_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245

RSVP_OPTIONS = (
    ("going", "Going", "✅", discord.ButtonStyle.success),
    ("maybe", "Maybe", "🤔", discord.ButtonStyle.secondary),
    ("cant", "Can't make it", "❌", discord.ButtonStyle.danger),
)
RSVP_LABELS = {key: label for key, label, _emoji, _style in RSVP_OPTIONS}


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_data():
    try:
        with open(EVENTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    """Atomic write: temp file in the same directory + os.replace."""
    directory = os.path.dirname(os.path.abspath(EVENTS_FILE))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".events-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, EVENTS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def get_rsvps(event):
    rsvps = event.setdefault("rsvps", {})
    for key, _label, _emoji, _style in RSVP_OPTIONS:
        rsvps.setdefault(key, [])
    return rsvps


def event_embed(event):
    """The event embed, with live RSVP counts."""
    cancelled = event.get("cancelled", False)
    embed = discord.Embed(
        title=event.get("title", "Event"),
        color=ERROR_COLOR if cancelled else EMBED_COLOR,
    )
    description = f"**When:** {event.get('when', '')}"
    if event.get("description"):
        description += f"\n\n{event['description']}"
    if cancelled:
        description += "\n\n**❌ Cancelled**"
    embed.description = description
    rsvps = get_rsvps(event)
    for key, label, emoji, _style in RSVP_OPTIONS:
        embed.add_field(
            name=f"{label} {emoji}",
            value=str(len(rsvps.get(key, []))),
            inline=True,
        )
    return embed


class RSVPView(discord.ui.View):
    """Persistent RSVP buttons for one event.

    Custom IDs are fixed per event (event_rsvp_<message_id>_<option>)
    so the view can be re-registered after a restart and route each
    click back to its event. State is loaded from events.json on
    every click, never from memory.
    """

    def __init__(self, message_id, disabled=False):
        super().__init__(timeout=None)
        self.message_id = int(message_id)
        for key, label, emoji, style in RSVP_OPTIONS:
            button = discord.ui.Button(
                label=label,
                emoji=emoji,
                style=style,
                custom_id=f"event_rsvp_{self.message_id}_{key}",
                disabled=disabled,
            )
            button.callback = self._make_callback(key)
            self.add_item(button)

    def _make_callback(self, option):
        async def callback(interaction: discord.Interaction):
            data = load_data()
            event = data.get(str(self.message_id))
            if event is None or event.get("cancelled"):
                await interaction.response.send_message(
                    embed=note(
                        "This event is no longer open for RSVPs.",
                        color=ERROR_COLOR,
                    ),
                    ephemeral=True,
                )
                return
            user_id = interaction.user.id
            rsvps = get_rsvps(event)
            if user_id in rsvps.get(option, []):
                # Clicking the same button again removes the RSVP.
                rsvps[option].remove(user_id)
                save_data(data)
                await interaction.response.edit_message(
                    embed=event_embed(event), view=self
                )
                await interaction.followup.send(
                    embed=note(
                        f"Your RSVP for **{event['title']}** has been "
                        "removed."
                    ),
                    ephemeral=True,
                )
                return
            # One RSVP per user: move them out of any other option.
            for key in rsvps:
                if user_id in rsvps[key]:
                    rsvps[key].remove(user_id)
            rsvps[option].append(user_id)
            save_data(data)
            await interaction.response.edit_message(
                embed=event_embed(event), view=self
            )
            await interaction.followup.send(
                embed=note(
                    f"You're down as **{RSVP_LABELS[option]}** for "
                    f"**{event['title']}**."
                ),
                ephemeral=True,
            )

        return callback


def setup_events(bot):
    # Re-register the RSVP view for every stored event so the buttons
    # keep working after a bot restart. Cancelled events get a
    # disabled view (harmless if the message is gone).
    for message_id, event in load_data().items():
        try:
            bot.add_view(RSVPView(int(message_id), disabled=bool(event.get("cancelled"))))
        except (TypeError, ValueError):
            continue

    @bot.tree.command(name="event", description="Post an event with RSVP buttons")
    @app_commands.describe(
        title="The event title",
        when="When it happens (free text, e.g. 'Saturday 7pm')",
        description="What the event is about",
        channel="The channel to post it in (defaults to this channel)",
    )
    async def event(
        interaction: discord.Interaction,
        title: str,
        when: str,
        description: str,
        channel: discord.TextChannel | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Messages permission to do that.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        target = channel or interaction.channel
        event_data = {
            "guild_id": interaction.guild_id,
            "channel_id": target.id,
            "title": title,
            "when": when,
            "description": description,
            "cancelled": False,
            "rsvps": {"going": [], "maybe": [], "cant": []},
        }
        # The view's custom IDs include the event message ID, which
        # only exists once the message is sent — so send the embed
        # first, then attach the view with an edit.
        try:
            message = await target.send(embed=event_embed(event_data))
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "I can't post in that channel — check my permissions "
                    "there.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        data[str(message.id)] = event_data
        save_data(data)
        await message.edit(view=RSVPView(message.id))
        await interaction.response.send_message(
            embed=note(f"Event **{title}** posted in {target.mention}."),
            ephemeral=True,
        )

    @bot.tree.command(name="eventlist", description="List upcoming events in this server")
    async def eventlist(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        data = load_data()
        upcoming = [
            event
            for event in data.values()
            if event.get("guild_id") == interaction.guild_id
            and not event.get("cancelled")
        ]
        embed = discord.Embed(title="📅 Upcoming events", color=EMBED_COLOR)
        if not upcoming:
            embed.description = "No upcoming events in this server."
        else:
            lines = []
            for event in upcoming:
                rsvps = get_rsvps(event)
                lines.append(
                    f"**{event.get('title', 'Event')}** — "
                    f"{event.get('when', '')}\n"
                    f"Going ✅ {len(rsvps.get('going', []))} · "
                    f"Maybe 🤔 {len(rsvps.get('maybe', []))} · "
                    f"Can't make it ❌ {len(rsvps.get('cant', []))}"
                )
            embed.description = "\n\n".join(lines)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="eventcancel", description="Cancel an event by its message ID")
    @app_commands.describe(message_id="The message ID of the event to cancel")
    async def eventcancel(interaction: discord.Interaction, message_id: str):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Messages permission to do that.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        event = data.get(message_id.strip())
        if event is None:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't find an event with that message ID.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        event["cancelled"] = True
        save_data(data)
        # Update the original embed and disable its buttons. If the
        # channel or message is gone, the cancellation in storage
        # still stands — say so instead of failing.
        message_gone = False
        guild = interaction.guild
        channel = guild.get_channel(event.get("channel_id")) if guild else None
        if channel is None:
            message_gone = True
        else:
            try:
                message = await channel.fetch_message(int(message_id.strip()))
            except (discord.NotFound, discord.HTTPException, ValueError):
                message = None
                message_gone = True
            if message is not None:
                try:
                    await message.edit(
                        embed=event_embed(event),
                        view=RSVPView(int(message_id.strip()), disabled=True),
                    )
                except discord.HTTPException:
                    message_gone = True
        if message_gone:
            await interaction.response.send_message(
                embed=note(
                    f"Event **{event.get('title', 'Event')}** is marked "
                    "cancelled, but its original message is gone so I "
                    "couldn't update it.",
                ),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=note(
                    f"Event **{event.get('title', 'Event')}** has been "
                    "cancelled."
                ),
                ephemeral=True,
            )
