"""The views registry: the declared menus and panels stay coherent."""

from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

from botforge.discord import views_routing
from botforge.discord.bot.factory import BotforgeBot
from botforge.discord.views_declared import declare_views_from_config
from botforge.discord.views_registry import (
    ADMIN_EMOJI,
    SYNC_EMOJI,
    clear_registry,
    get_view,
    registered_views,
    validate_registry,
)


@pytest.fixture(autouse=True)
def _fresh_registry() -> None:
    clear_registry()
    declare_views_from_config("config")


def test_the_platform_views_are_declared() -> None:
    expected = {
        "menu:home",
        "panel:profile",
        "menu:admin",
        "panel:status",
        "menu:games:home",
        "menu:games:admin",
        "menu:games:aoe2",
        "menu:game:aoe2:admin",
        "panel:game:aoe2:live",
        "panel:game:aoe2:players",
        "menu:mods:home",
        "menu:mods:admin",
    }
    declared = {v.id for v in registered_views()}
    missing = expected - declared
    assert not missing, f"views declared in the doc but not in code: {missing}"


def test_every_button_target_is_declared() -> None:
    drifts = validate_registry()
    assert not drifts, f"the views registry drifted: {drifts}"


def test_home_opens_the_four_sections() -> None:
    home = get_view("menu:home")
    assert home is not None
    targets = {b.target for b in home.buttons}
    assert targets == {"panel:profile", "menu:games:home", "menu:mods:home", "menu:admin"}


def test_the_game_home_opens_with_the_profile_button() -> None:
    """A game's home menu opens with the generic Profile button, before the
    game's own panels (#409); the admin flip still closes the row."""
    aoe2_home = get_view("menu:games:aoe2")
    assert aoe2_home is not None
    assert aoe2_home.buttons[0].target == "panel:profile"
    assert aoe2_home.buttons[0].label_key == "ui.homes.btn_profile"
    assert aoe2_home.buttons[-1].target == "menu:game:aoe2:admin"
    assert aoe2_home.buttons[-1].admin


def test_admin_buttons_carry_the_padlock() -> None:
    for decl in registered_views():
        for button in decl.buttons:
            if button.admin:
                assert button.label_key, f"{decl.id}: an admin button needs a label"


def test_sync_buttons_exist_only_in_admin_menus() -> None:
    for decl in registered_views():
        for button in decl.buttons:
            if button.sync:
                assert decl.id.endswith(":admin"), f"{decl.id}: sync belongs to admin menus"
                assert not button.target, f"{decl.id}: a sync button never navigates"


def test_the_home_menus_carry_no_hand_written_mod_entries() -> None:
    """The mods home declares NO per-mod buttons: the entries are AUTO-injected
    at render time with the live install state (#377 — the dev declares
    nothing, the platform lists)."""
    mods_home = get_view("menu:mods:home")
    assert mods_home is not None
    assert all(not b.target.startswith("menu:mod:") for b in mods_home.buttons)


def test_the_game_admin_menu_declares_its_actions() -> None:
    admin_menu = get_view("menu:game:aoe2:admin")
    assert admin_menu is not None
    actions = {b.action for b in admin_menu.buttons if b.action}
    assert actions == {"import-map", "create-pool"}
    for button in admin_menu.buttons:
        if button.action:
            assert not button.target, "an action button never navigates"


def test_a_button_is_exactly_one_driver() -> None:
    for decl in registered_views():
        for button in decl.buttons:
            drivers = sum(1 for d in (button.target, button.sync, button.action) if d)
            assert drivers == 1, f"{decl.id}: a button is target, sync or action — never {drivers}"


def test_emojis() -> None:
    assert ADMIN_EMOJI == "\U0001f512"
    assert SYNC_EMOJI == "\U0001F527"


@pytest.mark.asyncio
async def test_a_mod_declares_its_own_views(tmp_path) -> None:
    """A mod's views.yaml merges into the registry (botforge#179)."""
    import yaml

    (tmp_path / "views.yaml").write_text(
        yaml.safe_dump(
            {"views": {"menu:home": {"kind": "menu", "buttons": [{"target": "menu:mymod:home", "label": "x"}]}}}
        ),
        encoding="utf-8",
    )
    mods = tmp_path / "mods"
    mods.mkdir()
    (mods / "mymod.yaml").write_text(
        yaml.safe_dump({"id": "mymod", "enabled": True, "seasonal": False}), encoding="utf-8"
    )
    (mods / "mymod.views.yaml").write_text(
        yaml.safe_dump({"views": {"menu:mymod:home": {"kind": "menu", "buttons": []}}}), encoding="utf-8"
    )

    clear_registry()
    from botforge.discord.views_declared import declare_views_from_config

    declare_views_from_config(tmp_path)
    assert get_view("menu:mymod:home") is not None, "the mod's view merged into the registry"
    assert not validate_registry(), "the cross-references validate both ways"


