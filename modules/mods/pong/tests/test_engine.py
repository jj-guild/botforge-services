"""The v0 season engine's tests: the pairing, the names, the A-to-Z flow.

FakeMongo (below) narrows to the few collection operations the stack
makes (equality queries, upserts, deletes): the registry stays the
merged platform code, exercised for real; the engine is the unit.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import pytest

from botforge.core.services.tournament_registry import TournamentStateError, tournament_seed
from botforge.mods.pong.engine import PongSeasonEngine
from botforge.mods.pong.errors import (
    AlreadyValidated,
    BadScoreFormat,
    NoPendingResult,
    NotTablePlayer,
    ResultContested,
    SelfValidation,
    TableNotFound,
)
from botforge.mods.pong.pairing import NEUTRAL_TABLE_NAMES, neutral_table_names, pair_seed_adjacent
from botforge.mods.pong.roster import import_players


class FakeCursor:
    """An async-iterable cursor over a list (sort is a stable no-op)."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self._items = [dict(item) for item in items]

    def sort(self, *args: Any, **kwargs: Any) -> "FakeCursor":
        """Accept the caller's sort; the tests keep their data ordered."""
        del args, kwargs
        return self

    def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        """Iterate a private copy (the consumer mutates nothing)."""
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[dict[str, Any]]:
        for item in self._items:
            yield item


class DeleteResult:
    """The deleted-count shape the adapters read off pymongo."""

    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class FakeCollection:
    """An async collection over a dict (the stack's equality queries)."""

    def __init__(self) -> None:
        self.documents: dict[str, dict[str, Any]] = {}

    async def replace_one(self, query: dict[str, Any], document: dict[str, Any], upsert: bool) -> None:
        """Insert or replace by the query's _id (the adapters' upsert)."""
        del upsert
        self.documents[str(query["_id"])] = dict(document)

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        """Return the first equality match (or None)."""
        return next((dict(item) for item in self.documents.values() if self._matches(item, query)), None)

    def find(self, query: dict[str, Any]) -> FakeCursor:
        """Return a cursor over the equality query's matches."""
        return FakeCursor([item for item in self.documents.values() if self._matches(item, query)])

    async def delete_one(self, query: dict[str, Any]) -> int:
        """Drop the first equality match; return the dropped count."""
        for key, item in list(self.documents.items()):
            if self._matches(item, query):
                del self.documents[key]
                return 1
        return 0

    async def delete_many(self, query: dict[str, Any]) -> DeleteResult:
        """Drop every equality match; return the pymongo-shaped result."""
        keys = [key for key, item in self.documents.items() if self._matches(item, query)]
        for key in keys:
            del self.documents[key]
        return DeleteResult(len(keys))

    def _matches(self, item: dict[str, Any], query: dict[str, Any]) -> bool:
        """An equality-only match (the stack's only query kind)."""
        return all(item.get(key) == value for key, value in query.items())


class FakeDatabase:
    """A named-collection database (the adapters index by name)."""

    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        """Return (and remember) one named collection."""
        return self.collections.setdefault(name, FakeCollection())


def test_import_players_returns_the_dumped_roster() -> None:
    """Ten players, the aoe2 profile id and the live elo on every entry."""
    players = import_players()
    assert len(players) == 10
    assert players[0]["discord_id"] == "273150953233055744"
    assert players[0]["display_name"] == "APM | Aramatu"
    assert players[0]["profile"]["profile_id"] == "76561197960547142"
    assert players[0]["profile"]["current_elo"] == 1778
    assert all(player["profile"]["current_elo"] > 0 for player in players)
    assert len({player["discord_id"] for player in players}) == 10


def test_the_roster_seeds_from_the_live_elo() -> None:
    """The live rm1v1 elo drives the registry's seed (D-PONG-007)."""
    seeded = sorted(
        (
            (
                tournament_seed(
                    {
                        "tournament_elo": player["profile"]["current_elo"],
                        "tournament_elo_max": player["profile"]["max_elo"],
                    }
                ),
                player["display_name"],
            )
            for player in import_players()
        ),
        reverse=True,
    )
    assert seeded == [
        (2415, "ATH | Lighty"),
        (2381, "Sharky aoe"),
        (2354, "TabA_Leonidas"),
        (1955, "AOKI_Baobab"),
        (1950, "Mr.smeagoul"),
        (1826, "APM | Aramatu"),
        (1761, "Luldo"),
        (1730, "Lylzor"),
        (1654, "TabA_Pas Charmant"),
        (1575, "TabA_Falcostrix"),
    ]


