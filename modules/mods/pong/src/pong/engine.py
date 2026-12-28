


"""The pong season engine v0: the tournament machinery over the registry.

The platform's season panels own the player-facing lifecycle (P3);
this engine owns the tournament machinery through the merged registry
(part A): every state move rides the registry's one-way machine
(D-PONG-038) and the roster stays the single truth (D-PONG-052
candidates in, deliberate validation out). The round documents ride the
mod's own storage seam (ModStorage's namespaced collection, R8: a mod
never touches a Mongo collection raw); the registry's own rounds API
replaces it when part D lands.

R6: no Discord, no network - the cog renders, the engine decides.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from botforge.core.services.mod_layout import default_repo_root
from botforge.core.services.mod_storage import ModStorage
from botforge.core.services.tournament_registry import (
    ROSTER_STATE_CANDIDATE,
    ROSTER_STATE_DEPARTED,
    ROSTER_STATE_ENROLLED,
    TOURNAMENT_STATE_CLOSED,
    TOURNAMENT_STATE_CLOSING,
    TOURNAMENT_STATE_DRAFT,
    TOURNAMENT_STATE_RUNNING,
    TournamentStateError,
    build_tournament_registry,
)
from botforge.mods.pong.errors import (
    AlreadyValidated,
    BadScoreFormat,
    CastAlreadyCasted,
    CastNeedsAppointment,
    CastNotFound,
    NoLiveTournament,
    NoPendingResult,
    NoSchedule,
    NotTablePlayer,
    NotTestTournament,
    PreviewEmpty,
    ResultContested,
    RoundAlreadyOpened,
    RoundClosed,
    RoundIncomplete,
    SelfContest,
    SelfValidation,
    StartEmpty,
    TableNotFound,
    TooManyCasts,
)
from botforge.mods.pong.pairing import (
    pair_montante_descendante,
    pair_seed_adjacent,
    pair_semi_blocked,
    project_unplayed_tables,
    seat_departures,
    seat_replacements,
)


def _resolve_move_policy(move_policy: str | None) -> str:
    """Resolve the declared movement policy (classic unless told otherwise).

    The owner's split (pinned 2026-12-11): the NORMAL rule is the
    montante/descendante over the WHOLE chain (every winner climbs
    one table, every loser drops one, across every boundary), the
    default every round; the SEMI-BLOCKED rule seals the boundaries
    (the movement stays inside each 2-table series), the admin's
    explicit choice at the opening.
    """
    if move_policy is None:
        return "classic"
    if move_policy not in ("classic", "semi_blocked"):
        raise ValueError(f"unknown move policy {move_policy!r}")
    return move_policy


def _round_table_names(round_index: int, count: int) -> list[str]:
    """Stamp the round's R{round}-T{n} table names (the owner's direction, 2026-12-11).

    The name replaces the neutral draw of D-PONG-014: the admin reads
    the round and the position straight off the name, and no two
    rounds share a salon name - an archived salon never gets reused,
    the next round always provisions a fresh one. T1 sits at the top
    (the highest level), Tn at the bottom (the owner's direction,
    2026-12-15): the ladder reads top-down like a classic ladder.
    """
    return [f"R{round_index}-T{position + 1}" for position in range(count)]


def _table_player(entry: dict[str, Any]) -> dict[str, Any]:
    """Project one roster entry onto the round document's player shape."""
    profile = dict(entry.get("profile") or {})
    return {
        "discord_id": str(entry.get("discord_id") or ""),
        "display_name": str(entry.get("display_name") or ""),
        "profile_id": str(profile.get("profile_id") or ""),
        "seed": int(entry.get("seed") or 0),
    }


def _preview_player(entry: dict[str, Any]) -> dict[str, Any]:
    """Project one roster entry onto the preview's player shape (with elo)."""
    profile = dict(entry.get("profile") or {})
    return {
        "discord_id": str(entry.get("discord_id") or ""),
        "display_name": str(entry.get("display_name") or ""),
        "current_elo": int(profile.get("current_elo") or 0),
        "max_elo": int(profile.get("max_elo") or 0),
    }


def _declared_settings() -> dict[str, Any]:
    """The mod's declared settings (mod.yaml): the engine's data."""
    repo_root = default_repo_root() or Path.cwd()
    conf = repo_root / "modules" / "mods" / "pong" / "conf" / "mod.yaml"
    data = yaml.safe_load(conf.read_text(encoding="utf-8")) or {}
    return dict(data.get("settings") or {})


def _salon_retention_days() -> int:
    """The declared salon retention (mod.yaml's settings; 7 by default)."""
    return int(_declared_settings().get("salon_retention_days") or 7)


def _declared_timezone() -> str:
    """The declared tournament timezone (mod.yaml's settings; Paris)."""
    return str(_declared_settings().get("timezone") or "Europe/Paris")


def _round_deadline(now: int, *, window: str, timezone: str) -> int:
    """The round's deadline epoch (the window's closing day, 23:59 local).

    wed_tue closes on the Tuesday after the opening (the owner's
    round window), any other window value rides a flat 7 days. The
    closing lands at 23:59 in the declared timezone - the DISPLAY is
    a Discord timestamp (each viewer reads their own clock), the
    stored value is the stable epoch. A round opened on the closing
    day itself keeps a full window: the anchor sits 48 hours past
    the opening before the closing day resolves.
    """
    if window != "wed_tue":
        return now + 7 * 86400
    try:
        tz = ZoneInfo(timezone)
    except Exception:  # noqa: BLE001 - an unknown zone degrades to the flat window
        return now + 7 * 86400
    anchor = datetime.fromtimestamp(now + 2 * 86400, tz)
    days_ahead = (1 - anchor.weekday()) % 7  # Tuesday is weekday() 1
    closing = (anchor + timedelta(days=days_ahead)).replace(
        hour=23, minute=59, second=0, microsecond=0
    )
    return int(closing.timestamp())


_SCORE_RE = re.compile(r"^([0-9]+)-([0-9]+)$")


def _parse_score(score: str, *, bo_format: int) -> tuple[int, int]:
    """Parse an X-Y score against the BO format (RG-RES-1).

    One side sits at the format's win count (BO5: 3) and the two
    sides never play more games than the format allows (BO5: 5).
    """
    match = _SCORE_RE.match(score.strip())
    if match is None:
        raise BadScoreFormat(f"the score {score!r} is not X-Y")
    left = int(match.group(1))
    right = int(match.group(2))
    wins = bo_format // 2 + 1
    if max(left, right) != wins or left + right > bo_format:
        raise BadScoreFormat(f"the score {score!r} does not fit a BO{bo_format}")
    return left, right


CIVS_PER_GAME = 2
CIV_BANS = 5


def civs_for_bo(bo_format: int) -> int:
    """The civ draft's pool size for a match format (the owner's 2026-12-20 rule).

    Every game draws one civ a side (``CIVS_PER_GAME``) and the draft's
    head keeps ``CIV_BANS`` spare civs: BO1=7, BO3=11, BO5=15, BO7=19.
    The setup wizard pins the format and the pool follows - the single
    source of the count (the cog's descriptions and the override door
    read the SAME helper).
    """
    return CIVS_PER_GAME * int(bo_format) + CIV_BANS


def _result_payload(
    document: dict[str, Any], table: dict[str, Any], **flags: Any
) -> dict[str, Any]:
    """Project one table's answer for the cog (plain data, R6)."""
    return {
        "round": int(document.get("round") or 0),
        "round_id": str(document.get("_id") or ""),
        "table": str(table.get("name") or ""),
        "result": dict(table.get("result") or {}),
        "players": list(table.get("players") or ()),
        **flags,
    }


