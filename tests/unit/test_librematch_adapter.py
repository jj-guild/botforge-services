"""Unit tests for the ext-librematch live adapter.

The adapter maps raw Worlds Edge Link lobby payloads to MatchDetails,
decoding the base64+zlib slotinfo/options blobs; decode failures degrade
to serving the rest of the match data.
"""

from __future__ import annotations

import base64
import json
import struct
import zlib
from typing import Any

import httpx
import pytest

from botforge.aoe2.codecs import decode_blob, decode_options, decode_slotinfo  # noqa: F401
from botforge.core.models.game import MatchDetails, Slot
from botforge.ext_librematch.adapter import LibrematchAdapter


def _slotinfo_blob(slots: list[dict[str, Any]]) -> str:
    """Encode a slotinfo payload as the API does: base64(zlib("<N>,<json>"))."""
    payload = f"{len(slots)},{json.dumps(slots)}"
    return base64.b64encode(zlib.compress(payload.encode())).decode()


def _options_blob(pairs: list[tuple[str, str]]) -> str:
    """Encode an options payload as the API does: base64(zlib(b64(records))).

    The inner stream is a sequence of uint32 LE length-prefixed ASCII
    "<key>:<value>" records, itself base64-encoded (the double-base64
    documented by the LibreMatch wiki).
    """
    records = [f"{k}:{v}" for k, v in pairs]
    stream = bytes([len(records)]) + b"".join(struct.pack("<I", len(r.encode())) + r.encode() for r in records)
    inner = base64.b64encode(stream).decode()
    return base64.b64encode(zlib.compress(inner.encode())).decode()


def _lobby(match_id: str = "777") -> dict[str, Any]:
    """Build a raw lobby payload with blobs, as served by the API."""
    return {
        "advertiserId": match_id,
        "mapname": "Arabia",
        "slotinfo": _slotinfo_blob(
            [
                {"profileInfo.id": 8488501, "stationID": 1, "teamID": 0, "factionID": 1, "isReady": 1},
                {"profileInfo.id": 925136, "stationID": 2, "teamID": 1, "factionID": 7, "isReady": 1},
            ]
        ),
        "options": _options_blob([("8", "2"), ("10", "9"), ("29", "200"), ("42", "3")]),
    }


WORLDEDGE_REPLY = {
    "result": {"code": 0, "message": "SUCCESS"},
    "statGroups": [
        {
            "id": 1103946,
            "members": [
                {
                    "profile_id": 123456,
                    "name": "/xboxlive/XYZ",
                    "alias": "qmaxquique",
                    "country": "ar",
                    "clanlist_name": "TATO",
                }
            ],
        }
    ],
    "leaderboardStats": [
        {"profile_id": 123456, "leaderboard_id": 3, "rank": 42, "rating": 1600, "wins": 30, "losses": 25}
    ],
}


