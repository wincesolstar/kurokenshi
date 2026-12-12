"""Server layout setup.

/layoutsetup (admin) previews the Solstar Lodge layout — categories,
channels and roles — and applies it when you press Apply.

It never deletes anything. Channels and roles that already exist
(matched by name, ignoring emoji and decoration) are renamed and
moved into place; missing ones are created. Anything not in the
layout is left exactly as it is. Safe to run again: a second run
picks up anything that failed the first time.

Notes:
- The staff quarters category is made private (staff roles only).
  The ticket forum stays member-visible or members couldn't see
  their tickets, and pm-chat is visible to Partnership Managers.
- Announcement-style channels are read-only for members (they can
  still reply in threads, e.g. monthly art submissions).
- Lodge keeper and head keeper roles are created with
  Administrator, snow angel with moderation permissions. Existing
  roles keep whatever permissions they already have.
- "Partnership Manager" has no emoji on purpose: the partnerships
  module looks it up by that exact name.
- Level roles 1-10 are created with the exact names/colours the
  levels module uses, so it finds them by name on level-up.
  Levels 11+ are created by the bot as members reach them.
"""

import re

import discord
from discord import app_commands

# (name, type, read-only for members, topic)
# type: "text", "voice" or "forum"
LAYOUT_CHANNELS = [
    (
        "🏡 ♡ ┈┈ the foyer ┈┈ ♡ 🏡",
        False,
        [
            ("🌿・start-here", "text", True, "How to verify and pick your roles"),
            ("📜・rules", "text", True, "Server rules"),
            ("👋・welcome", "text", False, "New Snowdrops arrive here"),
            ("📣・announcements", "text", True, "Server announcements"),
        ],
    ),
    (
        "🔥 ♡ ┈┈ the hearth ┈┈ ♡ 🔥",
        False,
        [
            ("☕・general", "text", False, "General chat"),
            ("🌱・introductions", "text", False, "Introduce yourself"),
            ("🖼️・media", "text", False, "Photos, clips and links"),
            ("🎂・birthdays", "text", False, "Birthday wishes"),
        ],
    ),
    (
        "🧶 ♡ ┈┈ the workshop ┈┈ ♡ 🧶",
        False,
        [
            ("🎨・art-showcase", "text", False, "Finished art"),
            (
                "🛒・commissions",
                "text",
                True,
                "How to order — Ko-fi, VGen, Draw Market",
            ),
            ("✏️・work-in-progress", "text", False, "Sketches and WIPs"),
            (
                "🔄・art-trades",
                "text",
                True,
                "Art collab requests — post with /trade post",
            ),
            (
                "🎨・monthly-art",
                "text",
                True,
                "Monthly art prompt — share yours in the thread",
            ),
            ("📌・references", "text", False, "Reference sheets and boards"),
            ("📚・resources", "text", False, "Brushes, tutorials, art resources"),
            ("💬・feedback", "text", False, "Critique and feedback requests"),
            ("🛍️・adoptables", "text", False, "Adoptables and YCH listings"),
            ("✏️・sketches", "text", False, "Doodles and sketch dumps"),
            ("📋・waitlist", "text", True, "Order waitlist"),
            ("✅・n2d", "text", True, "Orders being worked on"),
        ],
    ),
    (
        "🎟️ ♡ ┈┈ tix ┈┈ ♡ 🎟️",
        False,
        [
            ("🎟️・open-a-ticket", "text", True, "Open a support or order ticket"),
            ("❓・ticket-faq", "text", True, "How tickets work"),
            ("⭐・vouches", "text", False, "Customer reviews and vouches"),
            ("✅・completed-orders", "text", True, "Finished commissions"),
        ],
    ),
    (
        "📌 ♡ ┈┈ the notice board ┈┈ ♡ 📌",
        False,
        [
            ("🌙・social-update", "text", True, "YouTube and Bluesky posts"),
            ("🎁・giveaways", "text", True, "Giveaways"),
            ("🎉・events", "text", True, "Art contests, game nights, listening parties"),
            ("🤝・partner-ads", "text", True, "Partner servers"),
        ],
    ),
    (
        "❄️ ♡ ┈┈ snowfall ┈┈ ♡ ❄️",
        False,
        [
            ("🔢・counting", "text", False, "Count together — don't break the chain"),
            ("🧠・trivia", "text", False, "Trivia rounds"),
            ("❓・qotd", "text", False, "Question of the day"),
            ("📊・polls", "text", False, "Polls"),
            ("💡・suggestions", "text", False, "Server suggestions"),
            ("🎄・advent-calendar", "text", False, "December advent doors"),
            ("⭐・starboard", "text", True, "Best of the server"),
            ("🌟・level-ups", "text", True, "Level-up announcements"),
        ],
    ),
    (
        "🤖 ♡ ┈┈ cmds ┈┈ ♡ 🤖",
        False,
        [
            ("🤖・bot-commands", "text", False, "Use bot commands here"),
            ("❄️・economy", "text", False, "Snowflakes: /daily /work /store"),
            ("🎲・fun", "text", False, "Fun commands"),
        ],
    ),
    (
        "🌲 ♡ ┈┈ the porch ┈┈ ♡ 🌲",
        False,
        [
            ("☕ Fireside Chat", "voice", False, None),
            ("🚪 Cosy Corner", "voice", False, None),
        ],
    ),
    (
        "🛠️ ♡ ┈┈ the staff quarters ┈┈ ♡ 🛠️",
        True,  # private: staff roles only
        [
            ("🔒・moderator-only", "text", False, "Staff chat"),
            ("🎟️・ticket-forum", "forum", False, "Support and order tickets"),
            ("📝・logs", "text", False, "Bot logs"),
            ("💌・pm-chat", "text", False, "Partnership managers"),
            ("🎫・tix", "text", False, "Ticket discussion"),
            ("🧶・workshop", "text", False, "Workshop discussion"),
            ("⌨️・cmds", "text", False, "Command discussion"),
        ],
    ),
]

