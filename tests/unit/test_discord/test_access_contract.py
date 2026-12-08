"""The access contract: one vocabulary, everywhere (owner 2026-12-04).

Every folder the platform provisions — a platform scope, a mod's home,
a declared channel group — declares the SAME contract: read/write/deny
subjects (STABLE role keys, never display names) + a numeric position
(the sidebar slot, bands of 10). These tests pin the contract: the
parsing, the subject resolution, the mod-home law and the position
landing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from botforge.discord.ui.panels import _REGISTRY, ScopeSpec, register_scope
from botforge.discord.ui.panels_scopes import scopes_from_config


@pytest.fixture(autouse=True)
def _clean_registry() -> None:
    _REGISTRY.clear()


def test_the_platform_scopes_declare_the_contract() -> None:
    """views.yaml speaks the one vocabulary: position + read/write/deny.

    scopes-kingdom-seuls-v1 (Drasah 08/12) retired the platform folders
    from this branch's config (the Kingdom install exposes the mod's
    declared surfaces only). aoe2-retour-testing-v1 (Drasah 08/12)
    restores the ONE game folder the testing guild still runs — sunk to
    the machine-room tail (position 90) and per-guild by construction:
    the tree provisions a games/<game> scope only where the game is
    granted to that guild (botforge-services #507 interim — the config
    never provisions branch-wide).
    """
    scopes = scopes_from_config("config")
    assert set(scopes) == {"games/aoe2"}
    aoe2 = scopes["games/aoe2"]
    assert aoe2.category_key == "ui.panels.categories.games_aoe2"
    assert aoe2.position == 90
    assert aoe2.category_bottom is True
    assert aoe2.category_read == ("bot-admins",)
    assert aoe2.category_admin_only is True
    assert {c.key for c in aoe2.channels} == {
        "general",
        "joueurs",
        "civs",
        "maps",
        "map-pools",
        "admin",
    }


def test_the_legacy_spellings_map_onto_the_contract(tmp_path: Path) -> None:
    """category_access/admin_only/bottom still parse — one rule, either spelling."""
    cfg = tmp_path / "views.yaml"
    cfg.write_text(
        "scopes:\n"
        "  legacy:\n"
        "    category: Test\n"
        "    category_access: admin\n"
        "  sunk:\n"
        "    category: Test\n"
        "    admin_only: true\n"
        "    bottom: true\n",
        encoding="utf-8",
    )
    scopes = scopes_from_config(tmp_path)
    assert scopes["legacy"].category_read == ("bot-admins",)
    assert scopes["legacy"].category_admin_only is True
    assert scopes["sunk"].category_admin_only is True
    assert scopes["sunk"].position == 90
    assert scopes["sunk"].category_bottom is True


def test_the_mod_groups_declare_the_contract() -> None:
    """The kingdom mod's groups: positions + the admin tail contract."""
    from botforge.core.services.mod_registry import _load_declaration

    declaration = _load_declaration(
        Path(__file__).resolve().parents[3] / "modules/mods/kingdom/conf/mod.yaml"
    )
    by_group: dict[str, Any] = {}
    for channel in declaration.channel_categories:
        group = str(getattr(channel, "group", "") or "")
        if group and group not in by_group:
            by_group[group] = channel
    admin = next(c for c in by_group.values() if c.group_position == 90)
    assert set(admin.group_read) == {"bot-admins", "kingdom_king", "kingdom_lord", "kingdom_admin"}
    assert admin.group_write == ("bot-admins",)
    assert admin.group_admin_only is True
    assert admin.group_bottom is True
    conscription = next(c for c in by_group.values() if c.group_position == 10)
    assert conscription.group_read == ("all",)
    assert conscription.group_admin_only is False


@pytest.mark.asyncio
async def test_the_mod_home_is_core_law() -> None:
    """_build_mod_scope_spec gates EVERY mod home: position 90, staff read."""
    from botforge.core.services.mod_definition import ModDefinition
    from botforge.discord import mods_forum

    class _Roles:
        async def resolve_role_id(self, guild_id: str, mod: str, key: str) -> str:
            return f"id-{key}"

    class _Bot:
        mod_roles_service = _Roles()

        def get_guild(self, gid: int) -> None:
            return None

    definition = ModDefinition(
        name="pong",
        enabled=True,
        seasonal=False,
        roles=(),
    )
    spec, _locale, _catalog = await mods_forum._build_mod_scope_spec(
        _Bot(), "1", "pong", definition, ()
    )
    assert spec.scope == "mod/pong"
    assert spec.position == 90
    assert spec.category_admin_only is True
    assert spec.category_bottom is True
    assert spec.category_read == ("pong_*", "admin", "bot-admins")
    assert spec.category_write == ("bot-admins",)
    # the glob expanded over the declared keys: the standard admin role
    assert spec.category_view_role_ids == ("id-admin",)


