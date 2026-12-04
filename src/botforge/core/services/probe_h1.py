"""Tournament registry: the tournament-first core, part A (D-PONG-038).

Tournaments are first-class entities with a lifecycle of their own:
each instance carries its Discord template (provisioned in part B),
its roster (part C wires the scoped enrollment), its rounds (part D)
and its hall-of-fame summary (part F). The registry is the UNIQUE
WRITER (D-PONG-038): every state move is validated against the
machine below, appended to the document's ``state_history`` and
audited — the wizard and the panels never flip a state by hand.

Machine (one tournament)::

    draft → open → enrolling → running → closing → closed → purged

- ``publish`` (draft → open): the tournament becomes visible; the
  template provisioning rides the transition in part B.
- ``open_enrollment`` (open → enrolling): the scoped enrollment opens
  (D-PONG-042 — the panel pinned in the tournament's registrations
  channel, never a guild-level forum).
- ``start`` (enrolling → running): the roster freezes — every enrolled
  profile is refreshed at the SAME moment (the owner's rule: one
  ranking snapshot for all the players), the hidden tournament ratings
  ratchet (D-PONG-051), and each entry lands its seed (never
  player-facing, D-PONG-027).
- ``close`` (running → closing): the results are in; part F mints the
  hall-of-fame summary on this transition.
- ``finalize`` (closing → closed): the retention countdown starts
  (D-PONG-049 — 14 days, 7 when the guild runs out of headroom).
- ``purge`` (closed → purged): the roster and the rounds drop, the
  tournament document stays as a tombstone (D-PONG-048 — no
  resurrection, a minted summary never pops back).

Storage is namespaced per guild (R8 — one scope, one namespace): the
scope is ``tournament:<guild id>`` and the collections live under it
(``tournaments``, ``roster``, ``rounds``, ``ratings``); the wipe stays
surgical. The registry owns no Discord import (R6/R8): every seam is
a protocol, the platform side wires them.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from botforge.core.ids import roster_entry_id, tournament_id, tournament_scope

logger = logging.getLogger("botforge.core.tournaments")

# The lifecycle states a tournament document may hold; every move
# between them rides TRANSITIONS below (never a direct write).
TOURNAMENT_STATE_DRAFT = "draft"
TOURNAMENT_STATE_OPEN = "open"
TOURNAMENT_STATE_ENROLLING = "enrolling"
TOURNAMENT_STATE_RUNNING = "running"
TOURNAMENT_STATE_CLOSING = "closing"
TOURNAMENT_STATE_CLOSED = "closed"
TOURNAMENT_STATE_PURGED = "purged"

ROSTER_STATE_CANDIDATE = "candidate"
ROSTER_STATE_ENROLLED = "enrolled"
ROSTER_STATE_WAITLIST = "waitlist"
ROSTER_STATE_REPLACING = "replacing"
ROSTER_STATE_DEPARTED = "departed"

#: The one-way machine: (action → (from-state, to-state)). Actions
#: outside this map do not exist; a move whose from-state does not
#: match the document is a bug, never an admin's "oops".
TRANSITIONS: dict[str, tuple[str, str]] = {
    "publish": (TOURNAMENT_STATE_DRAFT, TOURNAMENT_STATE_OPEN),
    "open_enrollment": (TOURNAMENT_STATE_OPEN, TOURNAMENT_STATE_ENROLLING),
    "start": (TOURNAMENT_STATE_ENROLLING, TOURNAMENT_STATE_RUNNING),
    "close": (TOURNAMENT_STATE_RUNNING, TOURNAMENT_STATE_CLOSING),
    "finalize": (TOURNAMENT_STATE_CLOSING, TOURNAMENT_STATE_CLOSED),
    "purge": (TOURNAMENT_STATE_CLOSED, TOURNAMENT_STATE_PURGED),
}

#: The timestamp field each transition stamps on the document.
_TRANSITION_AT: dict[str, str] = {
    "publish": "published_at",
    "open_enrollment": "enrollment_opened_at",
    "start": "started_at",
    "close": "closing_at",
    "finalize": "finalized_at",
    "purge": "purged_at",
}

#: The roster moves (part A wires candidate/enrolled/waitlist/departed;
#: ``replacing`` rides part D — the waitlist backfill of a departure).
_ROSTER_MOVES: dict[str, tuple[str, ...]] = {
    ROSTER_STATE_ENROLLED: (ROSTER_STATE_CANDIDATE, ROSTER_STATE_WAITLIST),
    ROSTER_STATE_WAITLIST: (ROSTER_STATE_CANDIDATE,),
    ROSTER_STATE_DEPARTED: (ROSTER_STATE_ENROLLED, ROSTER_STATE_CANDIDATE),
}


class TournamentDatabase(Protocol):
    """Narrow async MongoDB seam the registry and the ratings depend on."""

    async def upsert_tournament(self, document: dict[str, Any]) -> None:
        """Insert or replace one tournament document by ``_id``."""
        ...

    async def find_tournament(self, tournament_id: str) -> dict[str, Any] | None:
        """Return one tournament document; None when absent."""
        ...

    async def list_tournaments(self) -> list[dict[str, Any]]:
        """List the scope's tournaments (ascending by type, then index)."""
        ...

    async def delete_tournament(self, tournament_id: str) -> None:
        """Drop one tournament document (never-published drafts only)."""
        ...

    async def upsert_roster_entry(self, document: dict[str, Any]) -> None:
        """Insert or replace one roster entry by ``_id``."""
        ...

    async def find_roster_entry(self, entry_id: str) -> dict[str, Any] | None:
        """Return one roster entry; None when absent."""
        ...

    async def list_roster(self, tournament_id: str, state: str | None = None) -> list[dict[str, Any]]:
        """List one tournament's roster entries (ascending by applied_at)."""
        ...

    async def delete_roster(self, tournament_id: str) -> int:
        """Delete one tournament's roster entries; return the count."""
        ...

    async def delete_rounds(self, tournament_id: str) -> int:
        """Delete one tournament's round documents; return the count."""
        ...

    async def find_rating(self, discord_id: str) -> dict[str, Any] | None:
        """Return one player's hidden tournament rating; None when absent."""
        ...

    async def upsert_rating(self, document: dict[str, Any]) -> None:
        """Insert or replace one rating document by ``_id``."""
        ...


