"""The pong mod's test roster: the bulk-import data (D-PONG-052).

The admin's A-to-Z runs import these ten players as roster CANDIDATES
(the season panel counts them); the deliberate validation enrolls
them. Pure data: the engine imports it, the tests assert its shape.
"""

from __future__ import annotations

from typing import Any

#: (steam id, game player id, discord id, nickname) - the dumped rows.
_TEST_PLAYERS: tuple[tuple[str, str, str, str], ...] = (
    ("76561197960547142", "1", "273150953233055744", "APM | Aramatu"),
    ("76561198067900453", "6", "1457839620447539251", "TabA_Pas Charmant"),
    ("76561198384511531", "5", "691563061861023764", "TabA_Falcostrix"),
    ("76561197969185271", "3", "188731341330841600", "AOKI_Baobab"),
    ("76561198260508237", "12", "288039767822696450", "Luldo"),
    ("76561199172849864", "22", "1095325131821289542", "Sharky aoe"),
    ("76561198095459580", "54", "233075352564400128", "TabA_Leonidas"),
    ("76561198035758453", "65", "303660373100462080", "ATH | Lighty"),
    ("76561197991975995", "51", "844943719102545940", "Lylzor"),
    ("76561198092963134", "77", "383689393086529557", "Mr.smeagoul"),
)


def import_players() -> list[dict[str, Any]]:
    """Return the test roster in the registry's import-candidate shape.

    The elo fields default to zero (the seed then falls back to the
    stable alphabetical order, D-PONG-007); the aoe2 profile id rides
    every entry so the round documents keep the game binding.
    """
    return [
        {
            "discord_id": discord_id,
            "display_name": nickname,
            "profile": {
                "profile_id": steam_id,
                "player_id": player_id,
                "current_elo": 0,
                "max_elo": 0,
            },
        }
        for steam_id, player_id, discord_id, nickname in _TEST_PLAYERS
    ]
