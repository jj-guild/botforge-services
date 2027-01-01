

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
from botforge.mods.pong.engine import PongSeasonEngine, _round_deadline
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
    ScheduleAlreadyConfirmed,
    ScheduleSelfConfirm,
    SelfContest,
    SelfValidation,
    StartEmpty,
    TableNotFound,
    TooManyCasts,
)
from botforge.mods.pong.grpc import PongServiceImpl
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
    """Ten players, the relic profile id and the live elo on every entry."""
    players = import_players()
    assert len(players) == 10
    assert players[0]["discord_id"] == "273150953233055744"
    assert players[0]["display_name"] == "APM | Aramatu"
    # the aoe2 relic profile id (the stats API's and Insights' namespace,
    # resolved off the steam id) - NOT the steam id the dump carried
    assert players[0]["profile"]["profile_id"] == "1326949"
    assert players[0]["profile"]["current_elo"] == 1778
    assert all(player["profile"]["current_elo"] > 0 for player in players)
    assert len({player["discord_id"] for player in players}) == 10
    # the mapping is COMPLETE (the 2026-12-15 round resolved the last
    # four drifted aliases off the organizer's names): every player
    # carries a relic id - the Insights links and the stats refresh
    # address the whole roster
    assert all(player["profile"]["profile_id"] for player in players), (
        "an empty profile id would hide the Insights link"
    )
    assert {player["profile"]["profile_id"] for player in players} == {
        "1326949",
        "1915175",
        "14834421",
        "255370",
        "1517585",
        "9702563",
        "1210686",
        "738035",
        "9948633",
        "1715738",
    }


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
        (2415, "ARC.Lighty"),
        (2381, "Sharky aoe"),
        (2354, "TabA_Leonidas"),
        (1955, "AOKI_Totor"),
        (1950, "Mr.smeagoul"),
        (1826, "APM | Aramatu"),
        (1761, "Luldo"),
        (1730, "Lylzor"),
        (1654, "Le Zèbre Champion"),
        (1575, "TabA_Falcostrix"),
    ]


def test_pair_seed_adjacent_sorts_then_pairs() -> None:
    """The pairs follow the (seed, name) DESCENDING order: T1 seats the top.

    The ladder reads top-down (the owner's direction, 2026-12-15):
    the two highest seeds meet on T1, the two lowest on Tn, the
    adjacent levels meet.
    """
    entries = [
        {"display_name": "delta", "seed": 10},
        {"display_name": "alpha", "seed": 7},
        {"display_name": "charlie", "seed": 9},
        {"display_name": "bravo", "seed": 8},
    ]
    tables, waitlist = pair_seed_adjacent(entries)
    assert [[player["display_name"] for player in table] for table in tables] == [
        ["delta", "charlie"],
        ["bravo", "alpha"],
    ]
    assert waitlist == []


def test_pair_seed_adjacent_waitlists_the_odd_player() -> None:
    """An odd roster waits at the exact slot: the LOWEST level waits."""
    entries = [{"display_name": f"p{index}", "seed": index} for index in range(5)]
    tables, waitlist = pair_seed_adjacent(entries)
    assert len(tables) == 2
    assert [player["display_name"] for player in tables[0]] == ["p4", "p3"]
    assert [player["display_name"] for player in waitlist] == ["p0"]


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
    """The semi-blocked rule, pinned on the user's example (top-down).

    Round 1: the high table seats A vs B, the low one C vs D; A and C
    win. Round 2 seats the winners together on the high table (A vs C)
    and the losers together on the low one (B vs D) - A and D stay at
    their slot, C climbs, B drops (on two tables the normal rule makes
    the same draw - the two rules only split from three tables up).
    """
    tables = [
        _settled("High", "A", [_named("A"), _named("B")]),
        _settled("Low", "C", [_named("C"), _named("D")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["A", "C"],
        ["B", "D"],
    ], "the winners meet on the high table, the losers on the low one"
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("A", "stay", "High"),
        ("C", "up", "Low"),
        ("B", "down", "High"),
        ("D", "stay", "Low"),
    ], "each player carries their move and their origin table"


def test_pair_semi_blocked_chains_the_bottom_three_tables_on_an_odd_count() -> None:
    """An odd count chains the BOTTOM three tables (the owner's direction, 2026-12-11).

    No forced rematch: the group rides the chain movement internally -
    the group's top winner stays, the group's bottom loser stays, the
    middles walk - exactly the normal rule confined to the group's
    bounds (T1 = the top, Tn = the bottom, 2026-12-15).
    """
    tables = [
        _settled("R2-T1", "e", [_named("e"), _named("f")]),
        _settled("R2-T2", "c", [_named("c"), _named("d")]),
        _settled("R2-T3", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["e", "c"],
        ["a", "f"],
        ["d", "b"],
    ], "the three tables chain internally"
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("e", "stay", "R2-T1"),
        ("c", "up", "R2-T2"),
        ("a", "up", "R2-T3"),
        ("f", "down", "R2-T1"),
        ("d", "down", "R2-T2"),
        ("b", "stay", "R2-T3"),
    ], "the group's extremes stay, its middles walk one table"


def test_pair_semi_blocked_seals_the_series_above_the_group_on_five_tables() -> None:
    """Five tables: the top pair seals, the bottom three chain.

    Tables 1-2 stay a sealed 2-table series at the top; tables 3-5
    (the bottom three) chain internally - nobody crosses the
    series/group boundary.
    """
    tables = [
        _settled(f"T{i}", f"w{i}", [_named(f"w{i}"), _named(f"l{i}")])
        for i in range(1, 6)
    ]
    pairs, waitlist = pair_semi_blocked(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["w1", "w2"],
        ["l1", "l2"],
        ["w3", "w4"],
        ["w5", "l3"],
        ["l4", "l5"],
    ], "the top two seal their series, the bottom three chain"
    assert waitlist == []
    moves = {player["display_name"]: player["move"] for pair in pairs for player in pair}
    assert moves == {
        "w1": "stay",
        "w2": "up",
        "l1": "down",
        "l2": "stay",
        "w3": "stay",
        "w4": "up",
        "w5": "up",
        "l3": "down",
        "l4": "down",
        "l5": "stay",
    }, "the series swaps, the group walks its chain, the boundary holds"


def test_pair_semi_blocked_seats_the_waiting_player_at_the_bottom_losers_seat() -> None:
    """A waiting player returns at the BOTTOM table; its loser waits."""
    tables = [
        _settled("T1", "c", [_named("c"), _named("d")]),
        _settled("T2", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_semi_blocked(tables, [_named("w")])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["c", "a"],
        ["d", "w"],
    ], "the waiting player takes the bottom table's loser seat"
    assert [player["display_name"] for player in waitlist] == ["b"]
    assert waitlist[0]["move"] == "waitlisted"
    assert [player["move"] for pair in pairs for player in pair] == [
        "stay",
        "up",
        "down",
        "rejoin",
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

    On four tables the movement crosses every boundary (T1 = the
    top, T4 = the bottom, the owner's direction 2026-12-15): the
    winners' stream flows towards T1 (w1 stays - nothing sits above),
    the losers' towards T4 (l4 stays - nothing sits below); the
    stayer keeps their slot, the mover inherits the outgoing seat.
    """
    tables = [
        _settled("T1", "w1", [_named("w1"), _named("l1")]),
        _settled("T2", "w2", [_named("w2"), _named("l2")]),
        _settled("T3", "w3", [_named("w3"), _named("l3")]),
        _settled("T4", "w4", [_named("w4"), _named("l4")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["w1", "w2"],
        ["w3", "l1"],
        ["w4", "l2"],
        ["l3", "l4"],
    ], "the chain crosses every series boundary"
    assert waitlist == []
    moves = {player["display_name"]: player["move"] for pair in pairs for player in pair}
    assert moves == {
        "w1": "stay",
        "w2": "up",
        "w3": "up",
        "l1": "down",
        "w4": "up",
        "l2": "down",
        "l3": "down",
        "l4": "stay",
    }, "the extremes stay, everyone else walks one table"
    origins = {
        player["display_name"]: player["moved_from"] for pair in pairs for player in pair
    }
    assert origins["w2"] == "T2" and origins["l1"] == "T1" and origins["l4"] == "T4"


def test_pair_montante_descendante_on_two_tables_seats_the_owners_example() -> None:
    """The user's pinned example rides the normal rule (top-down).

    Round 1: the high table seats A vs B, the low one C vs D; A and C
    win. Round 2 seats A vs C on the high table and B vs D on the low
    one - A and D keep their slot, C climbs, B drops (the semi-blocked
    rule draws the same on two tables).
    """
    tables = [
        _settled("High", "A", [_named("A"), _named("B")]),
        _settled("Low", "C", [_named("C"), _named("D")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["A", "C"],
        ["B", "D"],
    ]
    assert waitlist == []
    moves = [(player["display_name"], player["move"], player["moved_from"])
             for pair in pairs for player in pair]
    assert moves == [
        ("A", "stay", "High"),
        ("C", "up", "Low"),
        ("B", "down", "High"),
        ("D", "stay", "Low"),
    ]


def test_pair_montante_descendante_seats_the_waiting_player_at_the_bottom_losers_seat() -> None:
    """The rejoining player takes the bottom loser's seat; that loser waits."""
    tables = [
        _settled("T1", "c", [_named("c"), _named("d")]),
        _settled("T2", "a", [_named("a"), _named("b")]),
    ]
    pairs, waitlist = pair_montante_descendante(tables, [_named("z")])
    assert [[player["display_name"] for player in pair] for pair in pairs] == [
        ["c", "a"],
        ["d", "z"],
    ], "the waiting player takes the bottom table's loser seat"
    assert [player["display_name"] for player in waitlist] == ["b"]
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
    assert round_document["tournament_locale"] == "en", (
        "the round document carries the tournament's locale (the owner's 2026-12-15 direction)"
    )
    assert int(round_document["deadline"]) > 1004, "the round document carries its deadline"
    # the ladder reads top-down (T1 = the highest level): the two best
    # seeds meet on R1-T1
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
    assert [player["display_name"] for player in round_document["tables"][0]["players"]] == [
        seeded[0][1],
        seeded[1][1],
    ], "T1 seats the top of the ladder"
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
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000, from_tester=True)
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


async def test_the_matching_declaration_validates_the_standing_result() -> None:
    """The other player's SAME score is their validation (the owner's

    2026-12-28 evening direction): a matching declaration never
    replaces the standing one - it validates it at once, the original
    keeps its reporter and a DIFFERENT score stays a fresh
    declaration the other player validates (RG-RES-2).
    """
    engine, players = await _table_with_channel("guild-r10", "570")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    payload = await engine.submit_table_result(
        channel_id="570", reporter_id=first_id, score="3-1", now=1005
    )
    assert payload["result"]["status"] == "pending"
    assert payload["result"]["reporter"] == first_id

    # the SAME score by the OTHER player: the agreement validates the
    # standing declaration - no second pending declaration rides
    agreed = await engine.submit_table_result(
        channel_id="570", reporter_id=second_id, score="3-1", now=1006
    )
    assert agreed["agreed"] is True
    assert agreed["result"]["status"] == "validated"
    assert agreed["result"]["reporter"] == first_id
    assert agreed["result"]["validator"] == second_id
    assert agreed["result"]["validated_at"] == 1006
    assert agreed["result"]["winner"] == first_id

    # the validated table refuses any fresh declaration (RG-RES-2)
    with pytest.raises(AlreadyValidated):
        await engine.submit_table_result(
            channel_id="570", reporter_id=second_id, score="3-2", now=1007
        )

    # a DIFFERENT score stays a fresh declaration facing its own
    # validation: the replace flow keeps ruling the disagreement
    other, players = await _table_with_channel("guild-r11", "571")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])
    await other.submit_table_result(
        channel_id="571", reporter_id=first_id, score="3-1", now=1005
    )
    replaced = await other.submit_table_result(
        channel_id="571", reporter_id=second_id, score="1-3", now=1006
    )
    assert "agreed" not in replaced
    assert replaced["result"]["status"] == "pending"
    assert replaced["result"]["reporter"] == second_id
    assert replaced["result"]["validator"] == ""
    validated = await other.validate_table_result(
        channel_id="571", validator_id=first_id, now=1007
    )
    assert validated["result"]["status"] == "validated"


async def test_the_contest_resolves_when_the_contestant_redeclares_the_same_score() -> None:
    """A contested result settles by agreement (the owner's 2026-12-28

    evening direction): the contestant re-declaring the SAME score
    validates the standing declaration - the contest resolves
    without an admin and the audit trail keeps the contested marks.
    """
    engine, players = await _table_with_channel("guild-r12", "572")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    await engine.submit_table_result(
        channel_id="572", reporter_id=first_id, score="3-1", now=1005
    )
    contested = await engine.contest_table_result(
        channel_id="572", contestant_id=second_id, now=1006
    )
    assert contested["result"]["status"] == "contested"

    # the contestant re-declares the contested score: their agreement
    # resolves the contest - the standing result validates at once
    agreed = await engine.submit_table_result(
        channel_id="572", reporter_id=second_id, score="3-1", now=1007
    )
    assert agreed["agreed"] is True
    assert agreed["result"]["status"] == "validated"
    assert agreed["result"]["reporter"] == first_id
    assert agreed["result"]["validator"] == second_id
    # the audit trail keeps the contested marks (the admin override's
    # own precedent): the journal reads the whole life
    assert agreed["result"]["contested_by"] == second_id
    assert agreed["result"]["contested_at"] == 1006

    # a different score over a contested result stays the replace
    # flow: the admin arbitration keeps its seat
    other, players = await _table_with_channel("guild-r13", "573")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])
    await other.submit_table_result(
        channel_id="573", reporter_id=first_id, score="3-1", now=1005
    )
    await other.contest_table_result(channel_id="573", contestant_id=second_id, now=1006)
    replaced = await other.submit_table_result(
        channel_id="573", reporter_id=second_id, score="1-3", now=1007
    )
    assert "agreed" not in replaced
    assert replaced["result"]["status"] == "pending"
    assert replaced["result"]["contested_by"] == ""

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