def test_pair_seed_adjacent_sorts_then_pairs() -> None:
    """The pairs follow the (seed, name) order: adjacent seeds meet."""
    entries = [
        {"display_name": "delta", "seed": 10},
        {"display_name": "alpha", "seed": 7},
        {"display_name": "charlie", "seed": 9},
        {"display_name": "bravo", "seed": 8},
    ]
    tables, waitlist = pair_seed_adjacent(entries)
    assert [[player["display_name"] for player in table] for table in tables] == [
        ["alpha", "bravo"],
        ["charlie", "delta"],
    ]
    assert waitlist == []


def test_pair_seed_adjacent_waitlists_the_odd_player() -> None:
    """An odd roster waits at the exact slot (no reshuffle)."""
    entries = [{"display_name": f"p{index}", "seed": index} for index in range(5)]
    tables, waitlist = pair_seed_adjacent(entries)
    assert len(tables) == 2
    assert [player["display_name"] for player in waitlist] == ["p4"]


def test_neutral_table_names_are_distinct_and_deterministic() -> None:
    """The same tournament and round draw the same distinct names."""
    first = neutral_table_names(5, tournament_id="t-1", round_index=1)
    second = neutral_table_names(5, tournament_id="t-1", round_index=1)
    assert first == second
    assert len(set(first)) == 5
    assert set(first) <= set(NEUTRAL_TABLE_NAMES)


