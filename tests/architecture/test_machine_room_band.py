"""machine-room-band (Drasah 19/12): the two machine rooms are STAFF-ONLY.

A category-level role allow BEATS every salon-level @everyone deny
(Discord's resolution order): the day the home band carried the mod's
player-role glob (and the admin group's read listed the player roles),
a freshly accepted king saw the whole plumbing — machine à temps,
distributeur, paramètres, logs, saisons, candidats. The bands are
asserted at the SOURCE level: the player roles must never come back.
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def test_the_home_band_carries_no_player_role_glob() -> None:
    """The mod home's band is [bot-admins, admin] — the glob never returns."""
    source = (_ROOT / "src/botforge/discord/mods_forum.py").read_text(encoding="utf-8")
    assert 'category_read=(f"{mod_name}_*"' not in source
    assert 'category_read=("admin", "bot-admins")' in source


def test_the_admin_group_band_is_staff_only() -> None:
    """The kingdom admin group's read is staff-only — no player roles."""
    mod = (_ROOT / "modules/mods/kingdom/conf/mod.yaml").read_text(encoding="utf-8")
    assert "read: [bot-admins, kingdom_king, kingdom_lord" not in mod
    assert "read: [bot-admins, admin]" in mod


def test_one_single_admin_role_key() -> None:
    """role-unification-v1 (Drasah 20/12): the mod overrides the SDK's
    standard admin with its own display name — the old kingdom_admin
    key is GONE (the key collision bred two live roles, two mappings)."""
    mod = (_ROOT / "modules/mods/kingdom/conf/mod.yaml").read_text(encoding="utf-8")
    assert "key: kingdom_admin" not in mod
    assert "key: admin\n    display_name: kingdom_admin" in mod
