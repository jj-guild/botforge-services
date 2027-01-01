
"""Tournament registry: the tournament-first core, part A (D-PONG-038).

Tournaments are first-class entities with a lifecycle of their own:
each instance carries its Discord template (provisioned in part B),
its roster (part C wires the scoped enrollment), its rounds (part D)
and its hall-of-fame summary (part F). The registry is the UNIQUE
WRITER (D-PONG-038): every state move is validated against the
machine below, appended to the document's ``state_history`` and
audited — the wizard and the panels never flip a state by hand.

Machine (one tournament)::

    draft -> open -> enrolling -> running -> closing -> closed -> purged

- ``publish`` (draft -> open): the tournament becomes visible; the
  template provisioning rides the transition in part B.
- ``open_enrollment`` (open -> enrolling): the scoped enrollment opens
  (D-PONG-042 — the panel pinned in the tournament's registrations
  channel, never a guild-level forum).
- ``start`` (enrolling -> running): the roster freezes — every enrolled
  profile is refreshed at the SAME moment (the owner's rule: one
  ranking snapshot for all the players), the hidden tournament ratings
  ratchet (D-PONG-051), and each entry lands its seed (never
  player-facing, D-PONG-027).
- ``reopen_enrollment`` (running -> enrolling): the registrations ride
  again - the owner's 2026-12-23 direction (a freeze that stranded the
  seats walks home). The deliberate walk-home exception to the one-way
  rule: the guard lives ABOVE the registry (a round document is the
  point of no return, the caller checks), the seats keep their states
  and every enrollment door reads the enrollment again.
- ``close`` (running -> closing): the results are in; part F mints the
  hall-of-fame summary on this transition.
- ``finalize`` (closing -> closed): the retention countdown starts
  (D-PONG-049 — 14 days, 7 when the guild runs out of headroom).
- ``purge`` (closed -> purged): the roster and the rounds drop, the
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

#: The one-way machine: (action -> (from-state, to-state)). Actions
#: outside this map do not exist; a move whose from-state does not
#: match the document is a bug, never an admin's "oops".
TRANSITIONS: dict[str, tuple[str, str]] = {
    "publish": (TOURNAMENT_STATE_DRAFT, TOURNAMENT_STATE_OPEN),
    "open_enrollment": (TOURNAMENT_STATE_OPEN, TOURNAMENT_STATE_ENROLLING),
    "start": (TOURNAMENT_STATE_ENROLLING, TOURNAMENT_STATE_RUNNING),
    "reopen_enrollment": (TOURNAMENT_STATE_RUNNING, TOURNAMENT_STATE_ENROLLING),
    "close": (TOURNAMENT_STATE_RUNNING, TOURNAMENT_STATE_CLOSING),
    "finalize": (TOURNAMENT_STATE_CLOSING, TOURNAMENT_STATE_CLOSED),
    "purge": (TOURNAMENT_STATE_CLOSED, TOURNAMENT_STATE_PURGED),
}

#: The timestamp field each transition stamps on the document.
_TRANSITION_AT: dict[str, str] = {
    "publish": "published_at",
    "open_enrollment": "enrollment_opened_at",
    "start": "started_at",
    "reopen_enrollment": "enrollment_reopened_at",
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
    """Compute the seed: ``(2 * tournament_elo + tournament_elo_max) // 3``.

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
        """Override the tournament elo (admin edit, audited; the peak still tracks).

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


class TournamentRegistry:
    """The unique writer of one guild's tournaments (D-PONG-038).

    Every mutation goes through here: the document's ``state_history``
    is the journal, the audit seam the receipt. The registry never
    imports Discord (R6) and never writes outside its scope (R8).
    """

    def __init__(
        self,
        *,
        guild_id: str,
        database: TournamentDatabase,
        ratings: TournamentRatings,
        audit: TournamentAudit | None = None,
        events: TournamentEvents | None = None,
        profile_refresh: ProfileRefresh | None = None,
    ) -> None:
        """Wire the guild, the scoped database, the ratings and the seams."""
        self._guild_id = guild_id
        self._scope = tournament_scope(guild_id)
        self._db = database
        self._ratings = ratings
        self._audit = audit
        self._events = events
        self._profile_refresh = profile_refresh

    @property
    def scope(self) -> str:
        """The registry's storage scope: ``tournament:<guild id>``."""
        return self._scope

    async def create_tournament(
        self,
        *,
        tournament_type: str,
        name: str,
        locale: str,
        now: int,
        starts_at: int | None = None,
        ends_at: int | None = None,
        logo: str | None = None,
        from_tester: bool = False,
    ) -> dict[str, Any]:
        """Create a draft tournament; the visible id embeds its parts.

        ``tournament:<guild id>:<type>:<index>`` — the index is
        incremental per (guild, type); uniqueness is the embedded key
        pair, never the name. Several tournaments may live at once on
        one guild (the FR and EN instances of the same type included —
        D-PONG-040); the wizard owns that policy, the registry only
        guarantees the ids.

        ``from_tester`` marks the tournament's ORIGIN (the owner's
        2026-12-21 incident report): a tournament born in the 🧪
        tester panel carries ``True`` and the test cleanup owns it; a
        tournament born anywhere else carries ``False`` and the test
        doors never touch it. The flag is fixed at birth - a
        reconfigure never rewrites it.
        """
        existing = await self._db.list_tournaments()
        index = max(
            (int(doc.get("index", 0)) for doc in existing if doc.get("type") == tournament_type),
            default=0,
        ) + 1
        document = {
            "_id": tournament_id(self._guild_id, tournament_type, index),
            "scope": self._scope,
            "guild_id": self._guild_id,
            "type": tournament_type,
            "index": index,
            "name": name,
            "locale": locale,
            "logo": logo,
            "starts_at": starts_at,
            "ends_at": ends_at,
            "from_tester": bool(from_tester),
            "state": TOURNAMENT_STATE_DRAFT,
            "created_at": now,
            "state_history": [{"state": TOURNAMENT_STATE_DRAFT, "at": now}],
        }
        await self._db.upsert_tournament(document)
        await self._audit_record(
            "tournament.create", {"tournament_id": document["_id"], "type": tournament_type, "name": name}
        )
        return document

    async def get_tournament(self, tournament_id: str) -> dict[str, Any] | None:
        """Return one tournament document; None when unknown."""
        return await self._db.find_tournament(tournament_id)

    async def list_tournaments(self) -> list[dict[str, Any]]:
        """List the guild's tournaments (ascending by type, then index)."""
        return await self._db.list_tournaments()

    async def live_tournaments(self) -> list[dict[str, Any]]:
        """List the guild's live tournaments (everything not closed/purged)."""
        dead = (TOURNAMENT_STATE_CLOSED, TOURNAMENT_STATE_PURGED)
        return [doc for doc in await self._db.list_tournaments() if doc.get("state") not in dead]

    async def transition(self, tournament_id: str, action: str, now: int) -> dict[str, Any]:
        """Apply one validated machine move; the only door (D-PONG-038).

        Unknown actions and wrong from-states fail loudly — an admin
        never "fixes" a state by hand; the journal (``state_history``),
        the transition timestamp, the audit line and the notification
        intent all land together.
        """
        if action not in TRANSITIONS:
            raise ValueError(f"unknown tournament action {action!r}")
        document = await self._require(tournament_id)
        current, target = TRANSITIONS[action]
        if document.get("state") != current:
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {document.get('state')!r}, {action!r} needs {current!r}"
            )
        if action == "start":
            await self._freeze_roster(document, now)
        if action == "purge":
            # the tombstone keeps the document (D-PONG-048); the live
            # data drops — the roster and the rounds are nobody's truth
            # once the retention ran out
            await self._db.delete_roster(tournament_id)
            await self._db.delete_rounds(tournament_id)
        document = {
            **document,
            "state": target,
            _TRANSITION_AT[action]: now,
            "state_history": [*document.get("state_history", []), {"state": target, "at": now}],
        }
        await self._db.upsert_tournament(document)
        await self._audit_record("tournament.transition", {"tournament_id": tournament_id, "action": action})
        await self._emit(f"tournament.{action}", {"tournament_id": tournament_id, "guild_id": self._guild_id})
        return document

    async def delete_tournament(self, tournament_id: str) -> dict[str, Any]:
        """Delete a never-published draft (a published tournament is history)."""
        document = await self._require(tournament_id)
        if document.get("state") != TOURNAMENT_STATE_DRAFT:
            raise TournamentStateError(
                f"tournament {tournament_id!r} already left draft (state {document.get('state')!r}) "
                "- it cannot be deleted"
            )
        await self._db.delete_tournament(tournament_id)
        await self._audit_record("tournament.delete", {"tournament_id": tournament_id})
        return document

    async def rename_tournament(
        self, tournament_id: str, *, name: str, locale: str, now: int
    ) -> dict[str, Any]:
        """Apply the wizard's name (and locale) onto the live tournament.

        The owner's 2026-12-21 direction: a reconfigure RENAMES - the
        re-opened wizard's name field is the tournament's own name,
        never a creation-only hint. The registry stays the unique
        writer (D-PONG-038): the document upserts with the fresh name
        and locale (never a state move - the lifecycle is untouched),
        and one audit line rides the change.
        """
        document = await self._require(tournament_id)
        document = {
            **document,
            "name": str(name or document.get("name") or ""),
            "locale": str(locale or document.get("locale") or ""),
        }
        await self._db.upsert_tournament(document)
        await self._audit_record(
            "tournament.rename",
            {"tournament_id": tournament_id, "name": document.get("name"), "at": now},
        )
        return document

    # --- roster --------------------------------------------------------------

    async def add_candidate(
        self,
        tournament_id: str,
        *,
        discord_id: str,
        display_name: str,
        profile: dict[str, Any],
        now: int,
    ) -> dict[str, Any]:
        """Add one candidate; the hidden rating is born or ratcheted here.

        Uniqueness is the embedded id pair (``<tournament id>:<discord
        id>``): a player holding a live entry never doubles; a departed
        player may re-apply — the same entry reopens. The rating's
        first touch IS the live elo (D-PONG-051).
        """
        tournament = await self._require(tournament_id)
        if tournament.get("state") not in (TOURNAMENT_STATE_OPEN, TOURNAMENT_STATE_ENROLLING):
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {tournament.get('state')!r} - its enrollment is not open"
            )
        entry_id = roster_entry_id(tournament_id, discord_id)
        existing = await self._db.find_roster_entry(entry_id)
        if existing is not None and existing.get("state") != ROSTER_STATE_DEPARTED:
            raise RosterEntryExistsError(
                f"player {discord_id!r} already holds a {existing.get('state')!r} entry in {tournament_id!r}"
            )
        if existing is not None:
            # the departed entry reopens IN PLACE (2026-12-21): the
            # returning player keeps their binding and ratings - an
            # empty incoming profile never strips the aoe2 account the
            # seat already held
            profile = {**dict(existing.get("profile") or {}), **profile}
        current_elo = int(profile.get("current_elo") or 0)
        max_elo = int(profile.get("max_elo") or current_elo)
        await self._ratings.ratchet(discord_id, current_elo, max_elo, now)
        entry = {
            "_id": entry_id,
            "tournament_id": tournament_id,
            "discord_id": discord_id,
            "display_name": display_name,
            "state": ROSTER_STATE_CANDIDATE,
            "profile": dict(profile),
            "applied_at": now,
        }
        await self._db.upsert_roster_entry(entry)
        await self._audit_record(
            "tournament.roster", {"tournament_id": tournament_id, "discord_id": discord_id, "action": "candidate"}
        )
        return entry

    async def enroll(self, tournament_id: str, discord_id: str, now: int) -> dict[str, Any]:
        """Accept one candidate (or pull one off the waitlist)."""
        return await self._roster_move(tournament_id, discord_id, ROSTER_STATE_ENROLLED, now)

    async def waitlist(self, tournament_id: str, discord_id: str, now: int) -> dict[str, Any]:
        """Park one candidate on the waitlist (the admin's call)."""
        return await self._roster_move(tournament_id, discord_id, ROSTER_STATE_WAITLIST, now)

    async def depart(self, tournament_id: str, discord_id: str, now: int) -> dict[str, Any]:
        """Mark one enrolled player as departed (re-apply reopens the entry)."""
        return await self._roster_move(tournament_id, discord_id, ROSTER_STATE_DEPARTED, now)

    async def roster(self, tournament_id: str, state: str | None = None) -> list[dict[str, Any]]:
        """List one tournament's roster entries (optionally by state)."""
        return await self._db.list_roster(tournament_id, state=state)

    async def import_candidates(
        self, tournament_id: str, *, players: list[dict[str, Any]], now: int
    ) -> dict[str, int]:
        """Import an existing player base as roster candidates (D-PONG-052).

        Every entry lands as a CANDIDATE: the consent gate stays closed
        (the enrollment itself remains a deliberate validation), a
        player already holding a live entry is kept untouched (never a
        downgrade), and a departed entry reopens in place. The returned
        counts (``imported`` and ``kept``) make a dry-run read possible
        before the real call. One batch, one audit line.
        """
        tournament = await self._require(tournament_id)
        if tournament.get("state") not in (
            TOURNAMENT_STATE_DRAFT,
            TOURNAMENT_STATE_OPEN,
            TOURNAMENT_STATE_ENROLLING,
        ):
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {tournament.get('state')!r} - "
                "an import lands before or during the enrollment"
            )
        imported = 0
        kept = 0
        for player in players:
            discord_id = str(player.get("discord_id") or "")
            if not discord_id:
                raise ValueError("import entry without discord_id")
            profile = dict(player.get("profile") or {})
            entry_id = roster_entry_id(tournament_id, discord_id)
            existing = await self._db.find_roster_entry(entry_id)
            if existing is not None and existing.get("state") != ROSTER_STATE_DEPARTED:
                kept += 1
                continue
            if existing is not None:
                # a departed entry reopens IN PLACE (2026-12-21): the
                # returning player keeps their binding and ratings - an
                # empty incoming profile (the door's newcomer shape)
                # never strips the aoe2 account the seat already held
                profile = {**dict(existing.get("profile") or {}), **profile}
            current_elo = int(profile.get("current_elo") or 0)
            max_elo = int(profile.get("max_elo") or current_elo)
            await self._ratings.ratchet(discord_id, current_elo, max_elo, now)
            entry = {
                "_id": entry_id,
                "tournament_id": tournament_id,
                "discord_id": discord_id,
                "display_name": str(player.get("display_name") or discord_id),
                "state": ROSTER_STATE_CANDIDATE,
                "profile": profile,
                "applied_at": now,
            }
            await self._db.upsert_roster_entry(entry)
            imported += 1
        await self._audit_record(
            "tournament.roster",
            {
                "tournament_id": tournament_id,
                "action": "import",
                "imported": imported,
                "kept": kept,
            },
        )
        return {"imported": imported, "kept": kept}

    async def clear_roster(self, tournament_id: str) -> dict[str, int]:
        """Drop the tournament's roster seats (the enrollment's clean slate).

        The reset door's enrollment arm (2026-12-21, the owner's evening
        report): a Nettoyer during the inscriptions used to wipe the
        rounds and the applications but KEEP every seat standing - the
        imported test seats survived every cleanup while the machine
        exposes no teardown door from the enrollment states (#505). The
        tournament stays (reusable, never blocked) but the seats leave
        with the rest of the test data, so the registrations start over
        clean. The import's own states guard the door - a draft, an
        open or an enrolling roster clears, anything further down the
        machine refuses: a running tournament's seats belong to its
        tables, never to a cleanup pass.
        """
        tournament = await self._require(tournament_id)
        if tournament.get("state") not in (
            TOURNAMENT_STATE_DRAFT,
            TOURNAMENT_STATE_OPEN,
            TOURNAMENT_STATE_ENROLLING,
        ):
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {tournament.get('state')!r} - "
                "the roster clears before or during the enrollment"
            )
        cleared = await self._db.delete_roster(tournament_id)
        await self._audit_record(
            "tournament.roster",
            {
                "tournament_id": tournament_id,
                "action": "clear",
                "cleared": cleared,
            },
        )
        return {"cleared": cleared}

    async def refresh_roster_elo(
        self,
        tournament_id: str,
        *,
        ratings: list[dict[str, Any]],
        now: int,
        state: str = ROSTER_STATE_ENROLLED,
    ) -> dict[str, int]:
        """Re-ratchet the roster's ratings and reseed it (D-PONG-007/013).

        The between-rounds refresh door AND the enrollment's own
        refresh (the owner's 2026-12-21 direction: the organizer
        seeds the levels BEFORE freezing the roster): the caller
        fetched the live snapshot through the provider seam and hands
        the pairs over (discord_id + current_elo + max_elo). ``state``
        picks the phase's roster - the enrolled participants once the
        tournament runs (the default), the candidates while the
        inscriptions stand. The ratings ratchet (never backwards,
        D-PONG-051), the seed lands back on the roster entry exactly
        like the freeze's - the next draw pairs on the refreshed
        level. A pair carrying a ``profile_id`` (the platform-bound
        aoe2 relic id, resolved through the caller's registration
        seam) lands on the roster entry's profile: a seat that
        predates the register door's own binding resolution keeps its
        linked account from the first refresh on. Roster players
        without a pair count unknown; the counts return for the reply.
        """
        updated = 0
        unchanged = 0
        unknown = 0
        by_id = {str(item.get("discord_id") or ""): item for item in ratings or ()}
        for entry in await self._db.list_roster(tournament_id, state=state):
            discord_id = str(entry.get("discord_id") or "")
            snapshot = by_id.get(discord_id)
            current_elo = int((snapshot or {}).get("current_elo") or 0)
            if snapshot is None or current_elo <= 0:
                unknown += 1
                continue
            prior = await self._db.find_rating(discord_id)
            rating = await self._ratings.ratchet(
                discord_id, current_elo, int(snapshot.get("max_elo") or current_elo), now
            )
            profile = dict(entry.get("profile") or {})
            bound_id = str(snapshot.get("profile_id") or "")
            if bound_id:
                # the owner's 2026-12-21 evening report: the pair may
                # carry the platform-bound aoe2 relic id (a seat that
                # predates the door's own binding resolution) - the
                # binding lands here, the intros and the NEXT refresh
                # read it from the seat
                profile["profile_id"] = bound_id
            profile["current_elo"] = current_elo
            profile["max_elo"] = max(
                int(profile.get("max_elo") or 0), int(snapshot.get("max_elo") or 0)
            )
            display = str(snapshot.get("display_name") or "").strip()
            if display:
                entry["display_name"] = display
            await self._db.upsert_roster_entry(
                {
                    **entry,
                    "profile": profile,
                    "seed": tournament_seed(rating),
                    "seeded_at": now,
                }
            )
            if int((prior or {}).get("tournament_elo") or 0) < int(rating["tournament_elo"]):
                updated += 1
            else:
                unchanged += 1
        await self._audit_record(
            "tournament.ratings",
            {
                "tournament_id": tournament_id,
                "updated": updated,
                "unchanged": unchanged,
                "unknown": unknown,
            },
        )
        return {"updated": updated, "unchanged": unchanged, "unknown": unknown}

    # --- helpers -------------------------------------------------------------

    async def _freeze_roster(self, document: dict[str, Any], now: int) -> None:
        """Refresh every enrolled profile at the SAME moment, then seed.

        The owner's rule: when the admin starts the tournament, all the
        players' profiles are refreshed under one timestamp — one
        ranking snapshot for everyone, no player seeded on fresher data
        than another. The ratings ratchet (D-PONG-051), the seed lands
        on the roster entry (never player-facing, D-PONG-027), and the
        refreshed profile freezes with it.
        """
        for entry in await self._db.list_roster(document["_id"], state=ROSTER_STATE_ENROLLED):
            profile = dict(entry.get("profile") or {})
            if self._profile_refresh is not None:
                refreshed = None
                try:
                    refreshed = await self._profile_refresh.refresh(entry, now)
                except Exception:
                    logger.warning(
                        "TOURNAMENT PROFILE REFRESH FAILED (%s)", entry.get("discord_id"), exc_info=True
                    )
                if refreshed:
                    profile = {**profile, **refreshed}
            current_elo = int(profile.get("current_elo") or 0)
            max_elo = int(profile.get("max_elo") or current_elo)
            rating = await self._ratings.ratchet(entry["discord_id"], current_elo, max_elo, now)
            frozen = {
                **entry,
                "profile": profile,
                "seed": tournament_seed(rating),
                "seeded_at": now,
            }
            await self._db.upsert_roster_entry(frozen)

    async def _roster_move(self, tournament_id: str, discord_id: str, target: str, now: int) -> dict[str, Any]:
        """Apply one validated roster state move and journal it."""
        if target not in _ROSTER_MOVES:
            raise ValueError(f"unknown roster state {target!r}")
        entry_id = roster_entry_id(tournament_id, discord_id)
        entry = await self._db.find_roster_entry(entry_id)
        if entry is None:
            raise TournamentNotFoundError(f"player {discord_id!r} holds no entry in {tournament_id!r}")
        allowed_from = _ROSTER_MOVES[target]
        if entry.get("state") not in allowed_from:
            raise TournamentStateError(
                f"player {discord_id!r} is {entry.get('state')!r} in {tournament_id!r}, "
                f"the {target!r} move needs one of {allowed_from}"
            )
        entry = {**entry, "state": target}
        await self._db.upsert_roster_entry(entry)
        await self._audit_record(
            "tournament.roster", {"tournament_id": tournament_id, "discord_id": discord_id, "action": target}
        )
        return entry

    async def _require(self, tournament_id: str) -> dict[str, Any]:
        """Fetch one tournament or fail loudly (unknown ids are bugs)."""
        document = await self._db.find_tournament(tournament_id)
        if document is None:
            raise TournamentNotFoundError(f"unknown tournament {tournament_id!r}")
        return document

    async def _emit(self, intent: str, payload: dict[str, Any]) -> None:
        """Emit one notification intent (best-effort, never raises)."""
        if self._events is None:
            return
        try:
            await self._events.emit(intent, payload)
        except Exception:
            logger.warning("TOURNAMENT EVENT EMIT FAILED (%s)", intent, exc_info=True)

    async def _audit_record(self, action: str, payload: dict[str, Any]) -> None:
        """Write one audit line (best-effort: a store failure logs, never raises)."""
        if self._audit is None:
            return
        try:
            await self._audit.record(action, payload)
        except Exception:
            logger.warning("TOURNAMENT AUDIT FAILED (%s)", action, exc_info=True)


