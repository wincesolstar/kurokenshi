"""Levels + economy (winter themed).

Members earn XP by chatting (15-25 XP per message, 60s cooldown).
Levelling up gives +190 snowflakes (the currency) and a winter-named
level role the bot creates automatically — the old level role is
removed, so each member only holds their current one.

Level-up messages post to the level-up channel passed in from
main.py (pinging the member so they see it). With no channel set,
they post in the channel where the member levelled up.

Currency shop: staff add roles with /shopadd, members buy them with
snowflakes via /store (buttons) or /buy.

Level names (level 11+ continue as "Winter Solstice II", etc.):
  1 Snowflake, 2 Frost, 3 Icicle, 4 Snowdrift, 5 Blizzard,
  6 Glacier, 7 Aurora, 8 Snowstorm, 9 Polar Night, 10 Winter Solstice

Data: levels.json (xp, level, currency per user), shop.json (items).
"""

import json
import os
import random
import time
from datetime import datetime, timezone

import discord
from discord import app_commands

DATA_DIR = "/data" if os.path.isdir("/data") else "."
LEVELS_FILE = os.path.join(DATA_DIR, "levels.json")
SHOP_FILE = os.path.join(DATA_DIR, "shop.json")

CURRENCY_NAME = "snowflakes"
CURRENCY_EMOJI = "❄"
LEVEL_REWARD = 190  # snowflakes gained on every level up
DAILY_REWARD = 100  # snowflakes from /daily
XP_MIN, XP_MAX = 15, 25
XP_COOLDOWN = 60  # seconds between XP gains per user
MAX_SHOP_ITEMS = 25  # Discord allows 25 buttons per message

WORK_FLAVORS = [
    "shovelled snow off the lodge path",
    "made hot cocoa for the Snowdrops",
    "wrapped gifts for the winter fair",
    "built a snowman in the lodge garden",
    "decorated the lodge tree",
    "delivered letters around the lodge",
    "stocked the lodge firewood",
    "helped a Snowdrop find their lost mitten",
]

LEVEL_NAMES = [
    "Snowflake",  # 1
    "Frost",  # 2
    "Icicle",  # 3
    "Snowdrift",  # 4
    "Blizzard",  # 5
    "Glacier",  # 6
    "Aurora",  # 7
    "Snowstorm",  # 8
    "Polar Night",  # 9
    "Winter Solstice",  # 10
]

LEVEL_COLORS = [
    0xBFE3F0,
    0xA8D8EA,
    0x8ECAE6,
    0x7FB5D5,
    0x6FA8DC,
    0x5B9BD5,
    0x7E57C2,
    0x9575CD,
    0x4A6FA5,
    0xFF8FAB,
]


def level_name(level):
    if level <= 0:
        return "Snowdrop"
    if level <= len(LEVEL_NAMES):
        return LEVEL_NAMES[level - 1]
    return f"{LEVEL_NAMES[-1]} {level - len(LEVEL_NAMES) + 1}"


def level_color(level):
    if level <= 0:
        return LEVEL_COLORS[0]
    return LEVEL_COLORS[min(level, len(LEVEL_COLORS)) - 1]


def xp_needed(level):
    """XP needed to go from `level` to `level + 1`."""
    return 5 * level * level + 50 * level + 100


