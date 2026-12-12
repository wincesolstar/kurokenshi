"""Server map.

/servermap posts an embed map of the server: every category with its
channels as clickable links, grouped in the order they appear in the
server. All channels are included, locked or not — members who can't
see a private channel just see it as inaccessible. The map is a
normal bot message, so no "used a command" banner shows; run it
again after renaming or adding channels to refresh it.
"""

import discord
from discord import app_commands

EMBED_COLOR = 0x84A5BF  # the bot's default embed colour (icy blue)
FIELD_LIMIT = 1024  # Discord's max characters per embed field value


def _note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def _map_channels(channels):
    """All channels for the map, locked or not, in server order.
    Threads and categories themselves are skipped."""
    return [
        channel
        for channel in channels
        if not isinstance(channel, (discord.CategoryChannel, discord.Thread))
    ]


def _add_category_field(embed, name, channels):
    """Add one field per category, splitting into extra fields if the
    channel links would overflow Discord's field limit."""
    mentions = [channel.mention for channel in channels]
    chunks = []
    current = ""
    for mention in mentions:
        piece = mention if not current else f" · {mention}"
        if len(current) + len(piece) > FIELD_LIMIT:
            chunks.append(current)
            current = mention
        else:
            current += piece
    if current:
        chunks.append(current)
    for i, chunk in enumerate(chunks):
        field_name = name if i == 0 else f"{name} (continued)"
        embed.add_field(name=field_name, value=chunk, inline=False)


def build_server_map(guild):
    """Build the server map embed for a guild."""
    embed = discord.Embed(
        title="🗺️ server map",
        description="New here? Here's where everything lives ❄️",
        color=EMBED_COLOR,
    )
    if guild.icon is not None:
        embed.set_thumbnail(url=guild.icon.url)

    # Channels that don't sit in any category go first.
    loose = _map_channels(
        [c for c in guild.channels if c.category is None]
    )
    if loose:
        _add_category_field(embed, "📌 channels", loose)

    for category in guild.categories:
        channels = _map_channels(category.channels)
        if channels:
            _add_category_field(embed, category.name, channels)

    if not embed.fields:
        embed.description += "\n\nNo channels found."
    embed.set_footer(
        text=f"{guild.name} • {guild.member_count} members"
    )
    return embed


def setup_servermap(bot):
    @bot.tree.command(
        name="servermap",
        description="Post a map of the server's categories and channels (staff)",
    )
    @app_commands.describe(
        channel="Where to post the map (default: this channel)",
    )
    @app_commands.default_permissions(manage_channels=True)
    async def servermap(
        interaction: discord.Interaction,
        channel: discord.TextChannel = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=_note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=_note("You need Manage Channels to post the server map."),
                ephemeral=True,
            )
            return
        target = channel or interaction.channel
        try:
            message = await target.send(
                embed=build_server_map(interaction.guild)
            )
        except Exception as e:
            print(f"Couldn't post server map: {e}")
            await interaction.response.send_message(
                embed=_note(
                    "Couldn't post the server map there — check I can "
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
        text = f"Server map posted in {target.mention}."
        if pinned:
            text += " I pinned it for you."
        await interaction.response.send_message(
            embed=_note(text), ephemeral=True
        )
