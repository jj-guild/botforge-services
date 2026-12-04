"""The generic Profile button (#333): every game home opens with it.

The SDK injects the Profile button FIRST on every game's home menu
(``menu:games:<game>``, never a per-game copy): a game that declares
its own — aoe2 today — keeps its declaration without a duplicate, a
new game's home gets it for free the moment its menu exists.
"""

from __future__ import annotations

from typing import Any

import pytest

from botforge.discord.views_declared import declare_views_from_config
from botforge.discord.views_registry import (
    ButtonDecl,
    ViewDecl,
    clear_registry,
    register_view,
)


@pytest.fixture(autouse=True)
def _fresh_registry() -> None:
    clear_registry()
    declare_views_from_config("config")


def _register_second_game() -> None:
    """Declare a second game's home the way a new game would."""
    register_view(
        ViewDecl(
            id="menu:games:pong",
            kind="menu",
            scope="games/pong/general",
            buttons=(
                ButtonDecl(
                    target="menu:game:pong:admin",
                    label_key="ui.homes.btn_admin",
                    admin=True,
                ),
            ),
        )
    )


async def _render_row(view_id: str, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Render a declared menu's buttons (the notice stays out of the way)."""
    import botforge.discord.views_routing as views_routing

    async def _no_notice(*args: object) -> str:
        return ""

    monkeypatch.setattr(views_routing, "_declared_menu_notice", _no_notice)
    layout = await views_routing.build_declared_menu(None, view_id)("42")
    buttons: list[dict[str, Any]] = []
    for container in layout.to_components():
        for item in container.get("components", []):
            if item.get("type") == 2:
                buttons.append(item)
    return buttons


@pytest.mark.asyncio
async def test_a_second_games_home_opens_with_the_injected_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    """A game that never declares it still gets the Profile button FIRST."""
    _register_second_game()
    buttons = await _render_row("menu:games:pong", monkeypatch)
    customs = [str(b.get("custom_id")) for b in buttons]
    assert customs[0] == "view:open:panel:profile", (
        f"a game home must open with the clicker's profile — got {customs}"
    )


@pytest.mark.asyncio
async def test_an_injected_profile_never_duplicates_a_declared_one(monkeypatch: pytest.MonkeyPatch) -> None:
    """aoe2 declares its Profile button: the injection stays quiet."""
    buttons = await _render_row("menu:games:aoe2", monkeypatch)
    customs = [str(b.get("custom_id")) for b in buttons]
    profile = [c for c in customs if c == "view:open:panel:profile"]
    assert len(profile) == 1, f"one Profile button, never a duplicate — got {customs}"
    assert customs[0] == "view:open:panel:profile", "the declared Profile stays first"


@pytest.mark.asyncio
async def test_the_list_menus_never_get_the_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    """The games LIST menu (menu:games:home) navigates, never profiles."""
    buttons = await _render_row("menu:games:home", monkeypatch)
    customs = [str(b.get("custom_id")) for b in buttons]
    assert "view:open:panel:profile" not in customs, customs
