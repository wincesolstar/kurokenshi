"""Verification (password-based, not a button click).

/verifysetup (needs Manage Guild) sets the server's verification
password and the verified role. The role is an optional command
argument and defaults to a role called "Snowdrop", created if it
does not exist. The password is NOT a slash-command argument (it
would show in chat) — the command opens a modal and staff type the
password there instead.
/verify opens a modal with a password field. If the password matches
the stored one, the member gets the verified role. If it is wrong,
they get an ephemeral "wrong password, try again" embed. After 5
wrong tries by the same user, a 5-minute cooldown applies — further
/verify attempts during the cooldown get an ephemeral embed saying
to wait.

The password is never logged, printed, or echoed anywhere: no
prints, no embeds containing it, no error messages containing it.

Data: verification.json
  {guild_id: {"password": str, "role_id": int, "role_name": str}}

Wrong-guess counts and cooldowns are kept in memory only, so they
reset if the bot restarts.
"""

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
VERIFICATION_FILE = os.path.join(DATA_DIR, "verification.json")

DEFAULT_ROLE_NAME = "Snowdrop"
MAX_WRONG_TRIES = 5
COOLDOWN = timedelta(minutes=5)

EMBED_COLOR = 0x84A5BF
ERROR_COLOR = 0xED4245

# {(guild_id, user_id): {"wrong": int, "cooldown_until": datetime | None}}
_attempts = {}


def note(text, color=EMBED_COLOR):
    """A small embed for short replies — every bot reply is an embed."""
    return discord.Embed(description=text, color=color)