# (group header, [(name, colour hex or None, hoist, mentionable, perms)])
# perms: "admin", "mod" or None — only applied when a role is created.
LAYOUT_ROLES = [
    (
        "🏔️ ♡ ┈┈ staff roles ┈┈ ♡ 🏔️",
        [
            ("🏔️ lodge keeper", None, True, False, "admin"),
            ("🕯️ head keeper", None, True, False, "admin"),
            ("🪽 snow angel", None, True, False, "mod"),
        ],
    ),
    (
        "💌 ♡ ┈┈ pm roles ┈┈ ♡ 💌",
        [
            ("🕯️ head pm", None, True, False, None),
            ("Partnership Manager", None, True, False, None),
            ("🌱 pm in training", None, False, False, None),
        ],
    ),
    (
        "🌸 ♡ ┈┈ member roles ┈┈ ♡ 🌸",
        [
            ("❄️ snowdrop", None, True, False, None),
            ("💎 lodge supporter", None, False, False, None),
            ("🎨 artist", None, False, False, None),
            ("🏆 golden snowflake", None, False, False, None),
            ("☕ hot cocoa club", None, False, False, None),
        ],
    ),
    (
        "🔔 ♡ ┈┈ ping roles ┈┈ ♡ 🔔",
        [
            ("🌙 social pings", None, False, True, None),
            ("🎁 giveaway pings", None, False, True, None),
            ("🎉 event pings", None, False, True, None),
            ("🎨 art pings", None, False, True, None),
            ("🎮 game night", None, False, True, None),
            ("🎧 listening party", None, False, True, None),
        ],
    ),
    (
        "🎨 ♡ ┈┈ colour roles ┈┈ ♡ 🎨",
        [
            ("🩵 frost blue", "8FD0E8", False, False, None),
            ("🩷 blush pink", "F5A8C0", False, False, None),
            ("💜 lavender", "C0A8E0", False, False, None),
            ("🧡 peach sorbet", "FFB385", False, False, None),
            ("💚 mint", "93E2C0", False, False, None),
            ("🤍 snow cream", "F5E6C8", False, False, None),
        ],
    ),
    (
        "🌿 ♡ ┈┈ pronouns ┈┈ ♡ 🌿",
        [
            ("🌸 she/her", None, False, False, None),
            ("☃️ he/him", None, False, False, None),
            ("🌙 they/them", None, False, False, None),
        ],
    ),
    (
        "❄️ ♡ ┈┈ level roles ┈┈ ♡ ❄️",
        [
            # Exact names/colours levels.py uses — it finds these
            # by name when a member levels up. Levels 11+ are
            # created by the bot as needed.
            ("❄ Lv 1 · Snowflake", "BFE3F0", False, False, None),
            ("❄ Lv 2 · Frost", "A8D8EA", False, False, None),
            ("❄ Lv 3 · Icicle", "8ECAE6", False, False, None),
            ("❄ Lv 4 · Snowdrift", "7FB5D5", False, False, None),
            ("❄ Lv 5 · Blizzard", "6FA8DC", False, False, None),
            ("❄ Lv 6 · Glacier", "5B9BD5", False, False, None),
            ("❄ Lv 7 · Aurora", "7E57C2", False, False, None),
            ("❄ Lv 8 · Snowstorm", "9575CD", False, False, None),
            ("❄ Lv 9 · Polar Night", "4A6FA5", False, False, None),
            ("❄ Lv 10 · Winter Solstice", "FF8FAB", False, False, None),
        ],
    ),
]

