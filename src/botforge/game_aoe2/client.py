"""game-aoe2 client (bot side): the botforge.v1.GameData consumer.

Same shape as the dashboard client seam (``watch`` + ``stream_snapshots`` +
``stream_player_events``) so the bot wiring picks whichever process is
configured: the enriched GameData feed when ``GAME_AOE2_URI`` is set,
the plain Live feed otherwise. The GameData feed carries the full
match summaries (map, format, civs, aoe2lobby links, aoe2de deep
link) through ``GamePlayerState.match``.
"""

from __future__ import annotations

from typing import Any

from botforge.game_aoe2.rpc import dashboard_from_wire, event_from_wire


def _is_not_found(exc: Exception) -> bool:
    """Degrade a NOT_FOUND/UNIMPLEMENTED answer to None, never a crash."""
    import grpc

    code = getattr(exc, "code", None)
    if code is None:
        return False
    try:
        return code() in (grpc.StatusCode.NOT_FOUND, grpc.StatusCode.UNIMPLEMENTED)
    except Exception:
        return False


class GameDataClient:
    """Typed client for the botforge.v1.GameData service (bot side)."""

    def __init__(self, uri: str) -> None:
        """Keep the service address; channels are per-call (ADR-0020)."""
        self._uri = uri

    async def get_user_stats(self, user_id: str, window_days: int = 0) -> Any | None:
        """Fetch the per-user unified stats through the game service (#404).

        Degrades to None when the user owns no known account or the
        service is unreachable — the caller reads "unknown stats" and
        falls back to manual review, never a crash.
        """
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import user_stats_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            try:
                reply = await stub.GetUserStats(
                    game_pb2.UserStatsRequest(user_id=user_id, window_days=window_days),
                    timeout=15.0,
                )
            except Exception as exc:
                if _is_not_found(exc):
                    return None
                raise
        stats = user_stats_from_wire(reply.stats)
        return stats if stats.known else None

    async def get_account_stats(self, profile_ids: list[str], at_s: int = 0) -> Any:
        """Fetch the per-account elo status (current + max, #404).

        ``at_s > 0`` fetches the elo AS OF that epoch second (owner
        2026-11-25): the seat lines render the match's day - the
        provider's timeseries answers the last point at or before it.
        """
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import account_stats_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.GetAccountStats(
                game_pb2.AccountStatsRequest(profile_ids=list(profile_ids), at_s=int(at_s)),
                timeout=15.0,
            )
        return [account_stats_from_wire(a) for a in reply.accounts]

    async def get_match_history(
        self,
        profile_ids: list[str],
        limit: int = 0,
        since_s: int = 0,
        leaderboard_id: str = "",
        refresh: bool = False,
    ) -> Any:
        """Fetch the stored match history of the accounts (#404)."""
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import match_history_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.GetMatchHistory(
                game_pb2.MatchHistoryRequest(
                    profile_ids=list(profile_ids),
                    limit=limit,
                    since_s=since_s,
                    leaderboard_id=leaderboard_id,
                    refresh=refresh,
                ),
                timeout=15.0,
            )
        return [match_history_from_wire(e) for e in reply.matches]

    async def search_profiles(self, alias: str) -> list[dict[str, Any]]:
        """Search profiles by exact in-game alias (the #402 name path).

        Degrades to an empty list when the service is unreachable —
        the caller shows "no candidate" and keeps guiding the player.
        """
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        if not alias:
            return []
        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            try:
                reply = await stub.SearchProfiles(
                    game_pb2.SearchProfilesRequest(alias=alias), timeout=15.0
                )
            except Exception as exc:
                if _is_not_found(exc):
                    return []
                raise
        return [
            {
                "profile_id": c.profile_id,
                "alias": c.alias,
                "steam_name": c.steam_name,
                "country": c.country,
                "clan": c.clan,
                "elo_1v1": c.elo_1v1,
                "elo_tg": c.elo_tg,
                "matches": [
                    {
                        "map_name": m.map_name,
                        "description": m.description,
                        "completed_at": m.completed_at,
                        "opponents": list(m.opponents),
                    }
                    for m in c.matches
                ],
            }
            for c in reply.candidates
        ]

    async def sync_stats(self, profile_ids: list[str], wait: bool = False) -> dict[str, Any]:
        """Trigger the on-demand history sync through the game service (T4)."""
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.SyncStats(
                game_pb2.SyncStatsRequest(profile_ids=list(profile_ids), wait=wait),
                timeout=120.0 if wait else 15.0,
            )
        return {
            "ok": reply.ok,
            "synced": reply.synced,
            "error": reply.error,
            "histories": reply.histories,
        }

    async def sync_content(
        self, game_key: str, what: str, timeout_s: float = 900.0
    ) -> dict[str, Any]:
        """Ask the game service to run a content sync (civs, maps).

        The service runs it against ITS providers — the caller never
        touches one. The reply carries the counts or a FUNCTIONAL error
        the UI shows as-is. The timeout is long BY DESIGN: the maps
        enrichment rides the Liquipedia pacing (minutes).
        """
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import gamedata_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.SyncContent(
                gamedata_pb2.SyncContentRequest(game_key=game_key, what=what),
                timeout=timeout_s,
            )
        return {
            "ok": reply.ok,
            "error": reply.error,
            "counts": dict(reply.counts),
            "new_factions": list(reply.new_factions),
        }

    async def get_player_stats(self, profile_id: str) -> Any | None:
        """Fetch a profile's stats blocks through the game service.

        The service proxies its stats provider — the caller never sees
        one (rule 4). Degrades to None when the profile has no stats.
        """
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import player_stats_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            try:
                reply = await stub.GetProfileStats(
                    game_pb2.GetPlayerStatsRequest(profile_id=profile_id),
                    timeout=15.0,
                )
            except Exception as exc:
                if _is_not_found(exc):
                    return None
                raise
        return player_stats_from_wire(reply)

    async def get_match_result(self, profile_ids: list[str], started_after: int) -> Any | None:
        """Fetch a finished match's outcome through the game service."""
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import match_result_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            try:
                reply = await stub.GetMatchResult(
                    game_pb2.GetMatchResultRequest(
                        profile_ids=list(profile_ids), started_after=started_after
                    ),
                    timeout=15.0,
                )
            except Exception as exc:
                if _is_not_found(exc):
                    return None
                raise
        return match_result_from_wire(reply)

    async def get_capabilities(self) -> Any:
        """Fetch the stats provider's declared capabilities (proxied)."""
        from botforge.core.rpc.client import build_channel
        from botforge.core.rpc.game import capabilities_from_wire
        from botforge.rpc_generated.botforge.v1 import game_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.GetProviderCapabilities(
                game_pb2.CapabilitiesRequest(), timeout=10.0
            )
        return capabilities_from_wire(reply)

    async def get_last_completed_times(
        self, profile_ids: list[str], timeout_s: float = 15.0
    ) -> dict[str, int]:
        """Fetch the profiles' last completed-match times (the game's matches)."""
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import gamedata_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.GetLastCompletedTimes(
                gamedata_pb2.GetLastCompletedTimesRequest(
                    game_key="aoe2", profile_ids=list(profile_ids)
                ),
                timeout=timeout_s,
            )
        return {key: int(value) for key, value in reply.times_ms.items()}

    async def get_map_seed(self, map_key: str, timeout_s: float = 120.0) -> Any | None:
        """Resolve one map's seed through the game service (the import flow).

        The service proxies its liquipedia provider — the seed worker's
        coalescing, pacing and circuit breaker apply. The timeout is
        long BY DESIGN (the provider may back off on a rate-limited
        upstream); a circuit-open provider raises the functional error.
        """
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import content_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            reply = await stub.GetMapSeed(
                content_pb2.MapSeedRequest(game_key="aoe2", map_key=map_key),
                timeout=timeout_s,
            )
        if not reply.found:
            return None
        from botforge.aoe2.map_seed import MapSeed

        return MapSeed(
            name=reply.name,
            description=reply.description,
            resource_url=reply.resource_url,
            image_url=reply.image_url,
            icon_url=reply.icon_url,
            terrain=reply.terrain,
            size=reply.size,
            map_type=reply.map_type,
            # the RAW labels ONLY (owner direction 2026-11-06): the
            # infobox's own words — never the bools, whose str() is
            # garbage on a post ("False" where Liquipedia says "No")
            walls=str(reply.walls_label or ""),
            nomad=str(reply.nomad_label or ""),
            tc=str(reply.tc_label or ""),
            player_capacity=str(reply.player_capacity),
            creator=str(reply.creator),
            creator_url=str(reply.creator_url or ""),
            game_versions=tuple(reply.game_versions),
            versions=tuple(
                {"name": v.name, "description": v.description, "details": list(v.details)}
                for v in reply.versions
            ),
            tags=tuple(reply.tags),
            raw_wikitext=str(reply.raw_wikitext or ""),
            gallery_images=tuple(
                {"file": g.file, "caption": g.caption, "url": g.url}
                for g in reply.gallery_images
            ),
        )

    async def watch(self, game_key: str, timeout_s: float = 5.0) -> dict[str, Any]:
        """Fetch the current dashboard snapshot (first stream frame)."""
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import gamedata_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            call = stub.WatchDashboard(
                gamedata_pb2.WatchGameDataRequest(game_key=game_key),
                timeout=timeout_s,
            )
            async for frame in call:
                return dashboard_from_wire(frame)
        return {"players": [], "generated_at": 0, "degraded": True}

    async def stream_snapshots(self, game_key: str):
        """Yield dashboard snapshots continuously: one per effective change."""
        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import gamedata_pb2, gamedata_pb2_grpc

        async with build_channel(self._uri) as channel:
            stub = gamedata_pb2_grpc.GameDataStub(channel)
            call = stub.WatchDashboard(
                gamedata_pb2.WatchGameDataRequest(game_key=game_key)
            )
            async for frame in call:
                yield dashboard_from_wire(frame)

    async def stream_player_events(self, game_key: str = ""):
        """Yield normalized player transitions continuously, forever."""
        import asyncio

        import grpc

        from botforge.core.rpc.client import build_channel
        from botforge.rpc_generated.botforge.v1 import gamedata_pb2, gamedata_pb2_grpc

        while True:
            try:
                async with build_channel(self._uri) as channel:
                    stub = gamedata_pb2_grpc.GameDataStub(channel)
                    call = stub.WatchPlayerEvents(
                        gamedata_pb2.WatchGameDataRequest(game_key=game_key)
                    )
                    async for wire in call:
                        yield event_from_wire(wire)
            except grpc.aio.AioRpcError:
                await asyncio.sleep(5)
