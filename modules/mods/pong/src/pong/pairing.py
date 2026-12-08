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