class TournamentAudit(Protocol):
    """Narrow audit seam: every registry mutation is recorded."""

    async def record(self, action: str, payload: dict[str, Any]) -> None:
        """Persist one admin-audit line."""
        ...


class TournamentEvents(Protocol):
    """Notification-intent seam: the surface layer fans out."""

    async def emit(self, intent: str, payload: dict[str, Any]) -> None:
        """Emit one notification intent (best-effort)."""
        ...


class ProfileRefresh(Protocol):
    """The profile refresh seam — the stats providers behind it (part C)."""

    async def refresh(self, entry: dict[str, Any], now: int) -> dict[str, Any] | None:
        """Return the player's refreshed profile fields at ``now`` (None = keep)."""
        ...


class TournamentStateError(ValueError):
    """The tournament is not in the state this action requires."""


class TournamentNotFoundError(ValueError):
    """The quoted tournament id matches no document."""


class RosterEntryExistsError(ValueError):
    """The player already holds a live entry in this tournament's roster."""


def tournament_seed(rating: dict[str, Any]) -> int:
    """The seeding formula: ``(2 * tournament_elo + tournament_elo_max) // 3``.

    D-PONG-007 generalized (D-PONG-051): the live elo's place is taken
    by the hidden tournament elo, the all-time max by the tournament
    elo's own peak. Seeding stays admin-only — never player-facing
    (D-PONG-027).
    """
    return (2 * int(rating["tournament_elo"]) + int(rating["tournament_elo_max"])) // 3