async def test_the_elo_refresh_renames_the_roster_and_the_round_documents() -> None:
    """A live alias in the snapshot renames the roster AND the round.

    The owner's 2026-12-15 direction: the refresh carries the current
    in-game name - the registry entry takes it, the already-published
    round documents follow (the modals, the boards and the recap read
    the fresh names). A snapshot WITHOUT a display name leaves the
    stored name alone.
    """
    engine, players = await _table_with_channel("guild-r7", "561")
    first_id = str(players[0]["discord_id"])
    summary = await engine.update_roster_elo(
        [
            {
                "discord_id": first_id,
                "current_elo": 1900,
                "max_elo": 1900,
                "display_name": "FreshAlias",
            }
        ],
        now=1010,
    )
    renamed = next(item for item in summary["roster"] if str(item.get("discord_id")) == first_id)
    assert renamed["display_name"] == "FreshAlias", "the roster entry takes the live alias"
    round_document = await engine.latest_round()
    table_player = next(
        player
        for table in round_document["tables"]
        for player in table["players"]
        if str(player["discord_id"]) == first_id
    )
    assert table_player["display_name"] == "FreshAlias", (
        "the round document's players follow the rename (the panels read the current name)"
    )
    # no display_name in the snapshot: the stored name stands
    await engine.update_roster_elo(
        [{"discord_id": first_id, "current_elo": 1900, "max_elo": 1900}], now=1011
    )
    kept = next(
        player
        for table in (await engine.latest_round())["tables"]
        for player in table["players"]
        if str(player["discord_id"]) == first_id
    )
    assert kept["display_name"] == "FreshAlias"


async def test_the_cast_records_hold_two_live_casts_max() -> None:
    """record/list/update/cancel: the caster panel's storage and guards.

    The owner's 2026-12-15 direction: a caster holds at most TWO live
    casts; a cancelled cast frees the slot. The owner's 2026-12-24
    directions ride first: a cast records ONLY on a table whose
    appointment carries BOTH signatures - no plan, then a bare
    proposal, both refuse; the confirmed plan opens the door - and
    SEVERAL casters may cover the SAME match, the record keys on the
    event AND the caster (the caster's own repeat refuses).
    """
    engine, players = await _table_with_channel("guild-c1", "555")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    def _cast(event_id: str, caster: str = "caster-1") -> dict[str, Any]:
        return {
            "caster_id": caster,
            "round_id": "round-1",
            "table_name": "R1-T1",
            "channel_id": "555",
            "at": 2000,
            "end": 7200,
            "location": "https://twitch.tv/example",
            "event_id": event_id,
        }

    # the appointment gate: no plan, then a bare proposal, both refuse
    with pytest.raises(CastNeedsAppointment):
        await engine.record_cast(_cast("event-0"), now=999)
    await engine.set_table_schedule(channel_id="555", player_id=first_id, at=2000, now=999)
    with pytest.raises(CastNeedsAppointment):
        await engine.record_cast(_cast("event-0"), now=999)
    await engine.confirm_table_schedule(channel_id="555", player_id=second_id, now=999)

    one = await engine.record_cast(_cast("event-1"), now=1000)
    assert one["status"] == "active" and one["_id"] == "guild-c1:event-1:caster-1"
    # several casters cover the SAME match (2026-12-24): the second
    # record rides its own key, the first one stands untouched
    co = await engine.record_cast(_cast("event-1", caster="caster-2"), now=1001)
    assert co["_id"] == "guild-c1:event-1:caster-2"
    with pytest.raises(CastAlreadyCasted):
        await engine.record_cast(_cast("event-1"), now=1002)
    two = await engine.record_cast(_cast("event-2"), now=1003)
    with pytest.raises(TooManyCasts):
        await engine.record_cast(_cast("event-3"), now=1004)
    listed = await engine.list_casts()
    assert {(str(item["event_id"]), str(item["caster_id"])) for item in listed} == {
        ("event-1", "caster-1"),
        ("event-1", "caster-2"),
        ("event-2", "caster-1"),
    }
    # the edits address the caster's OWN record (the event AND caster)
    updated = await engine.update_cast("event-1", "caster-2", {"at": 5000}, now=1005)
    assert updated["at"] == 5000 and updated["updated_at"] == 1005
    untouched = next(
        item
        for item in await engine.list_casts()
        if str(item["event_id"]) == "event-1" and str(item["caster_id"]) == "caster-1"
    )
    assert int(untouched["at"]) == 2000, "the co-caster's edit never touches the other record"
    cancelled = await engine.cancel_cast("event-2", "caster-1", now=1006)
    assert cancelled["status"] == "cancelled"
    three = await engine.record_cast(_cast("event-3"), now=1007)
    assert three["status"] == "active", "a cancelled cast frees the slot"
    with pytest.raises(CastNotFound):
        await engine.update_cast("event-none", "caster-1", {}, now=1008)
    with pytest.raises(ValueError):
        await engine.record_cast({"caster_id": "", "event_id": ""}, now=1009)
    # the plan that left closes the door again (the live re-read)
    cancelled_plan = await engine.cancel_table_schedule(
        channel_id="555", player_id=first_id, now=1010
    )
    assert cancelled_plan["cancelled_at"] == 2000
    with pytest.raises(CastNeedsAppointment):
        await engine.record_cast(_cast("event-4"), now=1011)


async def test_the_event_retires_its_cast_not_the_match() -> None:
    """The EVENT retires its cast, not the match (the owner's
    2026-12-24 evening direction): a played match stays castable
    (the retro-cast), the validation and the round's close never
    touch the records, and the sweep rides the event's own end - the
    cast lives until its stream is over.
    """

    def _cast(event_id: str, caster: str) -> dict[str, Any]:
        return {
            "caster_id": caster,
            "round_id": "round-1",
            "table_name": "R1-T1",
            "channel_id": "555",
            "at": 2000,
            "end": 7200,
            "location": "https://twitch.tv/example",
            "event_id": event_id,
        }

    engine, players = await _table_with_channel("guild-c3", "555")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])
    await engine.set_table_schedule(channel_id="555", player_id=first_id, at=2000, now=999)
    await engine.confirm_table_schedule(channel_id="555", player_id=second_id, now=999)
    await engine.record_cast(_cast("event-1", "caster-1"), now=1000)
    # the players settle the match: the declaration, then the
    # signature - the cast RIDES ON (a played match stays castable)
    await engine.submit_table_result(channel_id="555", reporter_id=first_id, score="3-0", now=1001)
    await engine.validate_table_result(channel_id="555", validator_id=second_id, now=1002)
    listed = await engine.list_casts(now=1002)
    assert [str(item["status"]) for item in listed] == ["active"], (
        "the settled match never touches the cast"
    )
    # the retro-cast boards on the played match (the live re-read)
    retro = await engine.record_cast(
        {**_cast("event-2", "caster-2"), "end": 8000}, now=1003
    )
    assert retro["status"] == "active"

    # the event's own end retires its cast: the sweep rides every
    # read that carries the clock, the ended event's record leaves
    # the live board (the other one lives on)
    listed = await engine.list_casts(now=7200)
    assert sorted((str(item["event_id"]), str(item["status"])) for item in listed) == [
        ("event-1", "done"),
        ("event-2", "active"),
    ], "the sweep retires only the ended events"
    done = next(item for item in listed if str(item["event_id"]) == "event-1")
    assert int(done["done_at"]) == 7200

    # the round's close retires nothing either: a stalled table's
    # cast rides its own event's clock (a closed round's match stays
    # castable - the retro-cast)
    stalled, stalled_players = await _table_with_channel("guild-c4", "555")
    await stalled.set_table_schedule(
        channel_id="555", player_id=str(stalled_players[0]["discord_id"]), at=2000, now=999
    )
    await stalled.confirm_table_schedule(
        channel_id="555", player_id=str(stalled_players[1]["discord_id"]), now=999
    )
    await stalled.record_cast(_cast("event-1", "caster-1"), now=1000)
    closed = await stalled.close_round(admin_id="999", now=1004)
    assert closed.get("closed_at") == 1004
    standing = await stalled.list_casts(now=1005)
    assert [str(item["status"]) for item in standing] == ["active"], (
        "the closed round never touches the cast"
    )
    swept = await stalled.list_casts(now=7200)
    assert [str(item["status"]) for item in swept] == ["done"], (
        "the event's end retires the stalled table's cast"
    )


async def test_the_moved_appointment_hands_its_casts_back() -> None:
    """A moved or dropped plan cancels the table's casts (the owner's
    2026-12-24 evening direction): a cast rides the appointment it
    was planned on - the epoch moved (or left), the records cancel
    and the answer carries them so the cog deletes their events and
    warns each caster. A re-proposal at the SAME epoch keeps the
    casts: the event still matches the plan.
    """
    engine, players = await _table_with_channel("guild-c5", "555")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    def _cast(event_id: str, caster: str = "caster-1") -> dict[str, Any]:
        return {
            "caster_id": caster,
            "round_id": "round-1",
            "table_name": "R1-T1",
            "channel_id": "555",
            "at": 2000,
            "end": 7200,
            "location": "https://twitch.tv/example",
            "event_id": event_id,
        }

    await engine.set_table_schedule(channel_id="555", player_id=first_id, at=2000, now=999)
    await engine.confirm_table_schedule(channel_id="555", player_id=second_id, now=999)
    await engine.record_cast(_cast("event-1"), now=1000)
    # the match moves after its initial slot: the proposal carries a
    # different epoch - the casts hand back, the payload names them
    moved = await engine.set_table_schedule(
        channel_id="555", player_id=first_id, at=3000, now=1001
    )
    assert moved["scheduled_at"] == 3000
    assert [str(item["event_id"]) for item in moved["cancelled_casts"]] == ["event-1"], (
        "the moved plan hands its casts back"
    )
    handed = next(item for item in moved["cancelled_casts"])
    assert handed["status"] == "cancelled"
    assert handed["cancelled_reason"] == "schedule_moved"
    assert int(handed["cancelled_at"]) == 1001
    listed = await engine.list_casts()
    assert [str(item["status"]) for item in listed] == ["cancelled"]

    # the fresh plan signs again, a fresh cast boards, and the
    # SAME-epoch re-proposal keeps it (the event still matches)
    await engine.confirm_table_schedule(channel_id="555", player_id=second_id, now=1002)
    await engine.record_cast(_cast("event-2"), now=1003)
    same = await engine.set_table_schedule(
        channel_id="555", player_id=second_id, at=3000, now=1004
    )
    assert same["cancelled_casts"] == [], "a same-epoch re-proposal keeps the casts"
    listed = await engine.list_casts(now=1004)
    active = [item for item in listed if str(item["status"]) == "active"]
    assert [str(item["event_id"]) for item in active] == ["event-2"]

    # the dropped plan hands the casts back the same way
    dropped = await engine.cancel_table_schedule(
        channel_id="555", player_id=first_id, now=1005
    )
    assert dropped["cancelled_at"] == 3000
    assert [str(item["event_id"]) for item in dropped["cancelled_casts"]] == ["event-2"], (
        "the dropped plan hands its casts back"
    )
    listed = await engine.list_casts()
    assert [str(item["status"]) for item in listed] == ["cancelled", "cancelled"]


