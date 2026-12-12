"""YouTube + Bluesky notifier.

This file only watches your feeds. It does not create the bot or log in —
main.py does that, and calls start_notifier() when the bot is ready.

Bluesky posts and YouTube videos go out as a one-line message with
an embed underneath: "<role ping> wincesolstarsys just posted
[new bluesky post](link)" with the post text as the embed
description (plus its first image, if it has one), and
"<role ping> wincesolstar just posted [new video](link)" with the
video title and description in the embed and the thumbnail as the
embed image.

Staff pick the ping role with /notifysetup — it's saved in
notifier.json and takes effect straight away, no restart needed.
"""

import json
import urllib.request
import xml.etree.ElementTree as ET

import discord
from discord import app_commands
from discord.ext import tasks

YOUTUBE_CHANNEL_ID = "UC9fWgraO6Iv8cfRx6VO3dWA"  # @wincesolstar
BLUESKY_HANDLE = "wincesolstarsys.bsky.social"
CHECK_EVERY_MINUTES = 10

STATE_FILE = "seen.json"
SETTINGS_FILE = "notifier.json"


def load_seen():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_seen(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f)


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f)


def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kurokenshi-bot/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def latest_youtube_video():
    """Returns (video_id, title, description, link) for the newest
    video, or None."""
    data = fetch_url(
        f"https://www.youtube.com/feeds/videos.xml?channel_id={YOUTUBE_CHANNEL_ID}"
    )
    root = ET.fromstring(data)
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    entry = root.find("atom:entry", ns)
    if entry is None:
        return None
    video_id = entry.find("yt:videoId", ns).text
    title = entry.find("atom:title", ns).text
    link = entry.find("atom:link", ns).get("href")
    desc_el = entry.find("media:group/media:description", ns)
    description = desc_el.text if desc_el is not None and desc_el.text else ""
    return video_id, title, description.strip(), link


def latest_bluesky_post():
    """Returns (post_uri, text, link, image_url) for the newest own
    post, or None. image_url is the post's first image, if any."""
    data = fetch_url(
        "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"
        f"?actor={BLUESKY_HANDLE}&limit=5"
    )
    feed = json.loads(data)["feed"]
    for item in feed:
        # Skip reposts of other people's posts and replies
        if "reason" in item:
            continue
        post = item["post"]
        if "reply" in post["record"]:
            continue
        uri = post["uri"]
        rkey = uri.split("/")[-1]
        link = f"https://bsky.app/profile/{BLUESKY_HANDLE}/post/{rkey}"
        image_url = None
        embed = post.get("embed") or {}
        images = embed.get("images") or []
        if images:
            image_url = images[0].get("fullsize")
        return uri, post["record"].get("text", ""), link, image_url
    return None


def start_notifier(bot, channel_id, role_id=None):
    """Start the background loop. Called from main.py once the bot is ready.

    role_id is the default role to ping on new posts (0/None = no
    ping). Staff can change it any time with /notifysetup, which
    overrides this default.
    """

    @tasks.loop(minutes=CHECK_EVERY_MINUTES)
    async def check_feeds():
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find notify channel: {e}")
                return

        seen = load_seen()
        first_run = not seen

        # The ping role is read fresh each check, so /notifysetup
        # changes apply without a restart. A saved setting (even
        # "no ping") wins over the default from main.py.
        settings = load_settings()
        ping_role_id = settings["role_id"] if "role_id" in settings else role_id

        def ping_text():
            if not ping_role_id:
                return ""
            if channel.guild is not None and ping_role_id == channel.guild.id:
                return "@everyone "
            return f"<@&{ping_role_id}> "

        # YouTube — one-line message plus an embed with the video
        # title, description and thumbnail.
        try:
            video = latest_youtube_video()
            if video:
                video_id, title, description, link = video
                if seen.get("youtube") != video_id:
                    if not first_run:
                        ping = ping_text()
                        if len(description) > 1000:
                            description = description[:1000].rstrip() + "…"
                        embed = discord.Embed(
                            title=title or "New video",
                            url=link,
                            description=description or None,
                            color=0x87B5E0,
                        )
                        embed.set_image(
                            url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
                        )
                        await channel.send(
                            f"{ping}wincesolstar just posted "
                            f"[new video]({link})",
                            embed=embed,
                        )
                    seen["youtube"] = video_id
        except Exception as e:
            print(f"YouTube check failed: {e}")

        # Bluesky — one-line message plus an embed with the post
        # text as the description (and its first image, if any).
        try:
            post = latest_bluesky_post()
            if post:
                uri, text, link, image_url = post
                if seen.get("bluesky") != uri:
                    if not first_run:
                        ping = ping_text()
                        embed = discord.Embed(
                            title="New Bluesky post",
                            url=link,
                            description=text or None,
                            color=0x87B5E0,
                        )
                        if image_url:
                            embed.set_image(url=image_url)
                        await channel.send(
                            f"{ping}wincesolstarsys just posted "
                            f"[new bluesky post]({link})",
                            embed=embed,
                        )
                    seen["bluesky"] = uri
        except Exception as e:
            print(f"Bluesky check failed: {e}")

        save_seen(seen)

    @check_feeds.before_loop
    async def before_check_feeds():
        await bot.wait_until_ready()

    # Start on_ready, not here: tasks.loop.start() needs a running
    # event loop, and there isn't one yet at setup time. The
    # is_running() guard stops it starting twice on reconnects.
    async def _start_on_ready():
        if not check_feeds.is_running():
            check_feeds.start()

    bot.add_listener(_start_on_ready, "on_ready")

    @bot.tree.command(
        name="notifysetup",
        description="Choose the role pinged for new YouTube/Bluesky posts (staff)",
    )
    @app_commands.describe(
        role="The role to ping on new posts",
        clear="Stop pinging any role",
    )
    async def notifysetup(
        interaction: discord.Interaction,
        role: discord.Role = None,
        clear: bool = False,
    ):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=(
                        "You need the Manage Server permission to change "
                        "the ping role."
                    ),
                    color=0xED4245,
                ),
                ephemeral=True,
            )
            return
        settings = load_settings()
        if clear:
            settings["role_id"] = None
            save_settings(settings)
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Ping role cleared — new posts won't ping anyone.",
                    color=0x84A5BF,
                ),
                ephemeral=True,
            )
            return
        if role is not None:
            settings["role_id"] = role.id
            save_settings(settings)
            await interaction.response.send_message(
                embed=discord.Embed(
                    description=(
                        f"New YouTube and Bluesky posts will now ping "
                        f"{role.mention}. For the ping to notify people, "
                        "the role needs to be mentionable (Server Settings "
                        "→ Roles) or I need the Mention Everyone permission."
                    ),
                    color=0x84A5BF,
                ),
                ephemeral=True,
            )
            return
        # No arguments: show the current setting.
        current = settings["role_id"] if "role_id" in settings else role_id
        if current:
            text = (
                f"New posts currently ping <@&{current}>. Pick a role to "
                "change it, or set clear to stop pinging."
            )
        else:
            text = (
                "New posts don't ping anyone right now. Pick a role to "
                "set the ping."
            )
        await interaction.response.send_message(
            embed=discord.Embed(description=text, color=0x84A5BF),
            ephemeral=True,
        )
