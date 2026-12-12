"""Moderation logging — every event as an embed in a log channel.

Logs: member join/leave, message delete/edit, role add/remove,
channel create/delete, ban/unban.

Deleted messages with images: the first image is shown inline in
the log embed and every attachment is listed as a clickable link,
so the picture isn't lost with the message.

Needs the Server Members intent (already on) and Message Content
intent (already on) for the message text in delete/edit logs.

Listeners are added with bot.add_listener so they don't clash with
the welcome and ticket handlers, which use the same events.
"""

import discord


def _is_image(attachment):
    """True if an attachment looks like an image (shown inline in logs)."""
    content_type = getattr(attachment, "content_type", None)
    if content_type:
        return content_type.startswith("image/")
    return attachment.filename.lower().endswith(
        (".png", ".jpg", ".jpeg", ".gif", ".webp")
    )


def setup_modlog(bot, channel_id):
    async def get_log_channel():
        channel = bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await bot.fetch_channel(channel_id)
            except Exception as e:
                print(f"Couldn't find log channel: {e}")
                return None
        return channel

    async def send(embed):
        channel = await get_log_channel()
        if channel is not None:
            try:
                await channel.send(embed=embed)
            except Exception as e:
                print(f"Couldn't send log: {e}")

    def base(title, color, user=None):
        embed = discord.Embed(
            title=title, color=color, timestamp=discord.utils.utcnow()
        )
        if user is not None:
            embed.set_author(
                name=f"{user} ({user.id})", icon_url=user.display_avatar.url
            )
        return embed

    def channel_display(channel):
        return channel.mention if hasattr(channel, "mention") else "DMs"

    def short(text, limit=1000):
        text = text or "(empty)"
        return text if len(text) <= limit else text[:limit] + "…"

    async def on_member_join(member):
        embed = base("Member joined", 0x84A5BF, member)
        embed.add_field(
            name="Account created",
            value=discord.utils.format_dt(member.created_at, "R"),
            inline=True,
        )
        embed.add_field(
            name="Member #", value=str(member.guild.member_count), inline=True
        )
        await send(embed)

    async def on_member_remove(member):
        embed = base("Member left", 0x84A5BF, member)
        if member.joined_at is not None:
            embed.add_field(
                name="Joined",
                value=discord.utils.format_dt(member.joined_at, "R"),
                inline=True,
            )
        await send(embed)

    async def on_message_delete(message):
        if message.author is None or message.author.bot:
            return
        embed = base("Message deleted", 0x84A5BF, message.author)
        embed.add_field(
            name="Channel", value=channel_display(message.channel), inline=True
        )
        embed.add_field(
            name="Content", value=short(message.content), inline=False
        )
        if message.attachments:
            image_urls = [a.url for a in message.attachments if _is_image(a)]
            if image_urls:
                embed.set_image(url=image_urls[0])
            lines = [f"[{a.filename}]({a.url})" for a in message.attachments]
            embed.add_field(
                name="Attachments",
                value="\n".join(lines)[:1000],
                inline=False,
            )
        await send(embed)

    async def on_message_edit(before, after):
        if (
            before.author is None
            or before.author.bot
            or before.content == after.content
        ):
            return
        embed = base("Message edited", 0x84A5BF, before.author)
        embed.add_field(
            name="Channel", value=channel_display(before.channel), inline=True
        )
        embed.add_field(
            name="Jump to message",
            value=f"[Click here]({after.jump_url})",
            inline=True,
        )
        embed.add_field(name="Before", value=short(before.content), inline=False)
        embed.add_field(name="After", value=short(after.content), inline=False)
        await send(embed)

    async def on_member_update(before, after):
        added = [r for r in after.roles if r not in before.roles]
        removed = [r for r in before.roles if r not in after.roles]
        if not added and not removed:
            return
        embed = base("Roles updated", 0x84A5BF, after)
        if added:
            embed.add_field(
                name="Added", value=", ".join(r.mention for r in added), inline=False
            )
        if removed:
            embed.add_field(
                name="Removed",
                value=", ".join(r.mention for r in removed),
                inline=False,
            )
        await send(embed)

    async def on_guild_channel_create(channel):
        embed = base("Channel created", 0x84A5BF)
        embed.add_field(name="Name", value=channel.name, inline=True)
        embed.add_field(name="Type", value=str(channel.type), inline=True)
        await send(embed)

    async def on_guild_channel_delete(channel):
        embed = base("Channel deleted", 0x84A5BF)
        embed.add_field(name="Name", value=channel.name, inline=True)
        embed.add_field(name="Type", value=str(channel.type), inline=True)
        await send(embed)

    async def on_member_ban(guild, user):
        await send(base("Member banned", 0x84A5BF, user))

    async def on_member_unban(guild, user):
        await send(base("Member unbanned", 0x84A5BF, user))

    bot.add_listener(on_member_join, "on_member_join")
    bot.add_listener(on_member_remove, "on_member_remove")
    bot.add_listener(on_message_delete, "on_message_delete")
    bot.add_listener(on_message_edit, "on_message_edit")
    bot.add_listener(on_member_update, "on_member_update")
    bot.add_listener(on_guild_channel_create, "on_guild_channel_create")
    bot.add_listener(on_guild_channel_delete, "on_guild_channel_delete")
    bot.add_listener(on_member_ban, "on_member_ban")
    bot.add_listener(on_member_unban, "on_member_unban")