async def test_the_cast_doors_list_the_previous_rounds() -> None:
    """The cast doors list every round's SCHEDULED tables (the owner's
    2026-12-24 evening direction): the previous rounds ride along
    (the retro-cast), the played matches stay listed, and the
    appointment's signatures stay the only gate.
    """
    engine, tournament_id, settled = await _completed_round("guild-c6")
    # round one's first table signs an appointment (a played match
    # keeps its plan on the document - the retro-cast rides it)
    first_table = dict(list(settled["tables"])[0])
    first_channel = str(first_table["channel_id"])
    first_players = list(first_table["players"])
    await engine.set_table_schedule(
        channel_id=first_channel,
        player_id=str(first_players[0]["discord_id"]),
        at=2000,
        now=1006,
    )
    await engine.confirm_table_schedule(
        channel_id=first_channel,
        player_id=str(first_players[1]["discord_id"]),
        now=1006,
    )
    # the second round opens and its first table signs too
    second_round = await engine.open_round(tournament_id, now=1007)
    second_names = [str(table["name"]) for table in second_round["tables"]]
    second_updated = await engine.record_channels(
        str(second_round["_id"]), {second_names[0]: "777"}
    )
    assert second_updated is not None
    second_players = list(second_updated["tables"][0]["players"])
    await engine.set_table_schedule(
        channel_id="777", player_id=str(second_players[0]["discord_id"]), at=2100, now=1008
    )
    await engine.confirm_table_schedule(
        channel_id="777", player_id=str(second_players[1]["discord_id"]), now=1008
    )

    tables = await engine.castable_tables()
    names = [str(item["name"]) for item in tables]
    # the latest round reads first, the previous one follows; the
    # played first-round match STAYS listed (the retro-cast)
    assert names.index(second_names[0]) < names.index(str(first_table["name"]))
    by_name = {str(item["name"]): item for item in tables}
    first_entry = by_name[str(first_table["name"])]
    assert first_entry["round"] == 1
    assert str(first_entry["round_id"]) == str(settled["_id"])
    assert dict(first_entry["result"]).get("status") == "validated"
    second_entry = by_name[second_names[0]]
    assert second_entry["round"] == 2
    # the signatures stay the only gate: the unsigned tables stay
    # off the door whatever their round
    for entry in tables:
        assert dict(entry["schedule"]).get("confirmed_by")
        assert str(entry.get("channel_id") or "")


async def test_the_round_door_reads_the_castable_rounds() -> None:
    """The round door reads the castable rounds (the owner's
    2026-12-24 evening follow-up): a WIDE tournament overflows
    Discord's twenty-five-option cap, the intermediate picks keep
    every round reachable - the latest round reads first, the count
    rides each entry, and the round filter narrows the tables' read
    to that round alone.
    """
    engine, tournament_id, settled = await _completed_round("guild-c7")
    # round one's first table signs an appointment (the retro-cast
    # rides a played match's plan)
    first_table = dict(list(settled["tables"])[0])
    first_channel = str(first_table["channel_id"])
    first_players = list(first_table["players"])
    await engine.set_table_schedule(
        channel_id=first_channel,
        player_id=str(first_players[0]["discord_id"]),
        at=2000,
        now=1006,
    )
    await engine.confirm_table_schedule(
        channel_id=first_channel,
        player_id=str(first_players[1]["discord_id"]),
        now=1006,
    )
    # the second round opens and its first TWO tables sign
    second_round = await engine.open_round(tournament_id, now=1007)
    second_names = [str(table["name"]) for table in second_round["tables"]]
    second_updated = await engine.record_channels(
        str(second_round["_id"]),
        {second_names[0]: "777", second_names[1]: "778"},
    )
    assert second_updated is not None
    for index, channel in enumerate(("777", "778")):
        players = list(second_updated["tables"][index]["players"])
        await engine.set_table_schedule(
            channel_id=channel,
            player_id=str(players[0]["discord_id"]),
            at=2100 + index,
            now=1008,
        )
        await engine.confirm_table_schedule(
            channel_id=channel,
            player_id=str(players[1]["discord_id"]),
            now=1008,
        )

    rounds = await engine.castable_rounds()
    # the latest round reads first, the count rides each entry, the
    # rounds without a SCHEDULED table stay off the door
    assert [(int(entry["round"]), int(entry["castable"])) for entry in rounds] == [
        (2, 2),
        (1, 1),
    ]
    # the round filter narrows the read: the picked round's tables alone
    first = await engine.castable_tables(round_id=str(rounds[-1]["round_id"]))
    assert [int(item["round"]) for item in first] == [1]
    second = await engine.castable_tables(round_id=str(rounds[0]["round_id"]))
    assert [int(item["round"]) for item in second] == [2, 2]
    assert len(second) == 2
    # an unknown round reads empty, the unfiltered read keeps every round
    assert await engine.castable_tables(round_id="missing") == []
    every = await engine.castable_tables()
    assert {int(item["round"]) for item in every} == {1, 2}


async def test_reset_wipes_the_cast_records() -> None:
    """The reset's cleanup drops the guild's cast records with the rounds."""
    engine, players = await _table_with_channel("guild-c2", "555")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])
    await engine.set_table_schedule(channel_id="555", player_id=first_id, at=2000, now=1004)
    await engine.confirm_table_schedule(channel_id="555", player_id=second_id, now=1004)
    await engine.record_cast(
        {
            "caster_id": "caster-1",
            "round_id": "round-1",
            "table_name": "R1-T1",
            "channel_id": "555",
            "at": 2000,
            "end": 7200,
            "location": "https://twitch.tv/example",
            "event_id": "event-1",
        },
        now=1005,
    )
    summary = await engine.reset(now=1006)
    assert summary["casts"] == 1
    assert await engine.list_casts() == []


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


async def test_the_preview_projects_the_unplayed_tables_and_the_opening_refuses() -> None:
    """An unplayed table seats its outcome as placeholders (2026-12-27 evening).

    The preview no longer refuses an incomplete previous round: each
    unplayed table projects "winner {table}" and "loser {table}"
    placeholders at the very seats the movement would give them, so
    the admin reads the shape of the next round before the tables
    settle. The REAL opening keeps the typed refusal (nothing seats
    for real until every table settles) and the projection persists
    nothing.
    """
    engine, tournament_id = await _started_engine("guild-r7b")
    opened = await engine.open_round(tournament_id, now=1004)
    previous_names = [str(table["name"]) for table in opened["tables"]]
    assert previous_names == [f"R1-T{index}" for index in range(1, 6)]

    preview = await engine.pairing_preview()
    assert preview["round"] == 2
    assert preview["move_policy"] == "classic", "the unplayed projection keeps the default movement"
    assert len(preview["tables"]) == 5
    assert preview["waitlist"] == []
    # every seat is a placeholder: the kind names the unplayed table's
    # outcome, the origin rides moved_from, the name stays empty (the
    # cog renders the localized label)
    seats = [
        (str(player["placeholder"]), str(player["moved_from"]), str(player["display_name"]))
        for table in preview["tables"]
        for player in table["players"]
    ]
    assert seats == [
        ("winner", "R1-T1", ""), ("winner", "R1-T2", ""),
        ("winner", "R1-T3", ""), ("loser", "R1-T1", ""),
        ("winner", "R1-T4", ""), ("loser", "R1-T2", ""),
        ("winner", "R1-T5", ""), ("loser", "R1-T3", ""),
        ("loser", "R1-T4", ""), ("loser", "R1-T5", ""),
    ], "the placeholders seat exactly where the settled players would"

    # the projection persists nothing: the rounds collection still holds one round
    assert len(await engine._load_rounds(tournament_id)) == 1

    # the REAL opening keeps the typed refusal: a placeholder never seats a round
    with pytest.raises(RoundIncomplete):
        await engine.open_round(tournament_id, now=1007)
    assert len(await engine._load_rounds(tournament_id)) == 1, "the refusal persists nothing"


async def test_the_completed_round_walks_the_montante_descendante() -> None:
    """Round 2 defaults to the NORMAL movement: the whole chain walks.

    Every winner climbs one table and every loser drops one, across
    every boundary (the owner's split, pinned 2026-12-11; the ladder
    reads top-down, T1 = the top, 2026-12-15); the TOP table's winner
    and the BOTTOM table's loser stay. The round document pins the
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

    # every winner climbs one table (towards T1) and every loser drops
    # one (towards Tn), across every boundary; the extremes stay seated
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
        top = index == 0
        bottom = index == len(first["tables"]) - 1
        assert seated[winner] == (index if top else index - 1), "the winner climbs one table"
        assert seated[loser] == (index if bottom else index + 1), "the loser drops one table"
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
        table.get("result") in (None, {}) for table in opened["tables"]
    ), "the new round's tables start resultless"

    # a third round stays shut until round 2 settles
    with pytest.raises(RoundIncomplete):
        await engine.open_round(tournament_id, now=1011)


async def test_the_opening_honors_the_semi_blocked_pick() -> None:
    """The semi-blocked pick seals the 2-table series (the explicit choice).

    On the odd five-table count the BOTTOM three tables (R1-T3..T5)
    group on the chain (the owner's direction, 2026-12-11: no frozen
    rematch) and the TOP pair (R1-T1..T2) stays sealed - the boundary
    the normal rule crosses. Nobody crosses the series/group line.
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
    ), "the top series swaps its winners instead of freezing a rematch"
    series_origins = {f"R1-T{index}" for index in (1, 2)}
    group_origins = {f"R1-T{index}" for index in (3, 4, 5)}
    for position, table in enumerate(opened["tables"]):
        origins = series_origins if position < 2 else group_origins
        for player in table["players"]:
            if player.get("moved_from"):
                assert player["moved_from"] in origins, (
                    "the top series stays sealed and the group chains internally"
                )
    # the seats follow: the series' winners meet on T1, its losers on
    # T2; the group chains T3-T5 with nobody crossing the boundary
    seated = {
        str(player["discord_id"]): position
        for position, table in enumerate(opened["tables"])
        for player in table["players"]
    }
    winners: dict[int, dict[str, Any]] = {}
    losers: dict[int, dict[str, Any]] = {}
    for index, table in enumerate(first["tables"]):
        players = list(table["players"])
        winner_id = str(table["result"]["winner"])
        winners[index] = next(
            player for player in players if str(player["discord_id"]) == winner_id
        )
        losers[index] = next(
            player for player in players if str(player["discord_id"]) != winner_id
        )
    assert seated[str(winners[0]["discord_id"])] == 0
    assert seated[str(winners[1]["discord_id"])] == 0, "the series' winners meet on T1"
    assert seated[str(losers[0]["discord_id"])] == 1
    assert seated[str(losers[1]["discord_id"])] == 1, "the series' losers meet on T2"
    assert seated[str(winners[2]["discord_id"])] == 2, "the group's top winner stays"
    assert seated[str(winners[3]["discord_id"])] == 2, "the group's climber joins T3"
    assert seated[str(losers[2]["discord_id"])] == 3
    assert seated[str(winners[4]["discord_id"])] == 3
    assert seated[str(losers[3]["discord_id"])] == 4
    assert seated[str(losers[4]["discord_id"])] == 4, "the group's bottom loser stays"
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


async def test_the_preview_needs_a_live_tournament() -> None:
    """The projection door stays shut without a live tournament."""
    fresh = PongSeasonEngine(guild_id="guild-r8-fresh", database=FakeDatabase())
    with pytest.raises(NoLiveTournament):
        await fresh.pairing_preview()


