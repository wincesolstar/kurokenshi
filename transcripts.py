"""Ticket transcripts.

/transcript — run inside a ticket thread: fetches the thread's messages
and sends them back as a plain-text .txt file (ephemeral).

The transcript-building helper lives here so tickets.py can reuse it:
when a ticket is closed, tickets.py sends the same transcript file to
the log channel.
"""

import io
import re

import discord


def note(text, color=0xFF8FAB):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def transcript_filename(thread_name):
    """Turn a thread name into a safe .txt filename, e.g.
    "transcript-my-ticket.txt"."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", thread_name).strip("-._")
    if not safe:
        safe = "ticket"
    return f"transcript-{safe[:80]}.txt"


def _is_image(attachment):
    """True if an attachment looks like an image."""
    content_type = getattr(attachment, "content_type", None)
    if content_type:
        return content_type.startswith("image/")
    return attachment.filename.lower().endswith(
        (".png", ".jpg", ".jpeg", ".gif", ".webp")
    )


async def build_transcript(channel):
    """Fetch up to 500 messages from a channel/thread and format them
    as plain text lines:

        [YYYY-MM-DD HH:MM] Name: message

    A .txt file can't show pictures inline, so images are noted as
    clickable links: "[image: url]" for image attachments (and images
    inside embeds), "[attachment: filename (url)]" for other files.
    Returns the text.
    """
    lines = []
    async for message in channel.history(limit=500, oldest_first=True):
        author = getattr(message.author, "display_name", None) or "Unknown"
        timestamp = message.created_at.strftime("%Y-%m-%d %H:%M")
        parts = []
        if message.content:
            parts.append(message.content)
        for attachment in message.attachments:
            if _is_image(attachment):
                parts.append(f"[image: {attachment.url}]")
            else:
                parts.append(
                    f"[attachment: {attachment.filename} ({attachment.url})]"
                )
        for embed in message.embeds:
            if embed.image and embed.image.url:
                parts.append(f"[image: {embed.image.url}]")
        text = " ".join(parts) if parts else "(no text)"
        lines.append(f"[{timestamp}] {author}: {text}")
    return "\n".join(lines)


def setup_transcripts(bot, log_channel_id=None):
    """Register /transcript. log_channel_id is accepted for symmetry
    with the other modules but this module doesn't send anything to
    the log channel itself — tickets.py handles that on close."""

    @bot.tree.command(
        name="transcript",
        description="Send a .txt transcript of this ticket thread",
    )
    async def transcript(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_threads:
            await interaction.response.send_message(
                embed=note("You need Manage Threads to get a ticket transcript."),
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if not isinstance(channel, discord.Thread):
            await interaction.response.send_message(
                embed=note(
                    "Run this inside a ticket thread — "
                    "it only works in threads, not in a normal channel."
                ),
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            text = await build_transcript(channel)
        except Exception as e:
            print(f"Couldn't build transcript: {e}")
            await interaction.followup.send(
                embed=note("Couldn't fetch the messages for a transcript."),
                ephemeral=True,
            )
            return
        file = discord.File(
            io.BytesIO(text.encode("utf-8")),
            filename=transcript_filename(channel.name),
        )
        await interaction.followup.send(
            embed=note(f"Transcript for **{channel.name}** — {len(text.splitlines())} messages."),
            file=file,
            ephemeral=True,
        )