class _FakeTransport(httpx.AsyncBaseTransport):
    """Serve canned JSON responses without any network."""

    def __init__(self, payload: object) -> None:
        self._payload = payload

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Return the canned payload for every request."""
        return httpx.Response(200, json=self._payload)


def _adapter(payload: object) -> LibrematchAdapter:
    return LibrematchAdapter(base_url="https://test", transport=_FakeTransport(payload))


@pytest.mark.asyncio
async def test_match_details_decodes_blobs() -> None:
    """Slotinfo and options blobs are decoded into the MatchDetails."""
    adapter = _adapter([_lobby("777")])
    details = await adapter.match_details("777")
    assert details == MatchDetails(
        match_ref="777",
        map_name="Arabia",
        slots=(
            Slot(slot_index=1, profile_id="8488501", faction_key="1", team=0, filled=True, slot_kind="human"),
            Slot(slot_index=2, profile_id="925136", faction_key="7", team=1, filled=True, slot_kind="human"),
        ),
        options=(("8", "2"), ("10", "9"), ("29", "200"), ("42", "3")),
        started_at=0,
        match_kind="lobby",
    )


@pytest.mark.asyncio
async def test_match_details_unknown_match_returns_none() -> None:
    """An unknown match_ref degrades to None (not an error)."""
    adapter = _adapter([_lobby("777")])
    assert await adapter.match_details("unknown") is None


@pytest.mark.asyncio
async def test_undecodable_blob_degrades_to_empty() -> None:
    """An undecodable slotinfo blob serves the rest of the match."""
    lobby = _lobby("777")
    lobby["slotinfo"] = "bm90LXpsaWI="
    adapter = _adapter([lobby])
    details = await adapter.match_details("777")
    assert details is not None
    assert details.map_name == "Arabia"
    assert details.slots == ()
    assert details.options == (("8", "2"), ("10", "9"), ("29", "200"), ("42", "3"))


@pytest.mark.asyncio
async def test_list_maps_serves_distinct_lobby_maps() -> None:
    """The map catalog is the distinct maps across the current lobbies."""
    other = _lobby("778")
    other["mapname"] = "Arena"
    adapter = _adapter([_lobby("777"), other])
    maps = await adapter.list_maps()
    assert {m.map_key for m in maps} == {"Arabia", "Arena"}


@pytest.mark.asyncio
async def test_player_stats_works_without_any_api_key() -> None:
    """The community leaderboard endpoint is public: no key, still served.

    The 2026-10-16 lesson: the key gate silently rejected every profile
    while GetPersonalStat answers anyone — the key must never gate
    player_stats again (regression guard).
    """
    adapter = LibrematchAdapter(base_url="https://test", transport=_FakeTransport(WORLDEDGE_REPLY))
    stats = await adapter.player_stats("123456")
    assert stats is not None, "player_stats must work with no API key configured"
    entries = {e.key: e.value for block in stats.blocks for e in block.entries}
    assert entries["alias"] == "qmaxquique"


@pytest.mark.asyncio
async def test_player_stats_serves_identity_and_leaderboard_blocks() -> None:
    """A GetPersonalStat reply yields the identity entries plus stats blocks.

    The real reply shape (aoe-api.worldsedgelink.com,
    /community/leaderboard/GetPersonalStat): ``statGroups[].members[]``
    carries the identity (alias, country, clan), ``leaderboardStats[]``
    the per-board stats.
    """
    payload = {
        "result": {"code": 0, "message": "SUCCESS"},
        "statGroups": [
            {
                "id": 1103946,
                "name": "",
                "type": 1,
                "members": [
                    {
                        "profile_id": 12345,
                        "name": "/xboxlive/XYZ",
                        "alias": "qmaxquique",
                        "leaderboardregion_id": 4,
                        "country": "ar",
                        "clanlist_name": "TATO",
                    }
                ],
            }
        ],
        "leaderboardStats": [
            {
                "profile_id": 12345,
                "leaderboard_id": 3,
                "rank": 42,
                "rating": 1600,
                "wins": 30,
                "losses": 25,
                "streak": 3,
                "games": 55,
            }
        ],
    }
    adapter = LibrematchAdapter(base_url="https://test", transport=_FakeTransport(payload), api_key="secret")
    stats = await adapter.player_stats("12345")
    assert stats is not None
    assert stats.profile_id == "12345"
    assert stats.blocks, "at least one leaderboard block"
    block = stats.blocks[0]
    entries = {e.key: e.value for e in block.entries}
    assert entries["alias"] == "qmaxquique"
    assert entries["country"] == "ar"
    assert entries["clan"] == "TATO"
    assert entries["rank"] == "42"
    assert entries["rating"] == "1600"
    assert entries["wins"] == "30"


@pytest.mark.asyncio
async def test_player_stats_identity_only_profile_still_serves() -> None:
    """A profile known but unranked serves its identity (registration valid)."""
    payload = {
        "result": {"code": 0, "message": "SUCCESS"},
        "statGroups": [
            {
                "id": 1,
                "members": [
                    {"profile_id": 12345, "name": "/steam/XYZ", "alias": "someplayer", "country": "fr"}
                ],
            }
        ],
        "leaderboardStats": [],
    }
    adapter = LibrematchAdapter(base_url="https://test", transport=_FakeTransport(payload), api_key="secret")
    stats = await adapter.player_stats("12345")
    assert stats is not None
    entries = {e.key: e.value for e in stats.blocks[0].entries}
    assert entries["alias"] == "someplayer"


@pytest.mark.asyncio
async def test_player_stats_unknown_profile_returns_none() -> None:
    """A GetPersonalStat reply without the profile degrades to None."""
    payload = {
        "result": {"code": 0, "message": "SUCCESS"},
        "statGroups": [],
        "leaderboardStats": [],
    }
    adapter = LibrematchAdapter(base_url="https://test", transport=_FakeTransport(payload), api_key="secret")
    assert await adapter.player_stats("12345") is None


class _FakeRedis:
    """Minimal async Redis stand-in counting INCR calls per key."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.expirations: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, seconds: int) -> bool:
        self.expirations[key] = seconds
        return True


