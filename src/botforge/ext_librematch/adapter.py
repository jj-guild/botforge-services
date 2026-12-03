"""ext-librematch live adapter: Worlds Edge Link Community API client.

Source of truth for AoE2 reference data (developer direction): lobby
listings come from the public Community API endpoint documented by the
LibreMatch wiki (``GET /community/advertisement/findAdvertisements``).
The slotinfo/options fields of each lobby are base64+zlib blobs decoded
by the game module (``botforge.game_aoe2.blobs``).

Conservative by design: on any decode or transport failure the adapter
serves what it has and degrades — never fails the provider process.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urljoin

import httpx

from botforge.aoe2.codecs import BlobDecodeError, decode_blob
from botforge.core.debug import capture
from botforge.core.models.game import (
    GameMap,
    MatchDetails,
    MatchResult,
    PlayerStats,
    Slot,
    StatsBlock,
    StatsEntry,
)
from botforge.core.rpc.rate_limit import ProviderRateLimiter
from botforge.core_process.provider_endpoints import provider_url

logger = logging.getLogger(__name__)


DEFAULT_BASE_URL = provider_url("librematch", "api_url")
LOBBIES_PATH = "/community/advertisement/findAdvertisements"
LEADERBOARDS_PATH = "/api/leaderboard"
PERSONAL_STAT_PATH = "/community/leaderboard/GetPersonalStat"
RECENT_MATCH_PATH = "/community/leaderboard/GetRecentMatchHistory"
MATCH_DETAILS_HISTORY_PATH = "/community/leaderboard/GetMatchHistory"
# the standings route (the 2026-12-02 live probe): its reply carries
# ``rankTotal`` - the ladder's ranked players total, the top% denominator
LEADERBOARD2_PATH = "/community/leaderboard/getLeaderBoard2"
LOBBIES_QUERY_PARAMS = {"title": "age2"}
# The REAL World's Edge leaderboard ids (verified live 2026-11-20:
# the GetPersonalStat probe returned JeanJack's RM 1v1 rating under
# leaderboard_id 3 and the team rating under 4 — the aoe2.net-style
# 0..4 rotation this dict carried was WRONG for this backend, so the
# RM boards were served under the DM names).
LEADERBOARD_KEYS = {"0": "unranked", "1": "dm_1v1", "2": "dm_team", "3": "rm_1v1", "4": "rm_team"}

_SLOT_KINDS = {True: "human", False: "open"}


def _matching_entry(
    containers: list[Any],
    profile_id: str,
    nested_key: str = "",
) -> dict[str, Any]:
    """Find the entry (or nested member) matching one profile id."""
    for container in containers:
        candidates: list[Any] = []
        if nested_key:
            candidates = (container or {}).get(nested_key, []) or []
        elif isinstance(container, dict):
            candidates = [container]
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            if str(candidate.get("profile_id", "")) == str(profile_id):
                return candidate
    return {}


def _int_member_id(node: Any) -> int:
    """Read one statgroup join id (a member's or a row's), int or 0.

    The join key is ``personal_statgroup_id`` on a statGroups member
    and ``statgroup_id`` on a leaderboardStats row — one getter serves
    both sides of the join (#481's single-reply parse).
    """
    if not isinstance(node, dict):
        return 0
    raw = node.get("statgroup_id") if "statgroup_id" in node else node.get("personal_statgroup_id")
    try:
        return int(str(raw or 0))
    except (ValueError, TypeError):
        return 0


class LibrematchAdapter:
    """HTTP client for the Worlds Edge Link Community API (lobbies).

    Every external call goes through the Redis-backed throttle
    (``game:{game_key}:rate``, reference 2.4); over budget degrades to
    an empty answer, never an error.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout_s: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        api_key: str = "",
        rate_limiter: ProviderRateLimiter | None = None,
    ) -> None:
        self._base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport
        self._api_key = api_key
        self._rate_limiter = rate_limiter
        # the single-flight + memo of the personal-stat read (#481):
        # concurrent callers share ONE in-flight upstream call, and a
        # fresh answer serves the in-process window — the game service
        # TTL and the explicit sync own the rest of the refresh policy
        self._stat_memo: dict[str, tuple[float, PlayerStats | None]] = {}
        self._stat_inflight: dict[str, asyncio.Task[PlayerStats | None]] = {}

    def _client(self) -> httpx.AsyncClient:
        """One identified, throttled HTTP client (custom User-Agent, #277)."""
        from botforge.core.upstream_identity import project_user_agent

        return httpx.AsyncClient(
            timeout=self._timeout_s,
            transport=self._transport,
            headers={"User-Agent": project_user_agent()},
        )

    async def _allowed(self) -> bool:
        """Consume one throttle slot; no limiter configured means allowed."""
        if self._rate_limiter is None:
            return True
        return await self._rate_limiter.check()

    async def fetch_lobbies(self) -> list[dict[str, Any]]:
        """Fetch the current public lobby listings (raw API payloads)."""
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading to empty lobby list")
            return []
        async with self._client() as client:
            reply = await client.get(
                urljoin(self._base_url + "/", LOBBIES_PATH.lstrip("/")),
                params=LOBBIES_QUERY_PARAMS,
            )
            reply.raise_for_status()
            payload = reply.json()
        if isinstance(payload, list):
            items = payload
        else:
            items = payload.get("matches", payload.get("result", []))
        return [item for item in items if isinstance(item, dict)]

    async def match_details(self, match_ref: str) -> MatchDetails | None:
        """Build MatchDetails for a lobby, decoding slotinfo/options blobs.

        Cross-checks the advertisement list for the referenced lobby;
        returns None when the lobby is not visible (expired or unknown).
        """
        for lobby in await self.fetch_lobbies():
            if str(lobby.get("advertiserId", lobby.get("match_id", ""))) != match_ref:
                continue
            return self._to_match_details(lobby)
        return None

    async def list_maps(self) -> list[GameMap]:
        """Serve the map catalog seen across the current lobbies.

        The Community API exposes no dedicated map catalog; the distinct
        maps of the live lobbies are the best available catalog view.
        """
        maps: dict[str, GameMap] = {}
        for lobby in await self.fetch_lobbies():
            name = str(lobby.get("mapname", "") or lobby.get("mapName", ""))
            if not name or name in maps:
                continue
            maps[name] = GameMap(map_key=name, name=name, map_type="lobby")
        return list(maps.values())

    async def player_stats(self, profile_id: str) -> PlayerStats | None:
        """Fetch a profile's identity and leaderboard stats — ONE call.

        Calls the community leaderboard endpoint — it is PUBLIC (no API
        key; the 2026-10-16 lesson: the key gate rejected every profile
        while the endpoint answers anyone):
        ``/community/leaderboard/GetPersonalStat?title=age2&profile_ids=[...]``
        WITHOUT a ``leaderboard_id`` — one bare reply answers EVERY
        board (the verified statgroup join, the same one the syncer
        rides): the identity in ``statGroups[].members[]``, one row per
        board in ``leaderboardStats[]``. The OLD shape — one upstream
        GET per board — tripled the upstream calls for one profile in
        one second (#481); ONE call is the collapse's floor, and the
        single-flight + memo above it makes every concurrent caller
        share it: one upstream read per profile per window, whoever
        asks (the game service's TTL cache owns the longer window, the
        explicit sync forces the refresh). Transport failures degrade
        to None — the provider never fails the serving process; the
        Redis-backed rate budget is the only throttle.
        """
        if not profile_id:
            return None
        memo = self._stat_memo.get(profile_id)
        if memo is not None and memo[0] > asyncio.get_running_loop().time():
            return memo[1]
        inflight = self._stat_inflight.get(profile_id)
        if inflight is not None and not inflight.done():
            return await asyncio.shield(inflight)
        task = asyncio.get_running_loop().create_task(self._player_stats_upstream(profile_id))
        self._stat_inflight[profile_id] = task
        try:
            return await asyncio.shield(task)
        finally:
            self._stat_inflight.pop(profile_id, None)

    @staticmethod
    def _row_joins(entry: dict[str, Any], profile_id: str, statgroup: int) -> bool:
        """Tell whether one leaderboardStats row belongs to the profile.

        The primary join is the statgroup id; a reply whose rows carry
        the profile's id instead joins on it (the per-board shape).
        """
        if statgroup and _int_member_id(entry) == statgroup:
            return True
        return not statgroup and str(entry.get("profile_id", "")) == str(profile_id)

    async def _player_stats_upstream(self, profile_id: str) -> PlayerStats | None:
        """Run the ONE upstream read, shared by every concurrent caller."""
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading stats to None")
            return None
        import os

        memo_s = float(os.environ.get("LIBREMATCH_STAT_MEMO_S", "30"))
        try:
            async with self._client() as client:
                reply = await client.get(
                    urljoin(self._base_url + "/", PERSONAL_STAT_PATH.lstrip("/")),
                    params={"title": "age2", "profile_ids": f'["{profile_id}"]'},
                )
                reply.raise_for_status()
                payload = reply.json()
        except Exception:
            logger.warning("personal stat fetch failed (profile %s)", profile_id, exc_info=True)
            return None
        stats = self._stats_from_reply(payload, profile_id)
        loop = asyncio.get_running_loop()
        self._stat_memo[profile_id] = (loop.time() + memo_s, stats)
        return stats

    def _stats_from_reply(self, payload: dict[str, Any], profile_id: str) -> PlayerStats | None:
        """Build the per-board blocks from ONE bare GetPersonalStat reply.

        The verified join (2026-11-20, the same one the syncer's
        ``_boards_from_stat`` rides): the identity in
        ``statGroups[].members[]`` (the member whose ``profile_id``
        matches), the per-board rows in ``leaderboardStats[]`` joined
        by ``statgroup_id`` == the member's
        ``personal_statgroup_id``. Some replies carry the
        ``profile_id`` on the rows instead (the shape the per-board
        calls served) — both joins read, whichever the upstream
        answers. The identity entries ride EVERY block (the shape the
        per-board replies used to serve, the registration validation
        reads them from any block).
        """
        member = _matching_entry(payload.get("statGroups", []) or [], profile_id, "members")
        identity: list[StatsEntry] = []
        if member:
            alias = str(member.get("alias", "") or member.get("name", "") or "")
            identity.extend(
                [
                    StatsEntry(key="alias", value=alias),
                    StatsEntry(key="country", value=str(member.get("country", "") or "")),
                    StatsEntry(key="clan", value=str(member.get("clanlist_name", "") or "")),
                ]
            )
        statgroup = _int_member_id(member) if member else 0
        rows: dict[str, list[StatsEntry]] = {}
        for entry in payload.get("leaderboardStats", []) or []:
            if not isinstance(entry, dict) or not self._row_joins(entry, profile_id, statgroup):
                continue
            board_id = str(entry.get("leaderboard_id", "") or "")
            board_name = LEADERBOARD_KEYS.get(board_id)
            if board_name is None:
                continue
            rows.setdefault(board_name, []).extend(
                [
                    StatsEntry(key="rank", value=str(entry.get("rank", ""))),
                    StatsEntry(key="rating", value=str(entry.get("rating", entry.get("elo", "")))),
                    StatsEntry(key="wins", value=str(entry.get("wins", ""))),
                    StatsEntry(key="losses", value=str(entry.get("losses", ""))),
                    StatsEntry(key="streak", value=str(entry.get("streak", ""))),
                    StatsEntry(key="games", value=str(entry.get("games", ""))),
                ]
            )
        blocks: list[StatsBlock] = []
        for board_name in LEADERBOARD_KEYS.values():
            entries = [e for e in identity if e.value]
            entries.extend(e for e in rows.get(board_name, []) if e.value)
            if entries:
                blocks.append(StatsBlock(name=board_name, entries=tuple(entries)))
        if not blocks:
            return None
        return PlayerStats(profile_id=profile_id, blocks=tuple(blocks))

    async def search_profiles(self, alias: str, match_count: int = 3) -> list[dict[str, Any]]:
        """Search profiles by exact in-game alias (the #402 name path).

        ``GetPersonalStat`` accepts ``aliases`` instead of
        ``profile_ids`` (ONE identifier type per call — the upstream
        contract): the reply's ``statGroups[].members[]`` carries the
        relic profile_id, the alias, the steam name and the country of
        every exact-alias match. Homonyms ride along: each candidate
        \u2014 capped at 5 \u2014 is enriched with the profile's last matches so
        the player recognizes THEIR account by what they played, not
        by an id. Transport failures degrade to an empty list.
        """
        if not alias:
            return []
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading search to empty")
            return []
        async with self._client() as client:
            try:
                reply = await client.get(
                    urljoin(self._base_url + "/", PERSONAL_STAT_PATH.lstrip("/")),
                    params={"title": "age2", "aliases": f'["{alias}"]'},
                )
                reply.raise_for_status()
                payload = reply.json()
            except Exception:
                logger.warning("alias search failed (alias %s)", alias, exc_info=True)
                return []
        # ONE call answers the identity AND every leaderboard's stats:
        # leaderboardStats[].statgroup_id joins members[].personal_statgroup_id
        boards: dict[int, dict[int, int]] = {}
        for stat in payload.get("leaderboardStats") or []:
            if isinstance(stat, dict) and stat.get("statgroup_id") is not None:
                per_group = boards.setdefault(int(stat["statgroup_id"]), {})
                per_group[int(stat.get("leaderboard_id", 0))] = int(stat.get("rating", 0))
        candidates: list[dict[str, Any]] = []
        for group in payload.get("statGroups") or []:
            member = next(iter(group.get("members") or []), None)
            if not isinstance(member, dict) or not member.get("profile_id"):
                continue
            stats = boards.get(int(member.get("personal_statgroup_id", 0)), {})
            candidates.append(
                {
                    "profile_id": str(member["profile_id"]),
                    "alias": str(member.get("alias", alias)),
                    "steam_name": str(member.get("name", "")),
                    "country": str(member.get("country", "")),
                    "clan": str(member.get("clanlist_name", "")),
                    "elo_1v1": stats.get(3, 0),
                    "elo_tg": stats.get(4, 0),
                }
            )
            if len(candidates) >= 5:  # the upstream can answer dozens of homonyms
                break
        for candidate in candidates:
            candidate["matches"] = await self._match_previews(
                str(candidate["profile_id"]), match_count
            )
        return candidates

    async def _match_previews(self, profile_id: str, count: int) -> list[dict[str, Any]]:
        """Summarize a profile's last matches for the candidate list.

        The alias map of the WHOLE reply (``profiles[]``) turns the
        opponents' profile ids into aliases \u2014 a preview the player
        reads, not ids.
        """
        if not await self._allowed():
            return []
        async with self._client() as client:
            try:
                reply = await client.get(
                    urljoin(self._base_url + "/", RECENT_MATCH_PATH.lstrip("/")),
                    params={"title": "age2", "profile_ids": f'["{profile_id}"]', "count": str(count)},
                )
                reply.raise_for_status()
                payload = reply.json()
            except Exception:
                logger.warning("preview fetch failed (profile %s)", profile_id, exc_info=True)
                return []
        aliases = {
            str(p.get("profile_id")): str(p.get("alias", ""))
            for p in payload.get("profiles") or []
            if isinstance(p, dict)
        }
        previews: list[dict[str, Any]] = []
        for raw in payload.get("matchHistoryStats") or []:
            if not isinstance(raw, dict):
                continue
            opponents = sorted(
                {
                    aliases.get(str(r.get("profile_id")), str(r.get("profile_id")))
                    for r in raw.get("matchhistoryreportresults") or []
                    if isinstance(r, dict) and str(r.get("profile_id")) != profile_id
                }
            )
            previews.append(
                {
                    "map_name": str(raw.get("mapname", "")),
                    "description": str(raw.get("description", "")),
                    "completed_at": int(raw.get("completiontime", 0)),
                    "opponents": opponents[:4],
                }
            )
            if len(previews) >= count:
                break
        return previews

    async def fetch_match_history_raw(
        self, profile_id: str, leaderboard_id: str = ""
    ) -> list[dict[str, Any]]:
        """Fetch a profile's recent finished matches as RAW payloads (#404).

        ``GetRecentMatchHistory`` with NO count (owner 2026-12-01:
        the upstream's own default page is the truth) — the history
        store ingests the raw documents first (store now, exploit
        later), never a filtered projection. The leaderboard narrows
        the upstream query when given; transport failures degrade to
        an empty list, never an error.
        """
        if not profile_id:
            return []
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading history to empty")
            return []
        params: dict[str, str] = {"title": "age2", "profile_ids": f'["{profile_id}"]'}
        if leaderboard_id:
            params["leaderboard_id"] = leaderboard_id
        async with self._client() as client:
            try:
                reply = await client.get(
                    urljoin(self._base_url + "/", RECENT_MATCH_PATH.lstrip("/")),
                    params=params,
                )
                reply.raise_for_status()
                payload = reply.json()
            except Exception:
                logger.warning("history fetch failed (profile %s)", profile_id, exc_info=True)
                return []
        matches = payload.get("matchHistoryStats") or []
        # A DERIVED index rides each raw match ("store then exploit"):
        # the reply-level ``profiles[]`` carries the aliases of every
        # participant of every match in the page — attaching it per
        # match lets the stored documents name their players without
        # a second fetch. The raw payload stays verbatim otherwise.
        aliases = {
            str(p.get("profile_id")): str(p.get("alias", ""))
            for p in (payload.get("profiles") or [])
            if isinstance(p, dict) and p.get("profile_id")
        }
        out = []
        for m in matches:
            if not isinstance(m, dict):
                continue
            enriched = dict(m)
            enriched["profile_aliases"] = aliases
            out.append(enriched)
        return out

    async def fetch_personal_stat_raw(
        self, profile_id: str, leaderboard_id: str
    ) -> dict[str, Any]:
        """Fetch one leaderboard's personal-stat payload, RAW (#404).

        The account status (current elo, rank, wins/losses) reads from
        the raw reply — the store keeps it verbatim; a transport
        failure degrades to an empty payload.
        """
        if not profile_id:
            return {}
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading stat to empty")
            return {}
        # an EMPTY leaderboard_id never rides the query (owner
        # 2026-12-01: "tu ne devrais pas mettre &leaderboard_id= si tu
        # n'as pas de valeur à donner") - the bare profile answers
        # every board
        params: dict[str, str] = {"title": "age2", "profile_ids": f'["{profile_id}"]'}
        if leaderboard_id:
            params["leaderboard_id"] = leaderboard_id
        async with self._client() as client:
            try:
                reply = await client.get(
                    urljoin(self._base_url + "/", PERSONAL_STAT_PATH.lstrip("/")),
                    params=params,
                )
                reply.raise_for_status()
                payload = reply.json()
            except Exception:
                logger.warning("personal stat fetch failed (profile %s)", profile_id, exc_info=True)
                return {}
        return payload if isinstance(payload, dict) else {}

    async def fetch_leaderboard_total(self, leaderboard_id: str) -> int:
        """Fetch one board's RANKED PLAYERS TOTAL (owner 2026-12-01).

        The top% denominator: ``getLeaderBoard2``'s ``rankTotal`` field
        answers the total ranked players of the board (the 2026-12-02
        live probe finding: the standings reply carries ``rankTotal``
        top-level - no other route serves a total; the two invented
        routes before it 404'd and degraded every total to 0, the
        sub-line fell back to the bare rank). One page of ONE entry
        rides the query - the cheapest possible read; a transport
        failure degrades to 0 (unknown, the rank alone renders).
        """
        if not leaderboard_id:
            return 0
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading total to 0")
            return 0
        params: dict[str, str] = {
            "title": "age2",
            "leaderboard_id": str(leaderboard_id),
            "sortBy": "1",
            "start": "1",
            "count": "1",
        }
        try:
            async with self._client() as client:
                reply = await client.get(
                    urljoin(self._base_url + "/", LEADERBOARD2_PATH.lstrip("/")),
                    params=params,
                )
                reply.raise_for_status()
                payload = reply.json()
            if not isinstance(payload, dict):
                return 0
            total = int(payload.get("rankTotal", 0) or 0)
            if not total:
                rows = payload.get("leaderboardStats") or []
                total = int((rows[0] or {}).get("ranktotal", 0) or 0) if rows else 0
            return total
        except Exception:
            logger.warning(
                "leaderboard total fetch failed (board %s)", leaderboard_id, exc_info=True
            )
            return 0

    async def fetch_match_details_raw(self, match_id: str) -> dict[str, Any]:
        """Fetch one stored match's detailed payload, RAW (#288, T2).

        ``GetMatchHistory`` answers a match's full record once its id
        is known — including the ``options`` and ``slotinfo`` blobs the
        decode step (T2) exploits. The raw payload is returned
        verbatim; transport failures degrade to an empty payload, never
        an error.
        """
        if not match_id:
            return {}
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading details to empty")
            return {}
        async with self._client() as client:
            try:
                reply = await client.get(
                    urljoin(self._base_url + "/", MATCH_DETAILS_HISTORY_PATH.lstrip("/")),
                    params={"title": "age2", "match_ids": f'["{match_id}"]'},
                )
                reply.raise_for_status()
                payload = reply.json()
            except Exception:
                logger.warning("match details fetch failed (match %s)", match_id, exc_info=True)
                return {}
        entries = payload if isinstance(payload, list) else payload.get("matches") or [payload]
        for entry in entries:
            if isinstance(entry, dict) and str(entry.get("id", "")) == str(match_id):
                return entry
        return entries[0] if entries and isinstance(entries[0], dict) else {}

    async def recent_match_result(self, profile_ids: list[str], since_epoch_s: int) -> MatchResult | None:
        """Fetch the latest finished match of the profiles (WorldsEdge).

        ``GetRecentMatchHistory`` lists a profile's recent finished
        matches with the full outcome (winner, duration, map, elo
        deltas). The WorldsEdge match id is NOT the lobby provider's ref:
        the correlation rides the profiles and the time window —
        the most recent match whose start follows ``since`` and whose
        members include one of the ``profile_ids``.

        Returns None on transport failure or when nothing matches
        (the upstream has not recorded the match yet — the caller
        retries with a backoff).
        """
        if not profile_ids:
            return None
        probe = profile_ids[0]
        if not await self._allowed():
            logger.warning("librematch call over rate budget; degrading result to None")
            return None
        async with self._client() as client:
            reply = await client.get(
                urljoin(self._base_url + "/", RECENT_MATCH_PATH.lstrip("/")),
                params={"title": "age2", "profile_ids": f'["{probe}"]', "count": "5"},
            )
            reply.raise_for_status()
            payload = reply.json()
        matches = payload.get("matchHistoryStats") or []
        wanted = {str(pid) for pid in profile_ids}
        best: dict[str, Any] | None = None
        for match in matches:
            members = match.get("matchhistorymember") or []
            member_ids = {str(m.get("profile_id")) for m in members if isinstance(m, dict)}
            if not (member_ids & wanted):
                continue
            started = int(match.get("startgametime") or 0)
            if started < since_epoch_s:
                continue
            if best is None or started > int(best.get("startgametime") or 0):
                best = match
        if best is None:
            return None
        return self._to_match_result(best)

    def _to_match_result(self, match: dict[str, Any]) -> MatchResult:
        """Build the MatchResult from one WorldsEdge history entry."""
        members = match.get("matchhistorymember") or []
        winners: list[str] = []
        losers: list[str] = []
        teams: dict[str, int] = {}
        ratings: dict[str, tuple[int, int]] = {}
        for member in members:
            if not isinstance(member, dict):
                continue
            pid = str(member.get("profile_id", ""))
            if member.get("outcome") == 1:
                winners.append(pid)
            else:
                losers.append(pid)
            teams[pid] = int(member.get("teamid") or 0)
            old = int(member.get("oldrating") or 0)
            new = int(member.get("newrating") or 0)
            if old or new:
                ratings[pid] = (old, new)
        started = int(match.get("startgametime") or 0)
        finished = int(match.get("completiontime") or 0)
        return MatchResult(
            match_ref=str(match.get("id", "")),
            winner_profile_id=winners[0] if len(winners) == 1 else ",".join(winners),
            loser_profile_ids=tuple(losers),
            map_name=str(match.get("mapname") or "").removesuffix(".rms"),
            duration_ms=max(0, (finished - started)) * 1000,
            ended_at=finished * 1000,
            factions={},
            found=True,
            ratings=ratings,
            teams=teams,
        )

    def _parse_leaderboard_entry(self, payload: dict[str, Any], profile_id: str) -> list[StatsEntry]:
        """Extract one profile's entries from a GetPersonalStat reply.

        The identity lives in ``statGroups[].members[]`` (the member whose
        ``profile_id`` matches); the per-board stats in ``leaderboardStats[]``
        (each carrying ``profile_id`` alongside rank/rating/wins/losses).
        A profile present in ``statGroups`` but absent from
        ``leaderboardStats`` still yields its identity entries (alias,
        country, clan) — the registration validation only needs the
        profile to exist.
        """
        member = _matching_entry(payload.get("statGroups", []) or [], profile_id, "members")
        stat = _matching_entry(payload.get("leaderboardStats", []) or [], profile_id)
        if not member and not stat:
            return []
        entries: list[StatsEntry] = []
        if member:
            alias = str(member.get("alias", "") or member.get("name", "") or "")
            entries.append(StatsEntry(key="alias", value=alias))
            entries.append(StatsEntry(key="country", value=str(member.get("country", "") or "")))
            entries.append(StatsEntry(key="clan", value=str(member.get("clanlist_name", "") or "")))
        if stat:
            entries.extend(
                [
                    StatsEntry(key="rank", value=str(stat.get("rank", ""))),
                    StatsEntry(key="rating", value=str(stat.get("rating", stat.get("elo", "")))),
                    StatsEntry(key="wins", value=str(stat.get("wins", ""))),
                    StatsEntry(key="losses", value=str(stat.get("losses", ""))),
                    StatsEntry(key="streak", value=str(stat.get("streak", ""))),
                    StatsEntry(key="games", value=str(stat.get("games", ""))),
                ]
            )
        return [e for e in entries if e.value]

    def _to_match_details(self, lobby: dict[str, Any]) -> MatchDetails:
        """Map one raw lobby payload to MatchDetails, blobs decoded.

        Blob decode failures degrade to an empty slotinfo/options set —
        the raw blob stays available on the source payload, and the
        provider keeps serving the rest of the match data.
        """
        slots_raw: list[Slot] = []
        options_raw: tuple[tuple[str, str], ...] = ()
        for blob_field, target in (("slotinfo", "slots"), ("options", "options")):
            blob = lobby.get(blob_field)
            if not isinstance(blob, str):
                continue
            try:
                decoded = decode_blob(blob)
            except BlobDecodeError as exc:
                logger.warning("undecodable %s blob for lobby %s", blob_field, lobby.get("match_id"))
                capture(
                    "blob.decode_failed",
                    blob_field=blob_field,
                    match_id=lobby.get("match_id"),
                    error=str(exc),
                    blob_head=blob[:120],
                )
                continue
            if target == "slots":
                if isinstance(decoded, list):
                    slots_raw = self._parse_slots(decoded)
            elif isinstance(decoded, dict):
                options_raw = tuple((str(k), str(v)) for k, v in decoded.items() if not k.startswith("_"))
        return MatchDetails(
            match_ref=str(lobby.get("advertiserId", lobby.get("match_id", ""))),
            map_name=str(lobby.get("mapname", lobby.get("mapName", ""))),
            slots=tuple(slots_raw),
            options=options_raw,
            started_at=0,
            match_kind="lobby",
        )

    def _parse_slots(self, entries: list[dict[str, object]]) -> list[Slot]:
        """Parse the decoded slotinfo slot objects into per-slot models.

        Slot keys follow the Worlds Edge slotinfo format (profileInfo.id,
        factionID, teamID); the friendlier slot_index/civ keys used by
        earlier tests are still accepted.
        """
        if not isinstance(entries, list):
            return []
        slots: list[Slot] = []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            civ = entry.get("civ", entry.get("civilization", entry.get("factionID", 0)))
            filled = bool(
                entry.get("filled", "profile_id" in entry or "playerId" in entry or "profileInfo.id" in entry)
            )
            slots.append(
                Slot(
                    slot_index=int(str(entry.get("slot_index", entry.get("stationID", index)) or "0")),
                    profile_id=str(entry.get("profile_id", entry.get("playerId", entry.get("profileInfo.id", "")))),
                    faction_key=str(civ),
                    team=int(str(entry.get("team", entry.get("teamID", 0)) or "0")),
                    filled=filled,
                    slot_kind=str(entry.get("slot_kind", "")) or _SLOT_KINDS[filled],
                )
            )
        return slots