@pytest.mark.asyncio
async def test_the_menu_builder_honors_the_pin_builder_contract() -> None:
    """The declared menu builder takes the guild_id at build time.

    The static-pin machinery calls ``build_layout(guild_id)`` — a
    builder closing over the wrong arity broke every pinned menu on
    the test env (2026-10-20): this test pins the contract.
    """
    from unittest.mock import MagicMock

    from botforge.discord.views_routing import build_declared_menu

    builder = build_declared_menu(MagicMock(), "menu:home")
    layout = await builder("42")
    customs = [c.custom_id for c in layout.walk_children() if getattr(c, "custom_id", None)]
    assert any(c == "view:open:panel:profile" for c in customs), "the navigation buttons render"


@pytest.mark.asyncio
async def test_open_declared_view_answers_an_unwired_menu() -> None:
    """A declared menu opens without a handler (the router builds it).

    The 2026-10-20 live bug: every menu button answered "unknown view"
    because only the panels were wired. Menus navigate — the router
    builds them from the registry; only an undeclared id answers
    unknown_view.
    """

    class _Response:
        def __init__(self) -> None:
            self.sent_message = False
            self.deferred = False

        async def defer(self, ephemeral: bool = False, thinking: bool = False) -> None:
            self.deferred = True

        async def send_message(self, *args: object, **kwargs: object) -> None:
            self.sent_message = True

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[object] = []

        async def send(self, view: object = None, ephemeral: bool = False, **kwargs: object) -> None:
            self.sent.append(view)

    class _Inter:
        guild_id = 42
        client = None
        response = _Response()
        followup = _Followup()

    from botforge.discord.views_routing import open_declared_view

    inter = _Inter()
    await open_declared_view(inter, "menu:games:home")  # type: ignore[arg-type]
    assert inter.followup.sent, "the menu answered with its layout"

    unknown = _Inter()
    await open_declared_view(unknown, "menu:not:declared")  # type: ignore[arg-type]
    assert unknown.response.sent_message, "an undeclared id answers unknown_view"


def test_admin_menus_carry_a_scope_notice() -> None:
    """The admin surfaces resolve a tree scope (their channels/roles notice)."""
    for view_id in ("menu:admin", "menu:games:admin", "menu:game:aoe2:admin", "menu:mods:admin"):
        decl = get_view(view_id)
        assert decl is not None
        tree_scope = decl.scope.split("/general")[0].split("/admin")[0]
        assert tree_scope, f"{view_id}: an admin surface renders its scope's notice"


def test_scope_surfaces_registry_runs_the_scope_and_its_descendants() -> None:
    """The sync button discovers the registered syncs by scope prefix."""
    import asyncio

    from botforge.discord.scope_surfaces import (
        clear_scope_syncs,
        register_scope_sync,
        run_scope_syncs,
    )

    clear_scope_syncs()
    ran: list[str] = []

    async def _games(guild_id: str, bot: object) -> int:
        ran.append("games")
        return 1

    async def _aoe2(guild_id: str, bot: object) -> int:
        ran.append("aoe2")
        return 2

    async def _mods(guild_id: str, bot: object) -> int:
        ran.append("mods")
        return 4

    register_scope_sync("games", _games)
    register_scope_sync("games/aoe2", _aoe2)
    register_scope_sync("mods", _mods)

    total = asyncio.run(run_scope_syncs("1", None, "games/aoe2"))
    assert sorted(ran) == ["aoe2", "games"]
    assert total == 3

    ran.clear()
    total = asyncio.run(run_scope_syncs("1", None, "mods"))
    assert ran == ["mods"]
    clear_scope_syncs()


def test_the_router_re_arms_on_every_interaction() -> None:
    """The router re-registers its items on every interaction
    (2026-12-22): discord.py's global DynamicItem store can silently
    drop a pattern, and a dropped ``view:open`` pattern killed every
    navigation click - five orphan dead letters in one morning, the
    ``view:act`` buttons alive beside them; the re-arm is idempotent
    and disarms the router for at most one click."""
    src = inspect.getsource(views_routing.ensure_router_items)
    assert "bot.add_dynamic_items(ViewOpenButton)" in src, (
        "the re-arm re-registers the navigation pattern"
    )
    assert "bot.add_dynamic_items(ActionButton)" in src, (
        "the re-arm re-registers the action pattern"
    )
    assert "ensure_router_items" in views_routing.__all__, (
        "the re-arm is part of the router's public surface"
    )
    body = inspect.getsource(BotforgeBot.on_interaction)
    tree = ast.parse(textwrap.dedent(body))
    calls = [
        node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
    ]
    assert "ensure_router_items" in calls, (
        "the factory re-arms the router inside on_interaction"
    )
    assert "schedule_dead_letter_check" in calls, (
        "the dead-letter watchdog still rides on_interaction"
    )


def test_the_re_arm_precedes_the_dead_letter_watchdog() -> None:
    """The re-arm runs before the dead-letter watchdog is scheduled:
    the watchdog owns the interaction after the grace window, the
    re-arm must have restored the router pattern long before that."""
    body = inspect.getsource(BotforgeBot.on_interaction)
    assert body.index("ensure_router_items") < body.index("schedule_dead_letter_check"), (
        "the re-arm precedes the dead-letter scheduling"
    )
