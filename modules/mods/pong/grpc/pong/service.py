"""The pong mod's service implementation (its data, its collections).

Implements the contract (contract.py); never imports Discord (R6): the
cog is the mod's only Discord layer. The slice keeps an in-process
store; the v0 season engine rides the merged tournament registry
(D-PONG-038) over the live database: every state move goes through the
registry's machine, the panels and the cog never flip a state by hand.
"""

from __future__ import annotations

from typing import Any

from botforge.core.models.db import get_async_database
from botforge.mods.pong.engine import PongSeasonEngine
from botforge.mods.pong.grpc.contract import PongContract
from botforge.mods.pong.roster import import_players
from botforge.mods.pong.service import RegistrationService
from botforge.mods.pong.storage import PongStore


class _InProcessPongStore:
    """In-memory PongStore: the slice's ephemeral persistence."""

    def __init__(self) -> None:
        self._players: dict[str, dict[str, Any]] = {}

    async def upsert_player(self, document: dict[str, Any]) -> None:
        self._players[str(document["_id"])] = dict(document)

    async def get_player(self, discord_id: str) -> dict[str, Any] | None:
        document = self._players.get(discord_id)
        return dict(document) if document is not None else None

    async def player_count(self) -> int:
        return len(self._players)


class PongServiceImpl(PongContract):
    """The contract's implementation: a thin shell over the domain services."""

    def __init__(self, store: PongStore | None = None) -> None:
        self._service = RegistrationService(store if store is not None else _InProcessPongStore())

    def _engine(self, guild_id: str) -> PongSeasonEngine:
        """Wire one guild's engine over the live database (Discord-free)."""
        return PongSeasonEngine(guild_id=guild_id, database=get_async_database())

    async def status(self, guild_id: str) -> dict[str, Any]:
        """Return the mod's status payload (home panel, status probes)."""
        return await self._service.status(guild_id)

    async def register_player(self, guild_id: str, discord_id: str, consent: bool) -> dict[str, Any]:
        """Register (or refuse) a player, honoring the consent gate (RG-REG-1)."""
        return await self._service.register_with_consent(guild_id, discord_id, consent)

    async def engine_live(self, guild_id: str) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        return await self._engine(guild_id).live_tournament()

    async def engine_setup(self, guild_id: str, name: str, locale: str, now: int) -> dict[str, Any]:
        """Ensure the live tournament and import the test roster as candidates."""
        engine = self._engine(guild_id)
        tournament = await engine.ensure_tournament(name=name, locale=locale, now=now)
        counts = await engine.import_roster(str(tournament["_id"]), players=import_players(), now=now)
        return {"tournament_id": str(tournament["_id"]), **counts}

    async def engine_roster(self) -> list[dict[str, Any]]:
        """Return the normalized test roster (the Discord bridge's data)."""
        return import_players()

    async def engine_validate(self, guild_id: str, tournament_id: str, now: int) -> dict[str, int]:
        """Enroll every candidate (the admin's deliberate validation)."""
        return await self._engine(guild_id).validate_candidates(tournament_id, now=now)

    async def engine_start(self, guild_id: str, tournament_id: str, now: int) -> dict[str, Any]:
        """Start the tournament (the registry freezes and seeds the roster)."""
        return await self._engine(guild_id).start(tournament_id, now=now)

    async def engine_open_round(self, guild_id: str, tournament_id: str, now: int) -> dict[str, Any]:
        """Open the next round: seed-adjacent pairs, neutral tables, presets."""
        return await self._engine(guild_id).open_round(tournament_id, now=now)

    async def engine_record_channels(
        self, guild_id: str, round_id: str, mapping: dict[str, str]
    ) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        return await self._engine(guild_id).record_channels(round_id, mapping)

    async def engine_reset(self, guild_id: str, now: int) -> dict[str, Any]:
        """Tear down the guild's live tournament and rounds (the test reset)."""
        return await self._engine(guild_id).reset(now=now)

    async def engine_submit_result(
        self, guild_id: str, channel_id: str, reporter_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Record one table's declared score (RG-RES-1, D-PONG-032)."""
        return await self._engine(guild_id).submit_table_result(
            channel_id=channel_id, reporter_id=reporter_id, score=score, now=now
        )

    async def engine_validate_result(
        self, guild_id: str, channel_id: str, validator_id: str, now: int
    ) -> dict[str, Any]:
        """Validate the table's pending result (RG-RES-2, D-PONG-033)."""
        return await self._engine(guild_id).validate_table_result(
            channel_id=channel_id, validator_id=validator_id, now=now
        )

    async def engine_contest_result(
        self, guild_id: str, channel_id: str, contestant_id: str, now: int
    ) -> dict[str, Any]:
        """Contest the table's pending result (RG-RES-2, D-PONG-033)."""
        return await self._engine(guild_id).contest_table_result(
            channel_id=channel_id, contestant_id=contestant_id, now=now
        )

    async def engine_peek_table(self, guild_id: str, channel_id: str) -> dict[str, Any]:
        """Return the table riding one salon (the score modal's context)."""
        return await self._engine(guild_id).peek_table(channel_id=channel_id)

    async def engine_override_result(
        self, guild_id: str, channel_id: str, admin_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Force the table's final score (the admin arbitration)."""
        return await self._engine(guild_id).override_table_result(
            channel_id=channel_id, admin_id=admin_id, score=score, now=now
        )

    async def engine_archive_salon(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's archival (the cog locked the writes)."""
        return await self._engine(guild_id).archive_salon(channel_id=channel_id, now=now)

    async def engine_sweepable_salons(self, guild_id: str, now: int) -> list[dict[str, Any]]:
        """The archived salons past their retention (the sweeper's list)."""
        return await self._engine(guild_id).sweepable_salons(now=now)

    async def engine_mark_salon_deleted(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's deletion (the sweeper's bookkeeping)."""
        return await self._engine(guild_id).mark_salon_deleted(channel_id=channel_id, now=now)

    async def engine_live_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's enrolled roster (the refresh's fetch list)."""
        return await self._engine(guild_id).live_roster()

    async def engine_update_elo(
        self, guild_id: str, ratings: list[dict[str, Any]], now: int
    ) -> dict[str, Any]:
        """Re-ratchet the roster's ratings from a live snapshot (D-PONG-007)."""
        return await self._engine(guild_id).update_roster_elo(ratings, now=now)

    async def engine_preview(self, guild_id: str) -> dict[str, Any]:
        """Project the next round's draw without persisting (D-PONG-013)."""
        return await self._engine(guild_id).pairing_preview()

    async def engine_civ_draft_base(self, guild_id: str) -> str:
        """Return the declared civ-draft base preset URL (D-PONG-009)."""
        del guild_id  # the declared setting is guild-independent
        return self._engine(guild_id).civ_draft_base_preset()

    async def engine_civ_draft_pool_additions(self, guild_id: str) -> list[str]:
        """Return the declared civ-draft pool additions (D-PONG-009)."""
        del guild_id  # the declared setting is guild-independent
        return self._engine(guild_id).civ_draft_pool_additions()