def load_data():
    try:
        with open(VERIFICATION_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    """Atomic write: temp file in the same directory + os.replace."""
    directory = os.path.dirname(os.path.abspath(VERIFICATION_FILE))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".verification-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp_path, VERIFICATION_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _attempt_key(guild_id, user_id):
    return (guild_id, user_id)


def _cooldown_remaining(guild_id, user_id):
    """Seconds left on the user's cooldown, or 0 if none applies."""
    record = _attempts.get(_attempt_key(guild_id, user_id))
    if not record:
        return 0
    until = record.get("cooldown_until")
    if until is None:
        return 0
    remaining = (until - datetime.now(timezone.utc)).total_seconds()
    if remaining <= 0:
        _attempts.pop(_attempt_key(guild_id, user_id), None)
        return 0
    return remaining


def _record_wrong_try(guild_id, user_id):
    """Count a wrong guess; start the cooldown once the limit is hit."""
    key = _attempt_key(guild_id, user_id)
    record = _attempts.setdefault(key, {"wrong": 0, "cooldown_until": None})
    record["wrong"] += 1
    if record["wrong"] >= MAX_WRONG_TRIES:
        record["cooldown_until"] = datetime.now(timezone.utc) + COOLDOWN
        record["wrong"] = 0


def _clear_attempts(guild_id, user_id):
    _attempts.pop(_attempt_key(guild_id, user_id), None)


def _cooldown_embed(remaining_seconds):
    minutes = max(1, int(-(-remaining_seconds // 60)))  # ceil to minutes
    return note(
        "You're on a short break from verifying after too many wrong "
        f"guesses. Please wait about {minutes} minute"
        f"{'s' if minutes != 1 else ''} and try again.",
        color=ERROR_COLOR,
    )


async def _get_or_create_default_role(guild):
    """Return the role called "Snowdrop", creating it if needed."""
    role = discord.utils.get(guild.roles, name=DEFAULT_ROLE_NAME)
    if role is None:
        role = await guild.create_role(name=DEFAULT_ROLE_NAME)
    return role


class SetupPasswordModal(discord.ui.Modal, title="Set verification password"):
    """Modal for /verifysetup — the password is typed here, never in chat."""

    password = discord.ui.TextInput(
        label="Verification password",
        placeholder="Type the password members will need to enter",
        style=discord.TextStyle.short,
        required=True,
        min_length=1,
        max_length=100,
    )

    def __init__(self, role=None):
        super().__init__()
        # The role picked in /verifysetup, or None for the default
        # "Snowdrop" role (looked up / created on submit).
        self.role = role

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        value = self.password.value
        if not value:
            await interaction.response.send_message(
                embed=note(
                    "Please type a password — it can't be empty.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        guild = interaction.guild
        try:
            if self.role is not None:
                role = guild.get_role(self.role.id) or self.role
            else:
                role = await _get_or_create_default_role(guild)
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "I couldn't create the verified role — please check "
                    "that I have the Manage Roles permission.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=note(
                    "Something went wrong while setting up the verified "
                    "role. Please try again.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        data = load_data()
        data[str(guild.id)] = {
            "password": value,
            "role_id": role.id,
            "role_name": role.name,
        }
        save_data(data)
        await interaction.response.send_message(
            embed=discord.Embed(
                title="Verification set up",
                description=(
                    "Verification is ready. Members can now use /verify "
                    f"and, with the right password, get the {role.mention} "
                    "role."
                ),
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )


class VerifyPasswordModal(discord.ui.Modal, title="Verify yourself"):
    """Modal for /verify — the password is typed here, never in chat."""

    password = discord.ui.TextInput(
        label="Password",
        placeholder="Type the verification password",
        style=discord.TextStyle.short,
        required=True,
        min_length=1,
        max_length=100,
    )

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        guild = interaction.guild
        member = interaction.user
        data = load_data()
        entry = data.get(str(guild.id))
        if not entry or not entry.get("password"):
            await interaction.response.send_message(
                embed=note(
                    "Verification isn't set up in this server yet — "
                    "please ask a staff member to set it up.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        remaining = _cooldown_remaining(guild.id, member.id)
        if remaining > 0:
            await interaction.response.send_message(
                embed=_cooldown_embed(remaining),
                ephemeral=True,
            )
            return
        role = guild.get_role(entry.get("role_id"))
        if role is None:
            if entry.get("role_name") == DEFAULT_ROLE_NAME:
                try:
                    role = await _get_or_create_default_role(guild)
                except (discord.Forbidden, discord.HTTPException):
                    await interaction.response.send_message(
                        embed=note(
                            "The verified role is missing and I couldn't "
                            "recreate it — please ask a staff member to "
                            "check my permissions.",
                            color=ERROR_COLOR,
                        ),
                        ephemeral=True,
                    )
                    return
                entry["role_id"] = role.id
                entry["role_name"] = role.name
                save_data(data)
            else:
                await interaction.response.send_message(
                    embed=note(
                        "The verified role seems to have been deleted. "
                        "Please ask a staff member to run /verifysetup "
                        "again.",
                        color=ERROR_COLOR,
                    ),
                    ephemeral=True,
                )
                return
        if isinstance(member, discord.Member) and role in member.roles:
            await interaction.response.send_message(
                embed=note(
                    f"You're already verified — you already have the "
                    f"{role.mention} role."
                ),
                ephemeral=True,
            )
            return
        if self.password.value != entry["password"]:
            _record_wrong_try(guild.id, member.id)
            remaining = _cooldown_remaining(guild.id, member.id)
            if remaining > 0:
                await interaction.response.send_message(
                    embed=_cooldown_embed(remaining),
                    ephemeral=True,
                )
            else:
                await interaction.response.send_message(
                    embed=note(
                        "Wrong password — please try again.",
                        color=ERROR_COLOR,
                    ),
                    ephemeral=True,
                )
            return
        _clear_attempts(guild.id, member.id)
        try:
            await member.add_roles(role, reason="Password verification")
        except discord.Forbidden:
            await interaction.response.send_message(
                embed=note(
                    "That password was right, but I couldn't give you the "
                    "role — please ask a staff member to check that my "
                    "role is above the verified role and that I have the "
                    "Manage Roles permission.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        except discord.HTTPException:
            await interaction.response.send_message(
                embed=note(
                    "That password was right, but something went wrong "
                    "while giving you the role. Please try again or ask "
                    "a staff member for help.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=discord.Embed(
                title="You're verified!",
                description=(
                    f"Welcome in, {member.mention} — you've been given "
                    f"the {role.mention} role."
                ),
                color=EMBED_COLOR,
            ),
            ephemeral=True,
        )


def setup_verification(bot):
    @bot.tree.command(
        name="verifysetup",
        description="Set the verification password and verified role",
    )
    @app_commands.describe(
        role="The role verified members get (default: Snowdrop, created if needed)",
    )
    async def verifysetup(
        interaction: discord.Interaction, role: discord.Role = None
    ):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Server permission to do that.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        # The password goes in the modal, never in a command argument.
        await interaction.response.send_modal(SetupPasswordModal(role=role))

    @bot.tree.command(
        name="verify",
        description="Verify yourself with the server password",
    )
    async def verify(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                embed=note("Please use this in a server channel."),
                ephemeral=True,
            )
            return
        data = load_data()
        entry = data.get(str(interaction.guild_id))
        if not entry or not entry.get("password"):
            await interaction.response.send_message(
                embed=note(
                    "Verification isn't set up in this server yet — "
                    "please ask a staff member to set it up.",
                    color=ERROR_COLOR,
                ),
                ephemeral=True,
            )
            return
        remaining = _cooldown_remaining(
            interaction.guild_id, interaction.user.id
        )
        if remaining > 0:
            await interaction.response.send_message(
                embed=_cooldown_embed(remaining),
                ephemeral=True,
            )
            return
        role = interaction.guild.get_role(entry.get("role_id"))
        if (
            role is not None
            and isinstance(interaction.user, discord.Member)
            and role in interaction.user.roles
        ):
            await interaction.response.send_message(
                embed=note(
                    f"You're already verified — you already have the "
                    f"{role.mention} role."
                ),
                ephemeral=True,
            )
            return
        # The password goes in the modal, never in a command argument.
        await interaction.response.send_modal(VerifyPasswordModal())
