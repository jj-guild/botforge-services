"""discord.py platform seam for the 🏛-home managed channel.

The home channel is the guild's front door: public by design (the
pinned menu's buttons answer ephemerally, guarded at click time), so
unlike the admin channel its policy applies no visibility restriction —
a read of the home grants nothing.
"""

from __future__ import annotations

import logging
from typing import Any

import discord

logger = logging.getLogger("botforge.home.platform")


class DiscordHomeChannelPlatform:
    """discord.py implementation of the managed-channel seam (public policy)."""

    def __init__(self, bot: discord.Client) -> None:
        self._bot = bot

    async def _guild(self, guild_id: str) -> discord.Guild | None:
        guild = self._bot.get_guild(int(guild_id)) if guild_id.isdigit() else None
        if guild is None and guild_id.isdigit():
            try:
                guild = await self._bot.fetch_guild(int(guild_id))
            except Exception:
                return None
        return guild

    # The legacy names a live home channel may still carry (pre-seam
    # deployments): declared CORE-side, never guessed from a stored
    # document — a same-named stranger is never adopted, the channel
    # is renamed in place instead. A mod's own legacy names live in the
    # MOD's config (or a one-off manual rename), never as a core string.
    HOME_LEGACY_CHANNEL_NAMES = ("🏛-botforge-home",)

    async def find_channel_by_name(self, guild_id: str, name: str) -> str | None:
        """Find a guild channel id by its exact name; None when absent.

        A live channel carrying one of the DECLARED legacy names is
        renamed in place — the stored channel id keeps pointing at the
        same channel, so the pinned home menu survives the rename.
        """
        guild = await self._guild(guild_id)
        if guild is None:
            return None
        channel = discord.utils.get(guild.text_channels, name=name)
        if channel is not None:
            return str(channel.id)
        for legacy_name in self.HOME_LEGACY_CHANNEL_NAMES:
            legacy = discord.utils.get(guild.text_channels, name=legacy_name)
            if legacy is not None:
                await legacy.edit(
                    name=name,
                    reason=f"BotForge: rename the home channel ({legacy_name} -> home)",
                )
                return str(legacy.id)
        return None

    async def create_channel(self, guild_id: str, name: str, reason: str) -> str:
        """Create the channel inside the machine room; return its id."""
        from botforge.discord.machine_room import machine_room_category

        guild = await self._guild(guild_id)
        if guild is None:
            raise RuntimeError(f"guild {guild_id} not reachable")
        room = await machine_room_category(self._bot, guild)
        channel = await guild.create_text_channel(name, category=room, reason=reason)
        return str(channel.id)

    async def channel_exists(self, guild_id: str, channel_id: str) -> bool:
        """Whether the channel still exists on the platform."""
        guild = await self._guild(guild_id)
        if guild is None or not channel_id.isdigit():
            return False
        return guild.get_channel(int(channel_id)) is not None

    async def delete_channel(self, guild_id: str, channel_id: str, reason: str) -> None:
        """Delete the live home channel (the retirement seam, Drasah 20/12)."""
        guild = await self._guild(guild_id)
        if guild is None or not channel_id.isdigit():
            return
        channel = guild.get_channel(int(channel_id))
        if channel is None:
            return
        await channel.delete(reason=reason)

    async def apply_policy(self, guild_id: str, channel_id: str) -> None:
        """Apply the pinned read-only default: public to read, closed to write."""
        from botforge.discord.pinned_views import apply_read_only_policy

        guild = await self._guild(guild_id)
        channel = guild.get_channel(int(channel_id)) if guild and channel_id.isdigit() else None
        if guild is not None and channel is not None:
            from botforge.discord.machine_room import fold_into_machine_room

            await fold_into_machine_room(self._bot, guild, channel)
        await apply_read_only_policy(guild, channel, "home", guild_id)

    async def send_layout(self, guild_id: str, channel_id: str, layout: Any) -> str:
        """Send a layout (a discord.py view) to the channel; the message id."""
        guild = await self._guild(guild_id)
        channel = guild.get_channel(int(channel_id)) if guild and channel_id.isdigit() else None
        if not isinstance(channel, discord.TextChannel):
            raise RuntimeError(f"home channel {channel_id} not reachable")
        message = await channel.send(view=layout)
        return str(message.id)
