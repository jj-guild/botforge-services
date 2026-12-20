"""The guild's machine room — the installed mod's home folder.

machine-room-v1 (Drasah 08/12): on a guild running an installed mod,
the mod's home category (the sidebar's bottom curtain) IS the machine
room. Every service channel (the admin surface, the platform home)
is born inside it and healed back into it — a service channel never
floats at the guild root nor spawns its own folder, no matter what an
operator deleted around it. A guild without an installed mod keeps
the plain root fallback (the pre-seam shape).
"""

from __future__ import annotations

import logging

import discord

from typing import Any

logger = logging.getLogger("botforge.discord.machine_room")


async def machine_room_category(bot: discord.Client, guild: discord.Guild) -> discord.CategoryChannel | None:
    """Resolve the installed mods' home category by its STORED id.

    The id comes from the provisioning store (never a name lookup), so
    a renamed-but-live category still heals, and a same-named stranger
    is never adopted.
    """
    try:
        from botforge.discord.ui.panels_provisioning import stored_channel_id

        registry = getattr(bot, "registry", None)
        enabled = registry.enabled() if registry is not None and hasattr(registry, "enabled") else {}
        for mod_name in enabled or {}:
            stored = await stored_channel_id(str(guild.id), f"mod/{mod_name}", "category")
            if stored and str(stored).isdigit():
                channel = guild.get_channel(int(stored))
                if isinstance(channel, discord.CategoryChannel):
                    return channel
    except Exception:
        logger.warning("machine room: the home category read failed — best-effort", exc_info=True)
    return None


async def fold_into_machine_room(bot: discord.Client, guild: discord.Guild, channel: discord.abc.GuildChannel) -> bool:
    """Move a service channel back into the machine room; True when moved.

    Idempotent and best-effort: a channel already inside the room (or a
    guild without an installed mod) is a no-op, and a failed move logs
    a warning without breaking the caller's flow.
    """
    room = await machine_room_category(bot, guild)
    if room is None or channel.category_id == room.id:
        return False
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "machine room: only text channels fold today — channel %s skipped",
            channel.id,
        )
        return False
    try:
        await channel.edit(
            category=room, reason="botforge: machine-room-v1 — the service channels fold into the mod's home"
        )
    except Exception:
        logger.warning(
            "machine room: folding channel %s into the home category failed — best-effort",
            getattr(channel, "id", "?"),
            exc_info=True,
        )
        return False
    return True


async def retire_home_channel(
    bot: discord.Client, guild: discord.Guild, home_service: Any
) -> str:
    """Retire the platform home under a machine room (Drasah 20/12).

    machine-room-v2: with a mod installed the home must NOT EXIST — the
    mod's own home menu serves the guild, and a folded home is a pierce
    risk (its public band rides from any root-floating era and
    nullifies the room's gate). Without a machine room the home stays:
    guilds without mods keep their root menu. The retirement deletes
    the live channel AND its stored resolution, so no later resolve
    resurrects it.
    """
    room = await machine_room_category(bot, guild)
    if room is None:
        return "machine room: none — the home stays."
    if home_service is None:
        return "machine room: the home surface is unwired — nothing retired."
    deleted = await home_service.retire_channel(str(guild.id))
    if deleted:
        return f"machine room: the home channel ({deleted}) retired — deleted, never folded."
    return "machine room: no home channel to retire (already gone)."