def _throttled_adapter(payload: object, max_calls: int = 1) -> tuple[LibrematchAdapter, _FakeRedis]:
    fake = _FakeRedis()
    from botforge.core.rpc.rate_limit import ProviderRateLimiter

    limiter = ProviderRateLimiter(fake, game_key="aoe2", max_calls=max_calls, window_s=60)
    return LibrematchAdapter(base_url="https://test", transport=_FakeTransport(payload), rate_limiter=limiter), fake


@pytest.mark.asyncio
async def test_rate_limit_over_budget_degrades_to_empty_lobbies() -> None:
    """Over the rate budget the lobby list degrades to empty, not an error."""
    adapter, fake = _throttled_adapter([_lobby("777")], max_calls=1)
    first = await adapter.fetch_lobbies()
    assert first  # first call within budget
    second = await adapter.fetch_lobbies()
    assert second == []  # over budget: degrade
    assert fake.counts, "the Redis counter was used (game:{game_key}:rate)"


@pytest.mark.asyncio
async def test_rate_limit_keys_carry_game_key() -> None:
    """The throttle keys are namespaced game:{game_key}:rate:* (2.4)."""
    adapter, fake = _throttled_adapter([_lobby("777")], max_calls=10)
    await adapter.fetch_lobbies()
    assert all(key.startswith("game:aoe2:rate:") for key in fake.counts)


@pytest.mark.asyncio
async def test_rate_limit_fail_open_without_limiter() -> None:
    """Without a configured limiter the adapter calls through (fail-open)."""
    adapter = _adapter([_lobby("777")])
    assert await adapter.fetch_lobbies()


@pytest.mark.asyncio
async def test_empty_base_url_never_builds_a_protocol_less_url() -> None:
    """An empty LIBREMATCH_API_URL falls back to the public default.

    The 2026-10-16 lesson: an empty base_url made every leaderboard call
    raise httpx.UnsupportedProtocol (no http(s)://) and every profile
    registration silently fail on the test env. The default stands in.
    """
    adapter = LibrematchAdapter(base_url="", transport=_FakeTransport(WORLDEDGE_REPLY))
    assert adapter._base_url.startswith("https://"), "the base url must carry its protocol"
    stats = await adapter.player_stats("123456")
    assert stats is not None, "the default base url must serve the leaderboard call"