class TournamentRatings:
    """The hidden per-guild tournament ratings (D-PONG-051).

    One document per player in the scope's ``ratings`` collection:
    ``tournament_elo`` (walks with the tournament results, ratchets to
    the live elo at every refresh) and ``tournament_elo_max`` (the
    historical peak). Admins see and edit them; players never do (the
    surfaces enforce D-PONG-013/027's privacy, the data carries it).
    """

    def __init__(self, database: TournamentDatabase, audit: TournamentAudit | None = None) -> None:
        """Wire the ratings' own database seam and the audit."""
        self._db = database
        self._audit = audit

    async def ratchet(self, discord_id: str, current_elo: int, max_elo: int, now: int) -> dict[str, Any]:
        """Create or ratchet one rating — the tournament elo never walks backwards.

        First touch: the tournament elo IS the live elo (the owner's
        rule), the peak starts at the profile's all-time max. Later
        touches ratchet: a live elo higher than the tournament elo
        catches it up in ONE step (the Marcel case — a live elo only
        hovers around the real level (within roughly 100 points), it never collapses, so
        ``max`` is the correct merge); a lower live elo changes nothing.
        """
        rating = await self._db.find_rating(discord_id)
        if rating is None:
            rating = {
                "_id": discord_id,
                "tournament_elo": int(current_elo),
                "tournament_elo_max": max(int(current_elo), int(max_elo)),
                "updated_at": now,
            }
        else:
            tournament_elo = max(int(rating["tournament_elo"]), int(current_elo))
            rating = {
                **rating,
                "tournament_elo": tournament_elo,
                "tournament_elo_max": max(int(rating["tournament_elo_max"]), tournament_elo),
                "updated_at": now,
            }
        await self._db.upsert_rating(rating)
        return rating

    async def record_result(self, discord_id: str, delta: int, now: int) -> dict[str, Any]:
        """Apply one match result's elo delta (part D computes the deltas).

        The peak tracks the walk: a new high updates ``tournament_elo_max``,
        a dip only moves ``tournament_elo`` (the ratchet catches it up at
        the next refresh anyway).
        """
        rating = await self._require(discord_id)
        tournament_elo = int(rating["tournament_elo"]) + int(delta)
        rating = {
            **rating,
            "tournament_elo": tournament_elo,
            "tournament_elo_max": max(int(rating["tournament_elo_max"]), tournament_elo),
            "updated_at": now,
        }
        await self._db.upsert_rating(rating)
        return rating

    async def override(self, discord_id: str, tournament_elo: int, now: int, actor: str = "") -> dict[str, Any]:
        """Admin edit of the tournament elo (audited, the peak still tracks).

        D-PONG-051: the ratings are admin-visible AND admin-editable —
        an admin who knows better straightens a player's tournament elo
        by hand; the audit line carries the actor.
        """
        rating = await self._db.find_rating(discord_id) or {
            "_id": discord_id,
            "tournament_elo": int(tournament_elo),
            "tournament_elo_max": int(tournament_elo),
            "updated_at": now,
        }
        rating = {
            **rating,
            "tournament_elo": int(tournament_elo),
            "tournament_elo_max": max(int(rating["tournament_elo_max"]), int(tournament_elo)),
            "updated_at": now,
        }
        await self._db.upsert_rating(rating)
        await self._audit_record(
            "tournament.rating.override",
            {"discord_id": discord_id, "tournament_elo": int(tournament_elo), "actor": actor},
        )
        return rating

    async def get(self, discord_id: str) -> dict[str, Any]:
        """Return one player's rating; unknown ids fail loudly."""
        return await self._require(discord_id)

    async def _require(self, discord_id: str) -> dict[str, Any]:
        """Fetch one rating or fail loudly (unknown ids are bugs)."""
        rating = await self._db.find_rating(discord_id)
        if rating is None:
            raise ValueError(f"unknown tournament rating {discord_id!r}")
        return rating

    async def _audit_record(self, action: str, payload: dict[str, Any]) -> None:
        """Write one audit line (best-effort: a store failure logs, never raises)."""
        if self._audit is None:
            return
        try:
            await self._audit.record(action, payload)
        except Exception:
            logger.warning("TOURNAMENT RATING AUDIT FAILED (%s)", action, exc_info=True)


