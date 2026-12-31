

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

    async def engine_roster_lookup(self, guild_id: str, discord_id: str) -> dict[str, Any] | None:
        """Return the player's roster entry when the live tournament knows them."""
        return await self._engine(guild_id).roster_lookup(discord_id)

    async def engine_register_candidate(
        self,
        guild_id: str,
        discord_id: str,
        display_name: str,
        now: int,
        *,
        profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register one consenting player as a live-tournament candidate."""
        return await self._engine(guild_id).register_candidate(
            discord_id, display_name, now=now, profile=profile
        )

    async def engine_live(self, guild_id: str) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        return await self._engine(guild_id).live_tournament()

    async def engine_setup(
        self,
        guild_id: str,
        name: str,
        locale: str,
        now: int,
        *,
        from_tester: bool = False,
        import_roster: bool = True,
    ) -> dict[str, Any]:
        """Ensure the live tournament; the roster rides a FRESH TESTER-BORN creation alone.

        The owner's 2026-12-21 evening report: a wizard that
        reconfigures a standing tournament never re-imports the test
        roster - the 🧪 configure door edits the live document (the
        rename, the deadline, the format) and the seats it finds stay
        exactly what they are, an imported seat once withdrawn never
        returns through the wizard either.

        The owner's 2026-12-21 incident report adds the origin rails:
        a FRESH creation carries ``from_tester`` (the 🧪 panel births
        a test tournament, ⚙️ births a prod one), and the import rides
        the tester-born creation ALONE - an ``import_roster`` request
        that reaches a prod-born tournament (a fresh prod creation
        included) never lands a single test seat.
        """
        engine = self._engine(guild_id)
        standing = await engine.live_tournament()
        tournament = await engine.ensure_tournament(
            name=name, locale=locale, now=now, from_tester=from_tester
        )
        if not import_roster:
            # the PROD wizard (2026-12-21): the tournament opens on the
            # players' own registrations - the test roster never lands
            return {"tournament_id": str(tournament["_id"]), "imported": 0, "kept": 0}
        if standing is not None:
            # a RECONFIGURE never re-imports (the owner's evening
            # report): the roster that stands - the registered players
            # and the withdrawn test seats alike - stays as it is
            return {"tournament_id": str(tournament["_id"]), "imported": 0, "kept": 0}
        if not from_tester:
            # the owner's incident report: the test roster only lands
            # on a creation BORN in the tester panel - a prod-born
            # tournament never takes a single test seat
            return {"tournament_id": str(tournament["_id"]), "imported": 0, "kept": 0}
        counts = await engine.import_roster(str(tournament["_id"]), players=import_players(), now=now)
        return {"tournament_id": str(tournament["_id"]), **counts}

    async def engine_withdraw_candidate(
        self, guild_id: str, discord_id: str, now: int
    ) -> dict[str, Any]:
        """Withdraw one candidate's seat (the register door's own exit)."""
        return await self._engine(guild_id).withdraw_candidate(discord_id, now=now)

    async def engine_depart_seat(self, guild_id: str, discord_id: str, now: int) -> dict[str, Any]:
        """Depart one live seat (the mid-tournament changes' one door)."""
        return await self._engine(guild_id).depart_seat(discord_id, now=now)

    async def engine_sweep_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's seated roster (the Discord-leave sweep's read)."""
        return await self._engine(guild_id).sweep_roster()

    async def engine_manage_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's whole seat map (the player management door)."""
        return await self._engine(guild_id).manage_roster()

    async def engine_roster(self) -> list[dict[str, Any]]:
        """Return the normalized test roster (the Discord bridge's data)."""
        return import_players()

    async def engine_validate(self, guild_id: str, tournament_id: str, now: int) -> dict[str, int]:
        """Enroll every candidate (the admin's deliberate validation)."""
        return await self._engine(guild_id).validate_candidates(tournament_id, now=now)

    async def engine_start(self, guild_id: str, tournament_id: str, now: int) -> dict[str, Any]:
        """Start the tournament (the candidates enroll, the registry freezes and seeds)."""
        return await self._engine(guild_id).start(tournament_id, now=now)

    async def engine_reopen_enrollment(
        self, guild_id: str, tournament_id: str, now: int
    ) -> dict[str, Any]:
        """Reopen the registrations while no round stands (the start door's return)."""
        return await self._engine(guild_id).reopen_enrollment(tournament_id, now=now)

    async def engine_open_round(
        self,
        guild_id: str,
        tournament_id: str,
        now: int,
        move_policy: str | None = None,
        deadline: int | None = None,
    ) -> dict[str, Any]:
        """Open the next round: the declared movement, the R{round}-T{n} tables, presets."""
        return await self._engine(guild_id).open_round(
            tournament_id, now=now, move_policy=move_policy, deadline=deadline
        )

    async def engine_record_channels(
        self, guild_id: str, round_id: str, mapping: dict[str, str]
    ) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        return await self._engine(guild_id).record_channels(round_id, mapping)

    async def engine_reset(self, guild_id: str, now: int) -> dict[str, Any]:
        """Tear down the guild's live tournament and rounds (the test reset).

        The owner's 2026-12-21 incident report: a tournament born
        outside the 🧪 tester panel is not the cleanup's to touch - the
        engine refuses (``NotTestTournament``) before a single document
        moves, the prod data all stands.
        """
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

    async def engine_set_schedule(
        self, guild_id: str, channel_id: str, player_id: str, at: int, now: int
    ) -> dict[str, Any]:
        """Pin the table's planned meeting (the schedule button)."""
        return await self._engine(guild_id).set_table_schedule(
            channel_id=channel_id, player_id=player_id, at=at, now=now
        )

    async def engine_confirm_schedule(
        self, guild_id: str, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Sign the table's proposal (the other player's validation)."""
        return await self._engine(guild_id).confirm_table_schedule(
            channel_id=channel_id, player_id=player_id, now=now
        )

    async def engine_cancel_schedule(
        self, guild_id: str, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Drop the table's plan (either player; the board follows)."""
        return await self._engine(guild_id).cancel_table_schedule(
            channel_id=channel_id, player_id=player_id, now=now
        )

    async def engine_archive_salon(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's archival (the cog locked the writes)."""
        return await self._engine(guild_id).archive_salon(channel_id=channel_id, now=now)

    async def engine_sweepable_salons(
        self, guild_id: str, now: int, force: bool = False
    ) -> list[dict[str, Any]]:
        """The archived salons past their retention (force sweeps ahead)."""
        return await self._engine(guild_id).sweepable_salons(now=now, force=force)

    async def engine_mark_salon_deleted(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's deletion (the sweeper's bookkeeping)."""
        return await self._engine(guild_id).mark_salon_deleted(channel_id=channel_id, now=now)

    async def engine_live_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's enrolled roster (the refresh's fetch list)."""
        return await self._engine(guild_id).live_roster()

    async def engine_phase_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The phase's own roster: the candidates while enrolling, the enrolled once running."""
        return await self._engine(guild_id).phase_roster()

    async def engine_update_elo(
        self, guild_id: str, ratings: list[dict[str, Any]], now: int
    ) -> dict[str, Any]:
        """Re-ratchet the roster's ratings from a live snapshot (D-PONG-007)."""
        return await self._engine(guild_id).update_roster_elo(ratings, now=now)

    async def engine_preview(
        self, guild_id: str, move_policy: str | None = None
    ) -> dict[str, Any]:
        """Project the next round's draw without persisting (D-PONG-013)."""
        return await self._engine(guild_id).pairing_preview(move_policy=move_policy)

    async def engine_civ_draft_base(self, guild_id: str) -> str:
        """Return the effective civ-draft base preset URL (D-PONG-009)."""
        return await self._engine(guild_id).civ_draft_base_preset()

    async def engine_civ_draft_pool_additions(self, guild_id: str) -> list[str]:
        """Return the declared civ-draft pool additions (D-PONG-009)."""
        return self._engine(guild_id).civ_draft_pool_additions()

    async def engine_latest_round(self, guild_id: str) -> dict[str, Any] | None:
        """The live tournament's current round (the boards' read)."""
        return await self._engine(guild_id).latest_round()

    async def engine_round_state(self, guild_id: str, round_id: str) -> dict[str, Any] | None:
        """Load one round document by id (the read-only doors)."""
        return await self._engine(guild_id).round_state(round_id)

    async def engine_close_round(
        self, guild_id: str, admin_id: str, now: int, round_index: int | None = None
    ) -> dict[str, Any]:
        """Close one round (the admin's door; None keeps the latest)."""
        return await self._engine(guild_id).close_round(
            admin_id=admin_id, now=now, round_index=round_index
        )

    async def engine_rounds_overview(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's rounds with their own state (the selector's read)."""
        return await self._engine(guild_id).rounds_overview()

    async def engine_declared_settings(self, guild_id: str) -> dict[str, Any]:
        """The mod's effective settings: the declaration plus the overrides."""
        return await self._engine(guild_id).effective_settings()

    async def engine_set_handbook(
        self, guild_id: str, url: str, admin_id: str, now: int
    ) -> dict[str, Any]:
        """Pin or clear the organizer's handbook link (the settings door)."""
        return await self._engine(guild_id).set_handbook_url(url, admin_id=admin_id, now=now)

    async def engine_set_registration_ends(
        self, guild_id: str, ends_at: int, admin_id: str, now: int
    ) -> dict[str, Any]:
        """Pin or clear the registrations' close epoch (the setup door)."""
        return await self._engine(guild_id).set_registration_ends(ends_at, admin_id=admin_id, now=now)

    async def engine_set_format(
        self,
        guild_id: str,
        draft_map_preset: str,
        civ_draft_base_preset: str,
        bo_format: int,
        timezone: str,
        admin_id: str,
        now: int,
    ) -> dict[str, Any]:
        """Pin the tournament's format (the setup wizard's own door, 2026-12-20)."""
        return await self._engine(guild_id).set_tournament_format(
            draft_map_preset=draft_map_preset,
            civ_draft_base_preset=civ_draft_base_preset,
            bo_format=bo_format,
            timezone=timezone,
            admin_id=admin_id,
            now=now,
        )

    async def engine_list_casts(self, guild_id: str, now: int = 0) -> list[dict[str, Any]]:
        """Every cast record of the guild; a positive ``now`` sweeps the
        ended events first (the retirement rides the event's clock).
        """
        return await self._engine(guild_id).list_casts(now=now)

    async def engine_castable_tables(
        self, guild_id: str, round_id: str = ""
    ) -> list[dict[str, Any]]:
        """Every SCHEDULED table of the live tournament's rounds (the
        cast doors' read - the previous rounds ride along, a non-empty
        round id narrows the read to that round).
        """
        return await self._engine(guild_id).castable_tables(round_id=round_id)

    async def engine_castable_rounds(self, guild_id: str) -> list[dict[str, Any]]:
        """The rounds that carry a castable table (the round door's
        read - the intermediate pick pages Discord's option cap).
        """
        return await self._engine(guild_id).castable_rounds()

    async def engine_record_cast(
        self, guild_id: str, cast: dict[str, Any], now: int
    ) -> dict[str, Any]:
        """Store one caster's scheduled event (two live casts max)."""
        return await self._engine(guild_id).record_cast(cast, now=now)

    async def engine_update_cast(
        self, guild_id: str, event_id: str, caster_id: str, patch: dict[str, Any], now: int
    ) -> dict[str, Any]:
        """Merge one patch into the caster's own cast record (the edits)."""
        return await self._engine(guild_id).update_cast(event_id, caster_id, patch, now=now)

    async def engine_cancel_cast(
        self, guild_id: str, event_id: str, caster_id: str, now: int
    ) -> dict[str, Any]:
        """Mark the caster's own cast cancelled (the Discord event left first)."""
        return await self._engine(guild_id).cancel_cast(event_id, caster_id, now=now)