def load_levels():
    try:
        with open(LEVELS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_levels(data):
    with open(LEVELS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f)


def get_user(data, user_id):
    return data.setdefault(str(user_id), {"xp": 0, "level": 0, "currency": 0})


def load_shop():
    try:
        with open(SHOP_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_shop(items):
    with open(SHOP_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f)


def level_role_name(level):
    return f"{CURRENCY_EMOJI} Lv {level} · {level_name(level)}"


def note(text, color=0x84A5BF):
    return discord.Embed(description=text, color=color)


async def get_level_role(guild, level):
    name = level_role_name(level)
    role = discord.utils.get(guild.roles, name=name)
    if role is None:
        try:
            role = await guild.create_role(
                name=name,
                color=discord.Color(level_color(level)),
                reason="Level role",
            )
        except discord.Forbidden:
            print(f"Couldn't create level role {name} — missing Manage Roles.")
            return None
        except Exception as e:
            print(f"Couldn't create level role {name}: {e}")
            return None
    return role


async def update_level_role(member, level):
    """Give the member their new level role, remove old level roles."""
    guild = member.guild
    new_role = await get_level_role(guild, level)
    old_roles = [
        r for r in member.roles if r.name.startswith(f"{CURRENCY_EMOJI} Lv ")
    ]
    try:
        if new_role is not None and new_role not in member.roles:
            await member.add_roles(new_role, reason=f"Reached level {level}")
        for r in old_roles:
            if r != new_role:
                await member.remove_roles(r, reason="New level reached")
    except discord.Forbidden:
        print("Couldn't assign level role — the bot's role needs to be higher.")
    except Exception as e:
        print(f"Couldn't assign level role: {e}")


def setup_levels(bot, levelup_channel_id=None):
    cooldowns = {}

    async def on_message(message):
        if message.author.bot or message.guild is None:
            return
        now = time.time()
        if now - cooldowns.get(message.author.id, 0) < XP_COOLDOWN:
            return
        cooldowns[message.author.id] = now
        data = load_levels()
        user = get_user(data, message.author.id)
        user["xp"] += random.randint(XP_MIN, XP_MAX)
        leveled = False
        while user["xp"] >= xp_needed(user["level"]):
            user["xp"] -= xp_needed(user["level"])
            user["level"] += 1
            user["currency"] += LEVEL_REWARD
            leveled = True
        save_levels(data)
        if leveled:
            await update_level_role(message.author, user["level"])
            embed = discord.Embed(
                title=f"{CURRENCY_EMOJI} Level up!",
                description=(
                    f"{message.author.mention} reached **Level {user['level']} — "
                    f"{level_name(user['level'])}**\n"
                    f"+{LEVEL_REWARD} {CURRENCY_EMOJI} {CURRENCY_NAME}"
                ),
                color=level_color(user["level"]),
            )
            # Level-up messages go to the level-up channel if one is
            # set (pinging the member so they see it), otherwise to
            # the channel they levelled up in.
            target = None
            if levelup_channel_id:
                target = bot.get_channel(levelup_channel_id)
                if target is None:
                    try:
                        target = await bot.fetch_channel(levelup_channel_id)
                    except Exception:
                        target = None
            sent = False
            if target is not None:
                try:
                    await target.send(
                        content=message.author.mention, embed=embed
                    )
                    sent = True
                except Exception:
                    pass
            if not sent:
                try:
                    await message.channel.send(embed=embed)
                except Exception:
                    pass

    bot.add_listener(on_message, "on_message")

    async def buy_role(interaction, role):
        """Shared by the /buy command and the store's Buy buttons."""
        shop = load_shop()
        item = next((i for i in shop if i["role_id"] == role.id), None)
        if item is None:
            await interaction.response.send_message(
                embed=note("That role isn't in the shop anymore."),
                ephemeral=True,
            )
            return
        if role in interaction.user.roles:
            await interaction.response.send_message(
                embed=note(f"You already have {role.mention}."),
                ephemeral=True,
            )
            return
        data = load_levels()
        user = get_user(data, interaction.user.id)
        if user["currency"] < item["price"]:
            await interaction.response.send_message(
                embed=note(
                    f"{role.mention} costs **{item['price']}** {CURRENCY_EMOJI} "
                    f"{CURRENCY_NAME}, but you have **{user['currency']}**. "
                    f"Keep chatting to level up and earn more!"
                ),
                ephemeral=True,
            )
            return
        user["currency"] -= item["price"]
        save_levels(data)
        try:
            await interaction.user.add_roles(role, reason="Bought in the shop")
        except discord.Forbidden:
            user["currency"] += item["price"]  # refund
            save_levels(data)
            await interaction.response.send_message(
                embed=note(
                    "I couldn't give you that role — my role needs to be "
                    "higher than it. Your snowflakes were refunded.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=note(
                f"You bought {role.mention} for **{item['price']}** "
                f"{CURRENCY_EMOJI} {CURRENCY_NAME}! "
                f"Balance: **{user['currency']}**."
            ),
            ephemeral=True,
        )

    class BuyButton(discord.ui.Button):
        def __init__(self, item):
            label = f"{item['name']} — {item['price']}{CURRENCY_EMOJI}"[:80]
            super().__init__(
                label=label,
                style=discord.ButtonStyle.primary,
                custom_id=f"levelshop_buy_{item['role_id']}",
            )
            self.role_id = item["role_id"]

        async def callback(self, interaction):
            role = interaction.guild.get_role(self.role_id)
            if role is None:
                await interaction.response.send_message(
                    embed=note("That item isn't available anymore."),
                    ephemeral=True,
                )
                return
            await buy_role(interaction, role)

    class StoreView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=None)
            for item in load_shop()[:MAX_SHOP_ITEMS]:
                self.add_item(BuyButton(item))

    # Keep store buttons working after a restart.
    bot.add_view(StoreView())

    @bot.tree.command(name="daily", description="Claim your daily snowflakes (once every 24 hours)")
    async def daily(interaction: discord.Interaction):
        data = load_levels()
        user = get_user(data, interaction.user.id)
        now = int(time.time())
        last = user.get("daily_last", 0)
        if now - last < 86400:
            next_claim = last + 86400
            await interaction.response.send_message(
                embed=note(
                    f"You've already claimed your daily snowflakes. "
                    f"Come back {discord.utils.format_dt(datetime.fromtimestamp(next_claim, tz=timezone.utc), 'R')}.",
                ),
                ephemeral=True,
            )
            return
        reward = 100
        user["currency"] += reward
        user["daily_last"] = now
        save_levels(data)
        await interaction.response.send_message(
            embed=note(
                f"{CURRENCY_EMOJI} Daily claimed! **+{reward}** {CURRENCY_NAME}. "
                f"Balance: **{user['currency']}**."
            ),
            ephemeral=True,
        )

    class WorkButton(discord.ui.Button):
        def __init__(self, user_id, label, style, low, high):
            super().__init__(
                label=label,
                style=style,
                custom_id=f"work_{label.split()[0].lower()}_{user_id}",
            )
            self.low = low
            self.high = high

        async def callback(self, interaction):
            await self.view.do_shift(interaction, self.label, self.low, self.high)

    class WorkView(discord.ui.View):
        """Pick a shift: each pays around 1,000, more or less by risk."""

        def __init__(self, user_id):
            super().__init__(timeout=120)
            self.user_id = user_id
            self.done = False
            self.message = None
            self.add_item(
                WorkButton(
                    user_id,
                    "Careful shift",
                    discord.ButtonStyle.success,
                    800,
                    1000,
                )
            )
            self.add_item(
                WorkButton(
                    user_id,
                    "Steady shift",
                    discord.ButtonStyle.primary,
                    900,
                    1300,
                )
            )
            self.add_item(
                WorkButton(
                    user_id,
                    "Risky shift",
                    discord.ButtonStyle.danger,
                    100,
                    2000,
                )
            )

        async def interaction_check(self, interaction):
            if interaction.user.id != self.user_id:
                await interaction.response.send_message(
                    embed=note("That's not your shift — run /work to start your own."),
                    ephemeral=True,
                )
                return False
            return True

        async def on_timeout(self):
            if self.message is not None and not self.done:
                for item in self.children:
                    item.disabled = True
                try:
                    await self.message.edit(
                        content="Your shift expired — run /work again to start a new one.",
                        view=self,
                    )
                except Exception:
                    pass

        async def do_shift(self, interaction, label, low, high):
            if self.done:
                return
            self.done = True
            data = load_levels()
            user = get_user(data, interaction.user.id)
            now = int(time.time())
            last = user.get("work_last", 0)
            if now - last < 3600:
                next_shift = last + 3600
                for item in self.children:
                    item.disabled = True
                await interaction.response.edit_message(
                    content=None,
                    embed=note(
                        f"You're still on break. Next shift "
                        f"{discord.utils.format_dt(datetime.fromtimestamp(next_shift, tz=timezone.utc), 'R')}.",
                    ),
                    view=self,
                )
                return
            reward = random.randint(low, high)
            flavor = random.choice(WORK_FLAVORS)
            user["currency"] += reward
            user["work_last"] = now
            save_levels(data)
            for item in self.children:
                item.disabled = True
            await interaction.response.edit_message(
                content=None,
                embed=note(
                    f"You worked a {label.lower()} and {flavor} — earned "
                    f"**+{reward}** {CURRENCY_EMOJI} {CURRENCY_NAME}. "
                    f"Balance: **{user['currency']}**."
                ),
                view=self,
            )

    @bot.tree.command(name="work", description="Work a shift for snowflakes (once an hour)")
    async def work(interaction: discord.Interaction):
        data = load_levels()
        user = get_user(data, interaction.user.id)
        now = int(time.time())
        last = user.get("work_last", 0)
        if now - last < 3600:
            next_shift = last + 3600
            await interaction.response.send_message(
                embed=note(
                    f"You're still on break. Next shift "
                    f"{discord.utils.format_dt(datetime.fromtimestamp(next_shift, tz=timezone.utc), 'R')}.",
                ),
                ephemeral=True,
            )
            return
        view = WorkView(interaction.user.id)
        await interaction.response.send_message(
            embed=discord.Embed(
                title=f"{CURRENCY_EMOJI} Work a shift",
                description=(
                    "Pick how to work — every shift pays around 1,000 "
                    f"{CURRENCY_NAME}, but how much depends on your pick:\n\n"
                    "**Careful shift** — safe, 800–1,000\n"
                    "**Steady shift** — balanced, 900–1,300\n"
                    "**Risky shift** — gamble, 100–2,000"
                ),
                color=0x84A5BF,
            ),
            view=view,
            ephemeral=True,
        )
        view.message = await interaction.original_response()

    @bot.tree.command(name="rank", description="Check your (or someone's) level and snowflakes")
    @app_commands.describe(member="Whose rank to check (default: you)")
    async def rank(interaction: discord.Interaction, member: discord.Member = None):
        member = member or interaction.user
        data = load_levels()
        user = get_user(data, member.id)
        needed = xp_needed(user["level"])
        progress = user["xp"] / needed if needed else 0
        filled = int(progress * 10)
        bar = "█" * filled + "░" * (10 - filled)
        embed = discord.Embed(
            title=f"{member.display_name}'s rank",
            color=level_color(user["level"]),
        )
        embed.add_field(
            name="Level",
            value=f"**{user['level']}** — {level_name(user['level'])}",
            inline=True,
        )
        embed.add_field(
            name=CURRENCY_NAME.capitalize(),
            value=f"{CURRENCY_EMOJI} **{user['currency']}**",
            inline=True,
        )
        embed.add_field(
            name="Progress",
            value=f"{bar}\n{user['xp']} / {needed} XP",
            inline=False,
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="leaderboard", description="Top 10 members by level")
    async def leaderboard(interaction: discord.Interaction):
        data = load_levels()
        rows = []
        for user_id, user in data.items():
            member = interaction.guild.get_member(int(user_id))
            if member is None:
                continue
            rows.append((user["level"], user["xp"], member))
        rows.sort(key=lambda r: (r[0], r[1]), reverse=True)
        embed = discord.Embed(title=f"{CURRENCY_EMOJI} Leaderboard", color=0x84A5BF)
        if not rows:
            embed.description = "Nobody has earned XP yet — start chatting!"
        for i, (level, xp, member) in enumerate(rows[:10], start=1):
            embed.add_field(
                name=f"#{i} — {member.display_name}",
                value=f"Level {level} ({level_name(level)}) — {xp} XP",
                inline=False,
            )
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="balance", description="Check your (or someone's) snowflakes")
    @app_commands.describe(member="Whose balance to check (default: you)")
    async def balance(interaction: discord.Interaction, member: discord.Member = None):
        member = member or interaction.user
        user = get_user(load_levels(), member.id)
        await interaction.response.send_message(
            embed=note(
                f"{member.display_name} has **{user['currency']}** "
                f"{CURRENCY_EMOJI} {CURRENCY_NAME}."
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="store", description="Browse the currency shop and buy roles")
    async def store(interaction: discord.Interaction):
        items = load_shop()
        embed = discord.Embed(
            title=f"{CURRENCY_EMOJI} Snowflake Store",
            description=(
                f"Spend your {CURRENCY_NAME} on special roles. "
                "Tap a button below to buy."
            ),
            color=0x84A5BF,
        )
        if not items:
            embed.description = (
                "The shop is empty — staff can add roles with /shopadd."
            )
        for item in items[:MAX_SHOP_ITEMS]:
            role = interaction.guild.get_role(item["role_id"])
            name = role.mention if role is not None else item["name"]
            embed.add_field(
                name=f"{name} — {item['price']} {CURRENCY_EMOJI}",
                value=item.get("description") or "A special role.",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, view=StoreView())

    @bot.tree.command(name="buy", description="Buy a role from the currency shop")
    @app_commands.describe(role="The role to buy")
    async def buy(interaction: discord.Interaction, role: discord.Role):
        await buy_role(interaction, role)

    @bot.tree.command(name="shopadd", description="Add a role to the currency shop (staff)")
    @app_commands.describe(
        role="The role to sell",
        price=f"Price in {CURRENCY_NAME}",
        description="Short description shown in the shop",
    )
    async def shopadd(
        interaction: discord.Interaction,
        role: discord.Role,
        price: int,
        description: str = "",
    ):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to add shop items.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message(
                embed=note("That role can't be sold.", color=0xED4245),
                ephemeral=True,
            )
            return
        if price < 1:
            await interaction.response.send_message(
                embed=note("The price needs to be at least 1.", color=0xED4245),
                ephemeral=True,
            )
            return
        shop = load_shop()
        if any(i["role_id"] == role.id for i in shop):
            await interaction.response.send_message(
                embed=note(f"{role.mention} is already in the shop."),
                ephemeral=True,
            )
            return
        if len(shop) >= MAX_SHOP_ITEMS:
            await interaction.response.send_message(
                embed=note(
                    f"The shop is full ({MAX_SHOP_ITEMS} items max).",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        shop.append(
            {
                "role_id": role.id,
                "name": role.name,
                "price": price,
                "description": description,
            }
        )
        save_shop(shop)
        warning = ""
        if (
            interaction.guild.me is not None
            and role.position >= interaction.guild.me.top_role.position
        ):
            warning = (
                "\nWarning: that role is higher than my top role, so I won't "
                "be able to give it out — move my role above it."
            )
        await interaction.response.send_message(
            embed=note(
                f"Added {role.mention} to the shop for **{price}** "
                f"{CURRENCY_EMOJI} {CURRENCY_NAME}.{warning}"
            ),
            ephemeral=True,
        )

    @bot.tree.command(name="shopremove", description="Remove a role from the currency shop (staff)")
    @app_commands.describe(role="The role to remove from the shop")
    async def shopremove(interaction: discord.Interaction, role: discord.Role):
        if not interaction.user.guild_permissions.manage_roles:
            await interaction.response.send_message(
                embed=note(
                    "You need the Manage Roles permission to remove shop items.",
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        shop = load_shop()
        new_shop = [i for i in shop if i["role_id"] != role.id]
        if len(new_shop) == len(shop):
            await interaction.response.send_message(
                embed=note(f"{role.mention} isn't in the shop."),
                ephemeral=True,
            )
            return
        save_shop(new_shop)
        await interaction.response.send_message(
            embed=note(
                f"Removed {role.mention} from the shop. Members who already "
                "bought it keep the role."
            ),
            ephemeral=True,
        )
