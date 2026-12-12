"""Suggestions.

Members post suggestions with /suggest and everyone votes on them with
👍 / 👎 buttons. Clicking a vote toggles it: clicking the same vote
again removes it, clicking the other vote switches it over.

Staff pick the suggestions channel with /suggestsetup (needs Manage
Channels). The suggestion embeds show live up/down counts.

Data: suggestions.json
  {channel_id, suggestions: {message_id: {author_id, author_name,
  text, up: [user_ids], down: [user_ids]}}}
"""

import json
import os

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
SUGGESTIONS_FILE = os.path.join(DATA_DIR, "suggestions.json")

MAX_SUGGESTION_LENGTH = 4000  # keep under Discord's 4096 embed limit
SUGGEST_COLOR = 0x84A5BF  # same icy blue as the log embeds
GUILD_ONLY_TITLE = "Use this in a server"
GUILD_ONLY_TEXT = "This command only works in a server channel, not in DMs."


def _load_data():
    """Return the stored suggestions data, or a fresh structure."""
    if os.path.isfile(SUGGESTIONS_FILE):
        try:
            with open(SUGGESTIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                data.setdefault("channel_id", None)
                data.setdefault("suggestions", {})
                return data
        except (OSError, ValueError):
            pass
    return {"channel_id": None, "suggestions": {}}


def _save_data(data):
    tmp = SUGGESTIONS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, SUGGESTIONS_FILE)


def _guild_only_embed():
    return discord.Embed(
        title=GUILD_ONLY_TITLE,
        description=GUILD_ONLY_TEXT,
        color=SUGGEST_COLOR,
    )


def _suggestion_embed(author_name, author_avatar_url, text, up, down):
    embed = discord.Embed(
        title="💡 New suggestion",
        description=text,
        color=SUGGEST_COLOR,
    )
    embed.set_author(name=author_name, icon_url=author_avatar_url)
    embed.add_field(name="👍 Upvotes", value=str(len(up)), inline=True)
    embed.add_field(name="👎 Downvotes", value=str(len(down)), inline=True)
    return embed


class SuggestionVoteView(discord.ui.View):
    """Persistent vote buttons for one suggestion message."""

    def __init__(self, message_id):
        super().__init__(timeout=None)
        self.message_id = str(message_id)
        up_button = discord.ui.Button(
            label="👍",
            style=discord.ButtonStyle.green,
            custom_id=f"suggest_up:{self.message_id}",
        )
        up_button.callback = self._vote_up
        down_button = discord.ui.Button(
            label="👎",
            style=discord.ButtonStyle.red,
            custom_id=f"suggest_down:{self.message_id}",
        )
        down_button.callback = self._vote_down
        self.add_item(up_button)
        self.add_item(down_button)

    async def _vote(self, interaction, vote):
        """Toggle `vote` ("up" or "down") for the clicking user."""
        data = _load_data()
        entry = data["suggestions"].get(self.message_id)
        if entry is None:
            # Message is gone from storage (e.g. data was reset); the
            # embed still exists, so rebuild a minimal entry from it.
            entry = {
                "author_id": None,
                "author_name": "",
                "text": "",
                "up": [],
                "down": [],
            }
            data["suggestions"][self.message_id] = entry
        other = "down" if vote == "up" else "up"
        user_id = interaction.user.id
        if user_id in entry[vote]:
            entry[vote].remove(user_id)  # clicking your vote removes it
        else:
            if user_id in entry[other]:
                entry[other].remove(user_id)  # switching sides
            entry[vote].append(user_id)
        _save_data(data)

        text = entry.get("text") or ""
        if not text and interaction.message and interaction.message.embeds:
            text = interaction.message.embeds[0].description or ""
        author_name = entry.get("author_name") or "Suggestion"
        avatar_url = None
        if interaction.message and interaction.message.embeds:
            author = interaction.message.embeds[0].author
            if author is not None:
                avatar_url = author.icon_url
                if not author_name or author_name == "Suggestion":
                    author_name = author.name
        embed = _suggestion_embed(
            author_name, avatar_url, text, entry["up"], entry["down"]
        )
        await interaction.response.edit_message(embed=embed, view=self)

    async def _vote_up(self, interaction):
        await self._vote(interaction, "up")

    async def _vote_down(self, interaction):
        await self._vote(interaction, "down")


def setup_suggestions(bot):
    @bot.tree.command(name="suggestsetup", description="Pick the channel suggestions are posted in")
    @app_commands.describe(channel="The channel suggestions will be posted in")
    @app_commands.default_permissions(manage_channels=True)
    async def suggestsetup(interaction: discord.Interaction, channel: discord.TextChannel):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Missing permission",
                    description="You need the Manage Channels permission to set up suggestions.",
                    color=SUGGEST_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        data["channel_id"] = channel.id
        _save_data(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Suggestions set up",
                description=f"Suggestions will now be posted in {channel.mention}.",
                color=SUGGEST_COLOR,
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="suggest", description="Post a suggestion for everyone to vote on")
    @app_commands.describe(text="Your suggestion")
    async def suggest(interaction: discord.Interaction, text: str):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_guild_only_embed(), ephemeral=True
            )
            return
        text = text.strip()
        if not text:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Empty suggestion",
                    description="Write something for your suggestion first.",
                    color=SUGGEST_COLOR,
                ),
                ephemeral=True,
            )
            return
        if len(text) > MAX_SUGGESTION_LENGTH:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Suggestion too long",
                    description=f"Keep it under {MAX_SUGGESTION_LENGTH} characters (yours is {len(text)}).",
                    color=SUGGEST_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = _load_data()
        channel_id = data.get("channel_id")
        if not channel_id:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Suggestions aren't set up yet",
                    description="Ask a staff member to run /suggestsetup first.",
                    color=SUGGEST_COLOR,
                ),
                ephemeral=True,
            )
            return
        channel = interaction.guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await interaction.guild.fetch_channel(channel_id)
            except Exception:
                channel = None
        if channel is None:
            await interaction.response.send_message(
                embed=discord.Embed(
                    title="Suggestions channel not found",
                    description="The saved suggestions channel no longer exists. Ask a staff member to run /suggestsetup again.",
                    color=SUGGEST_COLOR,
                ),
                ephemeral=True,
            )
            return
        avatar_url = interaction.user.display_avatar.url
        embed = _suggestion_embed(
            interaction.user.display_name, avatar_url, text, [], []
        )
        message = await channel.send(embed=embed)
        # Attach the vote buttons now the message id exists, so the
        # buttons' custom ids match it (needed for persistence).
        await message.edit(view=SuggestionVoteView(message.id))
        data["suggestions"][str(message.id)] = {
            "author_id": interaction.user.id,
            "author_name": interaction.user.display_name,
            "text": text,
            "up": [],
            "down": [],
        }
        _save_data(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Suggestion posted",
                description=f"Your suggestion is up in {channel.mention} — Snowdrops can vote on it now.",
                color=SUGGEST_COLOR,
            ),
            ephemeral=True,
        )

    # Re-register the vote buttons for every stored suggestion so they
    # keep working after a restart.
    data = _load_data()
    for message_id in data["suggestions"]:
        bot.add_view(SuggestionVoteView(message_id))
