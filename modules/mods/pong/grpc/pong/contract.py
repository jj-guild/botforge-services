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

    async def engine_roster_lookup(self, guild_id: str, discord_id: str) -> dict[str, Any] | None:
        """Return the player's roster entry when the live tournament knows them."""
        ...

    async def engine_register_candidate(
        self,
        guild_id: str,
        discord_id: str,
        display_name: str,
        now: int,
        *,
        profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Register one consenting player as a live-tournament candidate.

        ``profile`` may carry the player's platform-bound aoe2 relic id
        (2026-12-21): the seat lands its profile, so the enrollment's
        own elo refresh fetches their live level.
        """
        ...

    async def engine_live(self, guild_id: str) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        ...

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
        """Ensure the live tournament; the test roster rides the TESTER door alone.

        ``from_tester`` marks the creation's ORIGIN (the owner's
        2026-12-21 incident report): the 🧪 wizard births a TEST
        tournament and the cleanup owns it; the ⚙️ wizard births a
        PROD one and the test doors never touch it. The roster import
        lands on a FRESH TESTER-BORN creation alone.
        """
        ...

    async def engine_withdraw_candidate(
        self, guild_id: str, discord_id: str, now: int
    ) -> dict[str, Any]:
        """Withdraw one candidate's seat (the player's own door)."""
        ...

    async def engine_depart_seat(self, guild_id: str, discord_id: str, now: int) -> dict[str, Any]:
        """Depart one live seat (the mid-tournament changes' one door,
        2026-12-28): an enrolled seat ends at the close of the current
        round, a candidate seat cancels its registration.
        """
        ...

    async def engine_sweep_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's seated roster (players and candidates)
        for the Discord-leave sweep (2026-12-28).
        """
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

    async def engine_open_round(
        self,
        guild_id: str,
        tournament_id: str,
        now: int,
        move_policy: str | None = None,
        deadline: int | None = None,
    ) -> dict[str, Any]:
        """Open the next round: the declared movement, the R{round}-T{n} tables, presets.

        ``move_policy`` rides the round-2+ openings only (None is the
        classic default - the montante/descendante over the whole
        chain); the round-1 pairing stays seed-adjacent. ``deadline``
        is the organizer's custom close epoch (None keeps the declared
        window's computed close).
        """
        ...

    async def engine_record_channels(
        self, guild_id: str, round_id: str, mapping: dict[str, str]
    ) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        ...

    async def engine_reset(self, guild_id: str, now: int) -> dict[str, Any]:
        """Tear down the guild's test data (the confirmed cleanup action)."""
        ...

    async def engine_submit_result(
        self, guild_id: str, channel_id: str, reporter_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Record one table's declared score (RG-RES-1, D-PONG-032)."""
        ...

    async def engine_validate_result(
        self, guild_id: str, channel_id: str, validator_id: str, now: int
    ) -> dict[str, Any]:
        """Validate the table's pending result (RG-RES-2, D-PONG-033)."""
        ...

    async def engine_contest_result(
        self, guild_id: str, channel_id: str, contestant_id: str, now: int
    ) -> dict[str, Any]:
        """Contest the table's pending result (RG-RES-2, D-PONG-033)."""
        ...

    async def engine_peek_table(self, guild_id: str, channel_id: str) -> dict[str, Any]:
        """Return the table riding one salon (the score modal's context)."""
        ...

    async def engine_override_result(
        self, guild_id: str, channel_id: str, admin_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Force the table's final score (the admin arbitration)."""
        ...

    async def engine_set_schedule(
        self, guild_id: str, channel_id: str, player_id: str, at: int, now: int
    ) -> dict[str, Any]:
        """Pin the table's planned meeting (the schedule button)."""
        ...

    async def engine_confirm_schedule(
        self, guild_id: str, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Sign the table's proposal (the other player's validation)."""
        ...

    async def engine_cancel_schedule(
        self, guild_id: str, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Drop the table's plan (either player; the board follows)."""
        ...

    async def engine_archive_salon(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's archival (the cog locked the writes)."""
        ...

    async def engine_sweepable_salons(
        self, guild_id: str, now: int, force: bool = False
    ) -> list[dict[str, Any]]:
        """The archived salons past their retention (force sweeps ahead)."""
        ...

    async def engine_mark_salon_deleted(self, guild_id: str, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's deletion (the sweeper's bookkeeping)."""
        ...

    async def engine_live_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's enrolled roster (the refresh's fetch list)."""
        ...

    async def engine_phase_roster(self, guild_id: str) -> list[dict[str, Any]]:
        """The phase's own roster: the candidates while enrolling, the enrolled once running."""
        ...

    async def engine_update_elo(
        self, guild_id: str, ratings: list[dict[str, Any]], now: int
    ) -> dict[str, Any]:
        """Re-ratchet the roster's ratings from a live snapshot (D-PONG-007)."""
        ...

    async def engine_preview(
        self, guild_id: str, move_policy: str | None = None
    ) -> dict[str, Any]:
        """Project the next round's draw without persisting (D-PONG-013).

        ``move_policy`` rides the round-2+ projections (the same
        normal/semi_blocked pick the opening asks for, D-PONG-006);
        round 1 ignores it (the seed-adjacent spread has none).
        """
        ...

    async def engine_civ_draft_base(self, guild_id: str) -> str:
        """Return the effective civ-draft base preset URL (D-PONG-009).

        The declared value, or the setup wizard's pin when the
        organizer overrode it (the settings override).
        """
        ...

    async def engine_civ_draft_pool_additions(self, guild_id: str) -> list[str]:
        """Return the declared civ-draft pool additions (D-PONG-009)."""
        ...

    async def engine_latest_round(self, guild_id: str) -> dict[str, Any] | None:
        """The live tournament's current round (the boards' read)."""
        ...

    async def engine_round_state(self, guild_id: str, round_id: str) -> dict[str, Any] | None:
        """Load one round document by id (the read-only doors)."""
        ...

    async def engine_close_round(
        self, guild_id: str, admin_id: str, now: int, round_index: int | None = None
    ) -> dict[str, Any]:
        """Close one round (the admin's door; None keeps the latest)."""
        ...

    async def engine_rounds_overview(self, guild_id: str) -> list[dict[str, Any]]:
        """The live tournament's rounds with their own state (the selector's read)."""
        ...

    async def engine_declared_settings(self, guild_id: str) -> dict[str, Any]:
        """The mod's effective settings: the declaration plus the overrides."""
        ...

    async def engine_set_handbook(
        self, guild_id: str, url: str, admin_id: str, now: int
    ) -> dict[str, Any]:
        """Pin or clear the organizer's handbook link (the settings door)."""
        ...

    async def engine_set_registration_ends(
        self, guild_id: str, ends_at: int, admin_id: str, now: int
    ) -> dict[str, Any]:
        """Pin or clear the registrations' close epoch (the setup door)."""
        ...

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
        """Pin the tournament's format (the setup wizard's own door).

        The map/civ draft presets, the BO format (its civ count
        follows, two civs a game plus five spare) and the deadline
        timezone - an empty preset clears its pin, the write merges
        into the guild's standing override.
        """
        ...

    async def engine_list_casts(self, guild_id: str, now: int = 0) -> list[dict[str, Any]]:
        """Every cast record of the guild; a positive ``now`` sweeps the
        ended events first (the retirement rides the event's clock).
        """
        ...

    async def engine_castable_tables(
        self, guild_id: str, round_id: str = ""
    ) -> list[dict[str, Any]]:
        """Every SCHEDULED table of the live tournament's rounds (the
        cast doors' read - the previous rounds ride along, a non-empty
        round id narrows the read to that round).
        """
        ...

    async def engine_castable_rounds(self, guild_id: str) -> list[dict[str, Any]]:
        """The rounds that carry a castable table (the round door's
        read - the intermediate pick pages Discord's option cap).
        """
        ...

    async def engine_record_cast(
        self, guild_id: str, cast: dict[str, Any], now: int
    ) -> dict[str, Any]:
        """Store one caster's scheduled event (two live casts max)."""
        ...

    async def engine_update_cast(
        self, guild_id: str, event_id: str, caster_id: str, patch: dict[str, Any], now: int
    ) -> dict[str, Any]:
        """Merge one patch into the caster's own cast record (the edits)."""
        ...

    async def engine_cancel_cast(
        self, guild_id: str, event_id: str, caster_id: str, now: int
    ) -> dict[str, Any]:
        """Mark the caster's own cast cancelled (the Discord event left first)."""
        ...