STAFF_ROLE_NAMES = ("🏔️ lodge keeper", "🕯️ head keeper", "🪽 snow angel")

CHANNEL_TYPES = {
    "text": discord.ChannelType.text,
    "voice": discord.ChannelType.voice,
    "forum": discord.ChannelType.forum,
}

# Existing channels with a different name that should be renamed
# into the layout instead of duplicated (matched ignoring
# decoration, and only within the same channel type).
CHANNEL_ALIASES = {
    "☕ Fireside Chat": ("general",),
    "🎟️・ticket-forum": ("tickets", "ticket", "support", "support-tickets"),
}


def strip_name(name):
    """Name with emoji/decoration removed, for matching existing items."""
    cleaned = re.sub(r"[^a-z0-9\s/-]", "", name.lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip(" -/")


def plan_layout(categories, channels, roles):
    """Work out what applying the layout would do. Pure: no API calls.

    categories/channels/roles are the guild's current ones
    (duck-typed: name, id, and type/category for channels).
    Returns a list of action dicts.
    """
    actions = []
    claimed = set()

    def find(pool, layout_name, type_check=None, aliases=()):
        # Exact name match first, then decoration-stripped match,
        # then any alias names for existing channels.
        for item in pool:
            if item.id in claimed:
                continue
            if type_check is not None and not type_check(item):
                continue
            if item.name == layout_name:
                return item
        targets = {strip_name(layout_name)}
        targets.update(strip_name(a) for a in aliases)
        for item in pool:
            if item.id in claimed:
                continue
            if type_check is not None and not type_check(item):
                continue
            if strip_name(item.name) in targets:
                return item
        return None

    for cat_name, private, cat_channels in LAYOUT_CHANNELS:
        existing_cat = find(categories, cat_name)
        if existing_cat is not None:
            claimed.add(existing_cat.id)
        actions.append(
            {
                "kind": "category",
                "name": cat_name,
                "private": private,
                "existing": existing_cat,
                "action": (
                    "create"
                    if existing_cat is None
                    else "rename" if existing_cat.name != cat_name else "ok"
                ),
            }
        )
        for ch_name, ch_type, readonly, topic in cat_channels:
            existing = find(
                channels,
                ch_name,
                type_check=lambda c, t=CHANNEL_TYPES[ch_type]: c.type == t,
                aliases=CHANNEL_ALIASES.get(ch_name, ()),
            )
            if existing is not None:
                claimed.add(existing.id)
            if existing is None:
                action = "create"
            else:
                rename = existing.name != ch_name
                current_cat = getattr(existing, "category", None)
                move = (
                    existing_cat is None
                    or current_cat is None
                    or current_cat.id != existing_cat.id
                )
                if rename and move:
                    action = "rename+move"
                elif rename:
                    action = "rename"
                elif move:
                    action = "move"
                else:
                    action = "ok"
            actions.append(
                {
                    "kind": "channel",
                    "name": ch_name,
                    "type": ch_type,
                    "readonly": readonly,
                    "topic": topic,
                    "category_name": cat_name,
                    "private_category": private,
                    "existing": existing,
                    "action": action,
                }
            )

    for header, group_roles in LAYOUT_ROLES:
        for name, colour, hoist, mentionable, perms in [(header, None, True, False, None)] + list(group_roles):
            existing = find(
                roles,
                name,
                type_check=lambda r: not getattr(r, "managed", False)
                and not r.is_default(),
            )
            if existing is not None:
                claimed.add(existing.id)
            if existing is None:
                action = "create"
            elif existing.name != name:
                action = "rename"
            else:
                action = "ok"
            actions.append(
                {
                    "kind": "role",
                    "name": name,
                    "colour": colour,
                    "hoist": hoist,
                    "mentionable": mentionable,
                    "perms": perms,
                    "existing": existing,
                    "action": action,
                }
            )

    extras = [
        c
        for c in channels
        if c.id not in claimed and c.type != discord.ChannelType.category
    ]
    return actions, extras


def setup_layout(bot):
    def preview_embed(guild, actions, extras):
        embed = discord.Embed(
            title="🏡 Solstar Lodge layout — preview",
            description=(
                "Nothing is deleted. Existing channels and roles are "
                "renamed/moved into place; missing ones are created. "
                "Press **Apply layout** when you're happy."
            ),
            color=0xFF8FAB,
        )
        current_field = None
        lines = []
        for a in actions:
            if a["kind"] == "category":
                if current_field is not None:
                    embed.add_field(
                        name=current_field, value="\n".join(lines)[:1024], inline=False
                    )
                current_field = a["name"]
                tag = {"create": " (new category)", "rename": " (rename)", "ok": ""}[
                    a["action"]
                ]
                lines = [f"Category{tag}"]
            elif a["kind"] == "channel":
                if a["action"] == "create":
                    tag = " — new"
                elif a["action"] == "rename":
                    tag = f" — rename from {a['existing'].name}"
                elif a["action"] == "move":
                    tag = " — move here"
                elif a["action"] == "rename+move":
                    tag = f" — rename from {a['existing'].name} + move"
                else:
                    tag = " — ✓"
                lines.append(f"{a['name']}{tag}")
        if current_field is not None:
            embed.add_field(
                name=current_field, value="\n".join(lines)[:1024], inline=False
            )
        role_lines = []
        for a in actions:
            if a["kind"] != "role":
                continue
            if a["action"] == "create":
                tag = " — new"
            elif a["action"] == "rename":
                tag = f" — rename from {a['existing'].name}"
            else:
                tag = " — ✓"
            role_lines.append(f"{a['name']}{tag}")
        # Split role lines across fields to stay under the 1024 limit.
        chunk = []
        size = 0
        part = 1
        for line in role_lines:
            if size + len(line) + 1 > 1000 and chunk:
                embed.add_field(
                    name=f"Roles ({part})", value="\n".join(chunk), inline=False
                )
                chunk, size, part = [], 0, part + 1
            chunk.append(line)
            size += len(line) + 1
        if chunk:
            embed.add_field(
                name=f"Roles ({part})" if part > 1 else "Roles",
                value="\n".join(chunk),
                inline=False,
            )
        notes = [
            "• Staff quarters will be private (staff roles only). "
            "Ticket forum stays member-visible so members can see "
            "their tickets; pm-chat visible to Partnership Managers.",
            "• Announcement-style channels become read-only for "
            "members (thread replies still allowed).",
            "• Lodge keeper / head keeper created with Administrator, "
            "snow angel with moderation permissions. Existing roles "
            "keep their current permissions.",
            "• Partnership Manager has no emoji — the bot looks it "
            "up by that exact name.",
            "• After applying: /verifysetup (pick ❄️ snowdrop), "
            "/ticketpanel in open-a-ticket, /tradesetup and "
            "/monthlysetup to wire the bot to the new channels.",
        ]
        if extras:
            names = ", ".join(c.name for c in extras[:10])
            notes.append(f"• Left as-is (not in layout): {names}")
        embed.add_field(name="Notes", value="\n".join(notes)[:1024], inline=False)
        return embed

    async def apply_layout(guild):
        actions, _ = plan_layout(guild.categories, guild.channels, guild.roles)
        done = {"created": 0, "renamed": 0, "moved": 0, "ok": 0}
        errors = []

        # 1. Roles first (channel overwrites need the staff roles).
        role_by_name = {}
        for a in actions:
            if a["kind"] != "role":
                continue
            try:
                if a["existing"] is None:
                    perms = discord.Permissions.none()
                    if a["perms"] == "admin":
                        perms = discord.Permissions(administrator=True)
                    elif a["perms"] == "mod":
                        perms = discord.Permissions(
                            kick_members=True,
                            ban_members=True,
                            moderate_members=True,
                            manage_messages=True,
                            manage_threads=True,
                        )
                    role = await guild.create_role(
                        name=a["name"],
                        colour=(
                            discord.Colour(int(a["colour"], 16))
                            if a["colour"]
                            else discord.Colour.default()
                        ),
                        hoist=a["hoist"],
                        mentionable=a["mentionable"],
                        permissions=perms,
                        reason="Solstar Lodge layout setup",
                    )
                    done["created"] += 1
                else:
                    role = a["existing"]
                    changes = {}
                    if role.name != a["name"]:
                        changes["name"] = a["name"]
                    if a["colour"] and role.colour.value != int(a["colour"], 16):
                        changes["colour"] = discord.Colour(int(a["colour"], 16))
                    if role.hoist != a["hoist"]:
                        changes["hoist"] = a["hoist"]
                    if role.mentionable != a["mentionable"]:
                        changes["mentionable"] = a["mentionable"]
                    if changes:
                        await role.edit(
                            **changes, reason="Solstar Lodge layout setup"
                        )
                        done["renamed"] += 1
                    else:
                        done["ok"] += 1
                role_by_name[a["name"]] = role
            except Exception as e:
                errors.append(f"Role {a['name']}: {e}")

        # Role order: layout order, just below the bot's top role.
        try:
            top = guild.me.top_role.position
            positions = {}
            pos = top - 1
            for a in actions:
                if a["kind"] != "role":
                    continue
                role = role_by_name.get(a["name"])
                if role is None or pos < 1:
                    continue
                if role.position < top:
                    positions[role] = pos
                pos -= 1
            if positions:
                await guild.edit_role_positions(positions)
        except Exception as e:
            errors.append(f"Role ordering: {e}")

        staff_roles = [
            role_by_name[n] for n in STAFF_ROLE_NAMES if n in role_by_name
        ]
        pm_role = role_by_name.get("Partnership Manager")

        # 2. Categories.
        category_by_name = {}
        for index, a in enumerate(x for x in actions if x["kind"] == "category"):
            try:
                if a["existing"] is None:
                    category = await guild.create_category(
                        a["name"], position=index, reason="Solstar Lodge layout setup"
                    )
                    done["created"] += 1
                else:
                    category = a["existing"]
                    if category.name != a["name"]:
                        await category.edit(
                            name=a["name"], reason="Solstar Lodge layout setup"
                        )
                        done["renamed"] += 1
                    else:
                        done["ok"] += 1
                if a["private"]:
                    overwrites = {
                        guild.default_role: discord.PermissionOverwrite(
                            view_channel=False
                        )
                    }
                    for role in staff_roles:
                        overwrites[role] = discord.PermissionOverwrite(
                            view_channel=True
                        )
                    await category.edit(overwrites=overwrites)
                category_by_name[a["name"]] = category
            except Exception as e:
                errors.append(f"Category {a['name']}: {e}")

        # 3. Channels.
        position = 0
        for a in actions:
            if a["kind"] != "channel":
                continue
            position += 1
            category = category_by_name.get(a["category_name"])
            try:
                if a["existing"] is None:
                    if a["type"] == "voice":
                        channel = await guild.create_voice_channel(
                            a["name"],
                            category=category,
                            position=position,
                            reason="Solstar Lodge layout setup",
                        )
                    elif a["type"] == "forum":
                        channel = await guild.create_forum_channel(
                            a["name"],
                            category=category,
                            position=position,
                            topic=a["topic"],
                            reason="Solstar Lodge layout setup",
                        )
                    else:
                        channel = await guild.create_text_channel(
                            a["name"],
                            category=category,
                            position=position,
                            topic=a["topic"],
                            reason="Solstar Lodge layout setup",
                        )
                    done["created"] += 1
                    created = True
                else:
                    channel = a["existing"]
                    changes = {}
                    if channel.name != a["name"]:
                        changes["name"] = a["name"]
                    current_cat = getattr(channel, "category", None)
                    if category is not None and (
                        current_cat is None or current_cat.id != category.id
                    ):
                        changes["category"] = category
                    if changes:
                        await channel.edit(
                            **changes, reason="Solstar Lodge layout setup"
                        )
                        if "name" in changes:
                            done["renamed"] += 1
                        if "category" in changes:
                            done["moved"] += 1
                    else:
                        done["ok"] += 1
                    created = False

                # Permission overwrites.
                if a["private_category"]:
                    if strip_name(a["name"]) == "ticket-forum":
                        # Members must see the forum to use tickets.
                        await channel.edit(
                            overwrites={
                                guild.default_role: discord.PermissionOverwrite(
                                    view_channel=True,
                                    create_public_threads=False,
                                    send_messages_in_threads=True,
                                )
                            }
                        )
                    elif strip_name(a["name"]) == "pm-chat" and pm_role is not None:
                        overwrites = {
                            guild.default_role: discord.PermissionOverwrite(
                                view_channel=False
                            ),
                            pm_role: discord.PermissionOverwrite(
                                view_channel=True
                            ),
                        }
                        for role in staff_roles:
                            overwrites[role] = discord.PermissionOverwrite(
                                view_channel=True
                            )
                        await channel.edit(overwrites=overwrites)
                    else:
                        await channel.edit(sync_permissions=True)
                elif a["readonly"] and created:
                    overwrites = {
                        guild.default_role: discord.PermissionOverwrite(
                            send_messages=False,
                            send_messages_in_threads=True,
                        )
                    }
                    for role in staff_roles:
                        overwrites[role] = discord.PermissionOverwrite(
                            send_messages=True
                        )
                    await channel.edit(overwrites=overwrites)
            except Exception as e:
                errors.append(f"Channel {a['name']}: {e}")

        return done, errors

    class LayoutView(discord.ui.View):
        def __init__(self, user_id):
            super().__init__(timeout=300)
            self.user_id = user_id

        async def interaction_check(self, interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    embed=discord.Embed(
                        description="Only the person who ran /layoutsetup can apply it.",
                        color=0xED4245,
                    ),
                    ephemeral=True,
                )
                return False
            return True

        @discord.ui.button(label="Apply layout", style=discord.ButtonStyle.success)
        async def apply_button(self, interaction, button):
            for item in self.children:
                item.disabled = True
            await interaction.response.edit_message(
                content="Applying the layout — this can take a minute…",
                embed=None,
                view=self,
            )
            done, errors = await apply_layout(interaction.guild)
            lines = [
                f"Created: **{done['created']}** · Renamed: **{done['renamed']}** "
                f"· Moved: **{done['moved']}** · Already right: **{done['ok']}**"
            ]
            if errors:
                lines.append(
                    "\nSome things didn't work (run /layoutsetup again to retry):"
                )
                lines.extend(f"• {e}" for e in errors[:10])
            lines.append(
                "\nNext: /verifysetup (pick ❄️ snowdrop), /ticketpanel "
                "in open-a-ticket, /tradesetup, /monthlysetup, "
                "/notifysetup, /waitlistsetup."
            )
            await interaction.edit_original_response(
                content=None,
                embed=discord.Embed(
                    title="🏡 Layout applied",
                    description="\n".join(lines)[:4096],
                    color=0xFF8FAB,
                ),
                view=None,
            )

        @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
        async def cancel_button(self, interaction, button):
            await interaction.response.edit_message(
                content="Layout setup cancelled — nothing changed.",
                embed=None,
                view=None,
            )

    @bot.tree.command(
        name="layoutsetup",
        description="Preview and apply the Solstar Lodge server layout (admin)",
    )
    async def layoutsetup(interaction: discord.Interaction):
        perms = getattr(interaction.user, "guild_permissions", None)
        if not (perms and perms.administrator):
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Only admins can run the layout setup.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        me = interaction.guild.me
        missing = []
        if not me.guild_permissions.manage_channels:
            missing.append("Manage Channels")
        if not me.guild_permissions.manage_roles:
            missing.append("Manage Roles")
        if missing:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=(
                        "I need these permissions first: "
                        + ", ".join(missing)
                        + ". Give my role them (and put my role near "
                        "the top), then run /layoutsetup again."
                    ),
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        actions, extras = plan_layout(
            interaction.guild.categories,
            interaction.guild.channels,
            interaction.guild.roles,
        )
        await interaction.response.send_message(
            embed=preview_embed(interaction.guild, actions, extras),
            view=LayoutView(interaction.user.id),
            ephemeral=True,
        )
