"""The pong mod's test roster: the bulk-import data (D-PONG-052).

The admin's A-to-Z runs import these ten players as roster CANDIDATES
(the season panel counts them); the deliberate validation enrolls
them. Pure data: the engine imports it, the tests assert its shape.
"""

from __future__ import annotations

from typing import Any

#: (steam id, game player id, discord id, nickname, rm1v1 elo, rm1v1 max)
#: - the dumped rows. The elo pair is the LibreMatch rm1v1 snapshot of
#: 2026-12-08: the registry ratchets it at import (D-PONG-051), the
#: freeze seeds from it (D-PONG-007), so the test cycle pairs the
#: players on their real level instead of the alphabetical fallback.
_TEST_PLAYERS: tuple[tuple[str, str, str, str, int, int], ...] = (
    ("76561197960547142", "1", "273150953233055744", "APM | Aramatu", 1778, 1922),
    ("76561198067900453", "6", "1457839620447539251", "TabA_Pas Charmant", 1607, 1749),
    ("76561198384511531", "5", "691563061861023764", "TabA_Falcostrix", 1518, 1691),
    ("76561197969185271", "3", "188731341330841600", "AOKI_Baobab", 1953, 1961),
    ("76561198260508237", "12", "288039767822696450", "Luldo", 1749, 1786),
    ("76561199172849864", "22", "1095325131821289542", "Sharky aoe", 2370, 2405),
    ("76561198095459580", "54", "233075352564400128", "TabA_Leonidas", 2338, 2387),
    ("76561198035758453", "65", "303660373100462080", "ATH | Lighty", 2376, 2493),
    ("76561197991975995", "51", "844943719102545940", "Lylzor", 1695, 1800),
    ("76561198092963134", "77", "383689393086529557", "Mr.smeagoul", 1902, 2048),
)


def import_players() -> list[dict[str, Any]]:
    """Return the test roster in the registry's import-candidate shape.

    The rm1v1 elo pair rides every entry - the registry ratchets it
    at import, the freeze seeds from it (D-PONG-007); the aoe2
    profile id keeps the game binding on the round documents.
    """
    return [
        {
            "discord_id": discord_id,
            "display_name": nickname,
            "profile": {
                "profile_id": steam_id,
                "player_id": player_id,
                "current_elo": current_elo,
                "max_elo": max_elo,
            },
        }
        for steam_id, player_id, discord_id, nickname, current_elo, max_elo in _TEST_PLAYERS
    ]
