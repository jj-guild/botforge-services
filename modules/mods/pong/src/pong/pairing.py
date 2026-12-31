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
    return _rejoin_waitlist(tables, _series_pairs(tables), waitlist)


def _series_pairs(tables: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The semi-blocked composition alone (the walk's own core, no rejoin).

    The same rule the full door walks - the sealed 2-table series, the
    odd count's grouped lowest three - without the waitlist rejoin, so
    the progressive walk (:func:`pair_progressive`) composes the chain
    over the preview's projection without seating a waiter at a table
    that may not stand yet (the rejoin belongs to the full walk, whose
    bottom table is real).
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
    return new_pairs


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


def table_settled(table: dict[str, Any]) -> bool:
    """Whether one table carries a settled outcome (the public read)."""
    return _is_settled(table)


def pair_progressive(
    tables: list[dict[str, Any]],
    waitlist: list[dict[str, Any]],
    policy: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compose the next round over a PARTIALLY settled one (the 2027-01-01 walk).

    The owner's direction: the round opens BY PIECES - a next-round
    table seats once the feeders it reads carry validated results, and
    the players still playing stay in their old salons until their own
    result lands. The walk rides the SAME composition rules as the
    full opening (the montante/descendante chain or the semi-blocked
    series) over the PREVIEW's projection: an unsettled feeder reads
    as its two placeholders, so the rules compose the whole chain and
    this door splits the pairs - a pair without placeholders is
    OPENABLE now, a pair holding them carries the feeders' names for
    the door's state. The returned formed entries keep each pair's
    POSITION in the chain (the round's T{n} names stay stable across
    the waves); the blocked entries carry the position and the
    unsettled feeders' names.

    The waitlist mechanics (the bottom rejoin, the replacements, the
    paired admissions, the refit) stay the FULL walk's own: a
    reshuffle between waves would move players under standing salons.
    A progressively opened round seats its waiters at the next FULL
    opening - the waitlist door keeps them visible meanwhile. The
    ``waitlist`` read here belongs to the caller's honesty only.
    """
    projected = project_unplayed_tables(tables)
    pairs = _series_pairs(projected) if policy == "semi_blocked" else _chain_pairs(projected)
    formed: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for position, pair in enumerate(pairs):
        feeders = sorted(
            {
                str(seat.get("moved_from") or "")
                for seat in pair
                if str(seat.get("discord_id") or "").startswith("preview:")
            }
        )
        entry = {"position": position, "pair": pair}
        if feeders:
            blocked.append({**entry, "feeders": feeders})
        else:
            formed.append(entry)
    return formed, blocked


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


SEED_WINDOW = 50
"""The direct-seat tolerance: a replacement within +-50 seeds of the
departed player takes their seat itself (the owner's 2026-12-28
direction); anything wider rides the seed-average insertion."""


def seat_departures(
    pairs: list[list[dict[str, Any]]],
    waitlist: list[dict[str, Any]],
    enrolled_ids: set[str],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Turn the departed players' seats into FORFEIT ghosts (2026-12-28).

    The owner's mid-run direction: a seat whose player left the
    enrolled roster (their own withdrawal, the admin's forced
    departure, the Discord-leave sweep) never punches a hole in the
    ladder. The movement first walks the previous round exactly as it
    stands (the departed player's real result counts), then their seat
    turns a GHOST - marked ``ghost``, keeping the departed player's
    name, id and seed for the audit - and the ghost keeps following
    the movement with a 3-0 loss each round until a replacement steps
    in. A departed WAITER simply empties their waitlist seat (the
    waitlist is not the ladder, the parity rides the pairing); the
    preview's own placeholders pass through untouched.
    """

    def _is_enrolled(seat: dict[str, Any]) -> bool:
        seat_id = str(seat.get("discord_id") or "")
        if not seat_id or seat_id.startswith("preview:"):
            return True  # the projection's own placeholders ride as-is
        return seat_id in enrolled_ids

    pairs = [
        [dict(seat) if _is_enrolled(seat) else {**dict(seat), "ghost": True} for seat in pair]
        for pair in pairs
    ]
    waitlist = [dict(seat) for seat in waitlist if _is_enrolled(seat)]
    return pairs, waitlist


def seat_replacements(
    pairs: list[list[dict[str, Any]]],
    waitlist: list[dict[str, Any]],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Seat the waitlist's replacements into the ghosts (2026-12-28).

    The owner's split, one waiter per ghost, the TOP ghost first: a
    replacement within :data:`SEED_WINDOW` of the departed player's
    seed takes the ghost's seat itself; anything wider rides the
    SEED-AVERAGE INSERTION - the replacement lands at the table whose
    REAL players' seed average sits closest to theirs (the higher
    table wins a tie), the seats between the insertion and the ghost
    shift ONE place toward the ghost, and the ghost leaves (the
    displaced seats read ``move`` "shift", the replacement "step_in").
    The chosen table being the ghost's own seats the replacement
    directly. Ghosts beyond the waitlist persist (their forfait rides
    on), waiters beyond the ghosts keep waiting.
    """
    while waitlist:
        flat = [seat for pair in pairs for seat in pair]
        ghost_positions = [
            position for position, seat in enumerate(flat) if seat.get("ghost")
        ]
        if not ghost_positions:
            break
        waiter = dict(waitlist.pop(0))
        waiter["move"] = "step_in"
        waiter["moved_from"] = ""
        ghost_position = ghost_positions[0]  # the top ghost first (ladder order)
        ghost_seed = int(flat[ghost_position].get("seed") or 0)
        waiter_seed = int(waiter.get("seed") or 0)
        # each table's REAL players' seed average (a ghost seat never
        # skews the average; a table of ghosts alone is no candidate)
        averages = {
            index: (
                sum(
                    int(seat.get("seed") or 0)
                    for seat in pair
                    if not seat.get("ghost")
                )
                / sum(1 for seat in pair if not seat.get("ghost"))
            )
            for index, pair in enumerate(pairs)
            if any(not seat.get("ghost") for seat in pair)
        }
        chosen = (
            min(averages, key=lambda index: (abs(averages[index] - waiter_seed), index))
            if averages
            else ghost_position // 2
        )
        if (
            abs(waiter_seed - ghost_seed) <= SEED_WINDOW
            or chosen == ghost_position // 2
        ):
            # the seed window takes the ghost's seat itself; the chosen
            # average being the ghost's own table seats directly too
            flat[ghost_position] = waiter
            pairs = [flat[shift : shift + 2] for shift in range(0, len(flat), 2)]
            continue
        insertion = 2 * chosen + 2  # the chosen table's tail (a seat below it)
        if ghost_position < insertion:
            # the ghost sits BELOW the insertion: the seats between shift
            # one place UP toward the ghost's freed seat
            displaced = [flat[position] for position in range(ghost_position + 1, insertion)]
            del flat[ghost_position]
            flat.insert(insertion - 1, waiter)
        else:
            # the ghost sits ABOVE the insertion: the seats between
            # shift one place DOWN toward the ghost's freed seat
            displaced = [flat[position] for position in range(insertion, ghost_position)]
            del flat[ghost_position]
            flat.insert(insertion, waiter)
        for seat in displaced:
            seat["move"] = "shift"
        pairs = [flat[shift : shift + 2] for shift in range(0, len(flat), 2)]
    return pairs, waitlist


PAIR_WINDOW = 100
"""The paired-entry tolerance (the owner's 2026-12-28 evening
direction): two waiting players within +-100 seeds of each other enter
TOGETHER - one NEW table placed where their mean seed fits the ladder;
a wider gap enters them APART, each at the table whose REAL average
sits closest to their own seed, the chain sliding one place below."""


def _table_real_averages(pairs: list[list[dict[str, Any]]]) -> dict[int, float]:
    """Each table's REAL players' seed average (ghost seats never skew it)."""
    averages: dict[int, float] = {}
    for index, pair in enumerate(pairs):
        reals = [seat for seat in pair if not seat.get("ghost")]
        if reals:
            averages[index] = sum(int(seat.get("seed") or 0) for seat in reals) / len(reals)
    return averages


def admit_waiting_pairs(
    pairs: list[list[dict[str, Any]]],
    waiters: list[dict[str, Any]],
) -> tuple[list[list[dict[str, Any]]], list[dict[str, Any]]]:
    """Seat the waiting players TWO BY TWO (the mid-tournament enrollment).

    The owner's 2026-12-28 evening direction: a mid-run registration
    lands the LISTE D'ATTENTE, and TWO waiting players enter at the
    next round - the queue rides first-come-first-served. Close levels
    (within :data:`PAIR_WINDOW`, +-100 seeds) enter AGAINST each other:
    their own NEW table slots where its mean seed fits the ladder
    (above every table whose real average sits below-or-equal the mean,
    under every table above it). A wider gap enters them APART: each
    takes the TAIL seat of the table whose REAL average sits closest to
    their own seed (the higher table wins a tie), the table's former
    tail player and every seat below SLIDE one place down the chain
    (``move`` "shift", the newcomer "step_in") - two single insertions
    keep the parity whole. A LONE waiter never enters alone: they keep
    waiting (the queue's own head rule, never the old bottom seat).
    """
    while len(waiters) >= 2:
        first = dict(waiters.pop(0))
        second = dict(waiters.pop(0))
        first_seed = int(first.get("seed") or 0)
        second_seed = int(second.get("seed") or 0)
        for waiter in (first, second):
            waiter["move"] = "step_in"
            waiter["moved_from"] = ""
        if abs(first_seed - second_seed) <= PAIR_WINDOW:
            mean = (first_seed + second_seed) / 2
            position = 0
            for index, average in _table_real_averages(pairs).items():
                if average >= mean:
                    position = index + 1
            pairs.insert(position, [first, second])
            continue
        # wider than the window: each enters apart, at their own closest
        # average's table tail; the LARGER flat position lands first so
        # the lower insertion's original index keeps its meaning
        averages = _table_real_averages(pairs)

        def _chosen(seed: int) -> int:
            """The table whose real average sits closest (ties: the higher)."""
            if not averages:
                return max(len(pairs) - 1, 0)
            return min(averages, key=lambda index: (abs(averages[index] - seed), index))

        placements = sorted(
            (
                (2 * _chosen(waiter_seed) + 1, waiter)
                for waiter, waiter_seed in ((first, first_seed), (second, second_seed))
            ),
            key=lambda item: -item[0],
        )
        flat = [dict(seat) for pair in pairs for seat in pair]
        for position, waiter in placements:
            for displaced in flat[position:]:
                if str(displaced.get("move") or "") != "step_in":
                    displaced["move"] = "shift"
            flat.insert(position, dict(waiter))
        pairs = [flat[shift : shift + 2] for shift in range(0, len(flat), 2)]
    return pairs, waiters


def refit_unfilled_ghosts(
    pairs: list[list[dict[str, Any]]],
) -> list[list[dict[str, Any]]]:
    """Drop the unfilled ghosts and re-pair the REAL seats (the refit, 2026-12-28).

    The owner's second arbitration: a departed seat nobody replaces
    never keeps a table half-empty - the ghosts the waitlist could not
    fill LEAVE the chain and the real seats re-pair into whole tables
    in their ladder order, so every player fits a table and the table
    count follows the live count (two departures with nobody waiting
    remove a table). ONE ghost may stay: an ODD number of reals keeps
    the LOWEST ghost (the chain's bottom seat) as the parity seat -
    the round's own pre-settle hands its living opponent the 3-0
    walkover and the ghost keeps descending until a replacement
    arrives. Zero reals leave no table at all.
    """
    flat = [seat for pair in pairs for seat in pair]
    ghost_positions = [position for position, seat in enumerate(flat) if seat.get("ghost")]
    if not ghost_positions:
        return pairs
    reals = [dict(seat) for seat in flat if not seat.get("ghost")]
    if len(reals) % 2 == 1:
        # the odd count keeps the BOTTOM ghost - the forfait rides the
        # round's pre-settle, the parity never leaves a table half-empty
        reals.append(dict(flat[ghost_positions[-1]]))
    return [reals[start : start + 2] for start in range(0, len(reals), 2)]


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