class _CapturingTransport(httpx.AsyncBaseTransport):
    """Serve one canned JSON response, CAPTURE the request (the URL)."""

    def __init__(self, payload: object, status: int = 200) -> None:
        self._payload = payload
        self._status = status
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Record the request, answer the canned payload."""
        self.requests.append(request)
        return httpx.Response(self._status, json=self._payload)


@pytest.mark.asyncio
async def test_fetch_leaderboard_total_rides_the_standings_route() -> None:
    """The board total rides ``getLeaderBoard2``'s ``rankTotal``.

    The merlin 2026-12-02 hunt (live probe): no other route serves a
    ladder total - the two invented routes 404'd and every top% fell
    back to the bare rank. The guard pins the REAL standings route:
    ``/community/leaderboard/getLeaderBoard2`` with the NUMERIC board
    id answers ``rankTotal`` (46205 on the live RM 1v1 ladder).
    """
    payload = {
        "result": {"code": 0, "message": "SUCCESS"},
        "rankTotal": 4321,
        "leaderboardStats": [{"rank": 1, "ranktotal": 4321}],
    }
    transport = _CapturingTransport(payload)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    assert await adapter.fetch_leaderboard_total("3") == 4321
    request = transport.requests[-1]
    assert request.url.path == "/community/leaderboard/getLeaderBoard2", (
        "the total rides the standings route - the invented routes 404"
    )
    assert "leaderboard_id=3" in str(request.url), "the standings route speaks the numeric ids"

    # a reply carrying ONLY the row's ranktotal still serves the total
    transport2 = _CapturingTransport({"leaderboardStats": [{"rank": 1, "ranktotal": 900}]})
    adapter2 = LibrematchAdapter(base_url="https://test", transport=transport2)
    assert await adapter2.fetch_leaderboard_total("4") == 900

    # an EMPTY board id is a no-op - never a call
    assert await adapter.fetch_leaderboard_total("") == 0


@pytest.mark.asyncio
async def test_fetch_leaderboard_total_degrades_to_zero_on_a_transport_failure() -> None:
    """A 404 (or any transport failure) degrades to 0 - the rank alone
    renders, never an error to the caller."""
    transport = _CapturingTransport({"detail": "not found"}, status=404)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    assert await adapter.fetch_leaderboard_total("3") == 0
    assert transport.requests, "the guard above proves the call was MADE (not skipped)"


@pytest.mark.asyncio
async def test_player_stats_costs_one_bare_upstream_call() -> None:
    """The profile stats ride ONE bare call, never a per-board loop (#476).

    The old path fetched leaderboard_id 0..4 (5 upstream calls per
    profile per panel click); the bare call answers every board through
    the statgroup join.
    """
    payload = {
        "result": {"code": 0, "message": "SUCCESS"},
        "statGroups": [
            {
                "id": 1,
                "members": [
                    {
                        "profile_id": 12345,
                        "personal_statgroup_id": 77,
                        "alias": "someplayer",
                        "country": "fr",
                    }
                ],
            }
        ],
        "leaderboardStats": [
            {"statgroup_id": 77, "leaderboard_id": 0, "wins": 3, "losses": 1},
            {"statgroup_id": 77, "leaderboard_id": 1, "wins": 9, "losses": 9},
            {"statgroup_id": 77, "leaderboard_id": 3, "rating": 1650, "wins": 30, "losses": 25},
            {"statgroup_id": 77, "leaderboard_id": 4, "rating": 1400, "wins": 10, "losses": 8},
        ],
    }
    transport = _CapturingTransport(payload)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    stats = await adapter.player_stats("12345")
    assert stats is not None
    assert len(transport.requests) == 1, "ONE bare call answers every board"
    assert "leaderboard_id" not in transport.requests[0].url.params
    names = {block.name for block in stats.blocks}
    assert names == {"unranked", "rm_1v1", "rm_team"}, "the DM boards never serve"
    ratings = {
        block.name: next(e.value for e in block.entries if e.key == "rating")
        for block in stats.blocks
        if block.name != "unranked"
    }
    assert ratings == {"rm_1v1": "1650", "rm_team": "1400"}


@pytest.mark.asyncio
async def test_player_stats_raw_cache_replays_nothing() -> None:
    """A fresh raw copy stands: repeated clicks cost ZERO upstream calls."""
    transport = _CapturingTransport(WORLDEDGE_REPLY)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    first = await adapter.player_stats("123456")
    second = await adapter.player_stats("123456")
    assert first is not None and second is not None
    assert first.blocks == second.blocks
    assert len(transport.requests) == 1, "the raw TTL cache answers the replay"


@pytest.mark.asyncio
async def test_player_stats_raw_cache_expires() -> None:
    """An expired raw copy refetches (TTL 0 means every read refetches)."""
    transport = _CapturingTransport(WORLDEDGE_REPLY)
    adapter = LibrematchAdapter(base_url="https://test", transport=transport)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("LIBREMATCH_PERSONAL_STAT_TTL_S", "0")
    await adapter.player_stats("123456")
    await adapter.player_stats("123456")
    monkeypatch.undo()
    assert len(transport.requests) == 2, "a zero TTL means every read refetches"
