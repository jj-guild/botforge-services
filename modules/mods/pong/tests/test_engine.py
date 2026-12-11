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
    NoLiveTournament,
    NoPendingResult,
    NotTablePlayer,
    ResultContested,
    RoundIncomplete,
    SelfContest,
    SelfValidation,
    TableNotFound,
)
from botforge.mods.pong.pairing import (
    pair_montante_descendante,
    pair_seed_adjacent,
    pair_semi_blocked,
    table_civdraft_seed,
)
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


def _settled(name: str, winner_id: str, players: list[dict[str, Any]]) -> dict[str, Any]:
    """One two-player table with a validated result (the M/D input)."""
    return {
        "name": name,
        "players": players,
        "result": {"status": "validated", "winner": winner_id},
    }


def _named(name: str) -> dict[str, Any]:
    """One player named by their id (the tests' minimal player)."""
    return {"discord_id": name, "display_name": name, "seed": 0}


def test_pair_semi_blocked_swaps_within_each_two_table_series() -> None:
    """The semi-blocked rule, pinned on the user's example.

    Round 1: the high table seats A vs B, the low one C vs D; A and C
    win. Round 2 seats the winners together on the high table (A vs C)
    and the losers together on the low one (B vs D) - A and D stay at
    their slot, C climbs, B drops (on two tables the normal rule makes
    the same draw - the two rules only split from three tables up).
    """
    tables = [
        _settled("Low", "C", [_named("C"), _named("D")]),
        _settled("High", "A", [_named("A"), _named("B")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["B", "D"],
        ["A", "C"],
    ], "the winners meet on the high table, the losers on the low one"
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("B", "down", "High"),
        ("D", "stay", "Low"),
        ("A", "stay", "High"),
        ("C", "up", "Low"),
    ], "each player carries their move and their origin table"


def test_pair_semi_blocked_groups_the_lowest_three_tables_on_an_odd_count() -> None:
    """An odd count groups the lowest three tables (the owner's direction, 2026-12-11).

    No forced rematch: the group rides the chain movement internally -
    the bottom's loser stays, the top's winner stays, the middles
    walk - exactly the normal rule confined to the group's bounds.
    """
    tables = [
        _settled("R2-T1", "e", [_named("e"), _named("f")]),
        _settled("R2-T2", "c", [_named("c"), _named("d")]),
        _settled("R2-T3", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["d", "f"],
        ["e", "b"],
        ["a", "c"],
    ], "the three lowest tables chain internally"
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("d", "down", "R2-T2"),
        ("f", "stay", "R2-T1"),
        ("e", "up", "R2-T1"),
        ("b", "down", "R2-T3"),
        ("a", "stay", "R2-T3"),
        ("c", "up", "R2-T2"),
    ], "the group's extremes stay, its middles walk one table"


def test_pair_semi_blocked_seals_the_series_above_the_group_on_five_tables() -> None:
    """Five tables: the chain group rides the bottom, the top pair seals.

    Tables 1-3 chain internally; tables 4-5 stay a sealed 2-table
    series - nobody crosses the group/series boundary.
    """
    tables = [
        _settled(f"T{i}", f"w{i}", [_named(f"w{i}"), _named(f"l{i}")])
        for i in range(1, 6)
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["l2", "l1"],
        ["w1", "l3"],
        ["w3", "w2"],
        ["l5", "l4"],
        ["w5", "w4"],
    ], "the lowest three chain, the top two seal their boundary"
    assert waitlist == []
    moves = {player["display_name"]: player["move"] for pair in pairs for player in pair}
    assert moves == {
        "l1": "stay",
        "l2": "down",
        "w1": "up",
        "l3": "down",
        "w3": "stay",
        "w2": "up",
        "l4": "stay",
        "l5": "down",
        "w5": "stay",
        "w4": "up",
    }, "the group walks its chain, the series swaps, the boundary holds"


def test_pair_semi_blocked_seats_the_waiting_player_at_the_lowest_losers_seat() -> None:
    """A waiting player returns at the lowest table; its loser waits."""
    tables = [
        _settled("T1", "c", [_named("c"), _named("d")]),
        _settled("T2", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [_named("w")])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["b", "w"],
        ["a", "c"],
    ], "the waiting player takes the lowest loser's seat"
    assert [player["display_name"] for player in waitlist] == ["d"]
    assert waitlist[0]["move"] == "waitlisted"
    assert [player["move"] for pair in pairs for player in pair] == [
        "down",
        "rejoin",
        "stay",
        "up",
    ]


def test_pair_semi_blocked_refuses_an_unsettled_table() -> None:
    """Anything short of a validated result refuses the M/D door."""
    tables = [
        {"name": "T1", "players": [_named("c"), _named("d")], "result": {"status": "pending"}},
    ]
    with pytest.raises(ValueError, match="no validated result"):
        pair_semi_blocked(tables, [])
    tables[0]["result"] = None
    with pytest.raises(ValueError, match="no validated result"):
        pair_semi_blocked(tables, [])


def test_pair_montante_descendante_walks_the_whole_chain() -> None:
    """The NORMAL rule: every winner climbs one table, every loser drops one.

    On four tables the movement crosses every boundary: the winners'
    stream flows towards the top (w3 stays - nothing sits above), the
    losers' towards the bottom (l0 stays - nothing sits below); the
    stayer keeps their slot, the mover inherits the outgoing seat.
    """
    tables = [
        _settled("T0", "w0", [_named("w0"), _named("l0")]),
        _settled("T1", "w1", [_named("w1"), _named("l1")]),
        _settled("T2", "w2", [_named("w2"), _named("l2")]),
        _settled("T3", "w3", [_named("w3"), _named("l3")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["l1", "l0"],
        ["w0", "l2"],
        ["w1", "l3"],
        ["w3", "w2"],
    ], "the chain crosses every series boundary"
    assert waitlist == []
    moves = {player["display_name"]: player["move"] for pair in pairs for player in pair}
    assert moves == {
        "l0": "stay",
        "l1": "down",
        "w0": "up",
        "l2": "down",
        "w1": "up",
        "l3": "down",
        "w3": "stay",
        "w2": "up",
    }, "the extremes stay, everyone else walks one table"
    origins = {
        player["display_name"]: player["moved_from"] for pair in pairs for player in pair
    }
    assert origins["l1"] == "T1" and origins["w0"] == "T0" and origins["w3"] == "T3"


def test_pair_montante_descendante_on_two_tables_seats_the_owners_example() -> None:
    """The user's pinned example rides the normal rule unchanged.

    Round 1: the high table seats A vs B, the low one C vs D; A and C
    win. Round 2 seats A vs C on the high table and B vs D on the low
    one - A and D keep their slot, C climbs, B drops (the semi-blocked
    rule draws the same on two tables).
    """
    tables = [
        _settled("Low", "C", [_named("C"), _named("D")]),
        _settled("High", "A", [_named("A"), _named("B")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["B", "D"],
        ["A", "C"],
    ]
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("B", "down", "High"),
        ("D", "stay", "Low"),
        ("A", "stay", "High"),
        ("C", "up", "Low"),
    ]


def test_pair_montante_descendante_seats_the_waiting_player_at_the_bottom_losers_seat() -> None:
    """The rejoining player takes the bottom loser's seat; that loser waits."""
    tables = [
        _settled("T1", "c", [_named("c"), _named("d")]),
        _settled("T2", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [_named("z")])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["b", "z"],
        ["a", "c"],
    ], "the waiting player takes the bottom table's loser seat"
    assert [player["display_name"] for player in waitlist] == ["d"]
    assert waitlist[0]["move"] == "waitlisted"


def test_pair_montante_descendante_refuses_an_unsettled_table() -> None:
    """The normal door refuses anything short of a validated result too."""
    tables = [
        _settled("T1", "c", [_named("c"), _named("d")]),
        {"name": "T2", "players": [_named("a"), _named("b")], "result": {"status": "pending"}},
    ]
    with pytest.raises(ValueError, match="no validated result"):
        pair_montante_descendante(tables, [])


def test_the_table_civdraft_seed_replays_the_document_not_the_cycle() -> None:
    """D-PONG-009: the seed replays from the round document, never
    across cycles - a fresh round with the same id (the kept-enrollment
    reset, #505) draws fresh civs."""
    round_document = {"_id": "tournament:g:pong:2:round:1", "created_at": 1765432100}
    table = {"name": "R1-T1"}
    assert table_civdraft_seed(round_document, table) == (
        "tournament:g:pong:2:round:1:R1-T1:1765432100"
    )
    fresh_cycle = {**round_document, "created_at": 1765439999}
    assert table_civdraft_seed(fresh_cycle, table) != table_civdraft_seed(round_document, table)
    other_table = {**table, "name": "R1-T2"}
    assert table_civdraft_seed(round_document, other_table) != table_civdraft_seed(
        round_document, table
    )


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
    assert round_document["move_policy"] == "seed_adjacent", "round 1 carries no movement"
    assert round_document["bo_format"] == 5
    assert round_document["map_pool_preset"] == "https://aoe2cm.net/preset/pGWoJ"
    additions = [str(item) for item in round_document["civ_draft_pool_additions"] or []]
    assert "Shu" in additions, "the round document carries the declared pool additions"
    assert len(round_document["tables"]) == 5
    assert round_document["waitlist"] == []
    names = [str(table["name"]) for table in round_document["tables"]]
    assert len(set(names)) == 5
    assert names == [f"R1-T{position + 1}" for position in range(5)], (
        "the tables carry the R{round}-T{n} names (D-PONG-014 revised)"
    )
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
    with pytest.raises(SelfContest):
        await engine.contest_table_result(
            channel_id="556", contestant_id=first_id, now=1006
        )
    contested = await engine.contest_table_result(
        channel_id="556", contestant_id=second_id, now=1006
    )
    assert contested["result"]["status"] == "contested"
    with pytest.raises(ResultContested):
        await engine.validate_table_result(
            channel_id="556", validator_id=second_id, now=1007
        )
    with pytest.raises(SelfContest):
        await engine.contest_table_result(
            channel_id="556", contestant_id=first_id, now=1007
        )
    repeat = await engine.contest_table_result(
        channel_id="556", contestant_id=second_id, now=1007
    )
    assert repeat["already_contested"] is True

async def test_the_admin_override_forces_the_result_on_a_silent_table() -> None:
    """The admin's single arbitration move: force the final score (RG-RES-2)."""
    engine, players = await _table_with_channel("guild-r3", "557")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    context = await engine.peek_table(channel_id="557")
    assert [str(player["discord_id"]) for player in context["players"]] == [first_id, second_id]

    with pytest.raises(TableNotFound):
        await engine.override_table_result(
            channel_id="999", admin_id="admin", score="3-0", now=1005
        )
    with pytest.raises(BadScoreFormat):
        await engine.override_table_result(
            channel_id="557", admin_id="admin", score="31", now=1005
        )

    # a table that declares nothing settles the same way (the forfeit door)
    forced = await engine.override_table_result(
        channel_id="557", admin_id="admin", score="3-0", now=1005
    )
    assert forced["forced"] is True
    assert forced["result"]["status"] == "validated"
    assert forced["result"]["score"] == "3-0"
    assert forced["result"]["winner"] == first_id
    assert forced["result"]["reporter"] == ""

    # the admin owns the final word: a fresh forced score over a validated one
    again = await engine.override_table_result(
        channel_id="557", admin_id="admin", score="0-3", now=1006
    )
    assert again["result"]["score"] == "0-3"
    assert again["result"]["winner"] == second_id


async def test_the_admin_override_settles_a_contested_result() -> None:
    """A contested result settles through the admin's forced score (RG-RES-2)."""
    engine, players = await _table_with_channel("guild-r4", "558")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    await engine.submit_table_result(
        channel_id="558", reporter_id=first_id, score="3-1", now=1005
    )
    await engine.contest_table_result(
        channel_id="558", contestant_id=second_id, now=1006
    )

    forced = await engine.override_table_result(
        channel_id="558", admin_id="admin", score="1-3", now=1007
    )
    assert forced["forced"] is True
    assert forced["result"]["status"] == "validated"
    assert forced["result"]["winner"] == second_id
    assert forced["result"]["reporter"] == first_id
    assert forced["result"]["contested_by"] == second_id
    assert forced["result"]["validator"] == "admin"
    with pytest.raises(AlreadyValidated):
        await engine.submit_table_result(
            channel_id="558", reporter_id=first_id, score="3-2", now=1008
        )


async def test_the_archived_salons_sweep_after_the_retention() -> None:
    """Validation archives the salon; the sweeper deletes past retention."""
    engine, _players = await _table_with_channel("guild-r5", "559")

    assert await engine.sweepable_salons(now=2000) == []

    archived = await engine.archive_salon(channel_id="559", now=1005)
    assert archived["retention_days"] == 7
    assert archived["result"] == {}

    # inside the retention window: nothing to sweep
    assert await engine.sweepable_salons(now=1005 + 6 * 86400) == []
    due = await engine.sweepable_salons(now=1005 + 8 * 86400)
    assert [item["channel_id"] for item in due] == ["559"]

    await engine.mark_salon_deleted(channel_id="559", now=2000)
    assert await engine.sweepable_salons(now=1005 + 8 * 86400) == []


async def test_the_elo_refresh_ratchets_and_reseeds_the_roster() -> None:
    """update_roster_elo: the ratings ratchet, the seeds follow (D-PONG-007/013)."""
    engine, players = await _table_with_channel("guild-r6", "560")
    first_id = str(players[0]["discord_id"])
    roster = await engine.live_roster()
    assert len(roster) == 10
    entry = next(item for item in roster if str(item.get("discord_id")) == first_id)
    prior_elo = int((entry.get("profile") or {}).get("current_elo") or 0)
    prior_seed = int(entry.get("seed") or 0)

    # no live tournament on a fresh engine: the typed door
    fresh = PongSeasonEngine(guild_id="guild-r6-fresh", database=FakeDatabase())
    with pytest.raises(NoLiveTournament):
        await fresh.update_roster_elo([], now=1010)

    summary = await engine.update_roster_elo(
        [
            {
                "discord_id": first_id,
                "current_elo": prior_elo + 300,
                "max_elo": prior_elo + 300,
            }
        ],
        now=1010,
    )
    assert summary["updated"] == 1
    assert summary["unchanged"] == 0
    assert summary["unknown"] == 9
    refreshed = next(item for item in summary["roster"] if str(item.get("discord_id")) == first_id)
    assert refreshed["current_elo"] == prior_elo + 300
    assert refreshed["max_elo"] == prior_elo + 300
    assert refreshed["seed"] > prior_seed

    # the ratchet never walks backwards (D-PONG-051): the same snapshot
    # changes nothing on a second pass
    again = await engine.update_roster_elo(
        [
            {
                "discord_id": first_id,
                "current_elo": prior_elo + 300,
                "max_elo": prior_elo + 300,
            }
        ],
        now=1011,
    )
    assert again["updated"] == 0
    assert again["unchanged"] == 1
    assert again["unknown"] == 9


async def _started_engine(guild_id: str) -> tuple[PongSeasonEngine, str]:
    """One started tournament with its test roster enrolled (no round yet)."""
    engine = PongSeasonEngine(guild_id=guild_id, database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    return engine, tournament_id


async def _completed_round(guild_id: str) -> tuple[PongSeasonEngine, str, dict[str, Any]]:
    """One started tournament, its first round open and fully forced."""
    engine, tournament_id = await _started_engine(guild_id)
    round_document = await engine.open_round(tournament_id, now=1004)
    names = [str(table["name"]) for table in round_document["tables"]]
    channels = {name: f"{guild_id}:c{index}" for index, name in enumerate(names)}
    updated = await engine.record_channels(str(round_document["_id"]), channels)
    assert updated is not None
    for index, table in enumerate(updated["tables"]):
        # the admin's forced score settles each table (validated, the M/D door)
        score = "3-0" if index % 2 == 0 else "0-3"
        await engine.override_table_result(
            channel_id=str(table["channel_id"]), admin_id="999", score=score, now=1005 + index
        )
    settled = await engine._load_round(str(round_document["_id"]))
    assert settled is not None
    assert all(
        str(table["result"]["status"]) == "validated" for table in settled["tables"]
    ), "the admin's forced scores settle the whole round"
    return engine, tournament_id, settled


async def test_the_pairing_preview_projects_the_first_round_without_persisting() -> None:
    """pairing_preview: the round-1 draw the opening would make, stored nowhere."""
    engine, tournament_id = await _started_engine("guild-r7")
    assert await engine._load_rounds(tournament_id) == []

    preview = await engine.pairing_preview()
    assert preview["round"] == 1
    assert preview["move_policy"] == "seed_adjacent", "the round-1 draw carries no movement"
    assert len(preview["tables"]) == 5
    assert all(len(table["players"]) == 2 for table in preview["tables"])
    assert preview["waitlist"] == []
    assert all(
        int(player.get("current_elo") or 0) > 0
        for table in preview["tables"]
        for player in table["players"]
    )

    # nothing persisted: the rounds collection still carries no round
    assert await engine._load_rounds(tournament_id) == []

    # the projection matches the real opening's pairs (seed-adjacent)
    opened = await engine.open_round(tournament_id, now=1006)
    assert [
        [player["display_name"] for player in table["players"]] for table in opened["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ]


async def test_the_preview_and_the_opening_refuse_an_incomplete_previous_round() -> None:
    """A previous round with an unsettled table keeps the M/D door shut."""
    engine, tournament_id = await _started_engine("guild-r7b")
    await engine.open_round(tournament_id, now=1004)

    with pytest.raises(RoundIncomplete):
        await engine.pairing_preview()
    with pytest.raises(RoundIncomplete):
        await engine.open_round(tournament_id, now=1007)
    assert len(await engine._load_rounds(tournament_id)) == 1, "the refusal persists nothing"


async def test_the_completed_round_walks_the_montante_descendante() -> None:
    """Round 2 defaults to the NORMAL movement: the whole chain walks.

    Every winner climbs one table and every loser drops one, across
    every boundary (the owner's split, pinned 2026-12-11); the top
    winner and the bottom loser stay. The round document pins the
    applied policy for the audit.
    """
    engine, tournament_id, first = await _completed_round("guild-r11")

    preview = await engine.pairing_preview()
    assert preview["round"] == 2
    assert preview["move_policy"] == "classic"
    assert len(preview["tables"]) == 5
    assert preview["waitlist"] == []

    # the projection equals the pure rule over the settled first round
    expected_pairs, _expected_waitlist = pair_montante_descendante(
        list(first["tables"]), list(first["waitlist"])
    )
    assert [[player["display_name"] for player in table["players"]] for table in preview["tables"]] == [
        [player["display_name"] for player in pair] for pair in expected_pairs
    ]

    # every winner climbs one table and every loser drops one, across
    # every boundary; the extremes stay seated
    seated = {
        player["display_name"]: table_index
        for table_index, table in enumerate(preview["tables"])
        for player in table["players"]
    }
    for index, table in enumerate(first["tables"]):
        winner = next(
            player["display_name"]
            for player in table["players"]
            if str(player["discord_id"]) == str(table["result"]["winner"])
        )
        loser = next(
            player["display_name"]
            for player in table["players"]
            if str(player["discord_id"]) != str(table["result"]["winner"])
        )
        top = index == len(first["tables"]) - 1
        bottom = index == 0
        assert seated[winner] == (index if top else index + 1), "the winner climbs one table"
        assert seated[loser] == (index if bottom else index - 1), "the loser drops one table"
    for table in preview["tables"]:
        for player in table["players"]:
            assert player["move"] in ("up", "down", "stay")

    # the preview stores nothing: the rounds collection still holds one round
    assert len(await engine._load_rounds(tournament_id)) == 1

    # the real opening seats exactly the previewed pairs, moves and policy
    # pinned on the document for the audit
    opened = await engine.open_round(tournament_id, now=1010)
    assert opened["round"] == 2
    assert opened["move_policy"] == "classic", "the default policy lands on the document"
    assert [
        [player["display_name"] for player in table["players"]] for table in opened["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ]
    assert all(
        player.get("move") in ("up", "down", "stay")
        for table in opened["tables"]
        for player in table["players"]
    ), "the round document pins each player's move"
    assert all(
        table["result"] in (None, {}) for table in opened["tables"]
    ), "the new round's tables start resultless"

    # a third round stays shut until round 2 settles
    with pytest.raises(RoundIncomplete):
        await engine.open_round(tournament_id, now=1011)


async def test_the_opening_honors_the_semi_blocked_pick() -> None:
    """The semi-blocked pick seals the 2-table series (the explicit choice).

    On the odd five-table count the lowest THREE tables group on the
    chain (the owner's direction, 2026-12-11: no frozen rematch) and
    the top pair stays sealed - the boundary the normal rule crosses.
    """
    engine, tournament_id, first = await _completed_round("guild-r11b")

    preview = await engine.pairing_preview(move_policy="semi_blocked")
    assert preview["round"] == 2
    assert preview["move_policy"] == "semi_blocked"

    expected_pairs, _expected_waitlist = pair_semi_blocked(
        list(first["tables"]), list(first["waitlist"])
    )
    assert [[player["display_name"] for player in table["players"]] for table in preview["tables"]] == [
        [player["display_name"] for player in pair] for pair in expected_pairs
    ], "the projection carries the sealed 2-table series"

    opened = await engine.open_round(tournament_id, now=1010, move_policy="semi_blocked")
    assert opened["move_policy"] == "semi_blocked", "the picked policy lands on the document"
    assert not all(
        player["move"] == "stay" for player in opened["tables"][0]["players"]
    ), "the odd count groups the lowest three tables instead of freezing a rematch"
    group_origins = {f"R1-T{index}" for index in (1, 2, 3)}
    series_origins = {f"R1-T{index}" for index in (4, 5)}
    for position, table in enumerate(opened["tables"]):
        origins = group_origins if position < 3 else series_origins
        for player in table["players"]:
            if player.get("moved_from"):
                assert player["moved_from"] in origins, (
                    "the group chains internally and the series stays sealed"
                )
    assert all(
        player.get("move") in ("up", "down", "stay")
        for table in opened["tables"]
        for player in table["players"]
    )


async def test_an_unknown_move_policy_refuses() -> None:
    """Anything but classic/semi_blocked refuses the opening door."""
    engine, tournament_id, _first = await _completed_round("guild-r11c")
    with pytest.raises(ValueError, match="unknown move policy"):
        await engine.open_round(tournament_id, now=1010, move_policy="bogus")
    assert len(await engine._load_rounds(tournament_id)) == 1, "the refusal persists nothing"


async def test_the_preview_needs_a_running_tournament() -> None:
    """The projection door stays shut until the season actually runs."""
    fresh = PongSeasonEngine(guild_id="guild-r8-fresh", database=FakeDatabase())
    with pytest.raises(NoLiveTournament):
        await fresh.pairing_preview()

    engine = PongSeasonEngine(guild_id="guild-r8", database=FakeDatabase())
    await engine.ensure_tournament(name="Test", locale="en", now=1000)
    with pytest.raises(TournamentStateError):
        await engine.pairing_preview()


async def test_the_civ_draft_base_preset_reads_the_declared_setting() -> None:
    """civ_draft_base_preset: the declared base (mod.yaml) the drafts draw from."""
    engine = PongSeasonEngine(guild_id="guild-r9", database=FakeDatabase())
    base = engine.civ_draft_base_preset()
    assert base.startswith("https://"), "the declared base must carry its protocol"
    assert "/preset/" in base, "the declared base must point at one preset"


async def test_the_civ_draft_pool_additions_read_the_declared_setting() -> None:
    """civ_draft_pool_additions: the declared extras (mod.yaml) widen the pool."""
    engine = PongSeasonEngine(guild_id="guild-r10", database=FakeDatabase())
    additions = engine.civ_draft_pool_additions()
    assert additions and all(isinstance(item, str) for item in additions), (
        "the declared additions must be a non-empty list of names"
    )
    assert "Shu" in additions, "the additions cover the Three Kingdoms civs"
    assert "Varangians" in additions, "the additions cover the 2026 Viking civs"
    # the Chronicles-only civs never ride a pool: they only play with the
    # Chronicles mod, never on the 1v1 ladder (pinned 2026-12-11)
    assert "Puru" not in additions, "the Chronicles-only Puru stays out"
    assert "Macedonians" not in additions, "the Chronicles-only Macedonians stays out"
    assert "Thracians" not in additions, "the Chronicles-only Thracians stays out"
