"""The ephemeral menus never list the sub-channels (owner direction).

Every mod's and game's channels carry their OWN pinned home and admin
surfaces; the ephemeral menus (a mod view, the mods/games list views, a
game scope's menu) render the roles line only — the platform scopes
(bot) keeps its channel list, it IS the platform's own surface.
"""

from __future__ import annotations

from typing import Any

import pytest

from botforge.discord.views_declared import declare_views_from_config
from botforge.discord.views_registry import (
    ViewDecl,
    clear_registry,
    get_view,
    register_view,
)
from botforge.discord.views_routing import _declared_menu_notice


@pytest.fixture(autouse=True)
def _fresh_registry() -> None:
    """Declare the platform views + the kingdom mod's own surfaces."""
    clear_registry()
    declare_views_from_config("config")
    register_view(
        ViewDecl(id="menu:mod:kingdom:home", kind="menu", scope="mod/kingdom/general")
    )
    register_view(
        ViewDecl(id="menu:mod:kingdom:admin", kind="menu", scope="mod/kingdom/admin")
    )
    from botforge.discord.ui.panels import ChannelDecl, ScopeSpec, register_scope
    from botforge.discord.ui.panels_scopes import register_platform_scopes

    register_platform_scopes()
    # scopes-kingdom-seuls-v1 (Drasah 08/12): the platform folders are
    # retired from the config on this branch — the bot scope is rebuilt
    # inline so the platform-surface contract keeps its coverage
    register_scope(
        ScopeSpec(
            scope="bot",
            category_key="ui.panels.categories.bot",
            category_read=("bot-admins",),
            category_write=("bot-admins",),
            category_admin_only=True,
            position=10,
            channels=(
                ChannelDecl(
                    key="general",
                    label_key="ui.panels.channels.general",
                    kind="text",
                    access="admin",
                    position=0,
                ),
            ),
        )
    )


class _Channel:
    key = "court"
    display_name = "La Cour"
    description = ""


class _ModDefinition:
    seasonal = True
    channel_categories = (_Channel(),)


class _Registry:
    def get(self, name: str) -> Any:
        return _ModDefinition() if name == "kingdom" else None

    def enabled(self) -> dict[str, Any]:
        return {"kingdom": _ModDefinition()}


class _Bot:
    registry = _Registry()

    def get_guild(self, guild_id: int) -> None:
        return None


def _decl(view_id: str) -> Any:
    decl = get_view(view_id)
    assert decl is not None, f"{view_id} must be declared"
    return decl


async def test_mod_views_do_not_list_the_sub_channels() -> None:
    """menu:mod:kingdom:admin renders the roles, never the channels."""
    notice = await _declared_menu_notice(_Bot(), "1555", _decl("menu:mod:kingdom:admin"), None, "fr", "mod/kingdom")
    assert "Salons" not in notice
    assert "<#" not in notice


async def test_the_mods_list_view_does_not_list_the_mods_channels() -> None:
    """menu:mods:home lists the installed mods, never their channels."""
    notice = await _declared_menu_notice(
        _Bot(), "1555", _decl("menu:mods:home"), None, "fr", "mods"
    )
    assert "Salons" not in notice
    assert "<#" not in notice


async def test_the_games_list_view_does_not_list_the_games_channels() -> None:
    """menu:games:home (and admin) never list the games' channels."""
    for view_id in ("menu:games:home", "menu:games:admin"):
        notice = await _declared_menu_notice(
            _Bot(), "1555", _decl(view_id), None, "fr", "games"
        )
        assert "Salons" not in notice, f"{view_id} must not list channels"
        assert "<#" not in notice


async def test_a_game_scope_menu_does_not_list_its_sub_channels() -> None:
    """menu:games:aoe2 leaves the channel list to its own pinned surfaces."""
    notice = await _declared_menu_notice(
        _Bot(), "1555", _decl("menu:games:aoe2"), None, "fr", "games/aoe2"
    )
    assert "Salons" not in notice
    assert "<#" not in notice


async def test_the_platform_scopes_keep_their_channel_lists() -> None:
    """The bot scope IS the platform's surface: it lists."""
    for view_id, tree_scope in (("menu:home", "bot"), ("menu:admin", "bot")):
        notice = await _declared_menu_notice(
            _Bot(), "1555", _decl(view_id), None, "fr", tree_scope
        )
        assert "Salons" in notice, f"{view_id} keeps the platform's channel list"
