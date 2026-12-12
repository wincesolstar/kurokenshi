"""Voice XP.

Members earn XP just for hanging out in a voice channel: +10 XP every
5 minutes per member. No commands — a background loop does the work.

Levelling up works exactly like chat XP (see levels.py): while a
member's XP reaches the amount needed for their next level, the XP is
spent, the level goes up by 1 and they gain +190 snowflakes. Their
level role is updated silently — no message is sent anywhere and no
DMs are sent, since there's no text channel to announce in.

Bots are skipped, and so is the server's AFK channel. Members who are
deafened or muted still earn XP.

Data: the shared levels.json, via levels.py's helpers.
"""

from discord.ext import tasks

from levels import (
    LEVEL_REWARD,
    get_user,
    load_levels,
    save_levels,
    update_level_role,
    xp_needed,
)

VOICE_XP = 10  # XP per member, per 5-minute tick


def setup_voicexp(bot):
    @tasks.loop(minutes=5)
    async def voicexp_loop():
        data = load_levels()
        changed = False
        for guild in bot.guilds:
            try:
                afk_channel_id = (
                    guild.afk_channel.id if guild.afk_channel else None
                )
                leveled_up = []
                for channel in guild.voice_channels:
                    if channel.id == afk_channel_id:
                        continue
                    for member in channel.members:
                        try:
                            if member.bot:
                                continue
                            user = get_user(data, member.id)
                            user["xp"] += VOICE_XP
                            changed = True
                            leveled = False
                            while user["xp"] >= xp_needed(user["level"]):
                                user["xp"] -= xp_needed(user["level"])
                                user["level"] += 1
                                user["currency"] += LEVEL_REWARD
                                leveled = True
                            if leveled:
                                leveled_up.append((member, user["level"]))
                        except Exception as e:
                            print(f"Voice XP failed for a member in {guild.name}: {e}")
                for member, level in leveled_up:
                    try:
                        await update_level_role(member, level)
                    except Exception as e:
                        print(
                            f"Voice XP role update failed for {member} "
                            f"in {guild.name}: {e}"
                        )
            except Exception as e:
                print(f"Voice XP failed for guild {guild.name}: {e}")
        if changed:
            save_levels(data)

    # Start the loop once the bot is ready: setup_voicexp() is called
    # at module level (no event loop running yet), so the loop can't be
    # started here. The is_running() guard covers on_ready re-firing
    # after a reconnect.
    async def _start_loop():
        if not voicexp_loop.is_running():
            voicexp_loop.start()

    bot.add_listener(_start_loop, "on_ready")
