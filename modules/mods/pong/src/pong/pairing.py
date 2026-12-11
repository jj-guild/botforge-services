"""Round-1 pairing: seed-adjacent pairs, neutral table names.

Pure data in, pure data out (R6: no Discord, no I/O). The draw is
deterministic: the same roster produces the same tables, so a replay
or a test reproduces the round exactly.
"""

from __future__ import annotations

import random
from typing import Any

#: Neutral table names (D-PONG-014): a salon carries a neutral name,
#: the chain position is internal and never displayed.
NEUTRAL_TABLE_NAMES: tuple[str, ...] = (
    "Aurora",
    "Borealis",
    "Cygnus",
    "Draco",
    "Equinox",
    "Fjord",
    "Halcyon",
    "Meridian",
    "Nimbus",
    "Osprey",
    "Pinnacle",
    "Quasar",
)


def pair_seed_adjacent(
    entries: list[dict[str, Any]],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Pair the roster seed-adjacently (the round-1 rule).

    The entries sort by (seed, display name): equal seeds (the v0 test
    roster) fall back to a stable alphabetical order. Tables are
    players/2 (D-PONG-008); an odd player waits at the exact slot
    (D-PONG-015/017/019: no reshuffle, the admin pairing decides).
    """
    ordered = sorted(
        entries,
        key=lambda entry: (int(entry.get("seed") or 0), str(entry.get("display_name") or "")),
    )
    tables = [ordered[index : index + 2] for index in range(0, len(ordered) - 1, 2)]
    waitlist = ordered[-1:] if len(ordered) % 2 else []
    return tables, waitlist


def pair_montante_descendante(
    tables: list[dict[str, Any]], waitlist: list[dict[str, Any]]
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Pair the next round montante/descendante (the original Pong rule).

    The tables arrive in the round document's order, lowest level
    first. Inside each 2-table series the movement rides: the low
    table's winner climbs to the high table and the high table's
    loser drops to the low one - the winners meet on the high table,
    the losers on the low one (the levels smooth out and rematches
    thin out: A stays on the high table, C climbs there, B drops to
    the low table, D stays - the next round seats A vs C and B vs
    D). The staying player keeps their slot, the arriving one takes
    the other slot. An odd table count isolates the LOWEST table: no
    movement rides there, the rematch is assumed. A waiting player
    returns at the lowest table's loser seat and that loser becomes
    the next waiting player (the lowest level waits).

    Every table must carry a VALIDATED result (the admin's forced
    scores count): anything unsettled raises ValueError, which the
    engine converts to the typed RoundIncomplete door. Each returned
    player carries ``move`` ("up"/"down"/"stay"/"rejoin"/"waitlisted")
    and ``moved_from`` (the origin table's neutral name, "" for the
    waitlist).
    """
    for table in tables:
        _settled_outcome(table)
    new_pairs: list[list[dict[str, Any]]] = []
    # an odd count isolates the lowest table: both players stay seated
    if len(tables) % 2 and tables:
        low = tables[0]
        new_pairs.append([_moved(player, "stay", low) for player in low["players"]])
    for index in range(len(tables) % 2, len(tables) - 1, 2):
        low, high = tables[index], tables[index + 1]
        low_winner, low_loser = _settled_outcome(low)
        high_winner, high_loser = _settled_outcome(high)
        low_players = list(low.get("players") or ())
        high_players = list(high.get("players") or ())
        # winners together on the high table, losers together on the low one;
        # the stayer keeps their slot, the arriving player takes the other
        high_seats: list[dict[str, Any]] = [{}, {}]
        low_seats: list[dict[str, Any]] = [{}, {}]
        stayer_slot = _slot_of(high_winner, high_players)
        high_seats[stayer_slot] = _moved(high_winner, "stay", high)
        high_seats[1 - stayer_slot] = _moved(low_winner, "up", low)
        stayer_slot = _slot_of(low_loser, low_players)
        low_seats[stayer_slot] = _moved(low_loser, "stay", low)
        low_seats[1 - stayer_slot] = _moved(high_loser, "down", high)
        new_pairs.append(low_seats)
        new_pairs.append(high_seats)
    new_waitlist: list[dict[str, Any]] = []
    if waitlist and new_pairs:
        # the waiting player returns at the lowest table's loser seat;
        # that loser waits (the lowest level sits the round out)
        rejoining = _moved(waitlist[0], "rejoin", {"name": ""})
        _, low_loser = _settled_outcome(tables[0])
        seat = next(
            position
            for position, player in enumerate(new_pairs[0])
            if str(player.get("discord_id") or "") == str(low_loser.get("discord_id") or "")
        )
        exiting = dict(new_pairs[0].pop(seat))
        exiting["move"] = "waitlisted"
        new_pairs[0].insert(seat, rejoining)
        new_waitlist.append(exiting)
    elif waitlist:
        new_waitlist.append(_moved(waitlist[0], "waitlisted", {"name": ""}))
    for waiting in waitlist[1:]:
        new_waitlist.append(_moved(waiting, "waitlisted", {"name": ""}))
    return new_pairs, new_waitlist


def _settled_outcome(table: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split one settled table into (winner, loser); refuse anything else."""
    result = dict(table.get("result") or {})
    name = str(table.get("name") or "")
    if str(result.get("status") or "") != "validated":
        raise ValueError(f"table {name!r} carries no validated result")
    players = list(table.get("players") or ())
    if len(players) != 2:
        raise ValueError(f"table {name!r} does not hold two players")
    winner_id = str(result.get("winner") or "")
    ids = [str(player.get("discord_id") or "") for player in players]
    if winner_id not in ids:
        raise ValueError(f"table {name!r} carries no known winner")
    winner = players[ids.index(winner_id)]
    loser = players[0] if winner is players[1] else players[1]
    return winner, loser


def _moved(player: dict[str, Any], move: str, table: dict[str, Any]) -> dict[str, Any]:
    """Copy one player, pinning their movement off one origin table."""
    entry = dict(player)
    entry["move"] = move
    entry["moved_from"] = str(table.get("name") or "")
    return entry


def _slot_of(player: dict[str, Any], players: list[dict[str, Any]]) -> int:
    """The player's slot (0 or 1) inside their own table's pair."""
    target = str(player.get("discord_id") or "")
    if str(players[0].get("discord_id") or "") == target:
        return 0
    return 1


def neutral_table_names(count: int, *, tournament_id: str, round_index: int) -> list[str]:
    """Draw count distinct neutral names, deterministic per round.

    The same tournament and round always draw the same names: the draw
    is reproducible from the stored document (never a visible shuffle).
    A count beyond the pool cycles it (the chain stays unbroken).
    """
    if count <= 0:
        return []
    rng = random.Random(f"{tournament_id}:round:{round_index}")
    if count <= len(NEUTRAL_TABLE_NAMES):
        return rng.sample(list(NEUTRAL_TABLE_NAMES), count)
    return [NEUTRAL_TABLE_NAMES[index % len(NEUTRAL_TABLE_NAMES)] for index in range(count)]


def table_civdraft_seed(
    round_document: dict[str, Any], table: dict[str, Any]
) -> str:
    """Build one table's civ-draft seed, replayable from the document.

    The seed carries the round's id, the table's neutral name and the
    round's ``created_at`` (D-PONG-009): one round document always
    replays the same pool, while a fresh cycle never replays a wiped
    round's pool - two rounds sharing an id (the kept-enrollment reset,
    #505) differ by their created_at, so the drawn civs change between
    cycles.
    """
    return ":".join(
        (
            str(round_document.get("_id") or ""),
            str(table.get("name") or ""),
            str(round_document.get("created_at") or ""),
        )
    )