class MongoTournamentDatabase:
    """The TournamentDatabase protocol over one guild's scope (R8).

    The collections live under the scope's own namespace —
    ``tournament:<guild>:tournaments``, ``...:roster``, ``...:rounds``
    and ``...:ratings`` — never a bare prefix (one scope one namespace,
    the wipe stays surgical).
    """

    def __init__(self, database: Any, scope: str) -> None:
        """Wrap the raw async Mongo database and the tournament scope."""
        self._db = database
        self._scope = scope

    def _tournaments(self) -> Any:
        """Return the scope's tournaments collection."""
        return self._db[f"{self._scope}:tournaments"]

    def _roster(self) -> Any:
        """Return the scope's roster collection."""
        return self._db[f"{self._scope}:roster"]

    def _rounds(self) -> Any:
        """Return the scope's rounds collection."""
        return self._db[f"{self._scope}:rounds"]

    def _ratings(self) -> Any:
        """Return the scope's ratings collection."""
        return self._db[f"{self._scope}:ratings"]

    async def upsert_tournament(self, document: dict[str, Any]) -> None:
        """Insert or replace one tournament document by ``_id``."""
        await self._tournaments().replace_one({"_id": document["_id"]}, document, upsert=True)

    async def find_tournament(self, tournament_id: str) -> dict[str, Any] | None:
        """Return one tournament document."""
        doc = await self._tournaments().find_one({"_id": tournament_id})
        return dict(doc) if doc is not None else None

    async def list_tournaments(self) -> list[dict[str, Any]]:
        """Return the scope's tournaments (ascending by type, then index)."""
        cursor = self._tournaments().find({})
        return [dict(doc) async for doc in cursor.sort("type", 1).sort("index", 1)]

    async def delete_tournament(self, tournament_id: str) -> None:
        """Drop one tournament document."""
        await self._tournaments().delete_one({"_id": tournament_id})

    async def upsert_roster_entry(self, document: dict[str, Any]) -> None:
        """Insert or replace one roster entry by ``_id``."""
        await self._roster().replace_one({"_id": document["_id"]}, document, upsert=True)

    async def find_roster_entry(self, entry_id: str) -> dict[str, Any] | None:
        """Return one roster entry."""
        doc = await self._roster().find_one({"_id": entry_id})
        return dict(doc) if doc is not None else None

    async def list_roster(self, tournament_id: str, state: str | None = None) -> list[dict[str, Any]]:
        """List one tournament's roster entries (ascending by applied_at)."""
        query: dict[str, Any] = {"tournament_id": tournament_id}
        if state is not None:
            query["state"] = state
        cursor = self._roster().find(query)
        return [dict(doc) async for doc in cursor.sort("applied_at", 1)]

    async def delete_roster(self, tournament_id: str) -> int:
        """Delete one tournament's roster entries; return the count."""
        result = await self._roster().delete_many({"tournament_id": tournament_id})
        return int(getattr(result, "deleted_count", 0))

    async def delete_rounds(self, tournament_id: str) -> int:
        """Delete one tournament's round documents; return the count."""
        result = await self._rounds().delete_many({"tournament_id": tournament_id})
        return int(getattr(result, "deleted_count", 0))

    async def find_rating(self, discord_id: str) -> dict[str, Any] | None:
        """Return one player's hidden tournament rating."""
        doc = await self._ratings().find_one({"_id": discord_id})
        return dict(doc) if doc is not None else None

    async def upsert_rating(self, document: dict[str, Any]) -> None:
        """Insert or replace one rating document by ``_id``."""
        await self._ratings().replace_one({"_id": document["_id"]}, document, upsert=True)