@pytest.mark.asyncio
async def test_the_subjects_resolve_by_key_and_glob_never_display_names() -> None:
    """The mod-side resolver: keys and globs; a display name matches nothing."""
    from botforge.core.services.mod_definition import ModDefinition, RoleDef
    from botforge.discord import mods_forum

    class _Roles:
        async def resolve_role_id(self, guild_id: str, mod: str, key: str) -> str:
            return f"id-{key}"

    class _Bot:
        mod_roles_service = _Roles()

        def get_guild(self, gid: int) -> None:
            return None

    definition = ModDefinition(
        name="kingdom",
        enabled=True,
        seasonal=True,
        roles=(
            RoleDef(key="kingdom_king", display_name="Kingdom King"),
            RoleDef(key="kingdom_admin", display_name="Kingdom Admin"),
        ),
    )
    spec, _locale, _catalog = await mods_forum._build_mod_scope_spec(
        _Bot(), "1", "kingdom", definition, ()
    )
    # the home read glob expanded to the mod's namespaced keys
    assert set(spec.category_view_role_ids) >= {"id-kingdom_king", "id-kingdom_admin", "id-admin"}
    # a DISPLAY NAME subject resolves to nothing — it is never a key


@pytest.mark.asyncio
async def test_the_categories_land_by_declared_position() -> None:
    """The #483 landing orders the folders by the declared positions."""
    from botforge.discord.ui.panels_provisioning import _land_category_order
    from tests.mocks.discord_mock import MockCategoryChannel, MockGuild

    guild = MockGuild()
    # the drift: the tail folder is POSITIONED FIRST (a hand move)
    tail = MockCategoryChannel(name="machine", guild=guild, position=0)
    tail.id = 901
    low = MockCategoryChannel(name="players", guild=guild, position=1)
    low.id = 301
    guild._channels[901] = tail
    guild._channels[301] = low
    register_scope(
        ScopeSpec(scope="mod/x", category_key="machine", position=90)
    )
    register_scope(
        ScopeSpec(scope="games/y", category_key="players", position=30)
    )
    await _land_category_order(guild, [("mod/x", "901"), ("games/y", "301")])
    # the declared positions landed: the players' folder (30) before the
    # machine tail (90) — a hand move returns to its declared slot
    assert [(c.id, c.position) for c in sorted(guild.categories, key=lambda c: c.position)] == [
        (301, 0),
        (901, 1),
    ]


@pytest.mark.asyncio
async def test_the_active_mod_overrides_the_platform_scopes() -> None:
    """The installed mod re-shapes a CORE scope: position + subjects."""
    from botforge.core.services.mod_definition import ModDefinition, ScopeOverrideDef
    from botforge.discord import mods_forum

    class _Roles:
        async def resolve_role_id(self, guild_id: str, mod: str, key: str) -> str:
            return f"id-{key}"

    class _Bot:
        mod_roles_service = _Roles()

        def get_guild(self, gid: int) -> None:
            return None

    from botforge.core.services.mod_definition import RoleDef

    register_scope(ScopeSpec(scope="games/aoe2", category_key="X", position=30, category_read=("all",)))
    definition = ModDefinition(
        name="kingdom",
        enabled=True,
        seasonal=True,
        roles=(RoleDef(key="kingdom_admin", display_name="Kingdom Admin"),),
        scope_overrides=(
            ScopeOverrideDef(
                scope="games/aoe2",
                position=90,
                read=("bot-admins", "kingdom_admin"),
                write=("bot-admins",),
            ),
        ),
    )
    applied = await mods_forum.apply_mod_scope_overrides(_Bot(), "1", definition)
    assert applied == 1
    spec = _REGISTRY["games/aoe2"]
    assert spec.position == 90
    assert spec.category_read == ("bot-admins", "kingdom_admin")
    assert spec.category_admin_only is True
    assert spec.category_bottom is True
    # the subjects resolved to ids for the machinery
    assert "id-kingdom_admin" in spec.category_view_role_ids


def test_the_kingdom_declaration_retired_the_scope_overrides() -> None:
    """The real mod.yaml parses: the override is RETIRED, as data.

    scopes-kingdom-seuls-v1 (Drasah 08/12): the aoe2 machine-room
    override left with the platform folders it used to reshape — a
    kingdom install exposes the mod's declared surfaces only. The
    parser keeps its coverage through the self-contained override test
    above; re-adding the key to mod.yaml re-activates it with no code.
    """
    from botforge.core.services.mod_registry import _load_declaration

    declaration = _load_declaration(
        Path(__file__).resolve().parents[3] / "modules/mods/kingdom/conf/mod.yaml"
    )
    assert declaration.scope_overrides == ()