async def test_the_preview_projects_the_enrollment_while_it_stands() -> None:
    """The registrations' preview (2026-12-21): while the tournament
    enrolls the projection rides the CANDIDATES - the round-1
    seed-adjacent draw the current sign-ups would make, stored
    nowhere. An empty roster answers PreviewEmpty (nobody to pair)."""
    engine = PongSeasonEngine(guild_id="guild-r8", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    assert tournament["state"] == "enrolling"
    with pytest.raises(PreviewEmpty):
        await engine.pairing_preview()

    seeded = PongSeasonEngine(guild_id="guild-r8b", database=FakeDatabase())
    live = await seeded.ensure_tournament(name="Test", locale="en", now=1000)
    await seeded.import_roster(str(live["_id"]), players=import_players(), now=1001)
    preview = await seeded.pairing_preview()
    assert preview["round"] == 1, "the enrollment projects the round-1 draw"
    assert preview["move_policy"] == "seed_adjacent", "no movement while nobody plays"
    assert len(preview["tables"]) == 5
    assert all(len(table["players"]) == 2 for table in preview["tables"])
    assert await seeded._load_rounds(str(live["_id"])) == [], "the projection persists nothing"


async def test_the_reconfigure_renames_the_live_tournament() -> None:
    """A reconfigure renames the live tournament (2026-12-21): the
    wizard's name (and locale) field lands on the document - the
    settings panel, the preview and the pins read the fresh name, the
    lifecycle never moves."""
    engine = PongSeasonEngine(guild_id="guild-r9", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    assert tournament["state"] == "enrolling"
    renamed = await engine.ensure_tournament(name="Coupe du gild", locale="fr", now=1002)
    assert str(renamed["_id"]) == str(tournament["_id"]), "the rename never mints a second tournament"
    assert renamed["name"] == "Coupe du gild"
    assert renamed["locale"] == "fr"
    live = await engine.live_tournament()
    assert live is not None
    assert live["name"] == "Coupe du gild"
    assert live["state"] == "enrolling", "the rename never moves the lifecycle"
    # an identical reconfigure is a plain no-op read
    again = await engine.ensure_tournament(name="Coupe du gild", locale="fr", now=1003)
    assert again["name"] == "Coupe du gild"


async def test_the_elo_refresh_covers_the_enrollment_while_it_stands() -> None:
    """The refresh runs DURING the registrations (2026-12-21): while the
    tournament enrolls the ratchet and the reseed ride the CANDIDATES
    (the levels seed BEFORE the freeze, the preview pairs on them);
    once it runs, the enrolled participants."""
    engine = PongSeasonEngine(guild_id="guild-r10", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    await engine.import_roster(str(tournament["_id"]), players=import_players(), now=1001)
    phase = await engine.phase_roster()
    assert len(phase) == 10, "while enrolling the phase roster reads the CANDIDATES"
    first_id = str(import_players()[0]["discord_id"])
    summary = await engine.update_roster_elo(
        [{"discord_id": first_id, "current_elo": 2500, "max_elo": 2600}], now=1010
    )
    assert summary["unknown"] == 9
    assert len(summary["roster"]) == 10, "the reply carries the phase's own roster"
    seeded = next(item for item in summary["roster"] if str(item.get("discord_id")) == first_id)
    assert seeded["current_elo"] == 2500
    assert int(seeded.get("seed") or 0) > 0, "the candidate lands its seed before the freeze"
    # once it runs, the same door rides the enrolled participants
    await engine.validate_candidates(str(tournament["_id"]), now=1011)
    await engine.start(str(tournament["_id"]), now=1012)
    running = await engine.phase_roster()
    assert len(running) == 10, "once running the phase roster reads the enrolled participants"
    second = await engine.update_roster_elo(
        [{"discord_id": first_id, "current_elo": 2600, "max_elo": 2600}], now=1013
    )
    assert second["updated"] == 1, "the ratchet walks forward on the enrolled side too"


async def test_the_refresh_lands_the_linked_account_on_the_seat() -> None:
    """The refresh's pair carries the platform-bound aoe2 relic id
    (2026-12-21, the owner's evening report "Aramatu 0 (max 0)"): a
    seat that predates the register door's own binding resolution
    reads its level through the Discord account's LINKED account -
    the pair lands the relic id on the seat once, the intros and the
    NEXT refresh read it from the seat."""
    engine = PongSeasonEngine(guild_id="guild-r12", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    bare = dict(import_players()[0])
    bare["profile"] = {
        key: value for key, value in (bare.get("profile") or {}).items() if key != "profile_id"
    }
    assert not str((bare["profile"] or {}).get("profile_id") or ""), "the seat starts bare"
    await engine.import_roster(str(tournament["_id"]), players=[bare], now=1001)
    discord_id = str(bare["discord_id"])
    summary = await engine.update_roster_elo(
        [
            {
                "discord_id": discord_id,
                "profile_id": "1326949",
                "current_elo": 2500,
                "max_elo": 2600,
            }
        ],
        now=1010,
    )
    assert summary["updated"] == 1, "the bare seat ratchets through its linked account"
    seat = await engine.roster_lookup(discord_id)
    profile = dict((seat or {}).get("profile") or {})
    assert str(profile.get("profile_id") or "") == "1326949", (
        "the refresh's pair lands the linked account on the seat"
    )


async def test_the_reset_clears_the_enrollment_roster() -> None:
    """The Nettoyer clears the roster from the enrollment states
    (2026-12-21, the owner's evening report): the tournament stays
    (reusable, never blocked - the teardown stays closed, #505) but the
    imported test seats leave with the rest of the test data, the
    registrations start over clean, and the preview answers the
    honest empty line."""
    engine = PongSeasonEngine(guild_id="guild-r13", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000, from_tester=True)
    tid = str(tournament["_id"])
    await engine.import_roster(tid, players=import_players(), now=1001)
    assert len(await engine.phase_roster()) == 10, "the test seats stand"
    summary = await engine.reset(now=1002)
    assert summary["tournament"] == "cleared", "the enrollment's reset clears the roster"
    assert summary["roster"] == 10, "the summary counts the seats that left"
    assert await engine.live_tournament() is not None, "the tournament stays (reusable)"
    assert await engine.phase_roster() == [], "the roster starts over clean"
    with pytest.raises(PreviewEmpty):
        await engine.pairing_preview()


async def test_the_tester_setup_never_reimports_a_standing_roster() -> None:
    """The tester wizard never re-imports the test roster on a
    standing tournament (2026-12-21, the evening report): the 🧪
    configure door edits the live document and the seats it finds stay
    exactly what they are - an imported seat once withdrawn never
    returns through the wizard. A FRESH creation imports alone."""
    engine = PongSeasonEngine(guild_id="guild-r14", database=FakeDatabase())
    service = PongServiceImpl()
    service._engine = lambda guild_id: engine
    first = await service.engine_setup(
        "guild-r14", "Test", "en", 1000, from_tester=True, import_roster=True
    )
    assert int(first.get("imported") or 0) == 10, "a fresh creation imports the test roster"
    first_seat = str(import_players()[0]["discord_id"])
    await engine.withdraw_candidate(first_seat, now=1001)
    remaining = len(await engine.phase_roster())
    assert remaining == 9, "one test seat withdrew"
    second = await service.engine_setup(
        "guild-r14", "Test", "en", 1002, from_tester=True, import_roster=True
    )
    assert second.get("imported") == 0 and second.get("kept") == 0, (
        "a reconfigure never re-imports (and never counts the standing seats as kept)"
    )
    assert len(await engine.phase_roster()) == 9, "the withdrawn seat never returns through the wizard"


async def test_the_reset_refuses_a_prod_tournament() -> None:
    """The cleanup only owns TEST tournaments (2026-12-21, the owner's
    incident report): the owner's live cleanup wiped a standing PROD
    tournament whole. The reset now refuses BEFORE a single document
    moves - the rounds, the casts, the seats and the tournament all
    stand exactly as they were."""
    engine = PongSeasonEngine(guild_id="guild-r15", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Prod Cup", locale="en", now=1000)
    tid = str(tournament["_id"])
    await engine.import_roster(tid, players=import_players(), now=1001)
    await engine.validate_candidates(tid, now=1002)
    await engine.start(tid, now=1003)
    round_document = await engine.open_round(tid, now=1004)
    with pytest.raises(NotTestTournament):
        await engine.reset(now=1005)
    live = await engine.live_tournament()
    assert live is not None, "the prod tournament stands"
    assert not bool(live.get("from_tester")), "the prod origin stays"
    assert len(await engine.phase_roster()) == 10, "every seat stands"
    still = [item for item in await engine._all_rounds() if str(item.get("tournament_id")) == tid]
    assert len(still) == 1, "the round stands - nothing was wiped"


async def test_the_import_never_lands_on_a_prod_creation() -> None:
    """The test roster rides a TESTER-BORN creation alone (2026-12-21,
    the owner's incident report): an import_roster request that
    reaches a prod-born tournament (a fresh prod creation included)
    never lands a single test seat - and a wizard reconfigure never
    rewrites the origin either."""
    engine = PongSeasonEngine(guild_id="guild-r16", database=FakeDatabase())
    service = PongServiceImpl()
    service._engine = lambda guild_id: engine
    setup = await service.engine_setup(
        "guild-r16", "Prod Cup", "en", 1000, from_tester=False, import_roster=True
    )
    assert int(setup.get("imported") or 0) == 0, "a prod-born creation never takes test seats"
    assert int(setup.get("kept") or 0) == 0
    assert await engine.phase_roster() == [], "the prod registrations start alone"
    live = await engine.live_tournament()
    assert live is not None and not bool(live.get("from_tester"))
    tester_engine = PongSeasonEngine(guild_id="guild-r17", database=FakeDatabase())
    tester_service = PongServiceImpl()
    tester_service._engine = lambda guild_id: tester_engine
    born = await tester_service.engine_setup(
        "guild-r17", "Test", "en", 1000, from_tester=True, import_roster=True
    )
    assert int(born.get("imported") or 0) == 10, "a tester-born creation imports alone"
    assert len(await tester_engine.phase_roster()) == 10


async def test_the_reapplied_seat_keeps_its_profile() -> None:
    """A withdrawn candidate's re-application keeps the seat's profile
    (2026-12-21): the departed entry reopens IN PLACE - the aoe2
    binding and the ratings survive the withdraw/re-register round
    trip (an empty incoming profile never strips them, the owner's own
    seat lost its elo to exactly that)."""
    engine = PongSeasonEngine(guild_id="guild-r11", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    player = dict(import_players()[0])
    await engine.import_roster(str(tournament["_id"]), players=[player], now=1001)
    discord_id = str(player["discord_id"])
    prior = await engine.roster_lookup(discord_id)
    assert prior is not None
    prior_profile = dict(prior.get("profile") or {})
    assert prior_profile.get("profile_id"), "the imported seat carries its binding"
    prior_elo = int(prior_profile.get("current_elo") or 0)
    assert prior_elo > 0, "the imported seat carries its ratings"

    outcome = await engine.withdraw_candidate(discord_id, now=1002)
    assert outcome["withdrawn"] is True
    assert await engine.roster_lookup(discord_id) is None, "the lookup never answers a departed seat"

    joined = await engine.register_candidate(discord_id, "Fresh Name", now=1003)
    assert joined["registered"] is True and not joined.get("already")
    reapplied = await engine.roster_lookup(discord_id)
    assert reapplied is not None
    kept_profile = dict(reapplied.get("profile") or {})
    assert kept_profile.get("profile_id") == prior_profile.get("profile_id"), (
        "the re-applied seat keeps its aoe2 binding"
    )
    assert int(kept_profile.get("current_elo") or 0) == prior_elo, (
        "the re-applied seat keeps its ratings"
    )
    assert reapplied.get("display_name") == "Fresh Name", "the fresh name still lands"


async def test_the_civ_draft_base_preset_reads_the_declared_setting() -> None:
    """civ_draft_base_preset: the declared base (mod.yaml) the drafts draw from.

    The door is async since the setup wizard's format pin (2026-12-20):
    the read resolves the EFFECTIVE base - the pinned override first,
    the declared value as the fallback (the wizard's own rule).
    """
    engine = PongSeasonEngine(guild_id="guild-r9", database=FakeDatabase())
    base = await engine.civ_draft_base_preset()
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


def test_the_round_deadline_closes_the_window_at_the_declared_hour() -> None:
    """The wed_tue window closes Tuesday 23:59 in the declared timezone.

    The anchor sits 48 hours past the opening so a round opened on
    the closing days keeps a full window; the DISPLAY is a Discord
    timestamp (each viewer reads their own clock), the stored value
    is the stable epoch. Any other window rides the flat 7 days, an
    unknown timezone degrades the same way.
    """
    from datetime import datetime
    from zoneinfo import ZoneInfo

    opened = int(datetime(2026, 12, 16, 12, 0, tzinfo=ZoneInfo("UTC")).timestamp())
    expected = int(
        datetime(2026, 12, 22, 23, 59, tzinfo=ZoneInfo("Europe/Paris")).timestamp()
    )
    assert _round_deadline(opened, window="wed_tue", timezone="Europe/Paris") == expected
    # an unknown window rides the flat 7-day deadline
    assert _round_deadline(opened, window="weekly", timezone="Europe/Paris") == opened + 7 * 86400
    # an unknown timezone degrades to the flat window too
    assert _round_deadline(opened, window="wed_tue", timezone="Mars/Olympus") == opened + 7 * 86400


async def test_the_round_document_carries_the_tournament_locale_and_deadline() -> None:
    """The round document carries the tournament's locale and its deadline.

    The tables, the announcement and the boards render in the
    TOURNAMENT's language (the owner's 2026-12-15 direction), so the
    document carries the locale the cog reads; the deadline rides
    the declared window's closing (the stable epoch).
    """
    engine = PongSeasonEngine(guild_id="guild-s0", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="fr", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    round_document = await engine.open_round(tournament_id, now=1004)
    assert round_document["tournament_locale"] == "fr"
    assert int(round_document["deadline"]) > 1004


async def test_the_opening_honors_the_organizers_custom_deadline() -> None:
    """The opening modal's epoch rides the document verbatim.

    The organizer answers "when does this round end" at the door
    (the owner's 2026-12-15 direction): a pasted Discord timestamp
    stores AS-IS (the display renders it, no recomputation), None
    keeps the declared window's computed close.
    """
    engine = PongSeasonEngine(guild_id="guild-s8", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    custom = 1766445540  # 2026-12-22 20:39 UTC, off a hammertime paste
    round_document = await engine.open_round(
        tournament_id, now=1004, deadline=custom
    )
    assert int(round_document["deadline"]) == custom, "the custom epoch rides untouched"


async def test_the_table_schedule_pins_confirms_and_cancels_the_plan() -> None:
    """The schedule doors: the proposal, the OTHER player's signature, the drop.

    The owner's 2026-12-23 direction: a plan boards only once BOTH
    players sign it - either player may propose (a fresh proposal
    resets any standing signature), the OTHER player signs it, the
    proposer cannot sign their own proposal, a second signature
    refuses, and either player may still drop the plan.
    """
    engine, players = await _table_with_channel("guild-s1", "561")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    with pytest.raises(NotTablePlayer):
        await engine.set_table_schedule(
            channel_id="561", player_id="outsider", at=2000, now=1005
        )
    payload = await engine.set_table_schedule(
        channel_id="561", player_id=first_id, at=2000, now=1005
    )
    assert payload["scheduled_at"] == 2000
    proposal = (await engine.peek_table(channel_id="561"))["schedule"]
    assert proposal["by"] == first_id
    assert proposal["confirmed_by"] is None
    # the proposer cannot sign their own proposal (the typed door)
    with pytest.raises(ScheduleSelfConfirm):
        await engine.confirm_table_schedule(channel_id="561", player_id=first_id, now=1005)
    confirmed = await engine.confirm_table_schedule(
        channel_id="561", player_id=second_id, now=1006
    )
    assert confirmed["scheduled_at"] == 2000
    signed = (await engine.peek_table(channel_id="561"))["schedule"]
    assert signed["confirmed_by"] == second_id
    assert signed["confirmed_at"] == 1006
    # a second signature refuses (the pair already stands)
    with pytest.raises(ScheduleAlreadyConfirmed):
        await engine.confirm_table_schedule(channel_id="561", player_id=first_id, now=1006)
    # either player may REPLACE the plan - the fresh proposal resets the signature
    payload = await engine.set_table_schedule(
        channel_id="561", player_id=second_id, at=2500, now=1006
    )
    assert payload["scheduled_at"] == 2500
    fresh = (await engine.peek_table(channel_id="561"))["schedule"]
    assert fresh["by"] == second_id
    assert fresh["confirmed_by"] is None
    # the other side signs the fresh proposal the same way
    confirmed = await engine.confirm_table_schedule(
        channel_id="561", player_id=first_id, now=1007
    )
    assert confirmed["scheduled_at"] == 2500

    with pytest.raises(TableNotFound):
        await engine.cancel_table_schedule(channel_id="999", player_id=first_id, now=1006)
    cancelled = await engine.cancel_table_schedule(
        channel_id="561", player_id=second_id, now=1008
    )
    assert cancelled["cancelled_at"] == 2500
    # a table without a plan refuses the cancel - and the signature
    with pytest.raises(NoSchedule):
        await engine.cancel_table_schedule(channel_id="561", player_id=first_id, now=1007)
    with pytest.raises(NoSchedule):
        await engine.confirm_table_schedule(channel_id="561", player_id=first_id, now=1007)


async def test_a_closed_round_refuses_the_player_doors_but_not_the_admin() -> None:
    """A closed round stops the player doors; the admin's edit settles it.

    The settings panel's CLOSE door (the owner's 2026-12-15
    direction): submit/validate/contest/schedule refuse with the
    typed RoundClosed, the admin's forced score still settles (the
    arbitration owns the last word), and the close itself is
    idempotent (a second close answers with the document).
    """
    engine, players = await _table_with_channel("guild-s2", "562")
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])

    closed = await engine.close_round(admin_id="999", now=1005)
    assert closed["closed_at"] == 1005
    assert int(closed["round"]) == 1

    with pytest.raises(RoundClosed):
        await engine.submit_table_result(
            channel_id="562", reporter_id=first_id, score="3-1", now=1006
        )
    with pytest.raises(RoundClosed):
        await engine.validate_table_result(channel_id="562", validator_id=second_id, now=1006)
    with pytest.raises(RoundClosed):
        await engine.contest_table_result(channel_id="562", contestant_id=second_id, now=1006)
    with pytest.raises(RoundClosed):
        await engine.set_table_schedule(channel_id="562", player_id=first_id, at=2000, now=1006)
    with pytest.raises(RoundClosed):
        await engine.confirm_table_schedule(channel_id="562", player_id=second_id, now=1006)
    with pytest.raises(RoundClosed):
        await engine.cancel_table_schedule(channel_id="562", player_id=first_id, now=1006)

    # the admin's arbitration settles a closed round (the forced score)
    forced = await engine.override_table_result(
        channel_id="562", admin_id="999", score="3-0", now=1006
    )
    assert forced["forced"] is True
    assert forced["result"]["status"] == "validated"

    # idempotent: a second close answers with the same document
    again = await engine.close_round(admin_id="999", now=1007)
    assert again["closed_at"] == 1005


async def test_close_round_reads_the_live_state() -> None:
    """The close door needs a live tournament and a round to close."""
    fresh = PongSeasonEngine(guild_id="guild-s3-fresh", database=FakeDatabase())
    with pytest.raises(NoLiveTournament):
        await fresh.close_round(admin_id="999", now=1000)

    engine = PongSeasonEngine(guild_id="guild-s3", database=FakeDatabase())
    await engine.ensure_tournament(name="Test", locale="en", now=1000)
    with pytest.raises(ValueError, match="no round to close"):
        await engine.close_round(admin_id="999", now=1001)


async def test_latest_round_reads_the_live_tournament_only() -> None:
    """The boards' read: the live tournament's highest round, else None."""
    fresh = PongSeasonEngine(guild_id="guild-s4-fresh", database=FakeDatabase())
    assert await fresh.latest_round() is None

    engine, tournament_id = await _started_engine("guild-s4")
    assert await engine.latest_round() is None
    round_document = await engine.open_round(tournament_id, now=1004)
    latest = await engine.latest_round()
    assert latest is not None
    assert str(latest["_id"]) == str(round_document["_id"])
    assert await engine.round_state(str(round_document["_id"])) is not None
    assert await engine.round_state("missing") is None


async def test_the_force_sweep_runs_ahead_of_the_retention() -> None:
    """The settings panel's purge rides force=True: the cutoff becomes now."""
    engine, _players = await _table_with_channel("guild-s5", "563")
    await engine.archive_salon(channel_id="563", now=1005)

    # inside the retention window: nothing to sweep
    assert await engine.sweepable_salons(now=1005 + 6 * 86400) == []
    # the force sweep ignores the window (the admin's purge button)
    due = await engine.sweepable_salons(now=1005 + 6 * 86400, force=True)
    assert [item["channel_id"] for item in due] == ["563"]
    # a pinned deletion stays out either way
    await engine.mark_salon_deleted(channel_id="563", now=2000)
    assert await engine.sweepable_salons(now=1005 + 8 * 86400, force=True) == []


def test_the_declared_settings_read_the_mods_declaration() -> None:
    """The panels' read-only door: the mod.yaml settings the cog renders."""
    engine = PongSeasonEngine(guild_id="guild-s7", database=FakeDatabase())
    settings = engine.declared_settings()
    assert str(settings.get("timezone") or "") == "Europe/Paris"
    assert str(settings.get("locale") or "en") == "en", (
        "the tournament's publication language is declared data (D-PONG-040),"
        " never the setup clicker's client language"
    )
    assert "handbook_url" in settings, "the intro's handbook line reads the declaration"
    assert str(settings.get("admin_doc_url") or "").endswith("docs/ADMIN.md")


async def test_the_handbook_override_layers_over_the_declaration() -> None:
    """The organizer's pinned handbook rides the effective reads.

    The settings panel's sixth door (the owner's 2026-12-15
    direction): the stored override layers over the declared
    ``handbook_url`` for EVERY consumer (the intro, the helper, the
    panel), the declaration stays read-only, an empty url clears
    the override - the reads fall back to the declared default.
    """
    engine = PongSeasonEngine(guild_id="guild-s9", database=FakeDatabase())
    declared = engine.declared_settings()
    assert str(declared.get("handbook_url") or "") == "", "the declaration ships no handbook"
    assert str((await engine.effective_settings()).get("handbook_url") or "") == ""
    document = await engine.set_handbook_url(
        "https://example.com/handbook", admin_id="admin-1", now=1000
    )
    assert document["handbook_url"] == "https://example.com/handbook"
    assert document["updated_by"] == "admin-1"
    effective = await engine.effective_settings()
    assert str(effective.get("handbook_url") or "") == "https://example.com/handbook"
    assert str(engine.declared_settings().get("handbook_url") or "") == "", (
        "the yaml's declaration stays read-only (the override is the door)"
    )
    # an empty url CLEARS the override: the reads fall back
    await engine.set_handbook_url("  ", admin_id="admin-1", now=1001)
    assert str((await engine.effective_settings()).get("handbook_url") or "") == ""


async def test_the_registration_close_pin_merges_into_the_standing_override() -> None:
    """The registrations' close epoch never wipes the handbook pin (2026-12-19).

    The owner's 2026-12-19 direction: the setup modal pins the
    registrations' close epoch, the settings panel pins the handbook
    link - the override is ONE standing document with many doors,
    every write merges its own keys and the sibling pins survive.
    An empty epoch (0) CLEARS the pin: the announcement and the
    boards hide the close line.
    """
    engine = PongSeasonEngine(guild_id="guild-s10", database=FakeDatabase())
    await engine.set_handbook_url("https://example.com/handbook", admin_id="admin-1", now=1000)
    document = await engine.set_registration_ends(1735689600, admin_id="admin-1", now=1001)
    assert document["handbook_url"] == "https://example.com/handbook", (
        "the close pin keeps the handbook's door (one standing override)"
    )
    assert int(document["registration_ends_at"]) == 1735689600
    effective = await engine.effective_settings()
    assert int(effective.get("registration_ends_at") or 0) == 1735689600
    assert str(effective.get("handbook_url") or "") == "https://example.com/handbook"
    # the handbook's door keeps the close pin too (the merge, never the wipe)
    await engine.set_handbook_url("https://example.com/other", admin_id="admin-2", now=1002)
    effective = await engine.effective_settings()
    assert int(effective.get("registration_ends_at") or 0) == 1735689600
    assert str(effective.get("handbook_url") or "") == "https://example.com/other"
    # an empty epoch CLEARS the pin, the handbook stays
    await engine.set_registration_ends(0, admin_id="admin-1", now=1003)
    effective = await engine.effective_settings()
    assert int(effective.get("registration_ends_at") or 0) == 0
    assert str(effective.get("handbook_url") or "") == "https://example.com/other"


async def test_the_format_pin_layers_the_round_document() -> None:
    """The setup wizard's format pin (the owner's 2026-12-20 direction).

    The BO drives the civ draft's pool (two civs a game plus five
    spare), the presets and the deadline timezone layer over the
    declaration, and the ROUND document rides the pin - the next round
    plays the organizer's format, never the yaml's standing values
    alone. The test draw previews the pinned base (the tester's civ
    preset button draws what the tables will actually draft).
    """
    engine = PongSeasonEngine(guild_id="guild-fmt", database=FakeDatabase())
    await engine.set_tournament_format(
        draft_map_preset="https://aoe2cm.net/preset/zz1",
        civ_draft_base_preset="https://cm.aoe2.se/preset/cv1",
        bo_format=7,
        timezone="Europe/London",
        admin_id="admin-1",
        now=1000,
    )
    settings = await engine.effective_settings()
    assert settings["bo_format"] == 7
    assert settings["civs_remaining"] == 19, "the BO drives the pool (2 civs a game + 5 spare)"
    assert settings["draft_map_preset"] == "https://aoe2cm.net/preset/zz1"
    assert settings["civ_draft_base_preset"] == "https://cm.aoe2.se/preset/cv1"
    assert settings["timezone"] == "Europe/London"
    assert await engine.civ_draft_base_preset() == "https://cm.aoe2.se/preset/cv1", (
        "the test draw previews the pinned base (never the declared one)"
    )
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1001)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=import_players(), now=1002)
    await engine.validate_candidates(tournament_id, now=1003)
    await engine.start(tournament_id, now=1004)
    round_document = await engine.open_round(tournament_id, now=1005)
    assert round_document["bo_format"] == 7
    assert round_document["civs_remaining"] == 19
    assert round_document["map_pool_preset"] == "https://aoe2cm.net/preset/zz1"
    assert round_document["civ_draft_base_preset"] == "https://cm.aoe2.se/preset/cv1"
    assert round_document["deadline"] == _round_deadline(
        1005, window="wed_tue", timezone="Europe/London"
    ), "the round's deadline anchors on the PINNED timezone"


async def test_the_format_pin_refuses_the_bad_shapes() -> None:
    """The format door refuses what the wizard cannot offer.

    A BO outside the 1/3/5/7 ladder and an unknown timezone never pin
    anything - the standing override keeps its prior state.
    """
    engine = PongSeasonEngine(guild_id="guild-fmt-bad", database=FakeDatabase())
    with pytest.raises(ValueError):
        await engine.set_tournament_format(
            draft_map_preset="",
            civ_draft_base_preset="",
            bo_format=4,
            timezone="Europe/Paris",
            admin_id="admin-1",
            now=1000,
        )
    with pytest.raises(ValueError):
        await engine.set_tournament_format(
            draft_map_preset="",
            civ_draft_base_preset="",
            bo_format=5,
            timezone="Mars/Olympus",
            admin_id="admin-1",
            now=1000,
        )
    settings = await engine.effective_settings()
    assert int(settings.get("bo_format") or 0) in (0, 5), "no format pin landed"
    assert str(settings.get("timezone") or "") != "Mars/Olympus", "no timezone pin landed"


async def test_the_enrolled_seat_leaves_while_the_window_stands() -> None:
    """D-PONG-023 amended (2026-12-22): while the live tournament still
    enrolls, an ENROLLED player leaves on their own click - the seat
    departs exactly like a candidate's; once the tournament runs, the
    departure is the organizer's arbitration again and the door refuses
    with "enrolled"."""
    engine = PongSeasonEngine(guild_id="guild-r18", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tid = str(tournament["_id"])
    players = [dict(item) for item in import_players()[:2]]
    await engine.import_roster(tid, players=players, now=1001)
    await engine.validate_candidates(tid, now=1002)
    first_id = str(players[0]["discord_id"])
    second_id = str(players[1]["discord_id"])
    first = await engine.roster_lookup(first_id)
    assert str((first or {}).get("state") or "") == "enrolled", "the seat enrolled"

    left = await engine.withdraw_candidate(first_id, now=1003)
    assert left["withdrawn"] is True, "the window releases an enrolled seat"
    assert await engine.roster_lookup(first_id) is None, "the seat departed"

    await engine.start(tid, now=1004)
    refused = await engine.withdraw_candidate(second_id, now=1005)
    assert refused["withdrawn"] is False and refused["reason"] == "enrolled", (
        "a running tournament keeps the departure the organizer's arbitration"
    )
    staying = await engine.roster_lookup(second_id)
    assert str((staying or {}).get("state") or "") == "enrolled", "the seat never left"


async def test_the_start_enrolls_the_candidates_at_the_freeze() -> None:
    """The owner's 2026-12-23 incident: the prod panel holds no validate
    door, so the registrations' candidates stayed candidates and the
    freeze answered zero players. The start IS the enrollment's close
    now - every candidate seat enrolls at the freeze."""
    engine = PongSeasonEngine(guild_id="guild-r48a", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Prod", locale="en", now=1000)
    tid = str(tournament["_id"])
    await engine.import_roster(tid, players=[dict(item) for item in import_players()], now=1001)
    started = await engine.start(tid, now=1002)
    assert started["tournament"]["state"] == "running"
    assert len(started["roster"]) == 10, "the freeze enrolls every candidate seat"
    assert len(await engine.live_roster()) == 10, "the running roster reads the frozen seats"


async def test_the_start_refuses_an_empty_roster() -> None:
    """A freeze that would seed nobody refuses (the typed door): the
    tournament never births into a state no round can open."""
    engine = PongSeasonEngine(guild_id="guild-r48b", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Prod", locale="en", now=1000)
    with pytest.raises(StartEmpty):
        await engine.start(str(tournament["_id"]), now=1001)
    live = await engine.live_tournament()
    assert str((live or {}).get("state") or "") == "enrolling", "the enrollment stands"


async def test_the_started_tournament_reopens_while_no_round_stands() -> None:
    """The owner's 2026-12-23 direction: a started tournament whose first
    round never opened walks home - the seats keep their states, the
    withdraw window reads the enrollment again and a fresh start
    refreezes the roster whole."""
    engine = PongSeasonEngine(guild_id="guild-r48c", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Prod", locale="en", now=1000)
    tid = str(tournament["_id"])
    players = [dict(item) for item in import_players()]
    await engine.import_roster(tid, players=players, now=1001)
    await engine.start(tid, now=1002)
    reopened = await engine.reopen_enrollment(tid, now=1003)
    assert reopened["tournament"]["state"] == "enrolling"
    left = await engine.withdraw_candidate(str(players[0]["discord_id"]), now=1004)
    assert left["withdrawn"] is True, "the reopened window releases an enrolled seat"
    await engine.register_candidate(
        "newcomer-1", "Newcomer", now=1005, profile={"current_elo": 1200, "max_elo": 1300}
    )
    restarted = await engine.start(tid, now=1006)
    assert restarted["tournament"]["state"] == "running"
    assert len(restarted["roster"]) == 10, "the refreeze counts the nine seats and the newcomer"


async def test_the_reopen_refuses_once_a_round_stands() -> None:
    """A round document is the point of no return: the reopen door
    answers the typed refusal and the tournament keeps running."""
    engine = PongSeasonEngine(guild_id="guild-r48d", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Prod", locale="en", now=1000)
    tid = str(tournament["_id"])
    await engine.import_roster(tid, players=[dict(item) for item in import_players()], now=1001)
    await engine.start(tid, now=1002)
    await engine.open_round(tid, now=1003)
    with pytest.raises(RoundAlreadyOpened):
        await engine.reopen_enrollment(tid, now=1004)
    live = await engine.live_tournament()
    assert str((live or {}).get("state") or "") == "running", "the tournament keeps running"


def _seeded_player(discord_id: str, display_name: str, elo: int) -> dict[str, Any]:
    """One import-candidate with a chosen live level (the seed ratchets off it)."""
    return {
        "discord_id": discord_id,
        "display_name": display_name,
        "profile": {
            "profile_id": f"profile-{discord_id}",
            "current_elo": elo,
            "max_elo": elo,
        },
    }


async def _started_engine_with(
    guild_id: str, players: list[dict[str, Any]]
) -> tuple[PongSeasonEngine, str]:
    """One started tournament over a CHOSEN roster (the departure tests' seam)."""
    engine = PongSeasonEngine(guild_id=guild_id, database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Test", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(tournament_id, players=[dict(item) for item in players], now=1001)
    await engine.validate_candidates(tournament_id, now=1002)
    await engine.start(tournament_id, now=1003)
    return engine, tournament_id


async def _forced_round(
    engine: PongSeasonEngine, round_document: dict[str, Any], *, now: int
) -> dict[str, Any]:
    """Record the round's channels and force every UNSETTLED table 3-0.

    The admin's override settles each table with the seat-0 winner; a
    table the forfeit pre-settled (a ghost's living opponent) keeps
    its own result and never takes a second override.
    """
    names = [str(table["name"]) for table in round_document["tables"]]
    channels = {name: f"forced:{name}" for name in names}
    updated = await engine.record_channels(str(round_document["_id"]), channels)
    assert updated is not None
    for table in updated["tables"]:
        if str((table.get("result") or {}).get("status") or "") == "validated":
            continue  # the forfeit pre-settled this one
        await engine.override_table_result(
            channel_id=str(table["channel_id"]), admin_id="999", score="3-0", now=now
        )
    return updated


async def test_the_departed_seat_rides_the_ladder_as_a_forfeit_ghost() -> None:
    """A lone departure keeps ONE parity ghost at the chain's bottom (2026-12-28).

    The owner's second arbitration: a departed seat nobody replaces
    never keeps a table half-empty - the real seats re-pair into whole
    tables in their ladder order, and an ODD count keeps the LOWEST
    ghost as the parity seat. Its table carries the match PRE-SETTLED
    (the living opponent collects the 3-0 win, validated, the forfeit
    flag for the audit) and the ghost re-drops to the bottom each
    round until a replacement arrives. The projection seats the ghost
    exactly where the real opening does.
    """
    players = [
        _seeded_player(f"g{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r63a", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    # the top player leaves mid-run, nobody waits - the departure rides
    # DEFERRED (the 2026-12-28 evening amendment): the pending record
    # holds the exit, the registry keeps the seat until the pairing
    departure = await engine.depart_seat("g9", now=1006)
    assert departure == {
        "departed": True,
        "state": "enrolled",
        "running": True,
        "pending": True,
    }

    preview = await engine.pairing_preview()
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ], "the projection seats the ghost exactly where the opening does"
    assert [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ] == [["P7", "P5"], ["P8", "P3"], ["P6", "P1"], ["P4", "P2"], ["P0", "P9"]], (
        "the nine reals re-pair into whole tables, the lone ghost rides the bottom"
    )
    ghost_table = second["tables"][4]
    assert [bool(player.get("ghost")) for player in ghost_table["players"]] == [False, True]
    result = ghost_table["result"]
    assert str(result["status"]) == "validated"
    assert str(result["validator"]) == "forfeit"
    assert bool(result["forfeit"]) is True
    assert str(result["winner"]) == "g0", "the living opponent collects the win"
    assert str(result["score"]) == "3-0", "the ghost sits at seat 1, the score reads seat-0 first"

    # the settled round re-drops the ghost at the BOTTOM like any loser
    await _forced_round(engine, second, now=1008)
    third = await engine.open_round(tournament_id, now=1009)
    ghosts = [
        (str(table["name"]), str(player["display_name"]))
        for table in third["tables"]
        for player in table["players"]
        if player.get("ghost")
    ]
    assert ghosts == [("R3-T5", "P9")], "the parity ghost rides the bottom table again"
    descended = next(
        table
        for table in third["tables"]
        if any(player.get("ghost") for player in table["players"])
    )
    assert str(descended["result"]["score"]) == "3-0", "the ghost sits at seat 1 again"
    assert str(descended["result"]["winner"]) == "g2"
    assert str(descended["result"]["validator"]) == "forfeit"


async def test_the_two_departures_refit_the_tables_with_no_ghost_left() -> None:
    """Two departures with nobody waiting REMOVE a table (2026-12-28).

    The owner's arbitration: two players leaving the same round with
    nobody to step in leave no half-empty table behind - the refit
    drops the unfilled ghosts, the eight reals re-pair into FOUR
    whole tables in their ladder order, no ghost survives, no match
    pre-settles. The projection reads exactly like the opening.
    """
    players = [
        _seeded_player(f"r{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r65a", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    # the top and the bottom seats leave, nobody waits
    assert (await engine.depart_seat("r9", now=1006))["pending"] is True
    assert (await engine.depart_seat("r0", now=1006))["pending"] is True

    preview = await engine.pairing_preview()
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ], "the projection reads exactly like the opening"
    assert [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ] == [["P7", "P5"], ["P8", "P3"], ["P6", "P1"], ["P4", "P2"]], (
        "the eight reals fit four whole tables, one table fewer"
    )
    assert len(second["tables"]) == 4, "two departures with nobody waiting remove a table"
    assert all(
        not player.get("ghost") for table in second["tables"] for player in table["players"]
    ), "no ghost survives the refit"
    assert all("result" not in table for table in second["tables"]), "no ghost, no forfeit"


async def test_the_waiter_steps_in_at_the_closest_seed_average() -> None:
    """A replacement beyond the window inserts at the closest average (2026-12-28).

    The owner's split: a waitlist replacement within +-50 seed of the
    departed takes the seat itself; anything wider lands at the table
    whose REAL players' seed average sits closest to theirs (the
    higher table wins a tie) and the seats between slide one place
    toward the freed seat. Eleven players, the top seed leaves, the
    bottom loser (seed 1100, far from the ghost's 2000) waits: the
    waiter inserts at the closest average and the whole chain reads
    its shift on the document.
    """
    players = [
        _seeded_player(f"s{index}", f"P{index}", 1000 + 100 * index) for index in range(11)
    ]
    engine, tournament_id = await _started_engine_with("guild-r63b", players)
    first = await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert [str(player["display_name"]) for player in first["waitlist"]] == ["P0"]

    # the top player (seed 2000) leaves; the movement seated P0 at the
    # bottom loser's seat, so P1 (seed 1100) waits - the gap rides far
    # beyond the window, the average insertion owns the replacement
    assert (await engine.depart_seat("s10", now=1006))["departed"] is True
    preview = await engine.pairing_preview()
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ], "the projection and the opening seat the same replacement"
    assert [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ] == [["P8", "P6"], ["P9", "P4"], ["P7", "P2"], ["P5", "P3"], ["P0", "P1"]]
    assert second["waitlist"] == [], "the waiter stepped in, nobody waits anymore"
    seats = {
        str(player["display_name"]): player
        for table in second["tables"]
        for player in table["players"]
    }
    assert str(seats["P1"].get("move") or "") == "step_in"
    assert all(not player.get("ghost") for player in seats.values())
    shifted = sorted(
        name for name, player in seats.items() if str(player.get("move") or "") == "shift"
    )
    assert shifted == ["P0", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9"], (
        "every seat between the insertion and the freed seat slid one place"
    )
    assert all("result" not in table for table in second["tables"]), "no ghost, no forfeit"


async def test_the_seed_window_seats_the_waiter_in_the_ghosts_own_seat() -> None:
    """Within +-50 seed the replacement takes the ghost's seat itself (2026-12-28)."""
    seeds = [500, 520, 540, 560, 580, 600, 620, 640, 660, 680, 700]
    players = [_seeded_player(f"n{index}", f"P{index}", seeds[index]) for index in range(11)]
    engine, tournament_id = await _started_engine_with("guild-r63c", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    # the bottom table's seat-0 (seed 540) leaves; the movement seated
    # P0 (seed 500) at the bottom loser's seat, so P1 (seed 520) waits -
    # |520 - 540| sits inside the window, the waiter takes the seat
    assert (await engine.depart_seat("n2", now=1006))["departed"] is True
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ] == [["P10", "P8"], ["P6", "P9"], ["P4", "P7"], ["P1", "P5"], ["P3", "P0"]]
    assert second["waitlist"] == []
    seats = {
        str(player["display_name"]): player
        for table in second["tables"]
        for player in table["players"]
    }
    assert str(seats["P1"].get("move") or "") == "step_in"
    assert all(not player.get("ghost") for player in seats.values())
    assert all("result" not in table for table in second["tables"])
    assert all(str(player.get("move") or "") != "shift" for player in seats.values()), (
        "the direct seat never shifts the chain"
    )


async def test_depart_seat_answers_the_typed_reasons() -> None:
    """The one departure door answers every refusal honestly (2026-12-28)."""
    empty = PongSeasonEngine(guild_id="guild-r63d", database=FakeDatabase())
    assert await empty.depart_seat("nobody", now=1000) == {
        "departed": False,
        "reason": "no_tournament",
    }

    players = [
        _seeded_player(f"r{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine = PongSeasonEngine(guild_id="guild-r63e", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Reasons", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(
        tournament_id, players=[dict(item) for item in players], now=1001
    )
    assert await engine.depart_seat("nobody", now=1002) == {"departed": False, "reason": "unknown"}
    # a candidate cancels its registration on the spot (the window still stands)
    assert await engine.depart_seat("r0", now=1003) == {
        "departed": True,
        "state": "candidate",
        "running": False,
    }
    # the departed seat is gone from the lookup: the second click answers unknown
    assert await engine.depart_seat("r0", now=1004) == {"departed": False, "reason": "unknown"}


async def test_sweep_roster_reads_the_candidates_and_the_enrolled() -> None:
    """The Discord-leave sweep's read covers both seat states (2026-12-28)."""
    players = [
        _seeded_player(f"v{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine = PongSeasonEngine(guild_id="guild-r63f", database=FakeDatabase())
    tournament = await engine.ensure_tournament(name="Sweep", locale="en", now=1000)
    tournament_id = str(tournament["_id"])
    await engine.import_roster(
        tournament_id, players=[dict(item) for item in players], now=1001
    )
    registered = await engine.register_candidate(
        "v-new", "Newcomer", now=1002, profile={"current_elo": 1500, "max_elo": 1500}
    )
    assert registered.get("registered") is True
    seats = await engine.sweep_roster()
    assert len(seats) == 11, "the read covers the ten imports and the newcomer"
    assert sorted(str(seat["state"]) for seat in seats) == ["candidate"] * 11
    assert "v-new" in {str(seat["discord_id"]) for seat in seats}
    await engine.validate_candidates(tournament_id, now=1003)
    await engine.start(tournament_id, now=1004)
    seats = await engine.sweep_roster()
    assert sorted(str(seat["state"]) for seat in seats) == ["enrolled"] * 11
    # a departure leaves the sweep's read - the mid-run departure rides
    # DEFERRED (the pending record owns the exit, the sweep skips the
    # seat, never re-departing what already walks)
    assert (await engine.depart_seat("v4", now=1005)) == {
        "departed": True,
        "state": "enrolled",
        "running": True,
        "pending": True,
    }
    assert len(await engine.sweep_roster()) == 10


async def test_manage_roster_lists_the_departed_seats_for_the_reentry() -> None:
    """The management door's read carries the departing and the gone (2026-12-28).

    The owner's evening amendment: a seat the admin withdrew by mistake
    must come back without the player's own click - the read lists the
    DEFERRED departure first (``departing``, the fresh mistake the door
    exists for), then the live seats (the sweep's own order), then the
    registry's and the waitlist's own DEPARTED seats (``departed``).
    """
    players = [
        _seeded_player(f"m{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r65b", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    # the deferred departure reads departing, ahead of the live seats
    assert (await engine.depart_seat("m2", now=1006))["pending"] is True
    # a waitlist seat that left reads departed too (the mod's own store)
    assert (await engine.register_candidate(
        "m-late", "Latecomer", now=1006, profile={"current_elo": 1500, "max_elo": 1500}
    ))["state"] == "waitlist"
    assert (await engine.withdraw_candidate("m-late", now=1007))["withdrawn"] is True

    seats = list(await engine.manage_roster())
    states = [str(seat["state"]) for seat in seats]
    assert states[0] == "departing", "the fresh mistake stands first"
    assert "m2" == str(seats[0]["discord_id"])
    assert states[1:-1] == ["enrolled"] * 9, "the live seats keep the sweep's order"
    assert states[-1] == "departed", "the waitlist's own departed seat closes the list"
    assert str(seats[-1]["discord_id"]) == "m-late"

    # a round walks: the deferred departure lands on the registry, the
    # read then carries it as departed - the re-entry finds it anyway
    await _forced_round(engine, await engine.open_round(tournament_id, now=1008), now=1009)
    seats = list(await engine.manage_roster())
    states = [str(seat["state"]) for seat in seats]
    assert states == ["enrolled"] * 9 + ["departed", "departed"], (
        "the walked departure reads departed, the waitlist's own stays too"
    )
    assert {str(seat["discord_id"]) for seat in seats[-2:]} == {"m2", "m-late"}


async def test_the_lone_midrun_registrant_waits_on_the_store() -> None:
    """A mid-run registration lands the WAITLIST, never a seat (2026-12-28).

    The owner's evening direction: a player who registers while the
    tournament runs waits on the mod's own store - a LONE waiter never
    enters alone (never the bottom seat, never the rotation's own
    waitlist), the recognition reads their waiting state and the
    preview names them among the late entries until a pair forms.
    """
    players = [
        _seeded_player(f"w{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64a", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    joined = await engine.register_candidate(
        "w-late", "Latecomer", now=1006, profile={"current_elo": 1500, "max_elo": 1500}
    )
    assert joined == {"registered": True, "already": False, "state": "waitlist"}
    known = await engine.roster_lookup("w-late")
    assert str((known or {}).get("state") or "") == "waitlist", "the recognition waits too"

    preview = await engine.pairing_preview()
    assert [str(entry.get("display_name") or "") for entry in preview["late"]] == ["Latecomer"]
    assert all(
        str(player.get("discord_id") or "") != "w-late"
        for table in preview["tables"]
        for player in table["players"]
    ), "the lone waiter never seats on the projection"

    second = await engine.open_round(tournament_id, now=1007)
    assert all(
        str(player.get("discord_id") or "") != "w-late"
        for table in second["tables"]
        for player in table["players"]
    ), "the lone waiter never seats on the opening either"
    assert second["waitlist"] == [], "the waiting seat rides the store, never the rotation"
    waiting = await engine.roster_lookup("w-late")
    assert str((waiting or {}).get("state") or "") == "waitlist", "the seat still waits"


async def test_a_close_waiter_pair_enters_against_each_other() -> None:
    """Two waiters within +-100 seed enter TOGETHER as a new table (2026-12-28).

    The owner's split: a close pair seats one against the other at a
    NEW table slotted where its mean seed fits the ladder - every
    table above reads a real average at or above the mean, every
    table below under it. The projection seats the pair exactly where
    the opening does, the waiting store empties into ADMITTED.
    """
    players = [
        _seeded_player(f"c{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64b", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert (await engine.register_candidate(
        "c-close-a", "CloseA", now=1006, profile={"current_elo": 1250, "max_elo": 1250}
    ))["state"] == "waitlist"
    assert (await engine.register_candidate(
        "c-close-b", "CloseB", now=1006, profile={"current_elo": 1300, "max_elo": 1300}
    ))["state"] == "waitlist"

    preview = await engine.pairing_preview()
    assert preview["late"] == [], "the projection seats the whole pair"
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ], "the projection and the opening seat the same pair"
    pair_tables = [
        table
        for table in second["tables"]
        if {str(player.get("discord_id") or "") for player in table["players"]}
        == {"c-close-a", "c-close-b"}
    ]
    assert len(pair_tables) == 1, "the close pair enters against each other"
    assert all(
        str(player.get("move") or "") == "step_in"
        for player in pair_tables[0]["players"]
    )
    mean = (1250 + 1300) / 2
    averages = [
        sum(int(player.get("seed") or 0) for player in table["players"]) / 2
        for table in second["tables"]
    ]
    bracket = second["tables"].index(pair_tables[0])
    assert all(average >= mean for average in averages[:bracket]), (
        "every table above reads at or above the pair's mean"
    )
    assert all(average < mean for average in averages[bracket + 1 :]), (
        "every table under reads under the pair's mean"
    )
    for discord_id in ("c-close-a", "c-close-b"):
        seated = await engine.roster_lookup(discord_id)
        assert str((seated or {}).get("state") or "") == "admitted", "the store admits the pair"
    assert all(not player.get("ghost") for table in second["tables"] for player in table["players"])


async def test_a_wide_waiter_pair_enters_apart_and_shifts_the_chain() -> None:
    """Two waiters beyond +-100 seed enter APART, two single insertions (2026-12-28).

    The owner's split: a wide pair never seats together - each player
    takes the tail of the table whose real average sits closest to
    their own seed, the former tail player and every seat below slide
    one place down the chain (``shift``), the parity holds.
    """
    players = [
        _seeded_player(f"p{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64c", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert (await engine.register_candidate(
        "p-wide-a", "WideA", now=1006, profile={"current_elo": 1000, "max_elo": 1000}
    ))["state"] == "waitlist"
    assert (await engine.register_candidate(
        "p-wide-b", "WideB", now=1006, profile={"current_elo": 1900, "max_elo": 1900}
    ))["state"] == "waitlist"

    preview = await engine.pairing_preview()
    second = await engine.open_round(tournament_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in preview["tables"]
    ] == [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ], "the projection and the opening seat the same insertions"
    assert len(second["tables"]) == 6, "two insertions keep the parity whole"
    seats = {
        str(player.get("discord_id") or ""): player
        for table in second["tables"]
        for player in table["players"]
    }
    homes = {
        table["name"]
        for table in second["tables"]
        if any(
            str(player.get("discord_id") or "") in ("p-wide-a", "p-wide-b")
            for player in table["players"]
        )
    }
    assert len(homes) == 2, "the wide pair never seats together"
    for discord_id in ("p-wide-a", "p-wide-b"):
        assert str(seats[discord_id].get("move") or "") == "step_in"
    assert any(
        str(player.get("move") or "") == "shift"
        for player in seats.values()
        if str(player.get("discord_id") or "") not in ("p-wide-a", "p-wide-b")
    ), "the chain slid under the insertions"
    assert all(not player.get("ghost") for player in seats.values())


async def test_the_same_round_return_keeps_the_exact_seat() -> None:
    """A deferred departure re-registered before the pairing keeps its seat (2026-12-28).

    The owner's split: a player who withdraws and re-registers during
    the SAME round returns at the EXACT place they stood - the pending
    record clears, the registry seat never walks and the round's
    result counts. The opening reads exactly like a tournament where
    nobody ever left.
    """
    players = [
        _seeded_player(f"x{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64d", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    control, control_id = await _started_engine_with("guild-r64e", players)
    await _forced_round(control, await control.open_round(control_id, now=1004), now=1005)

    assert (await engine.depart_seat("x9", now=1006))["pending"] is True
    reentered = await engine.register_candidate("x9", "P9", now=1006)
    assert reentered == {
        "registered": True,
        "already": False,
        "state": "enrolled",
        "reentered": True,
    }
    assert str((await engine.roster_lookup("x9") or {}).get("state") or "") == "enrolled"

    second = await engine.open_round(tournament_id, now=1007)
    controlled = await control.open_round(control_id, now=1007)
    assert [
        [player["display_name"] for player in table["players"]] for table in second["tables"]
    ] == [
        [player["display_name"] for player in table["players"]]
        for table in controlled["tables"]
    ], "the same-round return seats exactly like a tournament where nobody left"
    assert all(
        not player.get("ghost") for table in second["tables"] for player in table["players"]
    ), "the cancelled departure never ghosts"


async def test_the_late_return_anchors_at_the_seed_they_left_with() -> None:
    """A departed player returning AFTER the pairing rides approximately home (2026-12-28).

    The owner's split: a seat that left and let a round walk returns
    on the WAITLIST anchored at the seed it left with - never the
    exact seat (the round it missed counts against it), the waiting
    entry rides the store until a pair forms.
    """
    players = [
        _seeded_player(f"y{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64f", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert (await engine.depart_seat("y3", now=1006))["pending"] is True
    second = await engine.open_round(tournament_id, now=1007)
    assert any(
        player.get("ghost") for table in second["tables"] for player in table["players"]
    ), "the walked departure ghosts on the pairing"
    await _forced_round(engine, second, now=1008)

    returned = await engine.register_candidate("y3", "P3", now=1009)
    assert returned == {
        "registered": True,
        "already": False,
        "state": "waitlist",
        "returned": True,
    }
    known = await engine.roster_lookup("y3")
    assert str((known or {}).get("state") or "") == "waitlist"
    assert int((known or {}).get("seed") or 0) == 1300, (
        "the return anchors at the seed they left with"
    )


async def test_the_ghost_fills_off_the_queue_head_before_the_pairs_admit() -> None:
    """The ghosts fill from the queue's HEAD, the pairs then admit two by two (2026-12-28).

    The R63 rule rides first: a ghost takes the waiting queue's own
    head (the +-50 window may take the seat itself); the mid-run
    waiters behind it then enter as pairs - the queue's order owns
    who replaces and who pairs.
    """
    players = [
        _seeded_player(f"q{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64g", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert (await engine.depart_seat("q9", now=1006))["pending"] is True
    # the head waiter sits within the seed window of the ghost (1900)
    assert (await engine.register_candidate(
        "q-head", "HeadWaiter", now=1006, profile={"current_elo": 1880, "max_elo": 1880}
    ))["state"] == "waitlist"
    assert (await engine.register_candidate(
        "q-pair-a", "PairA", now=1006, profile={"current_elo": 1500, "max_elo": 1500}
    ))["state"] == "waitlist"
    assert (await engine.register_candidate(
        "q-pair-b", "PairB", now=1006, profile={"current_elo": 1540, "max_elo": 1540}
    ))["state"] == "waitlist"

    second = await engine.open_round(tournament_id, now=1007)
    assert all(
        not player.get("ghost") for table in second["tables"] for player in table["players"]
    ), "the queue's head replaced the ghost"
    seats = {
        str(player.get("discord_id") or ""): player
        for table in second["tables"]
        for player in table["players"]
    }
    assert "q-head" in seats, "the head waiter filled the ghost"
    pair_tables = [
        table
        for table in second["tables"]
        if {str(player.get("discord_id") or "") for player in table["players"]}
        == {"q-pair-a", "q-pair-b"}
    ]
    assert len(pair_tables) == 1, "the two waiters behind the head entered as a pair"
    assert len(second["tables"]) == 6


async def test_depart_seat_answers_the_late_and_pending_branches() -> None:
    """The one departure door covers the waitlist seats and stays idempotent (2026-12-28).

    A WAITLIST seat departs on the store on the spot (the registry
    never held it); an ADMITTED late seat departs the same way while
    its round seat walks; a seat already riding a DEFERRED departure
    answers ``pending`` (the record owns the exit); the departed
    late seat re-registers in place while its round still seats it.
    """
    players = [
        _seeded_player(f"d{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64h", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)

    assert (await engine.register_candidate(
        "d-late", "WaitlistSeat", now=1006, profile={"current_elo": 1500, "max_elo": 1500}
    ))["state"] == "waitlist"
    assert await engine.depart_seat("d-late", now=1007) == {
        "departed": True,
        "state": "waitlist",
        "running": True,
    }
    assert await engine.depart_seat("d-late", now=1008) == {
        "departed": False,
        "reason": "state",
    }, "the departed late seat never re-departs"
    assert (await engine.register_candidate(
        "d-late", "WaitlistSeat", now=1009, profile={"current_elo": 1500, "max_elo": 1500}
    ))["state"] == "waitlist", "the departed waitlist seat may return"

    # an enrolled seat rides deferred; the second click answers pending
    assert (await engine.depart_seat("d9", now=1010))["pending"] is True
    assert await engine.depart_seat("d9", now=1011) == {
        "departed": False,
        "reason": "pending",
    }
    assert (await engine.register_candidate("d9", "P9", now=1012))["reentered"] is True

    # two close waiters admit on the next opening, then the seat departs
    assert (await engine.register_candidate(
        "d-admit-a", "AdmitA", now=1013, profile={"current_elo": 1600, "max_elo": 1600}
    ))["state"] == "waitlist"
    assert (await engine.register_candidate(
        "d-admit-b", "AdmitB", now=1013, profile={"current_elo": 1640, "max_elo": 1640}
    ))["state"] == "waitlist"
    await _forced_round(engine, await engine.open_round(tournament_id, now=1014), now=1015)
    assert str((await engine.roster_lookup("d-admit-a") or {}).get("state") or "") == "admitted"
    assert await engine.depart_seat("d-admit-a", now=1016) == {
        "departed": True,
        "state": "admitted",
        "running": True,
    }
    reentered = await engine.register_candidate("d-admit-a", "AdmitA", now=1017)
    assert reentered == {
        "registered": True,
        "already": False,
        "state": "admitted",
        "reentered": True,
    }, "the round still seats them: the return re-admits in place"


async def test_the_refresh_reseeds_the_waiting_late_seats() -> None:
    """The elo refresh ratchets the mid-run waitlist's anchor seed too (2026-12-28).

    The fetch list carries the waiting seats (the same live refresh
    the enrollment rides): a fetched pair ratchets the late entry's
    seed - never backwards - so the next admission pairs on the
    refreshed level, and the bound profile id lands on the entry.
    """
    players = [
        _seeded_player(f"u{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r64i", players)
    await _forced_round(engine, await engine.open_round(tournament_id, now=1004), now=1005)
    assert (await engine.register_candidate(
        "u-late", "Reseeded", now=1006, profile={"profile_id": "p-u-late", "current_elo": 1500, "max_elo": 1500}
    ))["state"] == "waitlist"

    await engine.update_roster_elo(
        ratings=[
            {
                "discord_id": "u-late",
                "profile_id": "p-u-late",
                "current_elo": 1800,
                "max_elo": 1800,
            }
        ],
        now=1007,
    )
    refreshed = await engine.roster_lookup("u-late")
    assert int((refreshed or {}).get("seed") or 0) == 1800, "the anchor seed ratchets forward"
    profile = dict((refreshed or {}).get("profile") or {})
    assert int(profile.get("current_elo") or 0) == 1800
    assert str(profile.get("profile_id") or "") == "p-u-late"


async def _settle_named_tables(
    engine: PongSeasonEngine, round_document: dict[str, Any], names: list[str], *, now: int
) -> dict[str, Any]:
    """Record the channels and force 3-0 on the NAMED tables alone.

    The progressive waves' seam: the admin's override settles a CHOSEN
    slice of the round, the rest keeps playing (the 2027-01-01 pieces).
    """
    channels = {
        str(table["name"]): f"forced:{table['name']}" for table in round_document["tables"]
    }
    updated = await engine.record_channels(str(round_document["_id"]), channels)
    assert updated is not None
    for table in updated["tables"]:
        if str(table["name"]) not in names:
            continue
        await engine.override_table_result(
            channel_id=str(table["channel_id"]), admin_id="999", score="3-0", now=now
        )
    return updated


def _seated_names(round_document: dict[str, Any]) -> list[list[str]]:
    """The round's tables' seat names, read by the table's own index."""
    ordered = sorted(round_document["tables"], key=lambda table: int(table.get("index") or 0))
    return [
        [str(player["display_name"]) for player in table["players"]] for table in ordered
    ]


async def test_the_partial_round_opens_by_pieces() -> None:
    """The round opens BY PIECES over a partially settled one (2027-01-01).

    The owner's direction: a next-round table seats once the feeders
    it reads carry validated results - the settled players play ahead,
    the still-playing ones stay in their old salons. The blocked pairs
    ride the document's pending list with the feeders they still
    watch; a previous round with NOTHING settled keeps the typed
    refusal (no placeholder ever seats a real table).
    """
    players = [
        _seeded_player(f"p{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r69a", players)
    first = await engine.open_round(tournament_id, now=1004)
    # nothing settled: the typed refusal keeps its door
    with pytest.raises(RoundIncomplete):
        await engine.open_round(tournament_id, now=1005)
    # the two top tables settle: the chain's top pair composes alone
    await _settle_named_tables(engine, first, ["R1-T1", "R1-T2"], now=1006)
    second = await engine.open_round(tournament_id, now=1007)
    assert int(second["round"]) == 2
    assert [str(table["name"]) for table in second["tables"]] == ["R2-T1"], (
        "only the top pair seats: both its feeders settled"
    )
    formed = second["tables"][0]
    assert all(
        not str(player.get("discord_id") or "").startswith("preview:")
        for player in formed["players"]
    ), "a placeholder never seats a real table"
    assert sorted(str(player.get("moved_from")) for player in formed["players"]) == [
        "R1-T1",
        "R1-T2",
    ], "the top pair seats the two settled winners"
    assert [int(entry["position"]) for entry in second["pending"]] == [1, 2, 3, 4], (
        "the four blocked pairs keep their own chain positions"
    )
    assert [str(entry["name"]) for entry in second["pending"]] == [
        "R2-T2",
        "R2-T3",
        "R2-T4",
        "R2-T5",
    ], "the blocked pairs keep their position's stable salon name"
    assert [entry["feeders"] for entry in second["pending"]] == [
        ["R1-T3"],
        ["R1-T4"],
        ["R1-T3", "R1-T5"],
        ["R1-T4", "R1-T5"],
    ], "each blocked pair names the unsettled feeders it still watches"


async def test_the_wave_grows_to_the_full_opening() -> None:
    """The wave completes the progressive round EXACTLY like a full opening.

    The key invariant: a round that opened by pieces and grew across
    the waves lands the SAME seating the whole pipeline would have
    seated at once - the same document, the same names, the same seats
    (the waitlist mechanics aside, which the progressive opening
    defers to the next full opening by design).
    """
    players = [
        _seeded_player(f"p{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r69b", players)
    first = await engine.open_round(tournament_id, now=1004)
    await _settle_named_tables(engine, first, ["R1-T1", "R1-T2"], now=1005)
    partial = await engine.open_round(tournament_id, now=1006)
    assert len(partial["tables"]) == 1 and len(partial["pending"]) == 4
    # the remaining feeders settle: the wave grows the SAME document
    await _settle_named_tables(engine, first, ["R1-T3", "R1-T4", "R1-T5"], now=1007)
    completed = await engine.open_round(tournament_id, now=1008)
    assert str(completed["_id"]) == str(partial["_id"]), (
        "the wave grows the standing round, it never opens a new one"
    )
    assert not list(completed.get("pending") or ()), "nothing keeps waiting anymore"
    # the reference: the same roster, one complete opening
    reference_engine, reference_id = await _started_engine_with(
        "guild-r69c", [dict(player) for player in players]
    )
    reference_first = await reference_engine.open_round(reference_id, now=1004)
    await _forced_round(reference_engine, reference_first, now=1007)
    reference_second = await reference_engine.open_round(reference_id, now=1008)
    assert _seated_names(completed) == _seated_names(reference_second), (
        "the wave lands the full opening's exact seating"
    )
    assert [
        str(table["name"]) for table in sorted(completed["tables"], key=lambda t: int(t["index"]))
    ] == [str(table["name"]) for table in reference_second["tables"]], (
        "the materialized tables keep the full opening's stable names"
    )


async def test_the_close_names_the_picked_round() -> None:
    """The close door names ANY standing round (the 2027-01-01 incident).

    A round left open while a newer one plays still closes - the
    orphan recap never returns. The default keeps the LATEST (the
    callers' standing read), an unknown index answers the honest
    refusal, and the door stays idempotent.
    """
    players = [
        _seeded_player(f"p{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r69d", players)
    first = await engine.open_round(tournament_id, now=1004)
    await _forced_round(engine, first, now=1005)
    second = await engine.open_round(tournament_id, now=1006)
    await _forced_round(engine, second, now=1007)
    third = await engine.open_round(tournament_id, now=1008)
    # the incident's shape: round 2 stayed open while round 3 plays
    overview = await engine.rounds_overview()
    assert [int(item["round"]) for item in overview] == [1, 2, 3]
    assert all(int(item["closed_at"]) == 0 for item in overview), (
        "the engine never closes a round by itself (the cog's tail owns the auto-close)"
    )
    closed = await engine.close_round(admin_id="42", now=1009, round_index=2)
    assert int(closed["round"]) == 2 and int(closed["closed_at"]) == 1009
    assert str(closed["closed_by"]) == "42"
    overview = await engine.rounds_overview()
    assert [int(item["closed_at"]) for item in overview] == [0, 1009, 0], (
        "the picked round closes alone: the older and the newer keep standing"
    )
    # the default keeps the latest round (the callers' standing read)
    latest = await engine.close_round(admin_id="42", now=1010)
    assert int(latest["round"]) == 3
    # idempotent: a closed round answers with its document
    again = await engine.close_round(admin_id="42", now=1011, round_index=2)
    assert int(again["closed_at"]) == 1009, "closing a closed round changes nothing"
    with pytest.raises(ValueError, match="no round 9"):
        await engine.close_round(admin_id="42", now=1012, round_index=9)
    assert int(third["round"]) == 3, "the newer round keeps playing"


async def test_the_overview_reads_each_rounds_own_state() -> None:
    """The selector's read: each round's own truth (the 2027-01-01 door).

    The overview carries every round with its own state - closed or
    standing, the tables' settled flags, the pending pairs with the
    feeders they watch - so the round management door never guesses
    from the latest round alone.
    """
    players = [
        _seeded_player(f"p{index}", f"P{index}", 1000 + 100 * index) for index in range(10)
    ]
    engine, tournament_id = await _started_engine_with("guild-r69e", players)
    first = await engine.open_round(tournament_id, now=1004)
    await _settle_named_tables(engine, first, ["R1-T1", "R1-T2"], now=1005)
    second = await engine.open_round(tournament_id, now=1006)
    overview = await engine.rounds_overview()
    assert [int(item["round"]) for item in overview] == [1, 2]
    r1 = overview[0]
    assert str(r1["round_id"]) == str(first["_id"])
    assert r1["complete"] is False
    assert [bool(table["settled"]) for table in r1["tables"]] == [
        True,
        True,
        False,
        False,
        False,
    ], "the feeding round reads its own settled slice"
    assert r1["pending"] == [] and int(r1["waitlist"]) == 0
    r2 = overview[1]
    assert str(r2["round_id"]) == str(second["_id"])
    assert int(r2["closed_at"]) == 0 and r2["complete"] is False
    assert [bool(table["settled"]) for table in r2["tables"]] == [False], (
        "the freshly seated table starts resultless"
    )
    assert [str(entry["name"]) for entry in r2["pending"]] == [
        "R2-T2",
        "R2-T3",
        "R2-T4",
        "R2-T5",
    ]
    assert r2["pending"][0]["feeders"] == ["R1-T3"], (
        "the pending pair names the unsettled feeder it watches"
    )
