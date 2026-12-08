"""The pong mod's callable surface: the ONLY protocol the cog may use.

R5: the cog depends on this Protocol (and nothing deeper); the domain
stays free of Discord and network concerns (R6). Shapes are plain data
(dict) so the contract can later be served over the wire unchanged.

The v0 season engine rides the same seam: the admin actions go through
the engine methods and the cog never touches the registry directly.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PongContract(Protocol):
    """The pong mod's callable surface for the Discord layer."""

    async def status(self, guild_id: str) -> dict[str, Any]:
        """Return the mod's status payload (home panel, status probes)."""
        ...

    async def register_player(self, guild_id: str, discord_id: str, consent: bool) -> dict[str, Any]:
        """Register (or refuse) a player, honoring the consent gate (RG-REG-1)."""
        ...

    async def engine_live(self, guild_id: str) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        ...

    async def engine_setup(self, guild_id: str, name: str, locale: str, now: int) -> dict[str, Any]:
        """Ensure the live tournament and import the test roster (D-PONG-052)."""
        ...

    async def engine_roster(self) -> list[dict[str, Any]]:
        """Return the normalized test roster (the Discord bridge's data)."""
        ...

    async def engine_validate(self, guild_id: str, tournament_id: str, now: int) -> dict[str, int]:
        """Enroll every candidate (the admin's deliberate validation)."""
        ...

    async def engine_start(self, guild_id: str, tournament_id: str, now: int) -> dict[str, Any]:
        """Start the tournament (the registry freezes and seeds the roster)."""
        ...

    async def engine_open_round(self, guild_id: str, tournament_id: str, now: int) -> dict[str, Any]:
        """Open the next round: seed-adjacent pairs, neutral tables, presets."""
        ...

    async def engine_record_channels(
        self, guild_id: str, round_id: str, mapping: dict[str, str]
    ) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        ...

    async def engine_reset(self, guild_id: str, now: int) -> dict[str, Any]:
        """Tear down the guild's test data (the confirmed cleanup action)."""
        ...
