"""GetProfileStats rides the TTL stats cache (#404 T4, #476).

A panel click never replays the provider while a fresh copy stands;
the profile panel used to cost 5 upstream GetPersonalStat calls per
profile per click (the per-board loop in the librematch adapter).
"""

from __future__ import annotations

from typing import Any

import pytest

from botforge.core.models.game import PlayerStats, StatsBlock, StatsEntry
from botforge.game_aoe2.rpc import GameDataServicer
from botforge.game_aoe2.stats_cache import StatsCache
from botforge.rpc_generated.botforge.v1 import game_pb2


class _FakeContext:
    """A servicer context whose abort raises (the test never reaches it)."""

    async def abort(self, code: Any, details: str) -> None:
        raise AssertionError(f"unexpected abort: {code} {details}")


class _CountingProvider:
    """The stats provider seam, counting the fetches."""

    def __init__(self, stats: PlayerStats | None) -> None:
        self._stats = stats
        self.calls = 0

    async def get_player_stats(self, profile_id: str) -> PlayerStats | None:
        self.calls += 1
        return self._stats


class _FakeAggregator:
    """The aggregator seam (unused on the profile-stats path)."""


STATS = PlayerStats(
    profile_id="123",
    blocks=(
        StatsBlock(
            name="rm_1v1",
            entries=(
                StatsEntry(key="alias", value="someplayer"),
                StatsEntry(key="rating", value="1650"),
                StatsEntry(key="wins", value="30"),
            ),
        ),
    ),
)


@pytest.mark.asyncio
async def test_profile_stats_cached_across_calls() -> None:
    """A hot cache answers; the provider is asked once, never twice."""
    provider = _CountingProvider(STATS)
    servicer = GameDataServicer(_FakeAggregator(), stats_provider=provider, stats_cache=StatsCache())
    request = game_pb2.GetPlayerStatsRequest(profile_id="123")
    first = await servicer.GetProfileStats(request, _FakeContext())
    second = await servicer.GetProfileStats(request, _FakeContext())
    assert provider.calls == 1, "the second read rides the cache"
    assert first == second, "the cached answer is the same wire reply"
    blocks = {b.name for b in second.blocks}
    assert blocks == {"rm_1v1"}


@pytest.mark.asyncio
async def test_profile_stats_no_cache_still_serves() -> None:
    """Without a wired cache the proxy degrades to every-call fetch."""
    provider = _CountingProvider(STATS)
    servicer = GameDataServicer(_FakeAggregator(), stats_provider=provider)
    request = game_pb2.GetPlayerStatsRequest(profile_id="123")
    first = await servicer.GetProfileStats(request, _FakeContext())
    await servicer.GetProfileStats(request, _FakeContext())
    assert first is not None
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_the_explicit_sync_forces_exactly_one_refresh() -> None:
    """SyncStats drops the cached profile answer — the button is the refresh (#481)."""
    provider = _CountingProvider(STATS)

    async def _sync(profile_ids: list[str], wait: bool) -> Any:
        return True, len(profile_ids), "", len(profile_ids)

    provider.sync_stats = _sync  # type: ignore[method-assign]
    servicer = GameDataServicer(_FakeAggregator(), stats_provider=provider, stats_cache=StatsCache())
    request = game_pb2.GetPlayerStatsRequest(profile_id="123")
    await servicer.GetProfileStats(request, _FakeContext())
    await servicer.GetProfileStats(request, _FakeContext())
    assert provider.calls == 1, "the hot cache answers the second read"
    sync_request = game_pb2.SyncStatsRequest(profile_ids=["123"])
    reply = await servicer.SyncStats(sync_request, _FakeContext())
    assert reply.ok
    await servicer.GetProfileStats(request, _FakeContext())
    assert provider.calls == 2, "the sync invalidated the entry — one fresh upstream read"


@pytest.mark.asyncio
async def test_a_sick_provider_client_never_crashes_the_sync_rpc() -> None:
    """Defense in depth: a raising provider client answers ok=False (#404 T4).

    The 2026-12-21 live finding: the servicer proxied the client's
    AioRpcError straight into an UNKNOWN "Unexpected ..." RPC failure -
    the click saw a raw error instead of a readable reply.
    """
    import grpc

    class _ExplodingProvider:
        async def sync_stats(self, profile_ids: list[str], wait: bool) -> tuple[bool, int, str, int]:
            del profile_ids, wait
            raise grpc.aio.AioRpcError(grpc.StatusCode.INTERNAL, None, "boom")

    provider = _ExplodingProvider()
    servicer = GameDataServicer(_FakeAggregator(), stats_provider=provider, stats_cache=StatsCache())
    reply = await servicer.SyncStats(
        game_pb2.SyncStatsRequest(profile_ids=["123"]), _FakeContext()
    )
    assert reply.ok is False
    assert "INTERNAL" in reply.error, "the reply names the provider error readably"
