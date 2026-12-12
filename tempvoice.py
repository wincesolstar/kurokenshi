"""Temporary voice channels.

Joining the lobby voice channel creates a personal temporary voice
channel for that member ("{name}'s room") and moves them into it.
The room is deleted automatically once it is empty (no non-bot
members left).

Setup: /tempvoicesetup (Manage Channels) creates the lobby channel
(default name "➕ Create a channel"), in a given category or in a new
"Temporary Voice" category.

Owners can rename their room with /tempvoicename and lock/unlock it
with /tempvoicelock (locking denies @everyone the Connect permission).

Data: tempvoice.json ({lobby_id, category_id, rooms: {channel_id: owner_id}}).
"""

import json
import os
import tempfile

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
TEMPVOICE_FILE = os.path.join(DATA_DIR, "tempvoice.json")

DEFAULT_LOBBY_NAME = "\u2795 Create a channel"
DEFAULT_CATEGORY_NAME = "Temporary Voice"
MAX_CHANNEL_NAME = 100


def load_config():
    try:
        with open(TEMPVOICE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"lobby_id": None, "category_id": None, "rooms": {}}
    data.setdefault("lobby_id", None)
    data.setdefault("category_id", None)
    data.setdefault("rooms", {})
    return data


def save_config(config):
    fd, tmp_path = tempfile.mkstemp(
        dir=DATA_DIR, prefix="tempvoice-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f)
        os.replace(tmp_path, TEMPVOICE_FILE)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def note(text, color=0x84A5BF):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def setup_tempvoice(bot):
    async def get_channel(channel_id):
        """Fetch a channel by id, returning None if it no longer exists."""
        if channel_id is None:
            return None
        channel = bot.get_channel(channel_id)
        if channel is not None:
            return channel
        try:
            return await bot.fetch_channel(channel_id)
        except Exception:
            return None

    def owned_room(interaction):
        """The temp room the invoker owns and is currently in, or None.

        Looks up the invoker's current voice channel in the saved rooms
        and checks they are its owner.
        """
        voice = interaction.user.voice
        if voice is None or voice.channel is None:
            return None
        config = load_config()
        rooms = config.get("rooms", {})
        owner_id = rooms.get(str(voice.channel.id))
        if owner_id is None or owner_id != interaction.user.id:
            return None
        return voice.channel

    async def on_voice_state_update(member, before, after):
        try:
            # Ignore bots joining the lobby.
            if member.bot:
                return
            config = load_config()
            lobby_id = config.get("lobby_id")
            if lobby_id is None:
                return
            lobby = await get_channel(lobby_id)
            if lobby is None:
                # Lobby no longer exists — do nothing.
                return
            rooms = config.get("rooms", {})
            changed = False

            # Member joined the lobby -> make them their own room.
            if after.channel is not None and after.channel.id == lobby_id:
                category = await get_channel(config.get("category_id"))
                if category is None:
                    category = lobby.category
                room_name = f"{member.display_name}'s room"[:MAX_CHANNEL_NAME]
                try:
                    room = await member.guild.create_voice_channel(
                        room_name, category=category
                    )
                except discord.Forbidden:
                    return
                except discord.HTTPException:
                    return
                rooms[str(room.id)] = member.id
                config["rooms"] = rooms
                save_config(config)
                changed = True
                try:
                    await member.move_to(room)
                except Exception:
                    pass

            # Member left a temp room -> delete it if it is now empty.
            if (
                before.channel is not None
                and str(before.channel.id) in rooms
                and (after.channel is None or after.channel.id != before.channel.id)
            ):
                room = before.channel
                non_bots = [m for m in room.members if not m.bot]
                if not non_bots:
                    try:
                        await room.delete()
                    except discord.NotFound:
                        pass
                    except discord.Forbidden:
                        pass
                    except discord.HTTPException:
                        pass
                    rooms.pop(str(room.id), None)
                    config["rooms"] = rooms
                    save_config(config)
                    changed = True
            if changed:
                return
        except Exception as e:
            print(f"tempvoice listener error: {e}")

    bot.add_listener(on_voice_state_update, "on_voice_state_update")

    @bot.tree.command(
        name="tempvoicesetup",
        description="Create the temporary voice lobby channel (staff)",
    )
    @app_commands.describe(
        lobby_name="Name for the lobby channel (default: ➕ Create a channel)",
        category="Category to put the lobby and temp rooms in",
    )
    async def tempvoicesetup(
        interaction: discord.Interaction,
        lobby_name: str = DEFAULT_LOBBY_NAME,
        category: discord.CategoryChannel | None = None,
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Channels permission to set up "
                    "temporary voice channels.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        config = load_config()

        # Replacing an old setup: delete the old lobby if it still exists
        # and is empty, so the server isn't left with a dead lobby.
        old_lobby = await get_channel(config.get("lobby_id"))
        if old_lobby is not None and isinstance(
            old_lobby, discord.VoiceChannel
        ):
            if not old_lobby.members:
                try:
                    await old_lobby.delete()
                except discord.Forbidden:
                    await interaction.response.send_message(
                        embed=note(
                            "I couldn't delete the old lobby channel — "
                            "I need Manage Channels permission.",
                            color=0xED4245,
                        ),
                        ephemeral=True,
                    )
                    return
                except discord.HTTPException:
                    pass

        if category is None:
            try:
                category = await interaction.guild.create_category(
                    DEFAULT_CATEGORY_NAME
                )
            except discord.Forbidden:
                await interaction.response.send_message(
                    embed=note(
                        "I couldn't create the category — I need the "
                        "Manage Channels permission.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return
            except discord.HTTPException:
                await interaction.response.send_message(
                    embed=note(
                        "Something went wrong creating the category. "
                        "Try again.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return
        try:
            lobby = await interaction.guild.create_voice_channel(
                lobby_name[:MAX_CHANNEL_NAME], category=category
            )
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't create the lobby channel — I need the "
                    "Manage Channels permission.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=note(
                    "Something went wrong creating the lobby channel. "
                    "Try again.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return

        config["lobby_id"] = lobby.id
        config["category_id"] = category.id
        config.setdefault("rooms", {})
        save_config(config)
        await interaction.response.send_message(
            embed=note(
                "Temporary voice is set up! Join "
                f"{lobby.mention} and I'll make you your own room in "
                f"**{category.name}**. It disappears when everyone leaves."
            ),
            ephemeral=True,
        )

    @bot.tree.command(
        name="tempvoicename",
        description="Rename your temporary voice room",
    )
    @app_commands.describe(name="The new name for your room")
    async def tempvoicename(interaction: discord.Interaction, name: str):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        room = owned_room(interaction)
        if room is None:
            await interaction.response.send_message(
                embed=note(
                    "You're not in one of your own temporary voice rooms.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        try:
            await room.edit(name=name[:MAX_CHANNEL_NAME])
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't rename the room — I need the Manage "
                    "Channels permission.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=note(
                    "Something went wrong renaming the room. Try again.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=note(f"Your room is now called **{room.name}**."),
            ephemeral=True,
        )

    @bot.tree.command(
        name="tempvoicelock",
        description="Lock or unlock your temporary voice room",
    )
    async def tempvoicelock(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Use this in a server channel."), ephemeral=True
            )
            return
        room = owned_room(interaction)
        if room is None:
            await interaction.response.send_message(
                embed=note(
                    "You're not in one of your own temporary voice rooms.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        everyone = interaction.guild.default_role
        overwrite = room.overwrites_for(everyone)
        locked = overwrite.connect is False
        try:
            if locked:
                # Unlock: clear the Connect deny.
                await room.set_permissions(everyone, connect=None)
            else:
                # Lock: deny @everyone Connect.
                await room.set_permissions(everyone, connect=False)
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't change the room's permissions — I need "
                    "the Manage Channels permission.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=note(
                    "Something went wrong changing the room. Try again.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if locked:
            await interaction.response.send_message(
                embed=note(f"**{room.name}** is now unlocked — anyone can join."),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=note(
                    f"**{room.name}** is now locked — only people already "
                    "in it (or invited) can join.",
                    ephemeral=True,
                ),
                ephemeral=True,
            )
