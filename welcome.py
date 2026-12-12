"""Welcome messages — customisable with /welcomesetup.

This file only handles welcomes. It does not create the bot or log in —
bot-main.py does that, and calls setup_welcome() when the file loads.

Needs the Server Members intent enabled in the Developer Portal
(Bot -> Privileged Gateway Intents -> Server Members Intent).

Settings live in welcome.json (title, message, colour, role to ping).
Placeholders you can use in the title and message:
  {member}  pings the new member
  {name}    their username
  {server}  the server name
  {count}   their member number

The new member is always pinged in the message itself, because a
mention inside an embed doesn't notify anyone. A role is only pinged
if you set its ID in /welcomesetup — and the role has to be
mentionable for the ping to go through.
"""

import json
import os

import discord

DATA_DIR = "/data" if os.path.isdir("/data") else "."
SETTINGS_FILE = os.path.join(DATA_DIR, "welcome.json")

DEFAULTS = {
    "title": "Welcome to {server}, {name}!",
    "message": (
        "Hey {member}, welcome to **Solstar Lodge**! "
        "You're officially a Snowdrop now. Have a look around, "
        "say hi, and make yourself at home."
    ),
    "color": "FF8FAB",
    "ping_role_id": 0,
}


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            settings = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(DEFAULTS)
    return {**DEFAULTS, **settings}


def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f)


def format_text(text, member):
    """Swap the placeholders for the real member's details."""
    return (
        text.replace("{member}", member.mention)
        .replace("{name}", member.name)
        .replace("{server}", member.guild.name)
        .replace("{count}", str(member.guild.member_count))
    )


def parse_color(hex_text):
    try:
        return int(hex_text.strip().lstrip("#"), 16)
    except (ValueError, AttributeError):
        return 0xFF8FAB


def build_welcome(member, settings):
    """Returns (content, embed) — content carries the pings."""
    embed = discord.Embed(
        title=format_text(settings["title"], member),
        description=format_text(settings["message"], member),
        color=parse_color(settings["color"]),
    )
    embed.set_thumbnail(url=member.display_avatar.url)
    embed.set_footer(text=f"Member #{member.guild.member_count}")
    pings = member.mention
    if settings.get("ping_role_id"):
        pings += f" <@&{settings['ping_role_id']}>"
    return pings, embed


def setup_welcome(bot, channel_id):
    """Register the welcome message for new members."""

    @bot.event
    async def on_member_join(member):
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find welcome channel: {e}")
                return
        content, embed = build_welcome(member, load_settings())
        await channel.send(content=content, embed=embed)

    class WelcomeSetupModal(discord.ui.Modal, title="Customise the welcome"):
        def __init__(self):
            settings = load_settings()
            super().__init__()
            self.title_input = discord.ui.TextInput(
                label="Title",
                default=settings["title"],
                max_length=256,
            )
            self.message_input = discord.ui.TextInput(
                label="Message",
                default=settings["message"],
                placeholder="Use {member} to ping them, {name}, {server}, {count}",
                style=discord.TextStyle.paragraph,
                max_length=1000,
            )
            self.colour_input = discord.ui.TextInput(
                label="Colour (hex)",
                default=settings["color"],
                max_length=7,
            )
            self.role_input = discord.ui.TextInput(
                label="Role ID to ping (optional)",
                default=str(settings["ping_role_id"])
                if settings["ping_role_id"]
                else "",
                placeholder="Leave blank for no role ping",
                max_length=25,
                required=False,
            )
            for item in (
                self.title_input,
                self.message_input,
                self.colour_input,
                self.role_input,
            ):
                self.add_item(item)

        async def on_submit(self, interaction):
            role_text = self.role_input.value.strip()
            role_id = int(role_text) if role_text.isdigit() else 0
            settings = {
                "title": self.title_input.value,
                "message": self.message_input.value,
                "color": self.colour_input.value,
                "ping_role_id": role_id,
            }
            save_settings(settings)
            _, preview = build_welcome(interaction.user, settings)
            await interaction.response.send_message(
                content="Saved! Here's what new members will see:",
                embed=preview,
                ephemeral=True,
            )

    @bot.tree.command(
        name="welcomesetup", description="Customise the welcome message"
    )
    async def welcomesetup(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=discord.Embed(description="Use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="You need Manage Channels to customise the welcome."
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_modal(WelcomeSetupModal())
