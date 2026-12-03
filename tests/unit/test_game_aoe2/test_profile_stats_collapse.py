"""The GetPersonalStat collapse (#481): one upstream per profile per window.

The provider's player_stats makes ONE upstream call (the bare profile
answers every board) and shares it with every concurrent caller; the
game service's GetProfileStats rides the TTL cache with single-flight,
and the explicit sync invalidates the entry — the button stays the
refresh.
"""

from __future__ import annotations

import asyncio
from typing import ClassVar

import httpx
import pytest

from botforge.core.models.game import PlayerStats, StatsBlock, StatsEntry
from botforge.ext_librematch.adapter import LibrematchAdapter
from botforge.game_aoe2.rpc import GameDataServicer
from botforge.game_aoe2.stats_cache import StatsCache


class _CountingTransport(httpx.AsyncBaseTransport):
    """Serve one canned bare-reply payload, counting the upstream calls."""

    def __init__(self, payload: object) -> None:
        self._payload = payload
        self.calls: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Record the call and answer the canned payload."""
        self.calls.append(str(request.url))
        return httpx.Response(200, json=self._payload)


STATGROUP_REPLY = {
    "result": {"code": 0, "message": "SUCCESS"},
    "statGroups": [
        {
            "id": 1103946,
            "members": [
                {
                    "profile_id": 123456,
                    "alias": "qmaxquique",
                    "country": "ar",
                    "personal_statgroup_id": 1103946,
                }
            ],
        }
    ],
    "leaderboardStats": [
        {"statgroup_id": 1103946, "leaderboard_id": 3, "rank": 42, "rating": 1600, "wins": 30, "losses": 25},
        {"statgroup_id": 1103946, "leaderboard_id": 4, "rank": 17, "rating": 1500, "wins": 10, "losses": 7},
    ],
}


@pytest.mark.asyncio
async def test_one_bare_call_answers_every_board() -> None:
    """The statgroup join: ONE upstream call, both boards served."""
    transport = _CountingTransport(STATGROUP_REPLY)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    stats = await adapter.player_stats("123456")
    assert stats is not None
    boards = {block.name for block in stats.blocks}
    assert {"rm_1v1", "rm_team"} <= boards
    entries = {e.key: e.value for block in stats.blocks for e in block.entries}
    assert entries["alias"] == "qmaxquique"
    assert len(transport.calls) == 1, "one bare GetPersonalStat, never one per board"


@pytest.mark.asyncio
async def test_concurrent_reads_share_one_upstream_call() -> None:
    """The thundering herd collapses: three same-second callers, ONE call."""
    transport = _CountingTransport(STATGROUP_REPLY)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    results = await asyncio.gather(*(adapter.player_stats("123456") for _ in range(3)))
    assert all(r is not None for r in results)
    assert len(transport.calls) == 1, f"the herd must share one call — got {len(transport.calls)}"


@pytest.mark.asyncio
async def test_a_second_read_inside_the_memo_window_stays_off_upstream() -> None:
    """A re-read within the window serves the memo, no new call."""
    transport = _CountingTransport(STATGROUP_REPLY)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    await adapter.player_stats("123456")
    await adapter.player_stats("123456")
    await adapter.player_stats("123456")
    assert len(transport.calls) == 1


# ---------------------------------------------------------------------------
# The game service layer: GetProfileStats through the TTL cache + single-flight
# ---------------------------------------------------------------------------

STATS = PlayerStats(
    profile_id="123",
    blocks=(StatsBlock(name="rm_1v1", entries=(StatsEntry(key="rating", value="1650"),)),),
)


class _FakeProvider:
    """Count the provider reads; answer the canned wire."""

    def __init__(self) -> None:
        self.calls = 0
        self.sync_calls = 0

    async def get_player_stats(self, profile_id: str) -> PlayerStats:
        """Serve the canned stats, counting the reads."""
        self.calls += 1
        await asyncio.sleep(0.01)  # let the herd pile up on the same miss
        return STATS

    async def sync_stats(self, profile_ids: list[str], wait: bool) -> tuple[bool, int, str, int]:
        """Serve the explicit sync; the invalidation is the servicer's."""
        self.sync_calls += 1
        return True, len(profile_ids), "", 0


class _FakeContext:
    """The servicer context surface the happy paths touch."""

    async def abort(self, code: object, details: str) -> None:
        """Fail the test: the happy path never aborts."""
        raise AssertionError(f"unexpected abort: {code} {details}")


class _ProfileRequest:
    profile_id = "123"


class _SyncRequest:
    profile_ids: ClassVar[list[str]] = ["123"]
    wait = True


def _servicer(provider: _FakeProvider) -> GameDataServicer:
    return GameDataServicer(aggregator=None, stats_provider=provider, stats_cache=StatsCache())


@pytest.mark.asyncio
async def test_the_servicer_collapses_concurrent_profile_reads() -> None:
    """The boot's three sweeps of one profile cost ONE provider call."""
    provider = _FakeProvider()
    servicer = _servicer(provider)
    replies = await asyncio.gather(
        *(
            servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
            for _ in range(3)
        )
    )
    assert provider.calls == 1, f"the single-flight must collapse the herd — got {provider.calls}"
    assert all(reply.blocks[0].name == "rm_1v1" for reply in replies)


@pytest.mark.asyncio
async def test_a_re_read_inside_the_ttl_never_leaves_the_service() -> None:
    """The TTL cache owns the window: re-reads answer from the cache."""
    provider = _FakeProvider()
    servicer = _servicer(provider)
    await servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
    await servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
    await servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
    assert provider.calls == 1


@pytest.mark.asyncio
async def test_the_explicit_sync_forces_exactly_one_refresh() -> None:
    """SyncStats invalidates the entry: the next read is ONE fresh call."""
    provider = _FakeProvider()
    servicer = _servicer(provider)
    await servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
    assert provider.calls == 1
    await servicer.SyncStats(_SyncRequest(), _FakeContext())  # type: ignore[arg-type]
    await servicer.GetProfileStats(_ProfileRequest(), _FakeContext())  # type: ignore[arg-type]
    assert provider.calls == 2, "the sync's invalidation forces one fresh read, never a stale hit"
