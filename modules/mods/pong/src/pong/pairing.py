"""Round pairing: seed-adjacent round 1, the movements.

Pure data in, pure data out (R6: no Discord, no I/O). The draw is
deterministic: the same roster produces the same tables, so a replay
or a test reproduces the round exactly. The tables arrive in the
round document's order, HIGHEST LEVEL FIRST (the owner's direction,
2026-12-15): T1 seats the top of the ladder, Tn the bottom, and the
tables carry the R{round}-T{n} names the engine stamps (the owner's
direction, 2026-12-11, revising D-PONG-014: the admin reads the
position straight off the name, and no two rounds share a salon
name). The round-2+ movements ride two rules (the owner's split,
pinned 2026-12-11): the NORMAL montante/descendante walks the whole
chain - every winner climbs one table towards T1, every loser drops
one towards Tn, across every boundary; the SEMI-BLOCKED rule seals
the boundaries: the movement stays inside each 2-table series, and
an odd count groups the lowest three tables on the chain instead of
seating a forced rematch.
"""

from __future__ import annotations

from typing import Any


def pair_seed_adjacent(
    entries: list[dict[str, Any]],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Pair the roster seed-adjacently, highest seed first (the round-1 rule).

    The entries sort by (seed, display name) DESCENDING (the owner's
    direction, 2026-12-15): T1 seats the two highest seeds, Tn the two
    lowest; equal seeds (the v0 test roster) fall back to a stable
    alphabetical order. Tables are players/2 (D-PONG-008); an odd
    player waits at the exact slot - the LOWEST level waits
    (D-PONG-015/017/019: no reshuffle, the admin pairing decides).
    """
    ordered = sorted(
        entries,
        key=lambda entry: (-int(entry.get("seed") or 0), str(entry.get("display_name") or "")),
    )
    tables = [ordered[index : index + 2] for index in range(0, len(ordered) - 1, 2)]
    waitlist = ordered[-1:] if len(ordered) % 2 else []
    return tables, waitlist


def pair_semi_blocked(
    tables: list[dict[str, Any]], waitlist: list[dict[str, Any]]
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Pair the next round inside each 2-table series (the semi-blocked rule).

    The tables arrive in the round document's order, highest level
    first (T1 = the top). The boundaries between the series are
    SEALED: inside each 2-table series the LOW table's winner climbs
    to the HIGH table and the high table's loser drops to the low
    one - the winners meet on the high table, the losers on the low
    one (the levels smooth out and rematches thin out: A stays on
    the high table, C climbs there, B drops to the low table, D
    stays - the next round seats A vs C and B vs D). The staying
    player keeps their slot, the arriving one takes the other slot.
    An odd table count GROUPS THE LOWEST THREE TABLES (the owner's
    direction, 2026-12-11: no forced rematch): the group rides the
    chain movement internally - the bottom's loser stays, the top's
    winner stays, the middles walk - while the tables above keep
    sealing their 2-table series. A waiting player returns at the
    BOTTOM table's loser seat and that loser becomes the next
    waiting player (the lowest level waits).

    Every table must carry a VALIDATED result (the admin's forced
    scores count): anything unsettled raises ValueError, which the
    engine converts to the typed RoundIncomplete door. Each returned
    player carries ``move`` ("up"/"down"/"stay"/"rejoin"/"waitlisted")
    and ``moved_from`` (the origin table's name, "" for the waitlist).
    """
    for table in tables:
        _settled_outcome(table)
    # an odd count groups the LOWEST three tables (the last ones in the
    # document's highest-first order) on the chain; the tables above
    # keep sealing their 2-table series
    grouped = 3 if len(tables) % 2 else 0
    series_count = len(tables) - grouped
    new_pairs: list[list[dict[str, Any]]] = []
    for index in range(0, series_count, 2):
        high, low = tables[index], tables[index + 1]
        high_winner, high_loser = _settled_outcome(high)
        low_winner, low_loser = _settled_outcome(low)
        high_players = list(high.get("players") or ())
        low_players = list(low.get("players") or ())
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
        new_pairs.append(high_seats)
        new_pairs.append(low_seats)
    if grouped:
        new_pairs.extend(_chain_pairs(tables[-grouped:]))
    return _rejoin_waitlist(tables, new_pairs, waitlist)


def pair_montante_descendante(
    tables: list[dict[str, Any]], waitlist: list[dict[str, Any]]
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Pair the next round over the WHOLE chain (the normal rule).

    The tables arrive in the round document's order, highest level
    first (T1 = the top). Every winner climbs ONE table towards T1
    and every loser drops ONE table towards Tn, across every
    boundary: the winners' stream flows towards the top and the
    losers' towards the bottom, so the levels spread round after
    round (on two tables the rule seats A vs C on the high table and
    B vs D on the low one - the same draw as the semi-blocked rule,
    the two splits only differ from three tables up). The TOP
    table's winner stays (nothing sits above), keeping their slot
    while the climber from below takes the other seat; the BOTTOM
    table's loser stays (nothing sits below), keeping their slot
    while the dropper from above takes the other seat; on every
    middle table the climber inherits the outgoing winner's slot and
    the dropper the outgoing loser's. A waiting player returns at
    the bottom table's loser seat and that loser becomes the next
    waiting player (the lowest level waits).

    Every table must carry a VALIDATED result (the admin's forced
    scores count): anything unsettled raises ValueError, which the
    engine converts to the typed RoundIncomplete door. Each returned
    player carries ``move`` ("up"/"down"/"stay"/"rejoin"/"waitlisted")
    and ``moved_from`` (the origin table's name, "" for the waitlist).
    """
    if not tables:
        return [], [_moved(player, "waitlisted", {"name": ""}) for player in waitlist]
    return _rejoin_waitlist(tables, _chain_pairs(tables), waitlist)


def _chain_pairs(tables: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Walk the chain movement over the given tables (no waitlist).

    Every winner climbs ONE table towards index 0 (the top) and every
    loser drops ONE towards the last index (the bottom), across every
    boundary of the given slice: the top's winner stays (nothing sits
    above), keeping their slot while the climber from below takes the
    other seat; the bottom's loser stays (nothing sits below), keeping
    their slot while the dropper from above takes the other seat; on
    every middle table the climber from below inherits the outgoing
    winner's slot and the dropper from above the outgoing loser's. A
    single table seats its rematch: both players stay at their slot.
    The tables arrive settled (validated); the caller owns the
    waitlist seating.
    """
    outcomes = [_settled_outcome(table) for table in tables]
    if len(tables) == 1:
        # one table seats its rematch: both players stay at their slot
        winner, loser = outcomes[0]
        players = list(tables[0].get("players") or ())
        winner_slot = _slot_of(winner, players)
        seats = [{}, {}]
        seats[winner_slot] = _moved(winner, "stay", tables[0])
        seats[1 - winner_slot] = _moved(loser, "stay", tables[0])
        return [seats]
    new_pairs: list[list[dict[str, Any]]] = []
    for index, table in enumerate(tables):
        winner, loser = outcomes[index]
        players = list(table.get("players") or ())
        winner_slot = _slot_of(winner, players)
        loser_slot = 1 - winner_slot
        seats: list[dict[str, Any]] = [{}, {}]
        if index == 0:
            # the top: the winner stays (keeps their slot), the climber
            # from below takes the outgoing loser's seat
            seats[winner_slot] = _moved(winner, "stay", table)
            seats[loser_slot] = _moved(outcomes[1][0], "up", tables[1])
        elif index == len(tables) - 1:
            # the bottom: the loser stays (keeps their slot), the dropper
            # from above takes the outgoing winner's seat
            seats[loser_slot] = _moved(loser, "stay", table)
            seats[winner_slot] = _moved(outcomes[index - 1][1], "down", tables[index - 1])
        else:
            # a middle table: the climber from below inherits the outgoing
            # winner's slot, the dropper from above the outgoing loser's
            seats[winner_slot] = _moved(outcomes[index + 1][0], "up", tables[index + 1])
            seats[loser_slot] = _moved(outcomes[index - 1][1], "down", tables[index - 1])
        new_pairs.append(seats)
    return new_pairs


def _rejoin_waitlist(
    tables: list[dict[str, Any]],
    new_pairs: list[list[dict[str, Any]]],
    waitlist: list[dict[str, Any]],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Seat the waiting player at the bottom table's loser seat (both rules).

    The rejoining player takes the BOTTOM table's (Tn, the lowest
    level) loser seat and that loser becomes the next waiting
    player (the lowest level waits); further waiting players stay
    waiting.
    """
    new_waitlist: list[dict[str, Any]] = []
    if waitlist and new_pairs:
        # the waiting player returns at the bottom table's loser seat;
        # that loser waits (the lowest level sits the round out)
        rejoining = _moved(waitlist[0], "rejoin", {"name": ""})
        _, low_loser = _settled_outcome(tables[-1])
        seat = next(
            position
            for position, player in enumerate(new_pairs[-1])
            if str(player.get("discord_id") or "") == str(low_loser.get("discord_id") or "")
        )
        exiting = dict(new_pairs[-1].pop(seat))
        exiting["move"] = "waitlisted"
        new_pairs[-1].insert(seat, rejoining)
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


def project_unplayed_tables(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy the tables for the PREVIEW, seating placeholders on the unplayed ones.

    The owner's 2026-12-27 evening direction: an unplayed table no
    longer blocks the projection - the preview seats its outcome as
    placeholders (``winner R4-T3`` and ``loser R4-T3``, carried by the
    ``placeholder`` marker) at the very seats the movement would give
    them, so the admin reads the shape of the next round before the
    tables settle. The REAL opening stays untouched: it keeps calling
    the rules on the raw tables, where anything unsettled still
    raises ValueError (the typed RoundIncomplete door) - a
    placeholder never seats a real round.
    """
    projected: list[dict[str, Any]] = []
    for table in tables:
        if _is_settled(table):
            projected.append(dict(table))
            continue
        name = str(table.get("name") or "")
        projected.append(
            {
                **table,
                "players": [
                    _preview_placeholder("winner", name),
                    _preview_placeholder("loser", name),
                ],
                "result": {"status": "validated", "winner": _preview_placeholder_id("winner", name)},
            }
        )
    return projected


def _is_settled(table: dict[str, Any]) -> bool:
    """Whether the table carries a settled outcome (the preview's read)."""
    try:
        _settled_outcome(table)
    except ValueError:
        return False
    return True


def _preview_placeholder_id(kind: str, name: str) -> str:
    """The placeholder's stable id (never a roster id)."""
    return f"preview:{kind}:{name}"


def _preview_placeholder(kind: str, name: str) -> dict[str, Any]:
    """One unplayed table's projected outcome (the preview's own seat)."""
    return {
        "discord_id": _preview_placeholder_id(kind, name),
        "display_name": "",
        "placeholder": kind,
    }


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


def table_civdraft_seed(
    round_document: dict[str, Any], table: dict[str, Any]
) -> str:
    """Build one table's civ-draft seed, replayable from the document.

    The seed carries the round's id, the table's name and the round's
    ``created_at`` (D-PONG-009): one round document always replays the
    same pool, while a fresh cycle never replays a wiped round's pool -
    two rounds sharing an id (the kept-enrollment reset, #505) differ
    by their created_at, so the drawn civs change between cycles.
    """
    return ":".join(
        (
            str(round_document.get("_id") or ""),
            str(table.get("name") or ""),
            str(round_document.get("created_at") or ""),
        )
    )
