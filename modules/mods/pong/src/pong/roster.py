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
#: whose in-game alias has drifted away from the roster's nickname
#: stay EMPTY (the intro hides the link, the stats refresh reports
#: them unknown) until the organizer hands their relic ids over.
_TEST_PLAYERS: tuple[tuple[str, str, str, str, int, int], ...] = (
    # steam 76561197960547142 - "APM | Aramatu"
    ("1326949", "1", "273150953233055744", "APM | Aramatu", 1778, 1922),
    # steam 76561198067900453 - alias drifted, relic id pending
    ("", "6", "1457839620447539251", "TabA_Pas Charmant", 1607, 1749),
    # steam 76561198384511531 - "TabA_Falcostrix"
    ("14834421", "5", "691563061861023764", "TabA_Falcostrix", 1518, 1691),
    # steam 76561197969185271 - alias drifted, relic id pending
    ("", "3", "188731341330841600", "AOKI_Baobab", 1953, 1961),
    # steam 76561198260508237 - "Luldo"
    ("1517585", "12", "288039767822696450", "Luldo", 1749, 1786),
    # steam 76561199172849864 - alias drifted, relic id pending
    ("", "22", "1095325131821289542", "Sharky aoe", 2370, 2405),
    # steam 76561198095459580 - "TabA_Leonidas"
    ("1210686", "54", "233075352564400128", "TabA_Leonidas", 2338, 2387),
    # steam 76561198035758453 - alias drifted, relic id pending
    ("", "65", "303660373100462080", "ATH | Lighty", 2376, 2493),
    # steam 76561197991975995 - "Lylzz" (roster nickname kept)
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
    the round documents. An empty profile id hides the player's
    Insights link until the organizer completes the mapping.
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
