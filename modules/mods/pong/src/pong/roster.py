"""The pong mod's test roster: the bulk-import data (D-PONG-052).

The admin's A-to-Z runs import these ten players as roster CANDIDATES
(the season panel counts them); the deliberate validation enrolls
them. Pure data: the engine imports it, the tests assert its shape.
"""

from __future__ import annotations

from typing import Any

#: (relic profile id, game player id, discord id, nickname, rm1v1 elo, rm1v1 max)
#: - the dumped rows. The elo pair is the LibreMatch rm1v1 snapshot of
#: 2026-12-08: the registry ratchets it at import (D-PONG-051), the
#: freeze seeds from it (D-PONG-007), so the test cycle pairs the
#: players on their real level instead of the alphabetical fallback.
#:
#: The FIRST column is the World's Edge relic profile id - the id the
#: stats API (GetPersonalStat) and aoe2insights.com both address, which
#: the round documents carry so the intro's Insights links render. The
#: ids were resolved off each player's steam id (the WE API answers a
#: profile whose name embeds "/steam/<steam64>"); the four players
#: whose in-game alias had drifted away were resolved off the
#: organizer's aliases (2026-12-15: Arc.Lighty, AOKI_Totor, Le Zèbre
#: Champion; Sharky's id came off the Insights URL).
#:
#: The NICKNAME column carries each player's CURRENT in-game alias (the
#: owner's 2026-12-15 direction: the panels read the live name, not a
#: stale roster tag) - the drifted ones switched at the same date
#: (TabA_Pas Charmant -> Le Zèbre Champion, AOKI_Baobab -> AOKI_Totor,
#: ATH | Lighty -> ARC.Lighty); Sharky's live alias is "*" (kept as the
#: roster nickname), the alias refresh keeps the rest current.
_TEST_PLAYERS: tuple[tuple[str, str, str, str, int, int], ...] = (
    # steam 76561197960547142 - "APM | Aramatu"
    ("1326949", "1", "273150953233055744", "APM | Aramatu", 1778, 1922),
    # steam 76561198067900453 - roster nickname "TabA_Pas Charmant"
    ("1915175", "6", "1457839620447539251", "Le Zèbre Champion", 1607, 1749),
    # steam 76561198384511531 - "TabA_Falcostrix"
    ("14834421", "5", "691563061861023764", "TabA_Falcostrix", 1518, 1691),
    # steam 76561197969185271 - roster nickname "AOKI_Baobab"
    ("255370", "3", "188731341330841600", "AOKI_Totor", 1953, 1961),
    # steam 76561198260508237 - "Luldo"
    ("1517585", "12", "288039767822696450", "Luldo", 1749, 1786),
    # steam 76561199172849864 - live alias "*" (the id off the Insights URL)
    ("9702563", "22", "1095325131821289542", "Sharky aoe", 2370, 2405),
    # steam 76561198095459580 - "TabA_Leonidas"
    ("1210686", "54", "233075352564400128", "TabA_Leonidas", 2338, 2387),
    # steam 76561198035758453 - roster nickname "ATH | Lighty"
    ("738035", "65", "303660373100462080", "ARC.Lighty", 2376, 2493),
    # steam 76561197991975995 - live alias "Lylzz" (roster nickname kept)
    ("9948633", "51", "844943719102545940", "Lylzor", 1695, 1800),
    # steam 76561198092963134 - "Mr.smeagoul"
    ("1715738", "77", "383689393086529557", "Mr.smeagoul", 1902, 2048),
)


def import_players() -> list[dict[str, Any]]:
    """Return the test roster in the registry's import-candidate shape.

    The rm1v1 elo pair rides every entry - the registry ratchets it
    at import, the freeze seeds from it (D-PONG-007); the aoe2 relic
    profile id (NOT the steam id - the stats API and the Insights
    links both address the relic namespace) keeps the game binding on
    the round documents.
    """
    return [
        {
            "discord_id": discord_id,
            "display_name": nickname,
            "profile": {
                "profile_id": profile_id,
                "player_id": player_id,
                "current_elo": current_elo,
                "max_elo": max_elo,
            },
        }
        for profile_id, player_id, discord_id, nickname, current_elo, max_elo in _TEST_PLAYERS
    ]