class PongSeasonEngine:
    """One guild's pong engine: the registry machine plus the rounds."""

    TOURNAMENT_TYPE = "pong"

    def __init__(self, *, guild_id: str, database: Any) -> None:
        """Wire the registry and the rounds collection over the database."""
        self._guild_id = str(guild_id)
        self._database = database
        self._registry = build_tournament_registry(guild_id=self._guild_id, database=database)

    async def live_tournament(self) -> dict[str, Any] | None:
        """Return the guild's live pong tournament (None when absent)."""
        for document in await self._registry.live_tournaments():
            if str(document.get("type") or "") == self.TOURNAMENT_TYPE:
                return document
        return None

    async def ensure_tournament(
        self, *, name: str, locale: str, now: int, from_tester: bool = False
    ) -> dict[str, Any]:
        """Return the live tournament, creating and opening it when absent.

        The owner's 2026-12-21 direction: a reconfigure RENAMES - the
        wizard's name (and locale) field lands on the live document
        (the settings panel, the preview and the pins read the fresh
        name right away), the lifecycle never moves.

        The owner's 2026-12-21 incident report adds the ORIGIN: a
        FRESH creation carries ``from_tester`` (the wizard's own door
        - the 🧪 panel births a test tournament, ⚙️ births a prod
        one); a reconfigure never rewrites the flag, the tournament
        keeps the origin it was born with.
        """
        live = await self.live_tournament()
        if live is not None:
            if str(name or "") and (
                str(live.get("name") or "") != str(name)
                or str(live.get("locale") or "") != str(locale)
            ):
                live = await self._registry.rename_tournament(
                    str(live["_id"]), name=str(name), locale=str(locale), now=now
                )
            return live
        document = await self._registry.create_tournament(
            tournament_type=self.TOURNAMENT_TYPE,
            name=name,
            locale=locale,
            now=now,
            from_tester=from_tester,
        )
        published = await self._registry.transition(str(document["_id"]), "publish", now)
        return await self._registry.transition(str(published["_id"]), "open_enrollment", now)

    async def import_roster(
        self, tournament_id: str, *, players: list[dict[str, Any]], now: int
    ) -> dict[str, int]:
        """Bulk-import the roster as candidates (D-PONG-052)."""
        return await self._registry.import_candidates(tournament_id, players=players, now=now)

    async def roster_lookup(self, discord_id: str) -> dict[str, Any] | None:
        """Return the player's live-tournament roster entry (None when unknown).

        The owner's 2026-12-17 direction: the register door recognizes
        the imported roster on the spot - one click, their nickname,
        their seat, no consent form for the players the tournament
        already knows.
        """
        document = await self.live_tournament()
        if document is None:
            return None
        tournament_id = str(document["_id"])
        for state in (ROSTER_STATE_CANDIDATE, ROSTER_STATE_ENROLLED):
            for entry in await self._registry.roster(tournament_id, state=state):
                if str(entry.get("discord_id") or "") == str(discord_id):
                    return dict(entry)
        return None

    async def register_candidate(
        self, discord_id: str, display_name: str, *, now: int, profile: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Register one consenting player as a roster candidate (RG-REG-1).

        The owner's 2026-12-17 direction: the register door joins the
        LIVE tournament - a newcomer lands a CANDIDATE seat the
        organizer's validation enrolls (the bulk import's one-by-one
        sibling, the same registry seams, the same no-downgrade guard).
        A player the roster already knows answers "already"; a started
        tournament answers "locked" (the registry's import guard); no
        live tournament answers "no_tournament" (nothing persists).
        The caller may carry the player's platform-bound aoe2 relic id
        (``profile``): the seat lands its profile, so the enrollment's
        own elo refresh fetches their live level (2026-12-21).
        """
        document = await self.live_tournament()
        if document is None:
            return {"registered": False, "reason": "no_tournament"}
        known = await self.roster_lookup(discord_id)
        if known is not None:
            return {"registered": True, "already": True, "state": str(known.get("state") or "")}
        try:
            await self._registry.import_candidates(
                str(document["_id"]),
                players=[
                    {
                        "discord_id": str(discord_id),
                        "display_name": str(display_name or "") or str(discord_id),
                        "profile": dict(profile or {}),
                    }
                ],
                now=now,
            )
        except TournamentStateError:
            return {"registered": False, "reason": "locked"}
        return {"registered": True, "already": False, "state": ROSTER_STATE_CANDIDATE}

    async def withdraw_candidate(self, discord_id: str, *, now: int) -> dict[str, Any]:
        """Withdraw one candidate's seat (the player's own door, 2026-12-21).

        The owner's 2026-12-21 direction: a CANDIDATE may leave on
        their own - the register door offers the withdrawal beside the
        bare recognition, and a departed seat re-opens in place on the
        next registration (the registry's own re-apply rule, the same
        seam the bulk import rides). A player already ENROLLED may
        leave while the live tournament still enrolls (D-PONG-023,
        amended 2026-12-22: the registration window's own click); once
        it runs they answer "enrolled" (a mid-tournament departure is
        the organizer's arbitration, never the player's own click); no
        live tournament answers "no_tournament", an unknown player
        "unknown" (nothing persists in either case).
        """
        document = await self.live_tournament()
        if document is None:
            return {"withdrawn": False, "reason": "no_tournament"}
        known = await self.roster_lookup(discord_id)
        if known is None:
            return {"withdrawn": False, "reason": "unknown"}
        if str(known.get("state") or "") == ROSTER_STATE_ENROLLED:
            # D-PONG-023, amended 2026-12-22: while the window of
            # registrations stands the enrolled player leaves on
            # their own click - the seat departs exactly like a
            # candidate's; once the tournament runs the departure is
            # the organizer's arbitration again
            if str(document.get("state") or "") != "enrolling":
                return {"withdrawn": False, "reason": "enrolled"}
        await self._registry.depart(str(document["_id"]), discord_id, now)
        return {"withdrawn": True, "state": ROSTER_STATE_DEPARTED}

    async def depart_seat(self, discord_id: str, *, now: int) -> dict[str, Any]:
        """Depart one live seat (the owner's 2026-12-28 direction).

        The mid-tournament changes ride ONE door: the player's own
        exit, the admin's forced departure and the Discord-leave sweep
        all land here. An ENROLLED seat departs on the registry at
        once - the CURRENT round keeps them seated (their table's
        result still counts, the admin's override settles an unplayed
        one) and the NEXT pairing turns the seat into a forfait ghost
        until a replacement steps in; a CANDIDATE seat simply cancels
        its registration. No live tournament answers
        ``no_tournament``, an unknown player ``unknown`` (nothing
        persists in either case), a seat in any other state
        ``state`` - the registry's own machine guards the move.
        """
        document = await self.live_tournament()
        if document is None:
            return {"departed": False, "reason": "no_tournament"}
        known = await self.roster_lookup(discord_id)
        if known is None:
            return {"departed": False, "reason": "unknown"}
        state = str(known.get("state") or "")
        if state not in (ROSTER_STATE_CANDIDATE, ROSTER_STATE_ENROLLED):
            return {"departed": False, "reason": "state"}
        try:
            await self._registry.depart(str(document["_id"]), discord_id, now)
        except TournamentStateError:
            return {"departed": False, "reason": "state"}
        return {
            "departed": True,
            "state": state,
            "running": str(document.get("state") or "") == "running",
        }

    async def sweep_roster(self) -> list[dict[str, Any]]:
        """The live tournament's seated roster for the Discord-leave sweep.

        The owner's 2026-12-28 direction: the preview and the opening
        sweep the seats first - every ENROLLED player and every
        CANDIDATE whose Discord member is gone departs on the spot
        (the engine's own door above). The read carries each seat's
        id, display name and state; the COG owns the guild lookup
        (the engine never sees Discord, R6).
        """
        document = await self.live_tournament()
        if document is None:
            return []
        tournament_id = str(document["_id"])
        seats: list[dict[str, Any]] = []
        for state in (ROSTER_STATE_CANDIDATE, ROSTER_STATE_ENROLLED):
            for entry in await self._registry.roster(tournament_id, state=state):
                seats.append(
                    {
                        "discord_id": str(entry.get("discord_id") or ""),
                        "display_name": str(entry.get("display_name") or ""),
                        "state": state,
                    }
                )
        return seats

    async def validate_candidates(self, tournament_id: str, *, now: int) -> dict[str, int]:
        """Enroll every candidate: the admin's deliberate validation."""
        candidates = await self._registry.roster(tournament_id, state=ROSTER_STATE_CANDIDATE)
        for entry in candidates:
            await self._registry.enroll(tournament_id, str(entry["discord_id"]), now)
        participants = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        return {"enrolled": len(candidates), "participants": len(participants)}

    async def start(self, tournament_id: str, *, now: int) -> dict[str, Any]:
        """Start the tournament: the registrations close, the roster freezes.

        The owner's 2026-12-23 incident report: the prod panel holds no
        validate door, so the register button's candidate seats stayed
        candidates and the freeze answered ZERO players (the round door
        then refused every opening). The start IS the enrollment's
        close now: every CANDIDATE seat enrolls at the freeze (the
        waitlisted and the departed stay out), a roster that would
        freeze empty refuses (the typed door - the enrollment stands)
        and the registry then refreshes and seeds the frozen seats.
        """
        for entry in await self._registry.roster(tournament_id, state=ROSTER_STATE_CANDIDATE):
            await self._registry.enroll(tournament_id, str(entry["discord_id"]), now)
        if not await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED):
            raise StartEmpty(f"tournament {tournament_id!r} holds no seat to freeze")
        document = await self._registry.transition(tournament_id, "start", now)
        roster = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        return {"tournament": document, "roster": roster}

    async def reopen_enrollment(self, tournament_id: str, *, now: int) -> dict[str, Any]:
        """Reopen the registrations of a started tournament (no round yet).

        The owner's 2026-12-23 direction: a tournament that started by
        mistake - or froze a roster the organizer wants back - walks
        home to the enrollment as long as NO round ever opened (a
        round document is the point of no return). The seats keep
        their states (the enrolled stay enrolled, the candidates
        candidates), the registry stamps the move and every
        enrollment door reads the enrollment again: the register
        button, the withdraw window, the validate arm, the imports.
        """
        document = await self._registry.get_tournament(tournament_id)
        if document is None:
            raise ValueError(f"unknown tournament {tournament_id!r}")
        if await self._load_rounds(tournament_id):
            raise RoundAlreadyOpened(f"tournament {tournament_id!r} already opened a round")
        document = await self._registry.transition(tournament_id, "reopen_enrollment", now)
        return {"tournament": document}

    async def open_round(
        self,
        tournament_id: str,
        *,
        now: int,
        move_policy: str | None = None,
        deadline: int | None = None,
    ) -> dict[str, Any]:
        """Open the next round: the R{round}-T{n} tables, presets, the round's pairing.

        Round 1 pairs the roster seed-adjacently (the level spread,
        the highest level first - T1 reads at the top). EVERY later
        round walks a movement off the previous one
        (D-PONG-013's ladder): the previous round must be complete -
        every table validated, the admin's forced scores count - else
        the typed RoundIncomplete door refuses; the movement rides
        the declared policy (classic - the montante/descendante over
        the whole chain, the default - or semi_blocked, the sealed
        2-table series; pairing.py carries both rules and pins each
        player's move on the document for the audit). The deadline:
        the organizer's opening modal hands a custom epoch (a Discord
        timestamp pasted at the door, the owner's 2026-12-15
        direction); None keeps the declared window's computed close.
        """
        document = await self._registry.get_tournament(tournament_id)
        if document is None:
            raise ValueError(f"unknown tournament {tournament_id!r}")
        state = str(document.get("state") or "")
        if state != "running":
            raise TournamentStateError(
                f"tournament {tournament_id!r} is {state!r} - start it before opening a round"
            )
        roster = await self._registry.roster(tournament_id, state=ROSTER_STATE_ENROLLED)
        if not roster:
            raise ValueError(f"tournament {tournament_id!r} has no enrolled player")
        # the EFFECTIVE settings (the owner's 2026-12-20 direction): the
        # setup wizard's pin layers over the declaration - the round
        # rides the organizer's format (BO, presets, timezone), never
        # the yaml's standing values alone
        settings = dict(await self.effective_settings())
        rounds = await self._load_rounds(tournament_id)
        round_index = max((int(item.get("round") or 0) for item in rounds), default=0) + 1
        previous = next(
            (item for item in rounds if int(item.get("round") or 0) == round_index - 1), None
        )
        if previous is None:
            policy = "seed_adjacent"
            pairs, waitlist = pair_seed_adjacent(roster)
        else:
            policy = _resolve_move_policy(move_policy)
            pairs, waitlist = self._movement(previous, policy)
            # the owner's 2026-12-28 direction: a seat that left the
            # enrolled roster (the player's own exit, the admin's
            # forced departure, the Discord-leave sweep) never punches
            # a hole in the ladder - the movement first walks the
            # previous round as it stands, the departed seats then
            # turn FORFEIT ghosts and the waitlist's head steps into
            # the top ghost (the +-50 seed window takes the seat
            # itself, anything wider inserts at the seed's table
            # average and shifts the chain one place toward the ghost)
            enrolled_ids = {str(entry.get("discord_id") or "") for entry in roster}
            pairs, waitlist = seat_departures(pairs, waitlist, enrolled_ids)
            pairs, waitlist = seat_replacements(pairs, waitlist)
        names = _round_table_names(round_index, len(pairs))

        def _round_players(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
            """Project the pairs onto the document (fresh or moved players)."""
            if previous is None:
                return [_table_player(entry) for entry in entries]
            return [dict(entry) for entry in entries]  # already the document's shape

        round_document = {
            "_id": f"{tournament_id}:round:{round_index}",
            "tournament_id": tournament_id,
            "tournament_name": str(document.get("name") or ""),
            "tournament_locale": str(document.get("locale") or "en"),
            "round": round_index,
            "move_policy": policy,
            "bo_format": int(settings.get("bo_format") or 5),
            "round_window": str(settings.get("round_window") or "wed_tue"),
            "deadline": int(deadline)
            if deadline
            else _round_deadline(
                now,
                window=str(settings.get("round_window") or "wed_tue"),
                timezone=str(settings.get("timezone") or _declared_timezone()),
            ),
            "civs_remaining": int(settings.get("civs_remaining") or 0),
            "map_pool_preset": str(settings.get("draft_map_preset") or ""),
            "civ_draft_base_preset": settings.get("civ_draft_base_preset"),
            "civ_draft_pool_additions": settings.get("civ_draft_pool_additions"),
            "tables": [
                {
                    "index": index,
                    "name": names[index],
                    "channel_id": "",
                    "players": _round_players(pair),
                }
                for index, pair in enumerate(pairs)
            ],
            "waitlist": _round_players(waitlist),
            "created_at": now,
        }
        # a table seating a ghost carries its match PRE-SETTLED: the
        # opponent's 3-0 win lands validated on the document (the
        # round never waits on an empty seat) and the ghost descends
        # the ladder like any loser until a replacement arrives (the
        # owner's 2026-12-28 direction - a table of two ghosts hands
        # the walkover to the seat that reads first, so the ladder
        # keeps walking)
        for table in round_document["tables"]:
            players = list(table.get("players") or ())
            if not any(player.get("ghost") for player in players):
                continue
            alive = next(
                (player for player in players if not player.get("ghost")),
                players[0] if players else {},
            )
            table["result"] = {
                "score": "3-0" if players and alive is players[0] else "0-3",
                "reporter": "",
                "status": "validated",
                "winner": str(alive.get("discord_id") or ""),
                "submitted_at": now,
                "validated_at": now,
                "validator": "forfeit",
                "contested_at": None,
                "contested_by": "",
                "forfeit": True,
            }
        await self._save_round(round_document)
        return round_document

    def _movement(
        self, previous: dict[str, Any], policy: str
    ) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
        """Pair the next round off the previous one (the typed door).

        The pure rules ride pairing.py - classic walks the whole
        chain, semi_blocked seals the 2-table series; an unsettled
        table raises ValueError there and this door converts it to
        the typed RoundIncomplete so the cog renders the i18n line.
        """
        rule = pair_montante_descendante if policy == "classic" else pair_semi_blocked
        try:
            return rule(
                list(previous.get("tables") or ()), list(previous.get("waitlist") or ())
            )
        except ValueError as exc:
            raise RoundIncomplete(str(exc)) from exc

    async def record_channels(self, round_id: str, mapping: dict[str, str]) -> dict[str, Any] | None:
        """Persist the provisioned table channel ids onto the round document."""
        document = await self._load_round(round_id)
        if document is None:
            return None
        for table in document.get("tables") or ():
            channel_id = str(mapping.get(str(table.get("name") or "")) or "")
            if channel_id:
                table["channel_id"] = channel_id
        await self._save_round(document)
        return document

    # --- the table results (D-PONG-032/033, RG-RES) ------------------------

    async def _table_by_channel(
        self, channel_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Resolve the guild's live round and table riding one salon.

        The table salons are generated per round and the round
        document remembers every channel id (record_channels): the
        salon IS the table's address. The search stays scoped to
        this guild's tournaments (the engine is per-guild); when
        a salon rides several rounds, the latest round wins.
        """
        prefix = f"tournament:{self._guild_id}:"
        best: tuple[dict[str, Any], dict[str, Any]] | None = None
        best_round = -1
        for document in await self._all_rounds():
            if not str(document.get("tournament_id") or "").startswith(prefix):
                continue
            for table in document.get("tables") or ():
                if str(table.get("channel_id") or "") == str(channel_id):
                    if int(document.get("round") or 0) > best_round:
                        best = (document, table)
                        best_round = int(document.get("round") or 0)
        if best is None:
            raise TableNotFound(f"no live table rides the channel {channel_id!r}")
        return best

    async def submit_table_result(
        self, *, channel_id: str, reporter_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Record one table's declared score (RG-RES-1, D-PONG-032).

        The declarer must be one of the table's two players and the
        score must fit the BO format. A fresh declaration replaces
        a PENDING result (each declaration faces its own validation,
        RG-RES-2); a VALIDATED one refuses the change (the admin's
        edit - the forced score - settles any change, RG-RES-2).
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        players = list(table.get("players") or ())
        ids = {str(player.get("discord_id") or "") for player in players}
        if str(reporter_id) not in ids:
            raise NotTablePlayer(f"{reporter_id!r} is not one of the table's players")
        existing = dict(table.get("result") or {})
        if str(existing.get("status") or "") == "validated":
            raise AlreadyValidated("the table's result is already validated")
        left, right = _parse_score(score, bo_format=int(document.get("bo_format") or 5))
        winner = str((players[0] if left > right else players[1]).get("discord_id") or "")
        table["result"] = {
            "score": f"{left}-{right}",
            "reporter": str(reporter_id),
            "status": "pending",
            "winner": winner,
            "submitted_at": now,
            "validated_at": None,
            "validator": "",
            "contested_at": None,
            "contested_by": "",
        }
        await self._save_round(document)
        return _result_payload(document, table)

    async def validate_table_result(
        self, *, channel_id: str, validator_id: str, now: int
    ) -> dict[str, Any]:
        """Validate the pending result (RG-RES-2, D-PONG-033).

        The validator is the table's OTHER player - never the
        declarer (RG-RES-2's second player); a contested result
        waits for the admin; re-validating a validated result
        changes nothing (idempotent, RG-RES-3) and answers with
        the flag instead.
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        ids = {str(player.get("discord_id") or "") for player in table.get("players") or ()}
        if str(validator_id) not in ids:
            raise NotTablePlayer(f"{validator_id!r} is not one of the table's players")
        existing = dict(table.get("result") or {})
        status = str(existing.get("status") or "")
        if not existing:
            raise NoPendingResult("the table declares no result")
        if status == "validated":
            return _result_payload(document, table, already_validated=True)
        if status == "contested":
            raise ResultContested("the result is contested - an admin settles it")
        if str(existing.get("reporter") or "") == str(validator_id):
            raise SelfValidation("the declaring player cannot validate their own result")
        table["result"] = {
            **existing,
            "status": "validated",
            "validated_at": now,
            "validator": str(validator_id),
        }
        await self._save_round(document)
        # the EVENT retires its cast, not the match (the owner's
        # 2026-12-24 evening direction): a played match may still be
        # casted after the fact, the validation touches no record
        return _result_payload(document, table)

    async def contest_table_result(
        self, *, channel_id: str, contestant_id: str, now: int
    ) -> dict[str, Any]:
        """Contest the pending result (RG-RES-2): an admin settles.

        The contestant is one of the table's two players; a
        contested result stays pending until the admin arbitration
        rides in. Contesting twice changes nothing (idempotent,
        RG-RES-3).
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        ids = {str(player.get("discord_id") or "") for player in table.get("players") or ()}
        if str(contestant_id) not in ids:
            raise NotTablePlayer(f"{contestant_id!r} is not one of the table's players")
        existing = dict(table.get("result") or {})
        status = str(existing.get("status") or "")
        if not existing:
            raise NoPendingResult("the table declares no result")
        if status == "validated":
            raise AlreadyValidated("the table's result is already validated")
        if str(existing.get("reporter") or "") == str(contestant_id):
            raise SelfContest("the declaring player re-declares instead of contesting")
        if status == "contested":
            return _result_payload(document, table, already_contested=True)
        table["result"] = {
            **existing,
            "status": "contested",
            "contested_at": now,
            "contested_by": str(contestant_id),
        }
        await self._save_round(document)
        return _result_payload(document, table)

    async def live_roster(self) -> list[dict[str, Any]]:
        """The live tournament's enrolled roster ([] when none rides)."""
        document = await self.live_tournament()
        if document is None:
            return []
        return await self._registry.roster(str(document["_id"]), state=ROSTER_STATE_ENROLLED)

    async def phase_roster(self) -> list[dict[str, Any]]:
        """The roster the CURRENT phase acts on (the refresh's fetch list).

        The owner's 2026-12-21 direction: the elo refresh runs DURING
        the registrations too - while the tournament enrolls the door
        carries the CANDIDATES (the level the inscriptions hold before
        the freeze); once it runs, the enrolled participants. [] when
        no live tournament rides.
        """
        document = await self.live_tournament()
        if document is None:
            return []
        state = str(document.get("state") or "")
        roster_state = (
            ROSTER_STATE_ENROLLED if state == TOURNAMENT_STATE_RUNNING else ROSTER_STATE_CANDIDATE
        )
        return await self._registry.roster(str(document["_id"]), state=roster_state)

    async def update_roster_elo(
        self, ratings: list[dict[str, Any]], *, now: int
    ) -> dict[str, Any]:
        """Re-ratchet the roster's ratings from a live provider snapshot.

        The cog fetched the snapshot through the stats seam (the live
        rm-1v1 elo per profile, R7: no network in the engine); the
        registry ratchets the hidden ratings and reseeds the roster
        (D-PONG-007/013), and the reply carries the projected roster
        for the ephemeral confirmation. The owner's 2026-12-21
        direction: the refresh runs DURING the registrations too - the
        ratchet and the reseed ride the phase's own roster (the
        candidates while enrolling, the enrolled participants once it
        runs), so the organizer seeds the levels BEFORE freezing them.
        A pair carrying a ``profile_id`` (the platform-bound aoe2
        relic id, resolved by the door when the seat is bare) rides
        verbatim: the registry lands the binding on the seat's
        profile, so the intros and the NEXT refresh read it there.
        """
        document = await self.live_tournament()
        if document is None:
            raise NoLiveTournament("no live tournament rides the guild")
        tournament_id = str(document["_id"])
        state = str(document.get("state") or "")
        roster_state = (
            ROSTER_STATE_ENROLLED if state == TOURNAMENT_STATE_RUNNING else ROSTER_STATE_CANDIDATE
        )
        counts = await self._registry.refresh_roster_elo(
            tournament_id, ratings=ratings, now=now, state=roster_state
        )
        roster = await self._registry.roster(tournament_id, state=roster_state)
        await self._sync_round_names(tournament_id, roster)
        return {
            "tournament": str(document.get("name") or ""),
            **counts,
            "roster": [
                {
                    "discord_id": str(entry.get("discord_id") or ""),
                    "display_name": str(entry.get("display_name") or ""),
                    "current_elo": int((entry.get("profile") or {}).get("current_elo") or 0),
                    "max_elo": int((entry.get("profile") or {}).get("max_elo") or 0),
                    "seed": int(entry.get("seed") or 0),
                }
                for entry in roster
            ],
        }

    async def _sync_round_names(
        self, tournament_id: str, roster: list[dict[str, Any]]
    ) -> None:
        """Fold the roster's display names into the round documents.

        The tables' players carry a display_name snapshot at the
        opening; the live alias refresh renames the roster entries
        (the owner's 2026-12-15 direction: the panels read the current
        in-game name) - the already-published round documents follow so
        the modals, the boards and the recap read the fresh names too.
        """
        names = {
            str(entry.get("discord_id") or ""): str(entry.get("display_name") or "")
            for entry in roster
            if str(entry.get("display_name") or "")
        }
        if not names:
            return
        for document in await self._load_rounds(tournament_id):
            changed = False
            for table in document.get("tables") or ():
                for player in table.get("players") or ():
                    fresh = names.get(str(player.get("discord_id") or ""))
                    if fresh and fresh != str(player.get("display_name") or ""):
                        player["display_name"] = fresh
                        changed = True
            if changed:
                await self._save_round(document)

    async def record_cast(self, cast: dict[str, Any], *, now: int) -> dict[str, Any]:
        """Store one caster's scheduled event (the caster panel's door).

        A caster holds at most TWO live casts (the owner's 2026-12-15
        direction): the guard counts the guild's active records before
        the write. The cast must ride a SCHEDULED match (the owner's
        2026-12-24 direction): the record refuses a table whose
        appointment carries no BOTH-players signature - a bare proposal
        resets anytime, the confirmed plan is the match a cast may
        cover. SEVERAL casters may cover the SAME match (the owner's
        2026-12-24 direction): the record keys on the Discord event
        AND the caster, the panel's edits and cancels address the
        caster's own record - the caster's own repeat on the event is
        the typed CastAlreadyCasted. The EVENT retires its cast, not
        the match (the owner's 2026-12-24 evening direction): a match
        may be played and casted after the fact, and the read sweeps
        the ended events first so the cap counts only the records
        whose event still lives.
        """
        caster_id = str(cast.get("caster_id") or "")
        event_id = str(cast.get("event_id") or "")
        if not caster_id or not event_id:
            raise ValueError("cast without caster_id or event_id")
        # the appointment gate reads the LIVE round document (the
        # salon IS the table's address): the cog's filtered pick read
        # the same truth one interaction earlier, this catches the
        # plan that left between the pick and the submit
        _, cast_table = await self._table_by_channel(str(cast.get("channel_id") or ""))
        schedule = dict(cast_table.get("schedule") or {})
        if not schedule.get("confirmed_by"):
            raise CastNeedsAppointment(
                f"the table {cast.get('table_name')!r} carries no confirmed appointment"
            )
        live = 0
        for item in await self.list_casts(now=now):
            if str(item.get("status") or "") != "active":
                continue
            if str(item.get("caster_id") or "") != caster_id:
                continue
            if str(item.get("event_id") or "") == event_id:
                raise CastAlreadyCasted(
                    f"the caster {caster_id!r} already covers the event {event_id!r}"
                )
            live += 1
        if live >= 2:
            raise TooManyCasts(f"caster {caster_id!r} already holds two live casts")
        document = {
            **cast,
            "_id": f"{self._guild_id}:{event_id}:{caster_id}",
            "guild_id": self._guild_id,
            "caster_id": caster_id,
            "event_id": event_id,
            "status": "active",
            "created_at": int(now),
        }
        await self._casts().replace_one({"_id": document["_id"]}, document, upsert=True)
        return document

    async def list_casts(self, *, now: int = 0) -> list[dict[str, Any]]:
        """Every cast record of this guild (the panel's and the guards' read).

        A positive ``now`` sweeps first (the owner's 2026-12-24
        evening direction): the EVENT retires its cast, not the match
        - the records whose event ended leave the live board before
        the read answers, so the panel and the doors never list a
        cast whose stream is over.
        """
        if now > 0:
            await self._sweep_casts(now=now)
        cursor = self._casts().find({"guild_id": self._guild_id})
        return [dict(item) async for item in cursor]

    def _scheduled_tables(self, round_document: dict[str, Any]) -> list[dict[str, Any]]:
        """The round's SCHEDULED tables (the cast doors' shared filter).

        The appointment's pair of signatures stays the only gate (the
        owner's 2026-12-24 evening directions), the provisioned
        channel stays the table's address; each entry carries its
        round so a retro-cast reads the round it rides.
        """
        tables: list[dict[str, Any]] = []
        for table in round_document.get("tables") or ():
            schedule = dict(table.get("schedule") or {})
            if not schedule.get("confirmed_by"):
                continue
            if not str(table.get("channel_id") or ""):
                continue
            tables.append(
                {
                    **dict(table),
                    "round_id": str(round_document.get("_id") or ""),
                    "round": int(round_document.get("round") or 0),
                }
            )
        return tables

    async def castable_rounds(self) -> list[dict[str, Any]]:
        """The rounds that carry a castable table (the round door's read).

        The owner's 2026-12-24 evening follow-up rides here: a WIDE
        tournament overflows Discord's twenty-five-option cap, the
        intermediate round pick keeps every round reachable - the
        latest round reads first and the count tells the caster what
        waits behind each door; the rounds without a SCHEDULED table
        stay off the list, and the cog caps the round list at the
        same twenty-five options.
        """
        document = await self.live_tournament()
        if document is None:
            return []
        rounds = sorted(
            await self._load_rounds(str(document["_id"])),
            key=lambda item: int(item.get("round") or 0),
            reverse=True,
        )
        entries: list[dict[str, Any]] = []
        for round_document in rounds:
            tables = self._scheduled_tables(round_document)
            if not tables:
                continue
            entries.append(
                {
                    "round_id": str(round_document.get("_id") or ""),
                    "round": int(round_document.get("round") or 0),
                    "castable": len(tables),
                }
            )
        return entries

    async def castable_tables(self, *, round_id: str = "") -> list[dict[str, Any]]:
        """Every SCHEDULED table of the live tournament's rounds (the doors' read).

        The owner's 2026-12-24 evening directions ride here: a cast
        may cover a PREVIOUS round's match (the round closed, the
        appointment stands - the retro-cast), and a SETTLED match
        boards too (the match may be played and casted after the
        fact) - the appointment's pair of signatures stays the only
        gate, the provisioned channel stays the table's address. The
        latest round reads first (the natural pick), the older rounds
        follow; a non-empty ``round_id`` narrows the read to that
        round alone (the intermediate pick hands it over), and the
        cog pages the picker past Discord's twenty-five options.
        """
        document = await self.live_tournament()
        if document is None:
            return []
        rounds = sorted(
            await self._load_rounds(str(document["_id"])),
            key=lambda item: int(item.get("round") or 0),
            reverse=True,
        )
        tables: list[dict[str, Any]] = []
        for round_document in rounds:
            if round_id and str(round_document.get("_id") or "") != round_id:
                continue
            tables.extend(self._scheduled_tables(round_document))
        return tables

    async def update_cast(
        self, event_id: str, caster_id: str, patch: dict[str, Any], *, now: int
    ) -> dict[str, Any]:
        """Merge one patch into the addressed cast record (the edits).

        The record's address is the event AND the caster (the owner's
        2026-12-24 direction): several casters may cover one match,
        the panel's edits address the caster's own record. The lookup
        rides the query fields, so the pre-multi-caster records (keyed
        on the event alone) stay addressable too.
        """
        document = await self._casts().find_one(
            {
                "guild_id": self._guild_id,
                "event_id": str(event_id),
                "caster_id": str(caster_id),
            }
        )
        if document is None:
            raise CastNotFound(f"no cast of {caster_id!r} rides the event {event_id!r}")
        merged = {
            **document,
            **{key: value for key, value in patch.items() if key != "_id"},
            "updated_at": int(now),
        }
        await self._casts().replace_one({"_id": document["_id"]}, merged)
        return merged

    async def cancel_cast(self, event_id: str, caster_id: str, *, now: int) -> dict[str, Any]:
        """Mark the addressed cast cancelled (the Discord event left first)."""
        return await self.update_cast(event_id, caster_id, {"status": "cancelled"}, now=now)

    async def _sweep_casts(self, *, now: int) -> list[dict[str, Any]]:
        """Retire the casts whose event ended (the owner's 2026-12-24
        evening direction).

        The EVENT retires its cast, not the match: a match may be
        played and casted after the fact, so the validation, the
        forced score and the round's close never touch the records -
        the event's own end (the stored ``end`` epoch) is the only
        retirement clock. The sweep reads and writes record by record
        (the storage seam stays the equality-only queries): the
        retired records answer for the logs and the tests.
        """
        retired: list[dict[str, Any]] = []
        cursor = self._casts().find({"guild_id": self._guild_id, "status": "active"})
        for item in [dict(record) async for record in cursor]:
            if int(item.get("end") or 0) > int(now):
                continue
            record = {**item, "status": "done", "done_at": int(now)}
            await self._casts().replace_one({"_id": record["_id"]}, record)
            retired.append(record)
        return retired

    async def _cancel_table_casts(
        self, *, channel_id: str, now: int
    ) -> list[dict[str, Any]]:
        """Cancel the table's active casts (the moved appointment's flow).

        The owner's 2026-12-24 evening direction: the match's
        appointment moved (or left) under the cast's feet - the cast
        rides a plan that no longer stands, so the records cancel
        (the caster's slots free for a fresh plan), and the answer
        carries them so the cog deletes their Discord events and
        warns each caster. The ``schedule_moved`` reason tells the
        cog's reads these cancellations apart from the caster's own
        manual ones.
        """
        cancelled: list[dict[str, Any]] = []
        cursor = self._casts().find(
            {"guild_id": self._guild_id, "channel_id": str(channel_id), "status": "active"}
        )
        for item in [dict(record) async for record in cursor]:
            record = {
                **item,
                "status": "cancelled",
                "cancelled_at": int(now),
                "cancelled_reason": "schedule_moved",
            }
            await self._casts().replace_one({"_id": record["_id"]}, record)
            cancelled.append(record)
        return cancelled

    async def pairing_preview(self, *, move_policy: str | None = None) -> dict[str, Any]:
        """Project the next round's draw WITHOUT persisting it (D-PONG-013).

        The admin checks the draw before the round actually opens:
        round 1 projects the SAME seed-adjacent pairing as open_round
        (the highest level first - T1 reads at the top); EVERY later
        round projects the declared movement off the previous round
        (the same door as the real opening, with one projection-only
        mercy - an UNPLAYED table seats its outcome as placeholders,
        "winner R4-T3" and "loser R4-T3", instead of refusing; the
        real opening still refuses with RoundIncomplete;
        classic - the whole-chain montante/descendante, the default -
        or semi_blocked), each player carrying their ``move`` and
        ``moved_from`` so the admin reads the ups and downs. The names
        carry the same R{round}-T{n} pattern the next opening would
        stamp - nothing lands in storage until the real opening.

        The owner's 2026-12-21 direction: the preview runs DURING the
        registrations too - while the tournament enrolls the projection
        rides the CANDIDATES (the draw the current sign-ups would make,
        still the round-1 seed-adjacent pairing), so the organizer
        reads the shape the inscriptions carry before freezing them.
        """
        document = await self.live_tournament()
        if document is None:
            raise NoLiveTournament("no live tournament rides the guild")
        state = str(document.get("state") or "")
        if state not in ("running", "enrolling"):
            raise TournamentStateError(
                f"tournament {document['_id']!r} is {state!r} - start it before previewing a round"
            )
        tournament_id = str(document["_id"])
        # the enrollment's own roster: the registered candidates while
        # the inscriptions stand, the enrolled participants once it runs
        roster = await self._registry.roster(
            tournament_id,
            state=ROSTER_STATE_ENROLLED if state == "running" else ROSTER_STATE_CANDIDATE,
        )
        if not roster:
            raise PreviewEmpty(
                f"tournament {tournament_id!r} has no registered player yet"
            )
        rounds = await self._load_rounds(tournament_id)
        round_index = max((int(item.get("round") or 0) for item in rounds), default=0) + 1
        previous = next(
            (item for item in rounds if int(item.get("round") or 0) == round_index - 1), None
        )
        if previous is None:
            policy = "seed_adjacent"
            pairs, waitlist = pair_seed_adjacent(roster)
        else:
            policy = _resolve_move_policy(move_policy)
            # the owner's 2026-12-27 evening direction: an UNPLAYED
            # table no longer blocks the projection - the preview
            # seats its outcome as placeholders ("winner R4-T3",
            # "loser R4-T3") at the very seats the movement would
            # give them; the REAL opening keeps the typed refusal
            # (nothing seats for real until every table settles)
            pairs, waitlist = self._movement(
                {
                    **previous,
                    "tables": project_unplayed_tables(list(previous.get("tables") or ())),
                },
                policy,
            )
            # the owner's 2026-12-28 direction: the projection reads the
            # mid-tournament changes exactly like the real opening - the
            # departed seats turn forfait ghosts, the waitlist's head
            # steps into the top ghost, the ghosts keep their honest
            # name for the admin's read (nothing lands in storage)
            enrolled_ids = {str(entry.get("discord_id") or "") for entry in roster}
            pairs, waitlist = seat_departures(pairs, waitlist, enrolled_ids)
            pairs, waitlist = seat_replacements(pairs, waitlist)
        names = _round_table_names(round_index, len(pairs))

        def _project(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
            """Project the pairs onto the preview (elo joined when known)."""
            if previous is None:
                return [_preview_player(entry) for entry in entries]
            by_id = {str(entry.get("discord_id") or ""): entry for entry in roster}
            projected: list[dict[str, Any]] = []
            for entry in entries:
                known = by_id.get(str(entry.get("discord_id") or ""))
                base = _preview_player(known) if known is not None else {
                    "discord_id": str(entry.get("discord_id") or ""),
                    "display_name": str(entry.get("display_name") or ""),
                    "current_elo": 0,
                    "max_elo": 0,
                    "placeholder": str(entry.get("placeholder") or ""),
                    "ghost": bool(entry.get("ghost")),
                }
                projected.append(
                    {
                        **base,
                        "move": str(entry.get("move") or ""),
                        "moved_from": str(entry.get("moved_from") or ""),
                    }
                )
            return projected

        return {
            "tournament": str(document.get("name") or ""),
            "round": round_index,
            "move_policy": policy,
            "tables": [
                {
                    "index": index,
                    "name": names[index],
                    "players": _project(pair),
                }
                for index, pair in enumerate(pairs)
            ],
            "waitlist": _project(waitlist),
        }

    async def civ_draft_base_preset(self) -> str:
        """The effective civ-draft base preset URL ("" when unset).

        D-PONG-009: the test draw and the per-table civ drafts read
        the SAME base (mod.yaml's declared setting) - or the setup
        wizard's pin when the organizer overrode it (the settings
        override, the owner's 2026-12-20 direction): the test draw
        always previews what the tables will actually draft. The
        ext_aoe2cm adapter draws the pools, the engine hands the data.
        """
        return str((await self.effective_settings()).get("civ_draft_base_preset") or "")

    def civ_draft_pool_additions(self) -> list[str]:
        """The declared civ-draft pool additions (mod.yaml's settings; []).

        D-PONG-009: the base preset carries the draft's FORMAT, the
        pool rides the data - the declared additions extend the base
        mask so the drafts cover every civ playable without the
        Chronicles mod; the six Chronicles-only civs (Achaemenids,
        Athenians, Spartans, Macedonians, Thracians, Puru) stay out -
        they only play with the Chronicles mod, never on the 1v1
        ladder - and the removed Indians stays out (its free rework
        Hindustanis carries the slot); the ext_aoe2cm adapter unions
        the mask with these names before it draws.
        """
        declared = _declared_settings().get("civ_draft_pool_additions")
        if not isinstance(declared, list):
            return []
        return [str(item) for item in declared if str(item)]

    async def peek_table(self, *, channel_id: str) -> dict[str, Any]:
        """The table riding one salon (the score modal's context).

        The salon IS the table's address (record_channels): the cog
        peeks the two players' names before the score modal opens,
        so the declaration reads left-to-right (X = the first named
        player, D-PONG-032); the schedule door reads the standing
        appointment here too (the proposal, its author, its
        confirmation).
        """
        document, table = await self._table_by_channel(channel_id)
        return _result_payload(document, table, schedule=dict(table.get("schedule") or {}))

    async def set_table_schedule(
        self, *, channel_id: str, player_id: str, at: int, now: int
    ) -> dict[str, Any]:
        """Pin the table's proposed meeting (the schedule button's door).

        Either player may set or REPLACE the plan (the two players
        agree off-band - hammertime hands them the Discord timestamp,
        the cog parses it, the engine stores the stable epoch); the
        proposal rides UNCONFIRMED (the owner's 2026-12-23 direction:
        a plan boards only once BOTH players sign it) - a fresh
        proposal resets any standing confirmation, the OTHER player
        signs it through the confirm door; the plan rides the round
        document so the planning board and the settings panel read it
        straight. A MOVED plan cancels the table's casts (the owner's
        2026-12-24 evening direction): a cast rides the appointment
        it was planned on - the epoch moved, the records cancel and
        the answer carries them so the cog deletes their events and
        warns each caster. A closed round refuses (the tables play no
        more), a stranger refuses too.
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        ids = {str(player.get("discord_id") or "") for player in table.get("players") or ()}
        if str(player_id) not in ids:
            raise NotTablePlayer(f"{player_id!r} is not one of the table's players")
        standing = dict(table.get("schedule") or {})
        table["schedule"] = {
            "at": int(at),
            "by": str(player_id),
            "set_at": now,
            "confirmed_by": None,
            "confirmed_at": None,
        }
        await self._save_round(document)
        # the plan MOVED under the casts' feet: the epoch differs, the
        # casts ride a plan that no longer stands - they cancel, the
        # payload hands them to the cog (the events leave, the
        # casters read the warning). A re-proposal at the SAME epoch
        # keeps them: the event still matches the plan
        cancelled_casts: list[dict[str, Any]] = []
        if standing and int(standing.get("at") or 0) != int(at):
            cancelled_casts = await self._cancel_table_casts(channel_id=channel_id, now=now)
        return _result_payload(
            document, table, scheduled_at=int(at), cancelled_casts=cancelled_casts
        )

    async def confirm_table_schedule(
        self, *, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Sign the table's proposal (the OTHER player's validation).

        The owner's 2026-12-23 direction: a proposed plan boards ONLY
        once BOTH players sign it - the proposer pins the epoch, the
        OTHER player confirms it (each reads the Discord timestamp in
        their own clock), and the planning board follows the pair. The
        proposer cannot sign their own proposal (the typed door), a
        second signature refuses (the pair already stands), a plan
        that left refuses (nothing waits), and a closed round settles
        at the admin's door as everywhere.
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        ids = {str(player.get("discord_id") or "") for player in table.get("players") or ()}
        if str(player_id) not in ids:
            raise NotTablePlayer(f"{player_id!r} is not one of the table's players")
        schedule = dict(table.get("schedule") or {})
        if not schedule:
            raise NoSchedule("the table declares no schedule")
        if str(schedule.get("by") or "") == str(player_id):
            raise ScheduleSelfConfirm("the proposer does not sign their own proposal")
        if schedule.get("confirmed_by"):
            raise ScheduleAlreadyConfirmed("the appointment already carries both signatures")
        schedule["confirmed_by"] = str(player_id)
        schedule["confirmed_at"] = now
        table["schedule"] = schedule
        await self._save_round(document)
        return _result_payload(document, table, scheduled_at=int(schedule.get("at") or 0))

    async def cancel_table_schedule(
        self, *, channel_id: str, player_id: str, now: int
    ) -> dict[str, Any]:
        """Drop the table's plan - signed or not (either player; the board follows).

        A table without a plan refuses (there is nothing to drop); a
        SIGNED appointment drops the same way (either player may walk
        the plan back); the planning board reads the round document,
        so the line disappears on the next refresh - the answer
        carries the former epoch so the cog confirms honestly. The
        dropped plan cancels the table's casts too (the owner's
        2026-12-24 evening direction): a cast rides the appointment,
        the appointment left - the records cancel and the answer
        carries them so the cog deletes their events and warns each
        caster.
        """
        document, table = await self._table_by_channel(channel_id)
        if document.get("closed_at"):
            raise RoundClosed("the round is closed - the admin settles it")
        ids = {str(player.get("discord_id") or "") for player in table.get("players") or ()}
        if str(player_id) not in ids:
            raise NotTablePlayer(f"{player_id!r} is not one of the table's players")
        schedule = dict(table.get("schedule") or {})
        if not schedule:
            raise NoSchedule("the table declares no schedule")
        table["schedule"] = None
        await self._save_round(document)
        cancelled_casts = await self._cancel_table_casts(channel_id=channel_id, now=now)
        return _result_payload(
            document, table, cancelled_at=int(schedule.get("at") or 0), cancelled_casts=cancelled_casts
        )

    async def override_table_result(
        self, *, channel_id: str, admin_id: str, score: str, now: int
    ) -> dict[str, Any]:
        """Force the table's final score (the admin arbitration, RG-RES-2).

        The admin's SINGLE arbitration move: the players own the
        validation (confirming their own declaration is theirs), so
        the admin never confirms - the admin SETS the final score.
        Whatever sits on the table - a pending result, a contested
        one, a validated one or nothing at all (the forfeit door
        rides here too, D-PONG-011) - the forced score lands
        validated, the provenance stays (the original reporter and
        the contestation ride along) and the table settles.
        """
        document, table = await self._table_by_channel(channel_id)
        left, right = _parse_score(score, bo_format=int(document.get("bo_format") or 5))
        players = list(table.get("players") or ())
        winner = str((players[0] if left > right else players[1]).get("discord_id") or "")
        existing = dict(table.get("result") or {})
        table["result"] = {
            "score": f"{left}-{right}",
            "reporter": str(existing.get("reporter") or ""),
            "status": "validated",
            "winner": winner,
            "submitted_at": int(existing.get("submitted_at") or 0) or now,
            "validated_at": now,
            "validator": str(admin_id),
            "contested_at": existing.get("contested_at"),
            "contested_by": str(existing.get("contested_by") or ""),
            "forced": True,
            "forced_by": str(admin_id),
            "forced_at": now,
        }
        await self._save_round(document)
        # the EVENT retires its cast, not the match (the owner's
        # 2026-12-24 evening direction): the forced score settles the
        # table, the records ride their own events' clocks
        return _result_payload(document, table, forced=True)

    # --- the salon lifecycle: archived at validation, swept on retention --

    async def archive_salon(self, *, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's archival (the cog locked the writes first).

        A validated or forced result closes the table (D-PONG-033):
        the cog locks the salon's writes, this method pins the moment
        on the round document and the retention sweep below owns the
        deletion. The declared retention rides the answer so the cog
        publishes the honest deadline.
        """
        document, table = await self._table_by_channel(channel_id)
        table["salon_archived_at"] = now
        await self._save_round(document)
        return _result_payload(document, table, retention_days=_salon_retention_days())

    async def sweepable_salons(
        self, *, now: int, force: bool = False
    ) -> list[dict[str, Any]]:
        """The guild's archived salons past their retention (the sweeper's list).

        The sweep is the engine's data side: every archived salon of
        this guild whose retention window passed and whose deletion
        is not pinned yet rides the list; the cog owns the Discord
        side (the channel deletion) and books it below. The settings
        panel's purge button rides ``force=True`` (the cutoff becomes
        now - the admin sweeps ahead of the retention, the pinned
        deletions and the live salons stay out either way).
        """
        cutoff = now if force else now - _salon_retention_days() * 86400
        prefix = f"tournament:{self._guild_id}:"
        swept: list[dict[str, Any]] = []
        for document in await self._all_rounds():
            if not str(document.get("tournament_id") or "").startswith(prefix):
                continue
            for table in document.get("tables") or ():
                archived_at = int(table.get("salon_archived_at") or 0)
                channel_id = str(table.get("channel_id") or "")
                if not archived_at or archived_at > cutoff:
                    continue
                if table.get("salon_deleted_at") or not channel_id:
                    continue
                swept.append(
                    {
                        "round": int(document.get("round") or 0),
                        "table": str(table.get("name") or ""),
                        "channel_id": channel_id,
                        "archived_at": archived_at,
                    }
                )
        return swept

    async def mark_salon_deleted(self, *, channel_id: str, now: int) -> dict[str, Any]:
        """Pin the salon's deletion (the sweeper's bookkeeping)."""
        document, table = await self._table_by_channel(channel_id)
        table["salon_deleted_at"] = now
        await self._save_round(document)
        return _result_payload(document, table)

    # --- the admin's lifecycle doors: close, panels, board ---------------

    async def latest_round(self) -> dict[str, Any] | None:
        """The live tournament's highest round (None when none rides).

        The planning board, the settings panel and the helper all
        read the CURRENT round - the one the guild plays - whatever
        the storage holds below.
        """
        document = await self.live_tournament()
        if document is None:
            return None
        rounds = await self._load_rounds(str(document["_id"]))
        if not rounds:
            return None
        return max(rounds, key=lambda item: int(item.get("round") or 0))

    async def round_state(self, round_id: str) -> dict[str, Any] | None:
        """Load one round document by id (the cog's read-only doors)."""
        return await self._load_round(round_id)

    async def close_round(self, *, admin_id: str, now: int) -> dict[str, Any]:
        """Close the live tournament's current round (the admin's door).

        The tables stop accepting results (the typed RoundClosed
        guards), the cog archives every salon still standing - the
        admin closes ahead of the deadline or settles a stalled
        round, the FORCED scores ride the admin's edit as always.
        The door is idempotent: closing a closed round answers with
        the document instead of refusing, so a double click or a
        re-run lands honest.
        """
        document = await self.live_tournament()
        if document is None:
            raise NoLiveTournament("no live tournament rides the guild")
        rounds = await self._load_rounds(str(document["_id"]))
        if not rounds:
            raise ValueError("no round to close")
        round_document = max(rounds, key=lambda item: int(item.get("round") or 0))
        if not round_document.get("closed_at"):
            round_document["closed_at"] = now
            round_document["closed_by"] = str(admin_id)
            await self._save_round(round_document)
            # the EVENT retires its cast, not the match (the owner's
            # 2026-12-24 evening direction): a closed round's match
            # stays castable (the retro-cast), the records ride their
            # own events' clocks
        return round_document

    def declared_settings(self) -> dict[str, Any]:
        """The mod's declared settings (the yaml's read-only door)."""
        return _declared_settings()

    async def effective_settings(self) -> dict[str, Any]:
        """The declared settings with the guild's overrides merged (the reads).

        Every consumer (the table intro, the helper, the settings
        panel) reads through this door: the organizer's pinned
        handbook link layers over the declared ``handbook_url``
        (the settings panel's button, the owner's 2026-12-15
        direction), the registrations' pinned close epoch layers
        over the absent declared key (the setup modal's input, the
        owner's 2026-12-19 direction), the setup wizard's format pin
        layers the same way (the owner's 2026-12-20 direction): the
        map and civ draft presets, the BO format, its civ count (the
        BO drives it, ``civs_for_bo``) and the deadline timezone ride
        the override until another setup pins new values; the
        untouched keys keep their declared values.
        """
        merged = dict(_declared_settings())
        override = await self._settings_override()
        handbook = str(override.get("handbook_url") or "")
        if handbook:
            merged["handbook_url"] = handbook
        ends_at = int(override.get("registration_ends_at") or 0)
        if ends_at:
            merged["registration_ends_at"] = ends_at
        for key in ("draft_map_preset", "civ_draft_base_preset", "timezone"):
            value = str(override.get(key) or "").strip()
            if value:
                merged[key] = value
        bo_format = int(override.get("bo_format") or 0)
        if bo_format:
            merged["bo_format"] = bo_format
            # the BO is the count's single source: a pinned format
            # recomputes the pool, the declared civs never leak through
            merged["civs_remaining"] = civs_for_bo(bo_format)
        return merged

    async def set_handbook_url(self, url: str, *, admin_id: str, now: int) -> dict[str, Any]:
        """Pin or clear the organizer's handbook link (the settings door).

        An empty url CLEARS the override - the reads fall back to the
        declared ``handbook_url`` (empty by default: the intro hides
        the line). The write MERGES into the guild's standing override
        (the 2026-12-19 round): the handbook and the registrations'
        close epoch are two doors of the same document, neither write
        may wipe the other. The override survives the test env's
        reset: it is the guild's standing config, not round data.
        """
        value = str(url or "").strip()
        return await self._write_settings_override(
            {"handbook_url": value}, admin_id=admin_id, now=now
        )

    async def set_registration_ends(self, ends_at: int, *, admin_id: str, now: int) -> dict[str, Any]:
        """Pin or clear the registrations' close epoch (the setup door).

        The owner's 2026-12-19 direction: the organizer answers "when
        do the registrations close" AT the setup - the modal's parsed
        epoch rides the announcement and the boards. An empty epoch (0)
        CLEARS the pin: the announcement and the boards hide the line.
        The write merges into the guild's standing override (the
        handbook's sibling door, never a wipe).
        """
        return await self._write_settings_override(
            {"registration_ends_at": int(ends_at or 0)}, admin_id=admin_id, now=now
        )

    async def set_tournament_format(
        self,
        *,
        draft_map_preset: str,
        civ_draft_base_preset: str,
        bo_format: int,
        timezone: str,
        admin_id: str,
        now: int,
    ) -> dict[str, Any]:
        """Pin the tournament's format (the setup wizard's own door).

        The owner's 2026-12-20 direction: the organizer answers the
        tournament's shape AT the setup - the map draft preset
        (aoe2cm) and the civ draft preset (cm.aoe2.se), the match
        format (BO1/BO3/BO5/BO7) and the deadline timezone. The BO
        drives the civ draft's pool (``civs_for_bo``: two civs a game
        plus five spare); an EMPTY preset CLEARS its pin (the reads
        fall back to the declared values, the handbook's rule). The
        write MERGES into the guild's standing override: the handbook
        and the registrations' close stay put, never a wipe.
        """
        bo = int(bo_format or 0)
        if bo not in (1, 3, 5, 7):
            raise ValueError(f"the match format must be a BO1/BO3/BO5/BO7, not {bo!r}")
        zone = str(timezone or "").strip()
        try:
            ZoneInfo(zone)
        except Exception as exc:  # noqa: BLE001 - an unknown zone refuses loudly
            raise ValueError(f"unknown timezone {zone!r}") from exc
        return await self._write_settings_override(
            {
                "draft_map_preset": str(draft_map_preset or "").strip(),
                "civ_draft_base_preset": str(civ_draft_base_preset or "").strip(),
                "bo_format": bo,
                "civs_remaining": civs_for_bo(bo),
                "timezone": zone,
            },
            admin_id=admin_id,
            now=now,
        )

    async def _write_settings_override(
        self, patch: dict[str, Any], *, admin_id: str, now: int
    ) -> dict[str, Any]:
        """Merge one patch into the guild's settings override (read-modify-write).

        The override is one document with many doors (the handbook
        link, the registrations' close epoch): every door merges its
        own keys and stamps the writer, never replacing the rest.
        """
        document = dict(await self._settings_override())
        document.update(patch)
        document["_id"] = self._guild_id
        document["updated_by"] = str(admin_id)
        document["updated_at"] = int(now)
        await self._settings().replace_one({"_id": self._guild_id}, document, upsert=True)
        return document

    async def _settings_override(self) -> dict[str, Any]:
        """The guild's stored settings override (empty when never touched)."""
        return dict(await self._settings().find_one({"_id": self._guild_id}) or {})

    async def reset( self, *, now: int) -> dict[str, Any]:
        """Tear down the guild's test data (the admin's cleanup door).

        The rounds are the engine's own documents (ModStorage): every
        round of this guild is wiped whatever the tournament's state,
        and the provisioned channel ids ride the summary so the cog
        can delete the salons. The tournament itself only moves through
        the registry's machine (D-PONG-038): a running tournament walks
        close -> finalize -> purge (the purge drops the roster and the
        registry's rounds, the tombstone stays, D-PONG-048), a draft
        deletes outright; from the enrollment states the tournament
        stays (reusable, never blocked, #505 keeps the teardown closed)
        but its ROSTER clears with the rest of the test data (the
        owner's 2026-12-21 evening report: the imported test seats
        survived every cleanup) - the registrations start over clean.

        The owner's 2026-12-21 incident report adds the hard gate: a
        tournament born OUTSIDE the 🧪 tester panel is not the
        cleanup's to touch - the reset refuses before a single
        document moves (``NotTestTournament``, nothing is wiped: the
        rounds, the casts, the seats and the applications all stand).
        """
        live = await self.live_tournament()
        if live is not None and not bool(live.get("from_tester")):
            raise NotTestTournament(
                "the cleanup door only owns tournaments born in the tester panel"
            )
        prefix = f"tournament:{self._guild_id}:"
        channels: list[str] = []
        names: list[str] = []
        rounds = 0
        tournament_ids: set[str] = set()
        for document in await self._all_rounds():
            tournament_id = str(document.get("tournament_id") or "")
            if not tournament_id.startswith(prefix):
                continue
            tournament_ids.add(tournament_id)
            for table in document.get("tables") or ():
                channel_id = str(table.get("channel_id") or "")
                if channel_id:
                    channels.append(channel_id)
                name = str(table.get("name") or "")
                if name:
                    names.append(name)
        for tournament_id in sorted(tournament_ids):
            rounds += await self._delete_rounds(tournament_id)
        cast_result = await self._casts().delete_many({"guild_id": self._guild_id})
        casts = int(getattr(cast_result, "deleted_count", 0))
        live = await self.live_tournament()
        outcome = "none"
        roster = 0
        if live is not None:
            tournament_id = str(live["_id"])
            state = str(live.get("state") or "")
            roster = len(await self._registry.roster(tournament_id))
            if state == TOURNAMENT_STATE_DRAFT:
                await self._registry.delete_tournament(tournament_id)
                outcome = "deleted"
            elif state in (TOURNAMENT_STATE_RUNNING, TOURNAMENT_STATE_CLOSING, TOURNAMENT_STATE_CLOSED):
                chain = {
                    TOURNAMENT_STATE_RUNNING: ("close", "finalize", "purge"),
                    TOURNAMENT_STATE_CLOSING: ("finalize", "purge"),
                    TOURNAMENT_STATE_CLOSED: ("purge",),
                }[state]
                for action in chain:
                    await self._registry.transition(tournament_id, action, now)
                outcome = "purged"
            else:
                # the owner's 2026-12-21 evening report: the enrollment's
                # Nettoyer wiped the rounds and the applications but kept
                # every seat standing - the imported test seats survived
                # every cleanup. The tournament stays (reusable, never
                # blocked) but the seats leave with the rest of the test
                # data: the registrations start over clean.
                await self._registry.clear_roster(tournament_id)
                outcome = "cleared"
        return {
            "tournament": outcome,
            "roster": roster,
            "rounds": rounds,
            "casts": casts,
            "channels": channels,
            "names": names,
        }

    def _rounds(self) -> Any:
        """The round documents' collection (the mod's storage seam, R8)."""
        return ModStorage(self._database, "pong").collection("rounds")

    def _settings(self) -> Any:
        """The guilds' settings override documents (the organizer's door)."""
        return ModStorage(self._database, "pong").collection("settings")

    def _casts(self) -> Any:
        """The caster records' collection (the mod's storage seam, R8)."""
        return ModStorage(self._database, "pong").collection("casts")

    async def _save_round(self, document: dict[str, Any]) -> None:
        """Upsert one round document (the round id is the stable id)."""
        await self._rounds().replace_one({"_id": document["_id"]}, document, upsert=True)

    async def _load_round(self, round_id: str) -> dict[str, Any] | None:
        """Return one round document (None when absent)."""
        document = await self._rounds().find_one({"_id": round_id})
        return dict(document) if document is not None else None

    async def _load_rounds(self, tournament_id: str) -> list[dict[str, Any]]:
        """Every stored round of one tournament."""
        cursor = self._rounds().find({"tournament_id": tournament_id})
        return [dict(item) async for item in cursor]

    async def _all_rounds(self) -> list[dict[str, Any]]:
        """Every stored round document (all of the mod's tournaments)."""
        cursor = self._rounds().find({})
        return [dict(item) async for item in cursor]

    async def _delete_rounds(self, tournament_id: str) -> int:
        """Delete one tournament's round documents; return the count."""
        result = await self._rounds().delete_many({"tournament_id": tournament_id})
        return int(getattr(result, "deleted_count", 0))