async def test_the_v0_flow_runs_a_to_z() -> None:
    """ensure -> import -> validate -> start -> open round: five tables."""
    engine = PongSeasonEngine(guild_id="guild-1", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    assert tournament["state"] == "enrolling"
    imported = await engine.import_roster(str(tournament["_id"]), players=import_players(), now=1001)
    assert imported == {"imported": 10, "kept": 0}
    validated = await engine.validate_candidates(str(tournament["_id"]), now=1002)
    assert validated == {"enrolled": 10, "participants": 10}
    started = await engine.start(str(tournament["_id"]), now=1003)
    assert started["tournament"]["state"] == "running"
    assert len(started["roster"]) == 10
    round_document = await engine.open_round(str(tournament["_id"]), now=1004)
    assert round_document["round"] == 1
    assert round_document["bo_format"] == 5
    assert round_document["map_pool_preset"] == "https://aoe2cm.net/preset/pGWoJ"
    assert len(round_document["tables"]) == 5
    assert round_document["waitlist"] == []
    names = [str(table["name"]) for table in round_document["tables"]]
    assert len(set(names)) == 5
    again = await engine.ensure_tournament(name="Test", locale="en", now=1005)
    assert str(again["_id"]) == str(tournament["_id"])
    updated = await engine.record_channels(round_document["_id"], {names[0]: "111"})
    assert updated is not None
    recorded = next(table for table in updated["tables"] if table["name"] == names[0])
    assert recorded["channel_id"] == "111"


async def test_open_round_requires_a_running_tournament() -> None:
    """A tournament still enrolling refuses the round (the machine talks)."""
    engine = PongSeasonEngine(guild_id="guild-2", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    with pytest.raises(TournamentStateError):
        await engine.open_round(str(tournament["_id"]), now=1001)


async def test_reset_tears_the_test_env_down() -> None:
    """A full cycle then reset: rounds wiped, roster dropped, no live tournament."""
    engine = PongSeasonEngine(guild_id="guild-3", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    round_document = await engine.open_round(tournament_id, now=1004)
    names = [str(table["name"]) for table in round_document["tables"]]
    await engine.record_channels(str(round_document["_id"]), {names[0]: "555"})
    summary = await engine.reset(now=1005)
    assert summary["tournament"] == "purged"
    assert summary["rounds"] == 1
    assert summary["roster"] == 10
    assert "555" in summary["channels"]
    assert await engine.live_tournament() is None
    fresh = await engine.ensure_tournament(name="Test", locale="en", now=1006)
    assert str(fresh["_id"]) != tournament_id


async def _table_with_channel(
    guild_id: str, channel_id: str
) -> tuple[PongSeasonEngine, list[dict[str, Any]]]:
    """One started tournament, its round open, one provisioned table."""
    engine = PongSeasonEngine(guild_id=guild_id, database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    round_document = await engine.open_round(tournament_id, now=1004)
    names = [str(table["name"]) for table in round_document["tables"]]
    updated = await engine.record_channels(
        str(round_document["_id"]), {names[0]: channel_id}
    )
    assert updated is not None
    return engine, list(updated["tables"][0]["players"])


async def test_table_result_pends_then_the_other_player_validates() -> None:
    """Declare, validate: the RG-RES-1/2 happy path over one table."""
    engine, players = await _table_with_channel("guild-r1", "555")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    with pytest.raises(TableNotFound):
        await engine.submit_table_result(
            channel_id="999", reporter_id=first_id, score="3-1", now=1005
        )
    with pytest.raises(NotTablePlayer):
        await engine.submit_table_result(
            channel_id="555", reporter_id="outsider", score="3-1", now=1005
        )
    with pytest.raises(BadScoreFormat):
        await engine.submit_table_result(
            channel_id="555", reporter_id=first_id, score="31", now=1005
        )
    with pytest.raises(BadScoreFormat):
        await engine.submit_table_result(
            channel_id="555", reporter_id=first_id, score="4-1", now=1005
        )
    with pytest.raises(BadScoreFormat):
        await engine.submit_table_result(
            channel_id="555", reporter_id=first_id, score="3-3", now=1005
        )

    payload = await engine.submit_table_result(
        channel_id="555", reporter_id=first_id, score="3-1", now=1005
    )
    assert payload["result"]["status"] == "pending"
    assert payload["result"]["winner"] == first_id

    with pytest.raises(SelfValidation):
        await engine.validate_table_result(
            channel_id="555", validator_id=first_id, now=1006
        )
    validated = await engine.validate_table_result(
        channel_id="555", validator_id=second_id, now=1006
    )
    assert validated["result"]["status"] == "validated"
    assert validated["result"]["validator"] == second_id
    again = await engine.validate_table_result(
        channel_id="555", validator_id=second_id, now=1007
    )
    assert again["already_validated"] is True
    with pytest.raises(AlreadyValidated):
        await engine.submit_table_result(
            channel_id="555", reporter_id=first_id, score="3-2", now=1007
        )


async def test_table_result_contest_waits_for_the_admin() -> None:
    """Contest: the result stays pending until an admin settles it."""
    engine, players = await _table_with_channel("guild-r2", "556")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    with pytest.raises(NoPendingResult):
        await engine.validate_table_result(
            channel_id="556", validator_id=first_id, now=1005
        )
    with pytest.raises(NotTablePlayer):
        await engine.contest_table_result(
            channel_id="556", contestant_id="outsider", now=1005
        )

    payload = await engine.submit_table_result(
        channel_id="556", reporter_id=first_id, score="2-3", now=1005
    )
    assert payload["result"]["winner"] == second_id
    contested = await engine.contest_table_result(
        channel_id="556", contestant_id=second_id, now=1006
    )
    assert contested["result"]["status"] == "contested"
    with pytest.raises(ResultContested):
        await engine.validate_table_result(
            channel_id="556", validator_id=second_id, now=1007
        )
    repeat = await engine.contest_table_result(
        channel_id="556", contestant_id=first_id, now=1007
    )
    assert repeat["already_contested"] is True

async def test_the_admin_arbitration_settles_and_discards_the_result() -> None:
    """Confirm settles the contested result; discard returns the clean slate."""
    engine, players = await _table_with_channel("guild-r3", "557")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    context = await engine.peek_table(channel_id="557")
    assert [str(player["discord_id"]) for player in context["players"]] == [first_id, second_id]

    with pytest.raises(NoPendingResult):
        await engine.confirm_table_result(channel_id="557", admin_id="admin", now=1005)

    await engine.submit_table_result(
        channel_id="557", reporter_id=first_id, score="3-1", now=1005
    )
    await engine.contest_table_result(channel_id="557", contestant_id=second_id, now=1006)

    confirmed = await engine.confirm_table_result(channel_id="557", admin_id="admin", now=1007)
    assert confirmed["result"]["status"] == "validated"
    assert confirmed["result"]["validator"] == "admin"
    repeat = await engine.confirm_table_result(channel_id="557", admin_id="admin", now=1008)
    assert repeat["already_validated"] is True

    discarded = await engine.discard_table_result(channel_id="557", admin_id="admin", now=1009)
    assert discarded["discarded"]["status"] == "discarded"
    assert discarded["discarded"]["score"] == "3-1"
    with pytest.raises(NoPendingResult):
        await engine.discard_table_result(channel_id="557", admin_id="admin", now=1010)

    redeclared = await engine.submit_table_result(
        channel_id="557", reporter_id=second_id, score="3-2", now=1011
    )
    assert redeclared["result"]["status"] == "pending"
    assert redeclared["result"]["winner"] == second_id

