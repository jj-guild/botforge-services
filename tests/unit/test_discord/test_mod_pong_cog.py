"""The pong cog's Discord wiring: the platform-side seam.

R6 (tests/architecture/test_layering.py) keeps every discord import out
of the mod's own tree outside its cogs, so the declared-action wiring
assertion lives here — with the platform's discord tests — instead of
modules/mods/pong/tests (botforge-services#440).
"""

from __future__ import annotations

from typing import Any

from botforge.core.services.mod_entrypoint import load_mod_package
from botforge.core.services.mod_layout import default_repo_root
from botforge.discord.views_registry import ButtonDecl, ViewDecl, get_view, register_view
from botforge.discord.views_routing import action_is_wired


def test_the_cog_registers_no_command_and_wires_the_declared_action() -> None:
    """D-PONG-037 (owner direction 2026-11-24): the cog adds NO slash command
    (the surface rides /home, /admin and the auto-generated menus) and wires
    the one declared action (config/mods/pong.views.yaml) instead."""
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    added: list[Any] = []

    class _Tree:
        def add_command(self, command: Any) -> None:
            added.append(command)

    class _Bot:
        tree = _Tree()

    cogs.register(_Bot(), None)  # type: ignore[arg-type]
    assert not added
    assert action_is_wired("menu:mod:pong", "register")
    # the table salons' results panel (D-PONG-032/033): five wired actions -
    # declare, validate, contest, the admin arbitration pair (confirm, discard)
    assert action_is_wired("panel:mod:pong:table", "table_result")
    assert action_is_wired("panel:mod:pong:table", "table_validate")
    assert action_is_wired("panel:mod:pong:table", "table_contest")
    assert action_is_wired("panel:mod:pong:table", "table_confirm")
    assert action_is_wired("panel:mod:pong:table", "table_discard")


def test_the_setup_hook_redeclares_the_mods_views_after_the_config_pass() -> None:
    """The cog's setup_hook re-declares menu:mod:pong(:admin) with the mod's own

    buttons: the platform's config merge misses a modular §7 mod's views
    file (the loader resolves the declarations without the repo root), so
    the boot-time generated menus (the standard buttons only) would win
    without the hook's last-wins re-declaration.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    generated = (
        ViewDecl(
            id="menu:mod:pong",
            kind="menu",
            scope="mods/general",
            buttons=(
                ButtonDecl(target="menu:mod:pong:admin", label_key="ui.homes.btn_admin", admin=True),
            ),
        ),
        ViewDecl(
            id="menu:mod:pong:admin",
            kind="menu",
            scope="mods/admin",
            admin_surface=True,
            title_emoji="🔓",
            buttons=(ButtonDecl(label_key="ui.homes.btn_sync", sync=True),),
        ),
    )
    for decl in generated:
        register_view(decl)
    try:
        cogs.setup_hook(None)
        admin = get_view("menu:mod:pong:admin")
        assert admin is not None
        assert [button.action for button in admin.buttons if button.action] == [
            "engine_setup",
            "engine_validate",
            "engine_start",
            "engine_round",
            "engine_reset",
        ]
        assert len(admin.buttons) == 5, (
            "the platform renders a declared menu as ONE action row: Discord caps five children"
        )
        home = get_view("menu:mod:pong")
        assert home is not None
        assert [button.action for button in home.buttons if button.action] == ["register"]
        assert any(button.admin for button in home.buttons)
        table = get_view("panel:mod:pong:table")
        assert table is not None
        assert [button.action for button in table.buttons if button.action] == [
            "table_result",
            "table_validate",
            "table_contest",
            "table_confirm",
            "table_discard",
        ]
        assert len(table.buttons) == 5, (
            "the panel rides ONE action row: Discord caps five children"
        )
    finally:
        for decl in generated:
            register_view(decl)


def test_the_tables_category_key_follows_the_platform_group_contract() -> None:
    """The round provisioning stores the tables category under the platform's

    own group key (cat:<group display name>, never the group's logical
    key) so the platform's repair and heal adopt the category.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    group = cogs._tables_group_name()
    assert group and group != "tables"