def build_tournament_registry(
    *,
    guild_id: str,
    database: Any,
    audit: TournamentAudit | None = None,
    events: TournamentEvents | None = None,
    profile_refresh: ProfileRefresh | None = None,
) -> TournamentRegistry:
    """Wire the registry over one guild's scope — the panels' door (part B).

    ``database`` is the raw async Mongo database; the adapter owns the
    namespaced collections (R8) and the ratings share the seam.
    """
    scope = tournament_scope(guild_id)
    adapter = MongoTournamentDatabase(database, scope)
    ratings = TournamentRatings(adapter, audit=audit)
    return TournamentRegistry(
        guild_id=guild_id,
        database=adapter,
        ratings=ratings,
        audit=audit,
        events=events,
        profile_refresh=profile_refresh,
    )


__all__ = [
    "ROSTER_STATE_CANDIDATE",
    "ROSTER_STATE_DEPARTED",
    "ROSTER_STATE_ENROLLED",
    "ROSTER_STATE_REPLACING",
    "ROSTER_STATE_WAITLIST",
    "TRANSITIONS",
    "MongoTournamentDatabase",
    "ProfileRefresh",
    "RosterEntryExistsError",
    "TournamentAudit",
    "TournamentDatabase",
    "TournamentEvents",
    "TournamentNotFoundError",
    "TournamentRatings",
    "TournamentRegistry",
    "TournamentStateError",
    "build_tournament_registry",
    "tournament_seed",
]
