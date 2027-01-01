
"""The pong cog's Discord wiring: the platform-side seam.

R6 (tests/architecture/test_layering.py) keeps every discord import out
of the mod's own tree outside its cogs, so the declared-action wiring
assertion lives here — with the platform's discord tests — instead of
modules/mods/pong/tests (botforge-services#440).
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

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
    # the caster door (2026-12-17): the self-service role toggle beside
    # the register - one click joins the casters, one click leaves
    assert action_is_wired("menu:mod:pong", "register_caster")
    # the repair door (2026-12-16; the owner's 2026-12-28 arbitration):
    # the one provisioning surface that survives the mod's own folder
    # rides the ADMIN menu alone - the home's own repair door retired
    # (one repair surface, the organizer's surface)
    assert action_is_wired("menu:mod:pong:admin", "repair_scope")
    assert not action_is_wired("menu:mod:pong", "repair_scope"), (
        "the home menu carries no repair door anymore (the admin surface owns it)"
    )
    # the test cycle (the owner's 2026-12-17 clean split): the TEST
    # tournament's prep rides the admin-only tester panel - the prod
    # surfaces never carry it
    assert action_is_wired("panel:mod:pong:tester", "engine_setup")
    assert action_is_wired("panel:mod:pong:tester", "engine_validate")
    assert action_is_wired("panel:mod:pong:tester", "engine_civ_preset")
    assert action_is_wired("panel:mod:pong:tester", "engine_reset")
    # the table salons' results panel (D-PONG-032/033): five wired actions -
    # declare, validate, contest, the schedule button, the admin edit
    assert action_is_wired("panel:mod:pong:table", "table_result")
    assert action_is_wired("panel:mod:pong:table", "table_validate")
    assert action_is_wired("panel:mod:pong:table", "table_contest")
    assert action_is_wired("panel:mod:pong:table", "table_schedule")
    assert action_is_wired("panel:mod:pong:table", "table_override")
    # the settings panel (⚙️ paramètres): the PROD control surface - the
    # configure door (2026-12-19, reshaped 2026-12-20: the wizard
    # creates AND reconfigures - every field pre-filled), the start
    # (the label follows the live answer), the merged round management
    # door (2027-01-01: the open and the close became ONE selector),
    # the purge, the probes
    assert action_is_wired("panel:mod:pong:settings", "engine_setup")
    assert action_is_wired("panel:mod:pong:settings", "engine_round_manage")
    assert action_is_wired("panel:mod:pong:settings", "engine_start")
    assert action_is_wired("panel:mod:pong:settings", "engine_sweep")
    assert action_is_wired("panel:mod:pong:settings", "engine_preview")
    # the handbook door is RETIRED (2026-12-20): the handbook rides
    # the configure wizard's own field (pre-filled, an empty answer
    # clears the pin) - the standalone door never comes back
    assert not action_is_wired("panel:mod:pong:settings", "engine_handbook"), (
        "the handbook rides the configure wizard, not its own door anymore"
    )
    # the live elo refresh (the retired manage menu's action, the
    # panel's seventh door, second row): the draw and the elo live in the
    # settings panel, the home carries no second admin door
    assert action_is_wired("panel:mod:pong:settings", "engine_update_elo")
    # the caster panel (🎙️ caster-panel): the casters' two doors
    assert action_is_wired("panel:mod:pong:caster", "cast_create")
    assert action_is_wired("panel:mod:pong:caster", "cast_manage")


def _view_buttons(view_id: str) -> Any:
    """The declared view's live buttons (the one-row cap counts)."""
    view = get_view(view_id)
    assert view is not None, f"the declared view {view_id} is missing"
    return view.buttons


def _view_actions(view_id: str) -> list[Any]:
    """The declared view's button actions (the flip's target, the panels)."""
    return [button.action for button in _view_buttons(view_id) if button.action]


def _view_targets(view_id: str) -> list[Any]:
    """The declared view's button targets (the home's admin flip)."""
    return [button.target for button in _view_buttons(view_id) if button.target]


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
        assert _view_actions("menu:mod:pong:admin") == ["repair_scope"], (
            "the owner's 2026-12-28 arbitration: the admin flip's target carries "
            "the repair door alone (the home's own retired - one repair surface, "
            "the organizer's surface)"
        )
        assert not any(button.sync for button in _view_buttons("menu:mod:pong:admin")), (
            "the owner's 2026-12-31 merge: the platform's own repair door "
            "retires - ONE repair button, the mod's superset handler"
        )
        assert _view_actions("menu:mod:pong") == [
            "register",
            "register_caster",
        ]
        assert _view_targets("menu:mod:pong") == [
            "menu:mod:pong:admin",
        ], "the manage menu is retired: the home carries the admin flip alone"
        assert get_view("menu:mod:pong:manage") is None, "the manage menu is retired (2026-12-15)"
        assert _view_actions("panel:mod:pong:table") == [
            "table_result",
            "table_validate",
            "table_contest",
            "table_schedule",
            "table_override",
        ]
        assert len(_view_buttons("panel:mod:pong:table")) == 5, (
            "the panel rides ONE action row: Discord caps five children"
        )
        assert _view_actions("panel:mod:pong:settings") == [
            "engine_preview",
            "engine_round_manage",
            "engine_start",
            "engine_sweep",
        ]
        assert len(_view_buttons("panel:mod:pong:settings")) == 4, (
            "the DECLARED settings panel rides ONE action row (the declared views' "
            "cap, platform #506); the 2027-01-01 merge freed a slot - the round "
            "and the close doors became ONE management door"
        )
        assert _view_actions("panel:mod:pong:tester") == [
            "engine_setup",
            "engine_validate",
            "engine_civ_preset",
            "engine_reset",
        ]
        assert len(_view_buttons("panel:mod:pong:tester")) == 4, (
            "the tester panel rides one row: the TEST cycle's four doors"
        )
        assert _view_actions("panel:mod:pong:caster") == [
            "cast_create",
            "cast_manage",
        ]
        assert len(_view_buttons("panel:mod:pong:caster")) == 2, (
            "the caster panel rides one row: two doors"
        )
    finally:
        for decl in generated:
            register_view(decl)


def test_the_generated_category_keys_follow_the_platform_group_contract() -> None:
    """The generated categories (the tables per round, the archives at
    settling) store under the platform's own group key (cat:<group
    display name>, never the group's logical key) so the platform's
    repair and heal adopt them.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    tables = cogs._group_display_name("tables")
    assert tables and tables != "tables"
    archives = cogs._group_display_name("archives")
    assert archives and archives != "archives"


def test_every_archive_call_carries_the_full_seven_argument_contract() -> None:
    """The archive helper takes SEVEN positional arguments (2ca7c40's
    regression: a truncated call never reaches CI - py_compile passes,
    nothing exercises the click path - so a structural guard watches the
    wiring: every call site must carry the whole contract or the settled
    salons stop archiving silently).
    """
    load_mod_package("pong", default_repo_root())
    # §7: cogs/<mod>/ loads AS botforge.mods.<mod>.cogs (mod_entrypoint's
    # _load_package_at) - the cog module IS the cogs import, no submodule.
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the archive guard needs the repo checkout"
        source = (
            root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
        )
    tree = ast.parse(source.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_archive_table_salon"
    ]
    assert calls, "the cog must archive the settled salons (validate + override)"
    for call in calls:
        assert len(call.args) == 7 and not call.keywords, (
            f"_archive_table_salon at line {call.lineno}: the seven positional "
            "arguments (service, bot, guild, channel, payload, locale, now)"
        )


def test_the_settings_panel_carries_the_merged_round_management_door() -> None:
    """The panel's round and close doors merged into ONE door (2027-01-01).

    The owner's incident: a round opened while the previous one never
    closed - the recap never posted, the old close door could only
    read the LATEST round. The merged round management door reads the
    engine's own overview instead (the selector inside names EVERY
    round still standing), so the door never hides while a round
    runs anymore: the panel keeps SEVEN doors - the configure door
    first (it never hides), the draw preview SECOND (the look before
    the opening click), the round management THIRD, the players
    management door last (the second row's own close, the 2026-12-28
    mid-tournament departures).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    panel = cogs._settings_panel_view("en")
    assert len(panel.children) == 7, "the merged panel carries its seven doors (two rows)"
    # the doors read by their ACTIONS, never their labels: the test
    # environment renders the mod's catalog empty, so a label-based
    # order check compares empty strings (the round 27 lesson - the
    # vacuous guard)
    actions = [_door_action(child) for child in panel.children]
    assert actions[0] == "engine_setup", "the configure door rides the panel first"
    assert actions[1] == "engine_preview", "the draw preview rides second (2026-12-20)"
    assert actions[2] == "engine_round_manage", (
        "the merged round management door rides third (2027-01-01)"
    )
    assert actions[-1] == "engine_manage", (
        "the players management door closes the second row (2026-12-28)"
    )
    assert actions[-2] == "engine_update_elo", "the elo refresh keeps its second-row seat"
    assert "engine_round" not in actions and "engine_close" not in actions, (
        "the round and the close doors never come back as their own buttons"
    )


def _door_action(child: Any) -> str:
    """One panel button's action id (the wrapper's, or the wire's tail)."""
    action = str(getattr(child, "action_id", "") or "")
    if action:
        return action
    custom_id = str(getattr(child, "custom_id", "") or "")
    return custom_id.rsplit(":", 1)[-1] if custom_id else ""


def _panel_door_pairs(builder: ast.AST) -> list[tuple[str, str]]:
    """The builder's (action, label key) pairs, in the declared order."""
    for node in ast.walk(builder):
        if (
            isinstance(node, ast.For)
            and isinstance(node.target, ast.Tuple)
            and len(node.target.elts) == 2
            and isinstance(node.iter, ast.Tuple)
        ):
            return [
                (pair.elts[0].value, pair.elts[1].value)
                for pair in node.iter.elts
                if isinstance(pair, ast.Tuple)
                and len(pair.elts) == 2
                and all(isinstance(item, ast.Constant) for item in pair.elts)
            ]
    return []


def _hides_the_action(builder: ast.AST, action: str) -> bool:
    """Whether the builder's include guard skips one action's door."""
    return any(
        isinstance(node, ast.If)
        and isinstance(node.test, ast.BoolOp)
        and isinstance(node.test.op, ast.And)
        and any(
            isinstance(compare, ast.Compare)
            and isinstance(compare.left, ast.Name)
            and compare.left.id == "action"
            and any(isinstance(item, ast.Constant) and item.value == action for item in compare.comparators)
            for compare in node.test.values
        )
        for node in ast.walk(builder)
    )


def _flag_assignments(refresh: ast.AST, flag: str) -> list[ast.Compare]:
    """The refresh's ``flag = <compare>`` assignments (the live reads)."""
    return [
        node.value
        for node in ast.walk(refresh)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == flag for target in node.targets)
        and isinstance(node.value, ast.Compare)
    ]


def test_the_prod_panel_carries_the_configure_door() -> None:
    """The prod panel's CONFIGURE door (2026-12-19, reconfigured
    2026-12-20, live): the ⚙️ settings panel's setup door never
    leaves the panel anymore - with no tournament it CREATES (the
    wizard's modal, the handbook gate, the opening announcement),
    with a live tournament it re-opens the SAME wizard pre-filled
    with the standing configuration (the pins refresh, the
    announcement never repeats). The door rides the panel FIRST,
    under the PROD label (never the tester's test flavor). The
    START door's label follows the live answer: "Start the
    registrations" while no tournament exists (the click opens the
    same wizard - the creation IS the opening), "Start the
    tournament" once one does. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the configure-door guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    builder = _cog_function(tree, "_settings_panel_view")
    pairs = _panel_door_pairs(builder)
    assert pairs and pairs[0] == ("engine_setup", "pong.settings.btn_setup"), (
        "the configure door rides the panel FIRST, under the PROD label"
    )
    assert "pong.tester.btn_setup" not in {key for _, key in pairs}, (
        "the prod panel never cites the tester's test-flavored label"
    )
    assert not _hides_the_action(builder, "engine_setup"), (
        "the configure door never hides: it reconfigures a standing tournament"
    )
    assert "pong.settings.btn_start_registrations" in _string_constants(builder), (
        "the start door carries the registrations' opening label (the live answer)"
    )
    refresh = _cog_function(tree, "_refresh_settings_panel")
    compares = _flag_assignments(refresh, "start_registrations")
    assert compares, "the refresh derives start_registrations from the engine's live answer"
    live_compare = compares[0]
    assert isinstance(live_compare.left, ast.Name) and live_compare.left.id == "live", (
        "start_registrations reads the live tournament"
    )
    assert any(isinstance(item, ast.Constant) and item.value is None for item in live_compare.comparators), (
        "the start door reads 'Start the registrations' while NO live tournament exists"
    )
    # the start door's own handler: the wizard while no tournament
    # exists, the freeze once one does (the label's promise)
    door = _cog_function(tree, "_start_door_handler")
    handler = _cog_function(door, "handler")
    assert _calls_of_name(handler, "_open_setup_wizard"), (
        "the start door opens the configure wizard while no tournament exists"
    )
    assert _calls_of_name(handler, "_step_start"), (
        "the start door freezes the roster once a tournament exists"
    )
    # the wizard's own opener: the pre-fills read the effective
    # settings and the live tournament's own answers (the name, the
    # language), the modal rides the raw response
    wizard = _cog_function(tree, "_open_setup_wizard")
    assert _calls_named(wizard, "engine_declared_settings"), (
        "the wizard's pre-fills read the effective settings"
    )
    assert _calls_named(wizard, "engine_live"), (
        "the wizard reads the live tournament (the name, the language, exists)"
    )
    assert _calls_named(wizard, "send_modal"), "the wizard opens the text modal"


def test_the_repair_door_refuses_an_overlapping_click() -> None:
    """The repair door is single-flight per guild (2026-12-16): the
    catalog's Install button ran twice four seconds apart and each pass
    built the whole scope from scratch - the double folder. A click
    that lands while a repair is already provisioning gets the busy
    reply and starts no second pass.
    """
    load_mod_package("pong", default_repo_root())
    # the cog module IS the cogs import (mod_entrypoint's _load_package_at):
    # botforge.mods.pong.cogs is the cog itself, no .pong submodule
    from botforge.mods.pong import cogs

    handler = cogs._repair_handler(None, None)

    class _Response:
        async def defer(self, **_: Any) -> None:
            pass

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, content: str, **_: Any) -> None:
            self.sent.append(content)

    followup = _Followup()
    interaction = SimpleNamespace(
        guild_id=1458216584425246744,
        guild=SimpleNamespace(preferred_locale=None),
        user=SimpleNamespace(guild_permissions=SimpleNamespace(administrator=True)),
        locale="en",
        response=_Response(),
        followup=followup,
    )
    cogs._REPAIR_IN_FLIGHT.add(interaction.guild_id)
    try:
        asyncio.run(handler(interaction))
    finally:
        cogs._REPAIR_IN_FLIGHT.discard(interaction.guild_id)
    assert len(followup.sent) == 1
    assert "already running" in followup.sent[0]


def _appender(refreshed: list[str], name: str) -> Any:
    """One board-refresh fake: record the landing, await nothing (the guards' seam)."""

    async def _refresh(bot: Any, guild_id: str, service: Any = None) -> None:
        refreshed.append(name)

    return _refresh


def test_the_repair_door_lands_the_caster_board(monkeypatch: pytest.MonkeyPatch) -> None:
    """The repair door refreshes the caster board too (2026-12-16): the
    board otherwise lands only on the round lifecycle - a repaired scope
    left a bare caster-panel salon until the next round opened. The
    owner's direction: an empty board (its "no live cast" line and its
    two doors) beats a bare channel.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    from botforge.discord import mods_forum, scope_pins

    refreshed: list[str] = []

    async def _roles(bot: Any, guild_id: str, mod: str) -> int:
        return 5

    async def _channels(bot: Any, guild_id: str, mod: str) -> int:
        return 17

    async def _pins(bot: Any, guild_id: str, mod: str) -> int:
        return 0

    _settings = _appender(refreshed, "settings")
    _helper = _appender(refreshed, "helper")
    _tutorial = _appender(refreshed, "tutorial")
    _caster = _appender(refreshed, "caster")

    monkeypatch.setattr(mods_forum, "provision_mod_roles", _roles)
    monkeypatch.setattr(mods_forum, "provision_mod_channels", _channels)
    monkeypatch.setattr(scope_pins, "ensure_mod_pins", _pins)
    monkeypatch.setattr(cogs, "_refresh_settings_panel", _settings)
    monkeypatch.setattr(cogs, "_refresh_helper", _helper)
    monkeypatch.setattr(cogs, "_refresh_tutorial", _tutorial)
    monkeypatch.setattr(cogs, "_refresh_caster_panel", _caster)

    class _Response:
        async def defer(self, **_: Any) -> None:
            pass

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, content: str, **_: Any) -> None:
            self.sent.append(content)

    followup = _Followup()
    interaction = SimpleNamespace(
        guild_id=1458216584425246744,
        guild=SimpleNamespace(preferred_locale=None),
        user=SimpleNamespace(guild_permissions=SimpleNamespace(administrator=True)),
        locale="en",
        response=_Response(),
        followup=followup,
    )
    handler = cogs._repair_handler(None, None)
    asyncio.run(handler(interaction))
    assert refreshed == ["settings", "helper", "tutorial", "caster"], (
        "the repair lands every board, the caster board with them"
    )
    assert len(followup.sent) == 1, "the happy pass answers the counted reply alone"


def test_the_merged_repair_door_serves_the_retired_doors_audience(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The merged repair door keeps the platform door's reach (2026-12-31).

    The admin menu's two repair buttons ran the same provisioning under
    the same label; the merge keeps the mod's superset handler alone.
    The retired platform door answered the BOT_ADMINS operators, the
    Discord administrators, the MANAGE-GUILD hands and the bot-admins
    role (guards.require_admin) - a superset of the engine's own
    administrator-only read, so the merged handler must carry the
    platform seam: a manage-guild hand that never was a Discord
    administrator keeps the door.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    from botforge.discord import mods_forum, scope_pins

    provisioned: list[str] = []

    async def _roles(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("roles")
        return 1

    async def _channels(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("channels")
        return 1

    async def _pins(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("pins")
        return 0

    async def _noop_refresh(bot: Any, guild_id: str, service: Any = None) -> None:
        return None

    monkeypatch.setattr(mods_forum, "provision_mod_roles", _roles)
    monkeypatch.setattr(mods_forum, "provision_mod_channels", _channels)
    monkeypatch.setattr(scope_pins, "ensure_mod_pins", _pins)
    for name in (
        "_refresh_settings_panel",
        "_refresh_tester_panel",
        "_refresh_helper",
        "_refresh_tutorial",
        "_refresh_caster_panel",
    ):
        monkeypatch.setattr(cogs, name, _noop_refresh)

    class _Response:
        async def defer(self, **_: Any) -> None:
            pass

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, content: str, **_: Any) -> None:
            self.sent.append(content)

    followup = _Followup()
    interaction = SimpleNamespace(
        guild_id=1458216584425246744,
        guild=SimpleNamespace(preferred_locale=None),
        user=SimpleNamespace(
            id=4242,
            guild_permissions=SimpleNamespace(administrator=False, manage_guild=True),
        ),
        client=None,
        locale="en",
        response=_Response(),
        followup=followup,
    )
    handler = cogs._repair_handler(None, None)
    asyncio.run(handler(interaction))
    assert provisioned == ["roles", "channels", "pins"], (
        "the manage-guild hand heals the server - the platform door's audience"
    )
    assert len(followup.sent) == 1, "the pass answers the counted reply"


def test_the_merged_repair_door_denies_a_plain_member(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain member reads the denial and provisions nothing (2026-12-31).

    The merged door keeps the platform seam's denial: the engine's own
    admin line answers the click, and the provisioning never runs.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    from botforge.discord import mods_forum, scope_pins

    provisioned: list[str] = []

    async def _roles(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("roles")
        return 1

    async def _channels(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("channels")
        return 1

    async def _pins(bot: Any, guild_id: str, mod: str) -> int:
        provisioned.append("pins")
        return 0

    monkeypatch.setattr(mods_forum, "provision_mod_roles", _roles)
    monkeypatch.setattr(mods_forum, "provision_mod_channels", _channels)
    monkeypatch.setattr(scope_pins, "ensure_mod_pins", _pins)

    class _Response:
        def __init__(self) -> None:
            self.sent: list[str] = []

        def is_done(self) -> bool:
            return False

        async def send_message(self, content: str, **_: Any) -> None:
            self.sent.append(content)

        async def defer(self, **_: Any) -> None:
            pass

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, content: str, **_: Any) -> None:
            self.sent.append(content)

    response = _Response()
    followup = _Followup()
    interaction = SimpleNamespace(
        guild_id=1458216584425246744,
        guild=SimpleNamespace(preferred_locale=None),
        user=SimpleNamespace(
            id=4243,
            guild_permissions=SimpleNamespace(administrator=False, manage_guild=False),
        ),
        client=None,
        locale="en",
        response=response,
        followup=followup,
    )
    handler = cogs._repair_handler(None, None)
    asyncio.run(handler(interaction))
    assert not provisioned, "a refused click provisions nothing"
    assert len(response.sent) == 1, "the denial answers the click"
    assert "admin" in response.sent[0].lower(), (
        "the denial reads the engine's own admin line"
    )
    assert not followup.sent, "no counted reply for a refused click"


def test_the_cast_event_creation_carries_the_privacy_level() -> None:
    """The cast's event creation passes privacy_level (2026-12-16):
    discord.py 2.7 leaves the field out of the payload unless it is
    passed, and the API rejects the bare form - the live 50035 read "In
    privacy_level: This field is required". A structural guard watches
    the one creation site (the 2ca7c40 precedent: py_compile passes,
    nothing else exercises the click path).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the privacy guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "create_scheduled_event"
    ]
    assert calls, "the cast modal must create the guild's scheduled event"
    for call in calls:
        names = {keyword.arg for keyword in call.keywords}
        assert "privacy_level" in names, (
            "the event creation must pass privacy_level: discord.py 2.7 omits it "
            "otherwise and Discord answers 50035 (Invalid Form Body)"
        )


def test_the_recorded_cast_carries_the_discord_event_id() -> None:
    """The cast dict sent to engine_record_cast carries event_id (2026-12-16):
    the engine keys every cast record on the Discord event id and its
    record_cast guard rejects the bare form - the live failure read
    "cast without caster_id or event_id" and rolled the freshly created
    event back, right after the 50035 fix had made the creation pass.
    A structural guard watches the one cast literal (the 2ca7c40
    precedent: py_compile passes, nothing else exercises the click path).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the event id guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    casts = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Dict)
        and any(
            isinstance(key, ast.Constant) and key.value == "caster_id" for key in node.keys
        )
    ]
    assert casts, "the cast modal must build a cast dict with caster_id"
    for cast in casts:
        names = {
            key.value
            for key in cast.keys
            if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
        assert "event_id" in names, (
            "the recorded cast must carry the Discord event id: the engine keys "
            "the record on it and rejects the bare form (ValueError: cast "
            "without caster_id or event_id)"
        )
        event_id = next(
            value
            for key, value in zip(cast.keys, cast.values, strict=False)
            if isinstance(key, ast.Constant) and key.value == "event_id"
        )
        rendered = ast.unparse(event_id)
        assert "event" in rendered, (
            "the event_id field must read the created event's id, not a placeholder"
        )


def _refuses_the_past(node: ast.AST) -> bool:
    """Whether one on_submit compares the parsed start to the clock."""
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Compare) or not isinstance(sub.left, ast.Name):
            continue
        if sub.left.id == "at" and any(isinstance(op, ast.Lt) for op in sub.ops):
            return True
    return False


def test_the_schedule_doors_refuse_the_past() -> None:
    """Every schedule door refuses a start in the past (2026-12-16):
    the owner could schedule a match (and a cast) in the past - the
    doors now guard the parsed epoch against the wall clock. A
    structural guard watches the three modals' on_submit (the 2ca7c40
    precedent: py_compile passes, nothing else exercises the click
    path).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the past-time guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    modals = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
        and node.name in {"_CastModal", "_CastRescheduleModal", "_ScheduleModal"}
    ]
    assert len(modals) == 3, "the three schedule doors must exist"
    for modal in modals:
        submits = [
            item
            for item in modal.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            and item.name == "on_submit"
        ]
        assert submits, f"{modal.name} must carry its on_submit"
        assert _refuses_the_past(submits[0]), (
            f"{modal.name}.on_submit must refuse a start in the past "
            "(the owner's 2026-12-16 direction: no ghost match, no ghost cast)"
        )
def test_the_recap_reads_one_line_per_match() -> None:
    """The round recap reads one line per match (2026-12-16): the owner
    reads the round in the title and the table's position on the line -
    the recap embed's description joins the rows, no inline fields, and
    the label drops the round prefix. A structural guard (2ca7c40).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the recap guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    recap = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_post_round_recap"
    )
    joined = [
        call
        for call in ast.walk(recap)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and isinstance(call.func.value, ast.Constant)
        and call.func.value.value == "\n"
        and call.func.attr == "join"
    ]
    assert joined, "the recap must join one line per match into the description"
    for call in ast.walk(recap):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
            assert call.func.attr != "add_field", (
                "the recap must not ride inline fields: the owner reads one line per match"
            )
    for call in ast.walk(recap):
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "_tr"
            and call.args
            and isinstance(call.args[0], ast.Constant)
            and str(call.args[0].value).startswith("pong.recap.row")
        ):
            names = {kw.arg for kw in call.keywords}
            assert "table" in names, (
                "the recap's rows must carry the table's label (the round rides the title)"
            )
    label = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "_recap_table_label"
    )
    assert label is not None, "the recap needs the round-prefix stripper"


def test_the_records_salon_carries_no_result_line() -> None:
    """The records salon carries no result line (2026-12-16): the recap
    owns the results, the records salon waits for the auto-fetched
    games (v2). A structural guard: the poster is gone and no code
    addresses the records locale keys (2ca7c40).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the records guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert node.name != "_post_records_result", (
                "the records salon carries no result line (the owner's 2026-12-16 direction)"
            )
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert not node.value.startswith("pong.records."), (
                "no code may address the records locale keys anymore"
            )


def _calls_named(node: ast.AST, attr: str) -> list[ast.Call]:
    """Every method call riding this name (the guards' shared read)."""
    return [
        call
        for call in ast.walk(node)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == attr
    ]


def _calls_of_name(node: ast.AST, name: str) -> list[ast.Call]:
    """Every plain-name call riding this identifier (the guards' shared read)."""
    return [
        call
        for call in ast.walk(node)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == name
    ]


def _cog_function(node: ast.AST, name: str) -> ast.AST:
    """One function of the cog's source, whatever its nesting (the guards' read)."""
    return next(
        item
        for item in ast.walk(node)
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name
    )


def test_the_register_door_recognizes_the_roster() -> None:
    """The register door recognizes the roster (2026-12-17): a player the
    live tournament already knows answers with their nickname and their
    seat - no consent form, the owner's reassurance for the uneasy
    ones. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the register guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    handler = _cog_function(builder, "handler")
    lookups = _calls_named(handler, "engine_roster_lookup")
    views = _calls_of_name(handler, "ConfirmationView")
    assert lookups, "the register door must look the player up in the live roster first"
    assert views, "the register door must keep the consent view for the newcomers"
    assert lookups[0].lineno < views[0].lineno, (
        "the roster lookup must precede the consent view: a known player never sees the form"
    )
    keys = {
        node.value
        for node in ast.walk(builder)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith("pong.register.known_")
    }
    assert keys == {
        "pong.register.known_candidate",
        "pong.register.known_enrolled",
        "pong.register.known_waitlist",
    }, (
        "the recognized player must read their seat "
        "(candidate, enrolled or the 2026-12-28 waitlist)"
    )


def test_the_consenting_newcomer_joins_the_tournament() -> None:
    """A consenting newcomer joins the live tournament (2026-12-17): the
    register door lands a CANDIDATE seat the organizer's validation
    enrolls, while the consent gate keeps its trace. A structural
    guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the join guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    assert _calls_named(finish, "engine_register_candidate"), (
        "a consenting newcomer must join the live tournament as a candidate"
    )
    assert _calls_named(finish, "register_player"), (
        "the consent gate must keep its trace (the slice's register stays)"
    )


def test_the_caster_door_toggles_the_declared_role() -> None:
    """The caster door toggles the declared role (2026-12-17): one click
    joins the casters, one click leaves them - the organizer never
    manages the roles by hand. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the caster guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_caster_handler")
    handler = _cog_function(builder, "handler")
    assert _calls_named(handler, "add_roles"), "the caster door must add the declared role"
    assert _calls_named(handler, "remove_roles"), (
        "the caster door must remove it too - a caster may leave at any time"
    )
    assert any(
        isinstance(node, ast.Constant) and node.value == "pong_caster"
        for node in ast.walk(builder)
    ), "the door rides the DECLARED caster role (the resolver's logical key)"
    keys = {
        node.value
        for node in ast.walk(builder)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith("pong.caster.")
    }
    assert {"pong.caster.joined", "pong.caster.left"} <= keys, (
        "the toggle must answer with the caster's own keys (join and leave)"
    )


def test_the_roster_import_binds_the_aoe2_accounts() -> None:
    """The roster import binds the aoe2 accounts (2026-12-17): the old
    tournament's relic ids make every imported player a KNOWN platform
    player - the #joueurs post, the pseudo links, the match cards (the
    adoption bridge the owner asked for). A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the binding guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    bridge = _cog_function(tree, "_bridge_bindings")
    assert _calls_named(bridge, "bind_profile"), (
        "the bridge must ride the registration service's own seam (validate then bind)"
    )
    setup = _cog_function(tree, "_setup_body")
    assert _calls_of_name(setup, "_bridge_bindings"), (
        "the setup step must bind the imported roster's aoe2 accounts"
    )
    validate = _cog_function(tree, "_step_validate")
    assert _calls_of_name(validate, "_bridge_bindings"), (
        "the validate step must re-bind the players who joined since the setup"
    )
    register = _cog_function(tree, "_register_handler")
    handler = _cog_function(register, "handler")
    assert _calls_of_name(handler, "_bridge_bindings"), (
        "a player recognized at the register door must bind right there"
    )


def test_the_test_cycle_lives_in_the_admin_only_tester_channel() -> None:
    """The test cycle lives in the tester channel (2026-12-17): the
    TEST tournament's prep - the test-roster setup, the bulk
    validation, the test civ preset, the cleanup - rides the 🧪
    tester panel alone; the prod surfaces (the settings panel, the
    admin flip's target) never carry it. A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the tester guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    def _decl_actions(name: str) -> set[str]:
        builder = _cog_function(tree, name)
        return {
            keyword.value.value
            for node in ast.walk(builder)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ButtonDecl"
            for keyword in node.keywords
            if keyword.arg == "action" and isinstance(keyword.value, ast.Constant)
        }

    assert _decl_actions("_tester_view_decl") == {
        "engine_setup",
        "engine_validate",
        "engine_civ_preset",
        "engine_reset",
    }, "the tester panel carries the TEST cycle's four doors"
    settings_actions = _decl_actions("_settings_view_decl")
    assert "engine_civ_preset" not in settings_actions, (
        "the test preset door left the prod panel (the 2026-12-17 clean split)"
    )
    assert "engine_start" in settings_actions, "the prod start lives on the prod panel"
    assert _decl_actions("_admin_view_decl") == {"repair_scope"}, (
        "the admin flip's target carries the repair door alone "
        "(the owner's 2026-12-28 arbitration: the home's own retired)"
    )
    refresh = _cog_function(tree, "_refresh_tester_panel")
    assert any(
        isinstance(node, ast.Constant) and node.value == "tester"
        for node in ast.walk(refresh)
    ), "the tester board pins in the DECLARED tester salon (its own channel)"


def test_the_tutorial_pins_the_root_helper_channel() -> None:
    """The newcomer tutorial (2026-12-19): one READ-ONLY #helper channel
    at the general level, one pinned guide - the three-step path (the
    profile, the live tournaments and the registration, the started
    tournament's table salons). The channel is the platform's
    (config/views.yaml's root scope), the board the mod's: the
    tutorial rides the ROOT scope's persist resolutions and every
    helper refresh lands the tutorial with it. A structural guard
    (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the tutorial guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    refresh = _cog_function(tree, "_refresh_tutorial")
    constants = {
        node.value for node in ast.walk(refresh) if isinstance(node, ast.Constant)
    }
    for constant in ("helper", "msg:tutorial", "root", "mod/pong", "general", "seasons", "announcements"):
        assert constant in constants, f"the tutorial resolves the {constant!r} link"
    board = next(
        call
        for call in _calls_of_name(refresh, "_refresh_board")
        if any(keyword.arg == "message_key" and keyword.value.value == "msg:tutorial"
               for keyword in call.keywords)
    )
    board_kwargs = {keyword.arg: keyword.value for keyword in board.keywords}
    assert board_kwargs["scope"].value == "root", (
        "the tutorial board rides the ROOT scope (the platform's channel)"
    )
    assert board_kwargs["channel_key"].value == "helper", "the board pins in #helper"
    signature = _cog_function(tree, "_refresh_board")
    kwonly = [arg.arg for arg in signature.args.kwonlyargs]
    assert "scope" in kwonly, "the scope rides the board's keywords"
    default = signature.args.kw_defaults[kwonly.index("scope")]
    assert isinstance(default, ast.Constant) and default.value == "mod/pong", (
        "the boards stay mod-scoped by default (the tutorial is the exception)"
    )
    helper_calls = _calls_of_name(tree, "_refresh_helper")
    tutorial_calls = _calls_of_name(tree, "_refresh_tutorial")
    # 2026-12-20 reconfigure: the handbook door retired (the field
    # rides the wizard now) and its helper refresh went with it -
    # the pinned pair shrank from eight sites to seven; the 2026-12-23
    # reopen door (the stranded-seats incident) grew the pair back to
    # eight sites, its own helper refresh landing the tutorial too;
    # the 2027-01-01 wave body (the progressive opening's own pass)
    # grew the pair to nine sites
    assert len(helper_calls) == 9, (
        "every helper refresh lands the tutorial with it (the pinned pair)"
    )
    assert len(tutorial_calls) == len(helper_calls) + 1, (
        "the pinned pair plus the ROOT mirror sync (the Synchroniser's own landing)"
    )
    helper_homes = {
        func.name
        for func in ast.walk(tree)
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
        and _calls_of_name(func, "_refresh_helper")
    }
    tutorial_homes = {
        func.name
        for func in ast.walk(tree)
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
        and _calls_of_name(func, "_refresh_tutorial")
    }
    assert helper_homes <= tutorial_homes, (
        "every home that refreshes the helper refreshes the tutorial too"
    )


def test_the_tutorial_rides_the_root_scope_sync() -> None:
    """The tutorial rides the ROOT scope's Synchroniser (2026-12-19,
    live): #helper is created only by the bot admin menu's sync (the
    boot never creates a channel) and the mod's own repair door never
    provisions that channel - an admin's root sync left the fresh
    #helper EMPTY, the tutorial waiting for a pong action nobody
    thinks to click. The scope_surfaces extension contract closes the
    gap: the mod declares a ROOT mirror sync, the platform runs it
    right after the scope's channels stand (run_scope_repair's 3b) -
    the SAME click that creates #helper lands the pinned guide in it.
    A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the scope-sync guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    sync = _cog_function(tree, "_tutorial_scope_sync")
    refreshes = _calls_of_name(sync, "_refresh_tutorial")
    assert refreshes, "the ROOT mirror sync lands the tutorial (its only mirror)"
    assert any(
        isinstance(node, ast.Return)
        and isinstance(node.value, ast.Constant)
        and node.value.value == 0
        for node in ast.walk(sync)
    ), "the sync counts no posts (the tutorial is a pin, the repair report stays clean)"
    register = _cog_function(tree, "register")
    declarations = [
        call
        for call in _calls_of_name(register, "register_scope_sync")
        if call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == "root"
    ]
    assert declarations, "register() declares the ROOT mirror sync (the Synchroniser rides it)"
    target = declarations[0].args[1] if len(declarations[0].args) > 1 else None
    assert isinstance(target, ast.Name) and target.id == "_tutorial_scope_sync", (
        "the declared sync IS the tutorial's"
    )


def _cog_class(node: ast.AST, name: str) -> ast.AST:
    """One class of the cog's source (the guards' shared read)."""
    return next(
        item
        for item in ast.walk(node)
        if isinstance(item, ast.ClassDef) and item.name == name
    )


def _string_constants(node: ast.AST) -> set[str]:
    """Every string constant under the node (the guards' shared read)."""
    return {item.value for item in ast.walk(node) if isinstance(item, ast.Constant)}


def test_the_setup_door_gates_and_announces_the_enrollment() -> None:
    """The setup door (2026-12-19, reshaped 2026-12-20): the registrations'
    opening is a deliberate, announced moment - the door asks the
    wizard's questions first (the text modal, then the type view's
    selects), the body refuses to open the enrollment while no handbook
    is pinned (the gate, BEFORE any creation - the wizard's own link
    pins first), the format pin lands before the creation, a FRESH
    creation announces itself in the announcements salon, and the close
    epoch rides the standing override through the contract's own door.
    A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the setup guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the door opens the wizard's modal BEFORE anything else (never
    # the deferring wrapper): the door guards, the shared opener
    # reads the pre-fills and sends the modal
    door = _cog_function(tree, "_setup_door_handler")
    handler = _cog_function(door, "handler")
    assert _calls_of_name(handler, "_open_setup_wizard"), (
        "the configure door hands the click to the wizard's opener"
    )
    wizard = _cog_function(tree, "_open_setup_wizard")
    assert _calls_named(wizard, "send_modal"), (
        "the wizard's opener asks the questions BEFORE the creation"
    )

    # the wizard's chain: the text modal hands its answers to the TYPE
    # view (a modal submit cannot answer with another modal), the view's
    # Create door runs the body with the CHOSEN timezone
    modal = _cog_class(tree, "_SetupModal")
    submit = _cog_function(modal, "on_submit")
    assert _calls_of_name(submit, "_SetupTypeView"), (
        "the modal's answers ride the type view (Discord refuses a chained modal)"
    )
    view = _cog_class(tree, "_SetupTypeView")
    create = _cog_function(view, "_create")
    assert _calls_of_name(create, "_parse_schedule_time"), (
        "the view parses the close with the round modal's parser"
    )
    assert _calls_of_name(create, "_setup_body"), "the view's Create door runs the body"
    body_keywords = {
        keyword.arg
        for call in _calls_of_name(create, "_setup_body")
        for keyword in call.keywords
    }
    for keyword in (
        "name",
        "handbook",
        "setup_locale",
        "draft_map_preset",
        "civ_draft_base_preset",
        "bo_format",
        "timezone",
    ):
        assert keyword in body_keywords, f"the wizard's {keyword} answer rides the body"

    # the gate: no handbook, no enrollment - the wizard's link pins
    # FIRST, the refusal returns BEFORE the creation
    body = _cog_function(tree, "_setup_body")
    assert _calls_named(body, "engine_live"), "the body reads the live tournament first"
    assert _calls_named(body, "engine_set_handbook"), (
        "the wizard's handbook answer pins BEFORE the gate reads"
    )
    assert _calls_named(body, "engine_declared_settings"), (
        "the gate reads the effective settings (the handbook pin)"
    )
    gate_calls = [
        call
        for call in _calls_of_name(body, "_tr")
        if call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == "pong.tester.setup_handbook_first"
    ]
    assert gate_calls, "the gate's refusal line is the setup_handbook_first key"
    pin_calls = _calls_named(body, "engine_set_handbook")
    setup_calls = _calls_named(body, "engine_setup")
    assert setup_calls, "the body creates the tournament through the contract"
    assert pin_calls[0].lineno < gate_calls[0].lineno < setup_calls[0].lineno, (
        "the handbook pin lands, the gate refuses, THEN the creation (never before)"
    )
    assert len(pin_calls) == 2, (
        "the wizard owns the handbook pin AND the clear: the live branch re-pins "
        "the pre-filled field's whole truth (an empty answer clears, 2026-12-20)"
    )
    format_calls = _calls_named(body, "engine_set_format")
    assert format_calls, "the wizard's format answer pins through the contract's own door"
    assert format_calls[0].lineno < setup_calls[0].lineno, (
        "the format pin lands BEFORE the creation (the tournament is shaped at birth)"
    )
    assert "handbook_url" in _string_constants(body), "the gate reads the handbook pin"
    assert _calls_named(body, "engine_set_registration_ends"), (
        "the modal's close epoch rides the contract's own door (the standing override)"
    )
    assert _calls_of_name(body, "_announce_registrations"), (
        "a fresh creation announces the enrollment opening"
    )

    # the announcement: the announcements salon, the accueil's register door,
    # the root #helper tutorial, the handbook line, the close timestamp
    announce = _cog_function(tree, "_announce_registrations")
    announce_constants = _string_constants(announce)
    for constant in (
        "mod/pong",
        "announcements",
        "general",
        "root",
        "helper",
        "pong.engine.announce_reg_title",
        "pong.engine.announce_reg_deadline",
        "pong.engine.announce_reg_how",
    ):
        assert constant in announce_constants, f"the announcement carries the {constant!r} seam"
    assert _calls_of_name(announce, "footer"), "the platform's footer closes the announcement"


def test_the_setup_wizard_asks_the_full_config() -> None:
    """The setup wizard (the owner's 2026-12-20 direction): the preparation
    asks the tournament's whole shape - the modal carries the FIVE text
    questions (the name, the handbook, the registrations' close, the
    map and civ draft presets, every field pre-filled), the type view
    carries the dropdowns a modal cannot chain (the type - Pong alone
    today - then the language, the timezone and the BO format whose
    options show the civ draft's pool), and the BO→civs rule lives in
    ONE place: the engine's ``civs_for_bo``. A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog
    from botforge.mods.pong.engine import civs_for_bo

    # the owner's rule: BO1=7, BO3=11, BO5=15, BO7=19 (two civs a game
    # plus five spare) - the format select's descriptions read it
    assert [civs_for_bo(bo) for bo in (1, 3, 5, 7)] == [7, 11, 15, 19], (
        "the civ draft's pool follows the BO (two civs a game plus five spare)"
    )

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the setup guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the modal: five text questions, every identity key present
    modal = _cog_class(tree, "_SetupModal")
    modal_init = _cog_function(modal, "__init__")
    assert len(_calls_named(modal_init, "TextInput")) == 5, (
        "the wizard's text modal asks its five questions (Discord caps a modal at five)"
    )
    modal_keys = _string_constants(modal_init)
    for key in (
        "pong.settings.setup_wizard_title",
        "pong.settings.setup_name_label",
        "pong.settings.setup_handbook_label",
        "pong.settings.setup_close_label",
        "pong.settings.setup_map_label",
        "pong.settings.setup_civ_label",
    ):
        assert key in modal_keys, f"the modal asks the {key} question"
    assert "registration_ends_at" in modal_keys, (
        "the close question pre-fills with the pinned registration deadline "
        "(the reconfigure direction: every field carries the standing value)"
    )

    # the type view: the type select alone first (Pong the only option),
    # the PONG board's three selects and its Create door after the pick
    view = _cog_class(tree, "_SetupTypeView")
    view_init = _cog_function(view, "__init__")
    assert "pong.settings.setup_type_pong" in _string_constants(view_init), (
        "the type dropdown carries the Pong option (the only type today)"
    )
    pick_type = _cog_function(view, "_pick_type")
    assert "pong" in _string_constants(pick_type), "the picked type must be pong"
    assert _calls_named(pick_type, "edit_message"), "the pick swaps the board in place"
    assert len(_calls_named(pick_type, "Select")) == 3, (
        "the PONG board asks the language, the timezone and the match format"
    )
    assert len(_calls_named(pick_type, "Button")) == 1, "the board ends on its Create door"
    assert _calls_of_name(pick_type, "civs_for_bo"), (
        "the BO options show the civ draft's pool (the engine's own rule)"
    )
    pick_keys = _string_constants(pick_type)
    for key in (
        "pong.settings.setup_lang_label",
        "pong.settings.setup_tz_label",
        "pong.settings.setup_format_label",
        "pong.settings.setup_bo_desc",
        "pong.settings.setup_btn_create",
        "pong.settings.setup_btn_apply",
        "pong.settings.setup_shape_hint",
    ):
        assert key in pick_keys, f"the PONG board asks the {key} question"
    assert "Europe/Paris" in _string_constants(view), (
        "the timezone dropdown carries the declared zone"
    )


def test_the_tournament_lands_on_the_seasons_view() -> None:
    """The saisons view mirrors the tournament (2026-12-21): the
    wizard's opening lands the tournament on the platform's season -
    the panel's phase reads "Inscriptions ouvertes" while the
    tournament enrolls, "Ouverte" once it runs, and the teardown
    CLOSES the season (the create gate frees for the next one). A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the seasons guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    sync = _cog_function(tree, "_sync_season_with_tournament")
    # the live tournament drives the phase: enrolling reads "inscriptions",
    # anything else "ouverte", no live tournament closes the standing season
    assert _calls_named(sync, "engine_live"), "the sync reads the live tournament"
    assert _calls_named(sync, "active_season"), "the sync reads the standing season"
    assert _calls_named(sync, "create_season"), "the wizard's opening CREATES the season"
    constants = _string_constants(sync)
    for phase in ("inscriptions", "ouverte", "fermee"):
        assert phase in constants, f"the sync lands the {phase!r} phase"
    # the lifecycle doors sync: the wizard (create AND apply), the freeze,
    # the reset - the saisons view follows the tournament everywhere
    for home in ("_setup_body", "_step_start"):
        assert _calls_of_name(_cog_function(tree, home), "_sync_season_with_tournament"), (
            f"the {home} lands the tournament on the saisons view"
        )
    reset = _cog_function(tree, "_reset_handler")
    confirm = _cog_function(reset, "on_confirm")
    assert _calls_of_name(confirm, "_sync_season_with_tournament"), (
        "the reset closes the season with the tournament it purges"
    )
    land = _cog_function(tree, "_land_season_state")
    # the config the panels read (the season-config cache key), the
    # service transitions, the immediate pins refresh
    assert "season-config:" in _string_constants(land), (
        "the phase lands in the panels' own season config key"
    )
    assert _calls_named(land, "activate_season"), "ouverte ACTIVATES the season"
    assert _calls_named(land, "end_season"), "fermee ENDS the season (the create gate frees)"
    assert _calls_of_name(land, "_refresh_all_season_posts"), (
        "the saisons pins pick the change up immediately"
    )


def test_the_freeze_bridges_the_roster_onto_the_season_panel() -> None:
    """The prod freeze IS the enrollment's close (2026-12-23): the
    roster the start freezes walks onto the platform's season panel -
    the participants pin reads the enrollment service, never the
    registry, so the bridge the validate door runs rides the PROD
    start too (the tester panel refuses a prod-born tournament, the
    register door lands pending applications only). The live report:
    a prod tournament started and opened its round with the ten
    players while the saisons view read ZERO participants. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the freeze bridge guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    step = _cog_function(tree, "_step_start")
    # the frozen roster is the bridge's own data
    assert _calls_named(step, "engine_live_roster"), (
        "the freeze reads the roster it just enrolled for the bridge"
    )
    # the two stores stay ONE truth: the applications ACCEPT here (the
    # participants pin), and the aoe2 bindings ride the same door
    bridge_calls = _calls_of_name(step, "_bridge_applications")
    assert bridge_calls, "the freeze bridges the roster onto the season panel"
    accepted = [
        keyword
        for call in bridge_calls
        for keyword in call.keywords
        if keyword.arg == "accept"
    ]
    assert accepted and isinstance(accepted[0].value, ast.Constant) and accepted[0].value.value, (
        "the freeze's bridge ACCEPTS - the participants pin, not the pending candidacy"
    )
    assert _calls_of_name(step, "_bridge_bindings"), (
        "the freeze binds the roster's aoe2 accounts (the validate door's pair)"
    )
    # the mirror still lands after the bridge (the pins read the fresh state)
    assert _calls_of_name(step, "_sync_season_with_tournament"), (
        "the freeze still lands the tournament on the saisons view"
    )


def test_the_appointment_boards_once_both_players_sign_it() -> None:
    """The appointment carries the OTHER player's signature (2026-12-23):
    the proposer pins the epoch, the other player signs it through the
    same door (the Discord timestamp renders in each reader's own
    clock), and the planning board reads ONLY the signed pairs. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the signature guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the door reads the standing appointment and carries the other
    # player's signature (the confirm engine call rides the door)
    door = _cog_function(tree, "_table_schedule_handler")
    assert _calls_named(door, "engine_confirm_schedule"), (
        "the schedule door carries the other player's signature"
    )
    door_constants = _string_constants(door)
    assert "confirmed_by" in door_constants, "the door reads the appointment's confirmation"
    assert "pong.table.btn_schedule_confirm" in door_constants, (
        "the door offers the confirmation button"
    )
    # the board filters on the pair: a bare proposal stays OFF
    board = _cog_function(tree, "_planning_body")
    assert "confirmed_by" in _string_constants(board), (
        "the planning board reads only the signed appointments"
    )
    # the intro tells the two validations (the owner's direction)
    intro = _cog_function(tree, "_table_intro")
    assert "pong.table.intro_schedule_confirm" in _string_constants(intro), (
        "the table intro says the appointment boards once both players sign it"
    )


def test_the_planning_board_reads_only_the_signed_appointments() -> None:
    """The board's own filter (2026-12-23): a bare proposal stays OFF
    the planning board, a signed pair boards, a table without a plan
    never boards, and a played match leaves.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    def _table(name: str, channel: str, schedule: dict[str, Any] | None) -> dict[str, Any]:
        return {
            "name": name,
            "channel_id": channel,
            "players": [
                {"discord_id": "11", "display_name": "Alice"},
                {"discord_id": "22", "display_name": "Bob"},
            ],
            "schedule": schedule,
        }

    round_document = {
        "round": 1,
        "tables": [
            _table(
                "R1-T1",
                "101",
                {"at": 2000, "by": "11", "set_at": 90, "confirmed_by": None, "confirmed_at": None},
            ),
            _table(
                "R1-T2",
                "102",
                {"at": 2500, "by": "22", "set_at": 91, "confirmed_by": "11", "confirmed_at": 99},
            ),
            _table("R1-T3", "103", None),
        ],
    }
    body = pong_cog._planning_body(round_document, "en")
    assert "<#102>" in body, "the signed appointment boards"
    assert "<#101>" not in body, "the bare proposal stays off the board"
    assert "<#103>" not in body, "a table without a plan never boards"

    # a played match leaves the board even signed
    round_document["tables"][1]["result"] = {"status": "validated"}
    body = pong_cog._planning_body(round_document, "en")
    assert "<#102>" not in body, "a played match leaves the board"


def test_the_appointments_life_publishes_in_the_salon() -> None:
    """The appointment's every move publishes (2026-12-23 evening):
    the proposal, the signature and the cancel announce themselves in
    the table's salon - the room (and the TAGGED opponent) follows the
    plan instead of meeting a silent ephemeral. A structural guard
    (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the publication guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the proposal's door: the modal publishes the proposal with the
    # other player tagged (the receipt stays ephemeral)
    modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_ScheduleModal"
    )
    submit = _cog_function(modal, "on_submit")
    assert "pong.table.schedule_announced" in _string_constants(submit), (
        "the proposal publishes in the salon"
    )
    assert _calls_of_name(submit, "_other_player_mention"), (
        "the publication tags the table's other player"
    )
    # the signature and the cancel publish their own announcements
    door = _cog_function(tree, "_table_schedule_handler")
    door_constants = _string_constants(door)
    assert "pong.table.schedule_confirmed_announced" in door_constants, (
        "the signature publishes in the salon"
    )
    assert "pong.table.schedule_cancel_announced" in door_constants, (
        "the cancel publishes in the salon"
    )
    # the contest's publication tags the declared admin role (the
    # ping carries the arbitration call)
    contest = _cog_function(tree, "_table_contest_handler")
    assert _calls_of_name(contest, "_staff_role_mention"), (
        "the contest resolves the declared admin role"
    )
    notes = [
        call
        for call in ast.walk(contest)
        if isinstance(call, ast.Call)
        and any(keyword.arg == "admins" for keyword in call.keywords)
    ]
    assert notes, "the contested note carries the admins tag"


def test_the_opponent_mention_reads_the_other_side() -> None:
    """The publication's opponent read (2026-12-23 evening): the
    engine's answer carries the table's players - the helper returns
    the one that is not the proposer, and degrades to empty when the
    payload carries nobody else.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    payload = {
        "players": [
            {"discord_id": "11", "display_name": "Alice"},
            {"discord_id": "22", "display_name": "Bob"},
        ]
    }
    assert pong_cog._other_player_mention(payload, "11") == "<@22>"
    assert pong_cog._other_player_mention(payload, "22") == "<@11>"
    assert pong_cog._other_player_mention({"players": ()}, "11") == ""


def test_the_cast_doors_ride_the_engine_castable_truth() -> None:
    """The cast doors ride the engine's castable truth (the owner's
    2026-12-24 evening directions): every round of the live
    tournament lists behind the intermediate picks - the previous
    ones and the played matches included (the retro-cast), the
    appointment's signatures stay the only gate - and the picked
    appointment still pre-fills the modal's date. The 2026-12-24
    evening follow-up rides the same picks: Discord caps a select at
    twenty-five options, the ROUND pick and the RANGE pick page a
    WIDE tournament so no caster stays locked out. A structural
    guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the cast guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the intermediate picker owns the door's truth: the round pick
    # reads the engine's castable rounds, the picked round narrows
    # the castable read to its own tables (two args - the guild AND
    # the round)
    picker = _cog_function(tree, "_send_cast_table_pick")
    assert _calls_named(picker, "engine_castable_rounds"), (
        "the round pick reads the engine's castable rounds"
    )
    assert "pong.cast.needs_appointment" in _string_constants(picker), (
        "the door answers when no match is scheduled yet"
    )
    picked_round = _cog_function(picker, "_picked_round")
    reads = _calls_named(picked_round, "engine_castable_tables")
    assert reads, "the round pick reads the engine's castable truth"
    assert all(len(call.args) == 2 for call in reads), (
        "the castable read narrows to the picked round"
    )
    # the engine owns the appointment gate - the cog never refilters,
    # a played or closed-round match never skips the door
    for name in ("_send_cast_table_pick", "_send_table_range_pick", "_send_table_select"):
        door = _cog_function(tree, name)
        constants = _string_constants(door)
        assert "confirmed_by" not in constants, (
            "the engine owns the appointment gate - the cog never refilters"
        )
        assert "validated" not in constants, (
            "a played match stays castable - the door never skips the settled tables"
        )
        assert "closed_at" not in constants, (
            "a previous round's match stays castable - no closed-round refusal"
        )

    # both doors ride the picker: the create door and the
    # change-match door share the same intermediate picks
    create = _cog_function(tree, "_cast_create_handler")
    assert _calls_of_name(create, "_send_cast_table_pick"), (
        "the create door rides the intermediate picks"
    )
    assert "pong.cast.no_round" in _string_constants(create), (
        "the door answers when no tournament rides the guild"
    )
    assert "pong.cast.create_hint" in _string_constants(create), (
        "the create door teaches its picks"
    )
    change = _cog_function(tree, "_change_match")
    assert _calls_of_name(change, "_send_cast_table_pick"), (
        "the change-match door rides the same intermediate picks"
    )
    assert "pong.cast.change_choose" in _string_constants(change), (
        "the change-match door keeps its own label"
    )

    # the picked appointment pre-fills the modal's date, the table
    # carries its round (a retro-cast may ride a previous one)
    open_modal = _cog_function(create, "_open_modal")
    defaults = [
        keyword.arg
        for node in ast.walk(open_modal)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
    ]
    assert "default_at" in defaults, "the picked appointment pre-fills the modal"
    modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastModal"
    )
    init = _cog_function(modal, "__init__")
    assert "default_at" in {arg.arg for arg in init.args.args}, (
        "the modal carries the appointment epoch"
    )
    assert "default" in {
        keyword.arg
        for node in ast.walk(init)
        if isinstance(node, ast.Call)
        for keyword in node.keywords
    }, "the when input carries the appointment's default"

    # Discord caps a select at twenty-five options: the round list
    # caps, the range pick pages the wide rounds
    round_options = _cog_function(tree, "_cast_round_options")
    assert any(
        isinstance(node, ast.Slice)
        and isinstance(node.upper, ast.Constant)
        and node.upper.value == 25
        for node in ast.walk(round_options)
    ), "the round picker caps at Discord's twenty-five options"
    range_pick = _cog_function(tree, "_send_table_range_pick")
    assert any(
        isinstance(node, ast.Compare)
        and any(
            isinstance(comp, ast.Constant) and comp.value == 25
            for comp in node.comparators
        )
        for node in ast.walk(range_pick)
    ), "a round of twenty-five tables or fewer skips the range pick"
    range_options = _cog_function(tree, "_cast_range_options")
    assert any(
        isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "range"
        and len(node.args) == 3
        and isinstance(node.args[2], ast.Constant)
        and node.args[2].value == 25
        for node in ast.walk(range_options)
    ), "the range options page the tables by twenty-five"
    picked_range = _cog_function(range_pick, "_picked_range")
    assert [node for node in ast.walk(picked_range) if isinstance(node, ast.Slice)], (
        "the picked range reads its own page of tables"
    )



def test_the_cast_records_address_their_caster_and_retire_with_their_event() -> None:
    """Several casters may cover one match (2026-12-24): the record
    keys on the event AND the caster - the manage doors address the
    caster's own record (the engine calls carry both). The EVENT
    retires its cast, not the match (the owner's 2026-12-24 evening
    direction): the result doors and the round's close never touch
    the records - the sweep rides the reads' clock and the archived
    salon hands its casters the read access. A structural guard
    (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the cast guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the manage pick carries the composite address (event AND caster)
    manage = _cog_function(tree, "_cast_manage_handler")
    composites = [
        node
        for node in ast.walk(manage)
        if isinstance(node, ast.JoinedStr)
        and any(isinstance(value, ast.Constant) and value.value == ":" for value in node.values)
    ]
    assert composites, "the manage pick carries the event AND the caster in its value"

    # the manage doors address the caster's OWN record: the engine
    # calls carry the event AND the caster
    picked = _cog_function(manage, "_picked")
    updates = _calls_named(picked, "engine_update_cast")
    assert updates, "the manage doors must patch the engine's record"
    assert all(len(call.args) == 5 for call in updates), (
        "the update addresses the event AND the caster"
    )
    cancels = _calls_named(picked, "engine_cancel_cast")
    assert cancels, "the cancel door must address the engine's record"
    assert all(len(call.args) == 4 for call in cancels), (
        "the cancel addresses the event AND the caster"
    )
    modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastRescheduleModal"
    )
    reschedule = _cog_function(modal, "on_submit")
    assert all(
        len(call.args) == 5 for call in _calls_named(reschedule, "engine_update_cast")
    ), "the reschedule addresses the event AND the caster"

    # the EVENT retires its cast, not the match (the owner's
    # 2026-12-24 evening direction): no retirement helper exists and
    # the result doors never call one
    assert not [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_retire_table_casts"
    ], "the retirement helper is gone - the event's clock owns the retirement"
    # the sweep rides the reads' clock: every cast list passes now
    for name in ("_refresh_caster_panel", "_cast_manage_handler"):
        reader = _cog_function(tree, name)
        reads = _calls_named(reader, "engine_list_casts")
        assert reads, f"{name} reads the engine's records"
        assert all(len(call.args) == 2 for call in reads), (
            "every cast read passes the clock - the sweep rides it"
        )
    # the archived salon hands its active casters the read access
    archive = _cog_function(tree, "_archive_table_salon")
    assert _calls_named(archive, "engine_list_casts"), (
        "the archival reads the table's casts"
    )
    assert _calls_of_name(archive, "_grant_caster_archive_access"), (
        "the archived salon grants its casters the read access"
    )
    # the retro-cast on an archived salon grants the read too
    cast_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastModal"
    )
    submit = _cog_function(cast_modal, "on_submit")
    assert "salon_archived_at" in _string_constants(submit), (
        "the retro-cast reads the table's archival flag"
    )
    assert _calls_of_name(submit, "_grant_caster_archive_access"), (
        "a cast on an archived salon grants the caster the read access"
    )


def test_the_manage_door_hands_the_clicker_their_own_casts_only() -> None:
    """The manage door's ownership (the owner's 2026-12-25 evening
    direction): a caster could reach another caster's cast through
    the door - any guild administrator passed the caster guard and
    the pick listed EVERY active record. The door now hands the
    clicker their OWN records only (no admin override), and the
    reschedule modal re-checks that the submitter is the record's own
    caster (the defense in depth). A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the ownership guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the door: NO admin override rides the pick - a guild
    # administrator rides the same rule, never the whole board
    manage = _cog_function(tree, "_cast_manage_handler")
    handler = _cog_function(manage, "handler")
    assert not _calls_of_name(handler, "_is_admin"), (
        "the manage door lists the clicker's OWN records - the admin"
        " override is gone (a caster never reaches another's cast)"
    )
    id_reads = [
        call
        for call in ast.walk(handler)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "str"
        and call.args
        and isinstance(call.args[0], ast.Attribute)
        and call.args[0].attr == "id"
    ]
    assert id_reads, "the manage list reads the clicker's own id"

    # the modal: the reschedule re-checks the submitter against the
    # record's own caster before any edit
    modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastRescheduleModal"
    )
    reschedule = _cog_function(modal, "on_submit")
    assert "pong.cast.forbidden" in _string_constants(reschedule), (
        "the reschedule modal refuses a submitter who is not the record's caster"
    )
    ownership = [
        compare
        for compare in ast.walk(reschedule)
        if isinstance(compare, ast.Compare)
        and any(
            isinstance(item, ast.Constant) and item.value == "caster_id"
            for item in ast.walk(compare)
        )
    ]
    assert ownership, "the modal's gate compares the submitter with the record's caster_id"


def test_the_planning_doors_stay_within_the_rounds_window() -> None:
    """The planning horizon (the owner's 2026-12-27 morning
    direction): the schedules held dates years past the tournament's
    own clock - a mistyped year boarded a 2038 ghost on the Discord
    schedule. Every planning door - the appointment proposal, the
    cast creation, the cast reschedule - now refuses a date past the
    live round's deadline plus a fifteen-day delta, BEFORE Discord
    ever hears about it (the event never moves, the 2038 edit never
    lands). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the horizon guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the delta is the round's window plus FIFTEEN days - a module
    # constant, not a magic number buried in a door
    constants = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "_SCHEDULE_HORIZON" for t in node.targets)
    ]
    assert constants, "the horizon is a named constant of the cog"
    values = {item.value for item in ast.walk(constants[0].value) if isinstance(item, ast.Constant)}
    assert 15 in values and 86400 in values, "the delta rides fifteen days, no more"

    # the horizon reads the LIVE round's deadline and degrades open
    # (a malformed document never blocks the players)
    horizon = _cog_function(tree, "_planning_horizon")
    assert _calls_named(horizon, "engine_latest_round"), "the horizon anchors on the live round"
    assert "deadline" in _string_constants(horizon), "the horizon reads the round's deadline"
    assert [
        node for node in ast.walk(horizon) if isinstance(node, ast.Name) and node.id == "_SCHEDULE_HORIZON"
    ], "the horizon adds the fifteen-day delta"

    # every planning door asks the horizon and refuses past it - the
    # compare rides BEFORE the engine call or the Discord event
    schedule_modal = next(
        node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "_ScheduleModal"
    )
    cast_modal = next(
        node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "_CastModal"
    )
    reschedule_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastRescheduleModal"
    )
    for cls, key, after in (
        (schedule_modal, "pong.table.schedule_beyond", "engine_set_schedule"),
        (cast_modal, "pong.cast.beyond_time", "create_scheduled_event"),
        (reschedule_modal, "pong.cast.beyond_time", "edit"),
    ):
        door = _cog_function(cls, "on_submit")
        assert _calls_of_name(door, "_planning_horizon"), f"{cls.name} asks the horizon"
        assert key in _string_constants(door), f"{cls.name} refuses past the horizon in its own words"
        gate = [
            node
            for node in ast.walk(door)
            if isinstance(node, ast.Compare)
            and any(isinstance(side, ast.Name) and side.id == "horizon" for side in (node.left, *node.comparators))
        ]
        assert gate, f"{cls.name} compares the date with the horizon"
        writes = _calls_named(door, after)
        assert writes, f"{cls.name} still writes through {after}"
        assert gate[0].lineno < writes[0].lineno, (
            f"{cls.name} refuses the out-of-window date BEFORE {after} moves anything"
        )


def test_the_preview_projects_the_unplayed_tables_as_placeholders() -> None:
    """The preview's mercy (the owner's 2026-12-27 evening direction):
    an unplayed table no longer blocked the projection with a bare
    refusal - the admin read nothing while the tables stood unplayed.
    The engine now seats the unplayed table's outcome as placeholders
    ("winner R4-T3" and "loser R4-T3") at the very seats the movement
    would give them, the cog renders them in the reader's own
    language, and the REAL opening keeps the typed refusal (a
    placeholder never seats a real round). A structural guard (the
    2ca7c40 precedent).
    """
    root = default_repo_root()
    assert root is not None, "the placeholder guard needs the repo checkout"

    # the engine projects the unplayed tables - the real opening never does
    engine_tree = ast.parse(
        (root / "modules" / "mods" / "pong" / "src" / "pong" / "engine.py").read_text(
            encoding="utf-8"
        )
    )
    preview = _cog_function(engine_tree, "pairing_preview")
    assert _calls_of_name(preview, "project_unplayed_tables"), (
        "the preview seats the unplayed tables' outcomes as placeholders"
    )
    opening = _cog_function(engine_tree, "open_round")
    assert not _calls_of_name(opening, "project_unplayed_tables"), (
        "the real opening never seats a placeholder - RoundIncomplete keeps the door"
    )

    # the cog renders the placeholders in the reader's own words
    cog_tree = ast.parse(
        (root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py").read_text(
            encoding="utf-8"
        )
    )
    body = _cog_function(cog_tree, "_preview_body")
    keys = _string_constants(body)
    assert "pong.engine.preview_placeholder_winner" in keys, (
        "the winner placeholder reads its own line"
    )
    assert "pong.engine.preview_placeholder_loser" in keys, (
        "the loser placeholder reads its own line"
    )
    markers = [
        node
        for node in ast.walk(body)
        if isinstance(node, ast.Constant)
        and node.value == "placeholder"
    ]
    assert len(markers) >= 2, (
        "the body reads the placeholder marker - the seat's name AND the unseeded count stay honest"
    )


def test_the_moved_appointment_hands_its_casts_back() -> None:
    """The moved or dropped appointment hands its casts back (the
    owner's 2026-12-24 evening direction): the schedule doors call
    the warning helper, and the helper deletes each handed-back
    event and DMs each caster - the engine's cancelled records ride
    the payload. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the cast guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the schedule modal (the moved plan) and the cancel door (the
    # dropped plan) both hand the casts back
    modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_ScheduleModal"
    )
    set_flow = _cog_function(modal, "on_submit")
    assert _calls_of_name(set_flow, "_notify_schedule_change_casters"), (
        "the moved plan hands its casts back"
    )
    assert "cancelled_casts" in _string_constants(set_flow), (
        "the warning rides the engine's cancelled records"
    )
    handler = _cog_function(tree, "_table_schedule_handler")
    cancel_flow = _cog_function(handler, "_cancel")
    assert _calls_of_name(cancel_flow, "_notify_schedule_change_casters"), (
        "the dropped plan hands its casts back"
    )
    assert "cancelled_casts" in _string_constants(cancel_flow), (
        "the warning rides the engine's cancelled records"
    )
    for flow in (set_flow, cancel_flow):
        assert _calls_of_name(flow, "_refresh_caster_panel"), (
            "the caster panel follows the handed-back casts"
        )

    # the helper deletes each handed-back event and DMs each caster
    notify = _cog_function(tree, "_notify_schedule_change_casters")
    assert _calls_of_name(notify, "_find_scheduled_event"), (
        "the warning finds each Discord event before its delete"
    )
    deletes = _calls_named(notify, "delete")
    assert deletes, "the warning deletes the handed-back events"
    assert _calls_named(notify, "send"), (
        "the warning DMs each caster"
    )
    keys = {
        node.value
        for node in ast.walk(notify)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.startswith("pong.cast.schedule_")
    }
    assert keys == {"pong.cast.schedule_moved", "pong.cast.schedule_dropped"}, (
        "the moved and the dropped plans carry their own warning keys"
    )


def test_every_table_move_posts_to_the_admin_journal() -> None:
    """The journal-admin salon reads EVERY table move (the owner's
    2026-12-25 direction): before, only the admin commands and the
    settled results left a trace - the declarations, the contests,
    the appointments and the casts moved in silence. Each mutation's
    door now posts its line from the door that owns the mutation
    (the move and its trace never drift apart), the post reads the
    GUILD locale (the tournament's language, D-PONG-040) and carries
    the actor and the UTC stamp. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the journal guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the doors that own a table mutation
    score_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_ScoreModal"
    )
    schedule_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_ScheduleModal"
    )
    cast_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastModal"
    )
    reschedule_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_CastRescheduleModal"
    )
    override_modal = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_OverrideModal"
    )
    contest_door = _cog_function(tree, "_table_contest_handler")
    schedule_door = _cog_function(tree, "_table_schedule_handler")
    validate_door = _cog_function(tree, "_table_validate_handler")
    manage_door = _cog_function(tree, "_cast_manage_handler")
    change_door = _cog_function(tree, "_change_match")

    # every table mutation posts its journal line: the engine call
    # and the post share the door (the lifecycle posts - setup,
    # round, close... - already stood, the table moves join them)
    for name, door in (
        ("engine_submit_result", score_modal),
        ("engine_set_schedule", schedule_modal),
        ("engine_record_cast", cast_modal),
        ("engine_update_cast", reschedule_modal),
        ("engine_update_cast", change_door),
        ("engine_cancel_cast", manage_door),
        ("engine_contest_result", contest_door),
        ("engine_confirm_schedule", schedule_door),
        ("engine_cancel_schedule", schedule_door),
        ("engine_validate_result", validate_door),
        ("engine_override_result", override_modal),
    ):
        assert _calls_named(door, name), f"the {name} call rides its door"
        if door is validate_door:
            # the validated result's publication is shared (the owner's
            # 2026-12-28 evening direction): the validate button AND the
            # agreed declaration land on _publish_validated_table - the
            # journal rides the seam both doors call, the move and its
            # trace stay together
            assert _calls_of_name(door, "_publish_validated_table"), (
                f"{name} rides the shared validated publication (the journal rides it)"
            )
        else:
            assert _calls_of_name(door, "_post_admin_journal"), (
                f"{name} posts its journal line from its own door"
            )

    # each new post names its move: the title key rides the door
    # that owns the mutation, the actor and the stamp follow
    for key, door in (
        ("pong.journal.result_declared", score_modal),
        ("pong.journal.schedule_proposed", schedule_modal),
        ("pong.journal.cast_created", cast_modal),
        ("pong.journal.cast_rescheduled", reschedule_modal),
        ("pong.journal.result_contested", contest_door),
        ("pong.journal.schedule_confirmed", schedule_door),
        ("pong.journal.schedule_cancelled", schedule_door),
        ("pong.journal.cast_retabled", change_door),
        ("pong.journal.cast_cancelled", manage_door),
    ):
        assert key in _string_constants(door), f"{key} names its move"
        assert "pong.journal.by" in _string_constants(door), f"{key} names its actor"
        assert "pong.journal.at" in _string_constants(door), f"{key} stamps the post"
        assert _calls_of_name(door, "stored_guild_locale"), (
            f"{key} renders in the tournament's language"
        )

    # the slot line rides the appointment and the cast posts
    for key, door in (
        ("pong.journal.slot", schedule_modal),
        ("pong.journal.slot", cast_modal),
        ("pong.journal.slot", reschedule_modal),
        ("pong.journal.slot", schedule_door),
    ):
        assert key in _string_constants(door), f"{key} stamps the slot"


def test_the_register_door_journals_the_seat_moves() -> None:
    """The journal reads the seats' own moves (the owner's
    2026-12-27 direction): before, the admin moves and the table
    moves left their trace - a registration and a withdrawal moved
    in silence, and the organizer read the seats off the pins alone.
    The inscription posts from the consent flow's own door, the
    withdrawal from the door that owns the departure, each in the
    tournament's language with the UTC stamp (the 2026-12-25
    precedent: the move and its trace never drift apart). A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the journal guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the inscription: the fresh candidate's seat posts its trace
    # from the consent flow's own door
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    assert _calls_named(finish, "engine_register_candidate"), (
        "the join rides the consent flow's door"
    )
    assert _calls_of_name(finish, "_post_admin_journal"), (
        "the join posts its journal line from its own door"
    )
    assert "pong.journal.registered" in _string_constants(finish), (
        "the join names its move"
    )

    # the withdrawal: the departure posts its trace from the door
    # that owns it
    withdraw_door = _cog_function(tree, "_withdraw_candidate")
    assert _calls_named(withdraw_door, "engine_withdraw_candidate"), (
        "the withdrawal rides its own door"
    )
    assert _calls_of_name(withdraw_door, "_post_admin_journal"), (
        "the withdrawal posts its journal line from its own door"
    )
    assert "pong.journal.withdrawn" in _string_constants(withdraw_door), (
        "the withdrawal names its move"
    )

    # every seat post renders in the tournament's language and
    # carries the UTC stamp
    for door in (finish, withdraw_door):
        assert "pong.journal.at" in _string_constants(door), (
            "the seat post stamps the move"
        )
        assert _calls_of_name(door, "stored_guild_locale"), (
            "the seat post renders in the tournament's language"
        )


def test_the_register_door_hands_the_midrun_exit_to_the_player() -> None:
    """The register door hands the mid-run exit to the player (the owner's
    2026-12-28 direction): before, an ENROLLED player who clicked the
    register button mid-tournament read the "settles with the
    organizer" brush-off - the door owns the exit now. The click asks
    its confirmation (the seat stops at the close of the current
    round), the confirmed departure rides the engine's one door and
    posts its journal trace from the door that owns the move. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the midrun exit guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the register door asks its confirmation on the enrolled seat
    register_door = _cog_function(tree, "_register_handler")
    assert "pong.register.withdraw_ask_running" in _string_constants(register_door), (
        "the midrun click asks before it stops the seat"
    )

    # the confirmed departure rides the engine's one door and posts
    # its own trace (the 2026-12-25 precedent: the move and its
    # trace never drift apart)
    depart = _cog_function(tree, "_depart_enrolled_seat")
    assert _calls_named(depart, "engine_depart_seat"), (
        "the midrun exit rides the engine's one departure door"
    )
    assert _calls_of_name(depart, "_post_admin_journal"), (
        "the midrun exit posts its journal line from its own door"
    )
    assert "pong.journal.departed" in _string_constants(depart), (
        "the midrun exit names its move"
    )
    assert "pong.journal.at" in _string_constants(depart), (
        "the midrun exit stamps the move"
    )
    assert _calls_of_name(depart, "stored_guild_locale"), (
        "the midrun exit renders in the tournament's language"
    )


def test_the_preview_and_round_doors_sweep_the_departed_members() -> None:
    """The Discord-leave sweep rides the projection and the opening (the
    owner's 2026-12-28 direction): a player who leaves the server never
    keeps a seat in silence - both doors sweep the roster FIRST, the
    departed seat stops at the close of the current round, the reply
    names whoever left (the admin reads the pseudo and the tag for
    their own blacklist bookkeeping) and the journal carries the same
    line. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the sweep guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the sweep reads the roster, resolves the guild's members and
    # departs whoever left - one door, the engine's own
    sweep = _cog_function(tree, "_sweep_departed_members")
    assert _calls_named(sweep, "engine_sweep_roster"), (
        "the sweep reads the live seats from the engine"
    )
    assert _calls_named(sweep, "get_member"), (
        "the sweep resolves the Discord members itself (the engine never sees Discord)"
    )
    assert _calls_named(sweep, "engine_depart_seat"), (
        "the sweep rides the engine's one departure door"
    )
    assert _calls_of_name(sweep, "_post_admin_journal"), (
        "the sweep posts its journal line"
    )
    strings = _string_constants(sweep)
    assert "pong.journal.swept" in strings, "the sweep names its move in the journal"
    assert "pong.journal.at" in strings, "the sweep stamps the move"
    assert "pong.engine.swept_line" in strings, "the sweep names the leaver in the reply"

    # both doors sweep FIRST - the ghosts seat on the draw the admin
    # is about to read, not the next one
    preview_door = _cog_function(tree, "_preview_handler")
    assert _calls_of_name(preview_door, "_sweep_departed_members"), (
        "the preview door sweeps before it projects"
    )
    opening_body = _cog_function(tree, "_open_round_body")
    assert _calls_of_name(opening_body, "_sweep_departed_members"), (
        "the opening body sweeps before it opens"
    )


def test_the_player_management_door_forces_the_departure() -> None:
    """The players management door owns the admin's forced moves (the
    owner's 2026-12-28 direction): a "Gestion des joueurs" item on the
    settings panel - the admin picks a seat and confirms, an enrolled
    seat stops at the close of the current round and a candidate's
    registration cancels. The admin guard stays (R6: the engine never
    sees Discord permissions), the confirmation never departs on a
    single click and the journal reads the act with its author. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the manage guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the door: the admin guard, the seat pick and its confirmation
    manage = _cog_function(tree, "_manage_players_handler")
    assert _calls_of_name(manage, "_is_admin"), "the manage door keeps the admin guard"
    assert _calls_of_name(manage, "ConfirmationView"), (
        "the forced departure never lands on a single click"
    )
    assert _calls_of_name(manage, "_force_depart_seat"), (
        "the confirmed pick rides the forced-departure body"
    )
    strings = _string_constants(manage)
    assert "pong.engine.manage_ask" in strings, "the door asks its confirmation"
    assert "pong.engine.manage_confirm" in strings, "the confirmation names its act"
    assert "pong.engine.manage_pick" in strings, "the reply names its door"

    # the forced departure: the engine's one door, its own journal
    # trace with the author and the UTC stamp
    forced = _cog_function(tree, "_force_depart_seat")
    assert _calls_named(forced, "engine_depart_seat"), (
        "the forced departure rides the engine's one departure door"
    )
    assert _calls_of_name(forced, "_post_admin_journal"), (
        "the forced departure posts its journal line"
    )
    forced_strings = _string_constants(forced)
    assert "pong.journal.step_manage" in forced_strings, "the act names its door"
    assert "pong.journal.departed" in forced_strings, "the enrolled seat names its move"
    assert "pong.journal.withdrawn" in forced_strings, "the cancelled candidate names its move"
    assert "pong.journal.at" in forced_strings, "the forced departure stamps the move"
    assert _calls_of_name(forced, "stored_guild_locale"), (
        "the forced departure renders in the tournament's language"
    )

    # the panel declares the door beside the elo refresh (the second
    # row's item) and the registration wires it
    panel = _cog_function(tree, "_settings_panel_view")
    assert "engine_manage" in _string_constants(panel), (
        "the panel declares the players management door"
    )
    assert "pong.settings.btn_manage" in _string_constants(panel), (
        "the panel's door carries its own label"
    )
    assert action_is_wired("panel:mod:pong:settings", "engine_manage"), (
        "the declared action wires its handler"
    )


def test_the_table_intro_pins_on_the_salon() -> None:
    """The table salon's intro PINS (the owner's 2026-12-24 evening
    direction): the salon's discussion grows long, the pinned
    contract stays one tap away. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the intro guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    provisioning = _cog_function(tree, "_provision_table_salons")
    pins = _calls_named(provisioning, "pin")
    assert pins, "the intro must pin on the table's salon"
    assert all(
        any(keyword.arg == "reason" for keyword in call.keywords) for call in pins
    ), "the pin carries its audit reason"


def test_the_bot_commands_salon_reads_for_everyone() -> None:
    """The helper's salon is everyone's front door (the owner's
    2026-12-25 direction): bot-commands was visible only to the
    declared roles - the candidates, the waitlist, the players, the
    casters and the admins - so a newcomer with no role could not even
    find the registration. The declaration is the truth: the access
    matrix pins @everyone to read-only (the write stays admin-only)
    and the Repair channels & roles button re-applies it. A structural
    guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.core.services.mod_registry import load_mod_definitions

    root = default_repo_root()
    assert root is not None, "the access guard needs the repo checkout"
    defs = load_mod_definitions(root / "config", repo_root=root)
    pong = defs.get("pong")
    assert pong is not None, "the access guard needs the pong declaration"
    access = pong.channel_category("bot_commands").access
    assert access.everyone_view is True, (
        "the bot-commands salon is visible to @everyone (the front door"
        " before any role lands)"
    )
    assert access.everyone_post is False, (
        "the bot-commands salon stays read-only for @everyone"
    )
    assert "admin" in access.post, "the write stays admin-only"


def test_the_candidate_may_withdraw_through_the_register_door() -> None:
    """The register door offers the candidate's own exit (2026-12-21):
    a recognized CANDIDATE reads their seat AND the withdrawal - the
    two stores (the engine's roster, the platform's applications)
    leave together, so a re-registration never meets a ghost seat. A
    structural guard (the 2ca7c40 precedent). D-PONG-023 amended
    (2026-12-22, then 2026-12-28): the ENROLLED player rides the same
    withdrawal while the registration window stands; once the
    tournament runs the door owns the exit now - the midrun
    confirmation stops the seat at the close of the current round
    (the arbitration line retired with the owner's mid-tournament
    direction). The 2026-12-28 evening amendment: a mid-run
    registration lands the WAITLIST (a recognized waiting seat reads
    its own stay line) and a DEFERRED departure reads the re-entry
    door - the seat comes back to its exact place on its own click.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the withdraw guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the door: the recognized candidate reads a TWO-answer view (stay
    # or withdraw); the enrolled player rides the same view while the
    # window of registrations stands, once the tournament runs the
    # midrun exit asks its own confirmation (D-PONG-023, amended
    # 2026-12-28 - the seat stops at the close of the current round),
    # and a deferred mid-run departure reads the RE-ENTRY view (the
    # 2026-12-28 evening amendment - the seat returns to its exact
    # place on its own click)
    builder = _cog_function(tree, "_register_handler")
    handler = _cog_function(builder, "handler")
    views = _calls_of_name(handler, "ConfirmationView")
    assert len(views) == 4, (
        "the register door carries the consent view, the candidate's withdraw view, "
        "the midrun exit's confirmation AND the deferred departure's re-entry view"
    )
    handler_keys = _string_constants(handler)
    for key in (
        "pong.register.withdraw_ask",
        "pong.register.withdraw",
        "pong.register.stay",
        "pong.register.withdraw_ask_running",
        "pong.register.reentry_ask",
        "pong.register.reentry_confirm",
        "pong.register.reentry_let_go",
        "pong.register.known_waitlist",
    ):
        assert key in handler_keys, f"the register door carries the {key.split('.')[-1]!r} answer"
    assert _calls_named(handler, "engine_live"), (
        "the enrolled branch reads the live state before its answer"
    )

    # the withdrawal: the engine's seat departs FIRST, then the
    # platform's application rides the SHARED platform seam every
    # departure calls (2026-12-28: the candidate's own click, the
    # midrun exit, the admin's forced one, the Discord-leave sweep) -
    # the pin drops the name, the roles follow
    withdraw = _cog_function(tree, "_withdraw_candidate")
    assert _calls_named(withdraw, "engine_withdraw_candidate"), (
        "the withdrawal departs the engine's candidate seat"
    )
    assert _calls_of_name(withdraw, "_withdraw_platform_side"), (
        "the withdrawal drops the platform's pending application through the shared seam"
    )
    platform = _cog_function(tree, "_withdraw_platform_side")
    assert _calls_named(platform, "withdraw"), (
        "the platform seam withdraws the pending application"
    )
    assert _calls_of_name(platform, "_sync_season_roles"), (
        "the withdrawal drops the candidate/member roles"
    )
    assert _calls_of_name(platform, "_refresh_all_season_posts"), (
        "the pins pick the withdrawal up immediately"
    )
    keys = _string_constants(withdraw)
    for key in ("pong.register.withdrawn", "pong.register.withdraw_enrolled"):
        assert key in keys, f"the withdrawal answers the {key.split('.')[-1]!r} case"


def test_the_newcomer_lands_on_both_stores() -> None:
    """A consenting newcomer lands BOTH stores (2026-12-21): the engine's
    candidate seat AND the platform's pending application - the
    candidats pin shows them the moment they join (the two sides never
    drift apart again). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the newcomer guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    assert _calls_named(finish, "engine_register_candidate"), (
        "a consenting newcomer must join the live tournament as a candidate"
    )
    assert _calls_of_name(finish, "_bridge_applications"), (
        "the fresh candidate must land a pending application on the platform too"
    )
    assert _calls_of_name(finish, "_refresh_all_season_posts"), (
        "the candidats pin picks the newcomer up immediately"
    )


def test_the_test_roster_rides_the_tester_door_alone() -> None:
    """The test roster never lands on a PROD tournament (2026-12-21): the
    🧪 tester door imports the roster, the ⚙️ configure door opens the
    tournament on the players' own registrations alone - and the flag
    rides the wizard's whole chain (the door, the modal, the type view,
    the body). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the roster gate guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the wiring: the tester door carries the flag, the PROD door
    # keeps the default (False - nobody lands uninvited)
    wiring = _cog_function(tree, "register")
    door_calls = _calls_of_name(wiring, "_setup_door_handler")
    assert len(door_calls) == 2, "the tester and the settings panels wire the setup door"
    flagged = {
        index: any(
            keyword.arg == "from_tester"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in call.keywords
        )
        for index, call in enumerate(door_calls)
    }
    assert flagged == {0: True, 1: False}, (
        "the FIRST wired door is the tester (from_tester=True), the prod door follows"
    )

    # the chain: the door's flag rides the opener, the modal, the view
    door = _cog_function(tree, "_setup_door_handler")
    door_handler = _cog_function(door, "handler")
    wizard_calls = _calls_of_name(door_handler, "_open_setup_wizard")
    assert wizard_calls and any(keyword.arg == "from_tester" for keyword in wizard_calls[0].keywords), (
        "the door hands its flag to the wizard's opener"
    )
    modal = _cog_class(tree, "_SetupModal")
    submit = _cog_function(modal, "on_submit")
    view_calls = _calls_of_name(submit, "_SetupTypeView")
    assert view_calls and any(keyword.arg == "from_tester" for keyword in view_calls[0].keywords), (
        "the modal hands the flag to the type view"
    )
    view = _cog_class(tree, "_SetupTypeView")
    create = _cog_function(view, "_create")
    body_calls = _calls_of_name(create, "_setup_body")
    assert body_calls and any(keyword.arg == "import_roster" for keyword in body_calls[0].keywords), (
        "the Create door hands the flag to the body as the roster import"
    )

    # the body: the roster read AND the creation both sit behind the
    # flag - a prod tournament opens on the registrations alone
    body = _cog_function(tree, "_setup_body")
    assert "import_roster" in (
        {arg.arg for arg in body.args.args} | {arg.arg for arg in body.args.kwonlyargs}
    ), "the body carries the import_roster flag"
    roster_calls = _calls_named(body, "engine_roster")
    assert roster_calls, "the tester's body still reads the test roster"
    assert any(
        isinstance(node, ast.If)
        and any(
            isinstance(item, ast.Name) and item.id == "import_roster"
            for item in ast.walk(node.test)
        )
        and _calls_named(node, "engine_roster")
        for node in ast.walk(body)
    ), "the roster read rides the import_roster flag (the prod body reads nobody)"
    setup_calls = _calls_named(body, "engine_setup")
    assert setup_calls and any(
        keyword.arg == "import_roster" for keyword in setup_calls[0].keywords
    ), "the creation carries the flag to the contract's own door"


def test_the_tester_wizard_never_reimports_a_standing_tournament() -> None:
    """The tester wizard never re-imports the test roster on a
    standing tournament (2026-12-21, the evening report): the preview
    drew the registered players AND the ten test seats - a re-click on
    the 🧪 configure door re-imported the whole test roster (a withdrawn
    test seat included) into the live tournament. The import rides a
    FRESH creation alone: the service reads the standing tournament
    BEFORE it ensures one, and the import follows the standing check.
    A structural guard (the 2ca7c40 precedent).
    """
    root = default_repo_root()
    assert root is not None, "the re-import guard needs the repo checkout"
    source = root / "modules" / "mods" / "pong" / "grpc" / "pong" / "service.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    setup = _cog_function(tree, "engine_setup")

    standings = _calls_named(setup, "live_tournament")
    ensures = _calls_named(setup, "ensure_tournament")
    assert standings, "the service reads the standing tournament before it ensures one"
    assert ensures, "the service still ensures the live tournament"
    assert standings[0].lineno < ensures[0].lineno, (
        "the standing read precedes the ensure - the import must know what already stands"
    )
    imports = _calls_named(setup, "import_roster")
    assert imports, "a fresh creation still imports the test roster"
    standing_gates = [
        node
        for node in ast.walk(setup)
        if isinstance(node, ast.If)
        and any(isinstance(item, ast.Name) and item.id == "standing" for item in ast.walk(node.test))
        and any(isinstance(item, ast.Constant) and item.value is None for item in ast.walk(node.test))
    ]
    assert standing_gates, "the standing tournament gates the import"
    assert standing_gates[0].lineno < imports[0].lineno, (
        "the import follows the standing gate - a reconfigure never re-imports"
    )

    # the cog's own body mirrors the rule: the roster read (and the
    # pending applications it bridges) rides a FRESH creation alone
    cog_source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    cog_tree = ast.parse(cog_source.read_text(encoding="utf-8"))
    body = _cog_function(cog_tree, "_setup_body")
    body_reads = [
        node
        for node in ast.walk(body)
        if isinstance(node, ast.If)
        and _calls_named(node, "engine_roster")
        and any(isinstance(item, ast.Name) and item.id == "import_roster" for item in ast.walk(node.test))
        and any(isinstance(item, ast.Name) and item.id == "live" for item in ast.walk(node.test))
        and any(isinstance(item, ast.Constant) and item.value is None for item in ast.walk(node.test))
    ]
    assert body_reads, (
        "the body reads the test roster behind the flag AND the fresh creation "
        "(import_roster and live is None) - a reconfigure bridges nobody"
    )


def test_the_reset_reports_the_cleared_roster() -> None:
    """The reset's enrollment arm clears the roster and says so
    (2026-12-21, the evening report): the Nettoyer used to keep every
    seat standing from the enrollment states (the machine's teardown
    stays closed, #505) - the tournament stays reusable but the roster
    drops with the rest of the test data, and the reply reads the
    cleared outcome, never the silent kept. A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the reset outcome guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "_RESET_OUTCOME_KEYS"
        ):
            mapping = node.value
            assert isinstance(mapping, ast.Dict)
            keys = {
                key.value
                for key in mapping.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            }
            values = {
                value.value
                for value in mapping.values
                if isinstance(value, ast.Constant) and isinstance(value.value, str)
            }
            assert keys == {"none", "deleted", "purged", "cleared"}, (
                "the reset answers the four outcomes - kept is gone, cleared replaces it"
            )
            assert values == {
                "pong.engine.reset_tournament_none",
                "pong.engine.reset_tournament_deleted",
                "pong.engine.reset_tournament_purged",
                "pong.engine.reset_tournament_cleared",
            }, "the cleared outcome carries its own reply key"
            return
    raise AssertionError("the cog never declares _RESET_OUTCOME_KEYS")


def test_the_cleanup_never_touches_a_prod_tournament() -> None:
    """The cleanup only owns TEST tournaments (2026-12-21, the owner's
    incident report): the owner's live cleanup wiped a standing PROD
    tournament whole - the rounds, the seats, the applications. The
    reset now refuses BEFORE a single document moves: the engine gate
    raises ahead of every delete, the door never even opens the
    confirmation, and the typed refusal renders its own key. A
    structural guard (the 2ca7c40 precedent).
    """
    root = default_repo_root()
    assert root is not None, "the cleanup guard needs the repo checkout"

    engine_source = root / "modules" / "mods" / "pong" / "src" / "pong" / "engine.py"
    engine_tree = ast.parse(engine_source.read_text(encoding="utf-8"))
    reset = _cog_function(engine_tree, "reset")
    raises = [
        node for node in ast.walk(reset) if isinstance(node, ast.Raise)
    ]
    typed_refusals = [
        node
        for node in raises
        if any(
            isinstance(item, ast.Name) and item.id == "NotTestTournament"
            for item in ast.walk(node)
        )
    ]
    assert typed_refusals, "the engine's reset raises the typed refusal"
    deletes = _calls_named(reset, "_delete_rounds") + _calls_named(reset, "delete_many")
    assert deletes, "the reset still deletes the test data"
    assert typed_refusals[0].lineno < min(call.lineno for call in deletes), (
        "the refusal precedes every delete - a prod tournament never loses a document"
    )

    cog_source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    cog_tree = ast.parse(cog_source.read_text(encoding="utf-8"))
    reset_builder = _cog_function(cog_tree, "_reset_handler")
    handler = next(
        node
        for node in ast.walk(reset_builder)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "handler"
    )
    on_confirm = next(
        node
        for node in ast.walk(reset_builder)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "on_confirm"
    )
    gates = [
        node
        for node in ast.walk(handler)
        if isinstance(node, ast.If)
        and any(isinstance(item, ast.Name) and item.id == "live" for item in ast.walk(node.test))
        and any(
            isinstance(item, ast.Constant) and item.value == "from_tester"
            for item in ast.walk(node.test)
        )
        and any(isinstance(item, ast.Return) for item in node.body)
    ]
    assert gates, "the door checks the live tournament's origin before anything else"
    confirms = _calls_of_name(handler, "ConfirmationView")
    assert confirms, "the door still builds its confirmation for a test tournament"
    typed_reply = [
        call
        for call in _calls_of_name(handler, "_tr")
        if any(
            isinstance(item, ast.Constant) and item.value == "pong.engine.reset_not_test"
            for item in call.args
        )
    ]
    assert typed_reply, "the refusal renders its own key"
    assert gates[0].lineno < confirms[0].lineno and gates[0].lineno < typed_reply[0].lineno, (
        "the origin gate precedes the confirmation - the door never opens on a prod tournament"
    )
    pong_catches = [
        node
        for node in ast.walk(on_confirm)
        if isinstance(node, ast.ExceptHandler) and node.type is not None
        and (
            (isinstance(node.type, ast.Name) and node.type.id == "PongError")
            or (
                isinstance(node.type, ast.Attribute)
                and node.type.attr == "PongError"
            )
        )
    ]
    assert pong_catches, "the confirm renders the typed refusals' own key (the defense in depth)"


def test_the_test_doors_refuse_a_prod_tournament() -> None:
    """The test doors never touch a PROD-born tournament and the prod
    wizard never touches a TESTER-born one (2026-12-21, the owner's
    incident report): the origin is fixed at birth and no wizard ever
    crosses it - the 🧪 setup and validate doors refuse a prod
    tournament, the ⚙️ setup door refuses a tester-born one. A
    structural guard (the 2ca7c40 precedent).
    """
    root = default_repo_root()
    assert root is not None, "the origin rails guard needs the repo checkout"
    cog_source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    cog_tree = ast.parse(cog_source.read_text(encoding="utf-8"))

    body = _cog_function(cog_tree, "_setup_body")
    origin_gates = [
        node
        for node in ast.walk(body)
        if isinstance(node, ast.If)
        and any(isinstance(item, ast.Name) and item.id == "born_test" for item in ast.walk(node.test))
        and any(
            isinstance(item, ast.Name) and item.id == "import_roster" for item in ast.walk(node.test)
        )
        and any(isinstance(item, ast.Return) for item in node.body)
    ]
    assert len(origin_gates) == 2, "both crossings refuse (🧪 on prod, ⚙️ on tester-born)"
    keys = {
        key
        for node in origin_gates
        for key in (
            item.value
            for item in ast.walk(node)
            if isinstance(item, ast.Constant) and isinstance(item.value, str)
            and item.value.startswith("pong.settings.")
        )
    }
    assert keys == {"pong.settings.prod_refuses_test", "pong.settings.test_refuses_prod"}, (
        "each crossing carries its own refusal key"
    )

    validate = _cog_function(cog_tree, "_step_validate")
    validate_gates = [
        node
        for node in ast.walk(validate)
        if isinstance(node, ast.If)
        and any(
            isinstance(item, ast.Constant) and item.value == "from_tester"
            for item in ast.walk(node.test)
        )
        and any(isinstance(item, ast.Return) for item in node.body)
    ]
    assert validate_gates, "the validate door (a TEST door) checks the origin first"
    engine_validates = _calls_named(validate, "engine_validate")
    assert engine_validates, "the validation still runs for a test tournament"
    assert validate_gates[0].lineno < engine_validates[0].lineno, (
        "the origin gate precedes the validation - the test door never enrolls a prod roster"
    )


def test_the_import_lands_on_a_tester_born_creation_alone() -> None:
    """The test roster rides a TESTER-BORN creation alone (2026-12-21,
    the owner's incident report): the creation carries the wizard's
    own origin, the import follows the origin gate (an import_roster
    request that reaches a prod-born tournament never lands a single
    test seat), and the contract rides the origin flag. A structural
    guard (the 2ca7c40 precedent).
    """
    root = default_repo_root()
    assert root is not None, "the origin rails guard needs the repo checkout"

    service_source = root / "modules" / "mods" / "pong" / "grpc" / "pong" / "service.py"
    service_tree = ast.parse(service_source.read_text(encoding="utf-8"))
    setup = _cog_function(service_tree, "engine_setup")
    ensures = _calls_named(setup, "ensure_tournament")
    assert ensures, "the service still ensures the live tournament"
    ensure_keywords = {keyword.arg for keyword in ensures[0].keywords}
    assert "from_tester" in ensure_keywords, "the creation carries the wizard's origin"
    origin_gates = [
        node
        for node in ast.walk(setup)
        if isinstance(node, ast.If)
        and any(isinstance(item, ast.Name) and item.id == "from_tester" for item in ast.walk(node.test))
        and any(isinstance(item, ast.Return) for item in node.body)
    ]
    assert origin_gates, "a prod-born creation gates the import away"
    imports = _calls_named(setup, "import_roster")
    assert imports, "a tester-born creation still imports the test roster"
    assert origin_gates[0].lineno < imports[0].lineno, (
        "the import follows the origin gate - the roster never lands on a prod-born tournament"
    )

    contract_source = root / "modules" / "mods" / "pong" / "grpc" / "pong" / "contract.py"
    contract_tree = ast.parse(contract_source.read_text(encoding="utf-8"))
    contract_setup = _cog_function(contract_tree, "engine_setup")
    assert any(
        arg.arg == "from_tester" for arg in getattr(contract_setup.args, "kwonlyargs", [])
    ), "the contract carries the from_tester flag"

    cog_source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    cog_tree = ast.parse(cog_source.read_text(encoding="utf-8"))
    body = _cog_function(cog_tree, "_setup_body")
    setup_calls = _calls_named(body, "engine_setup")
    assert setup_calls, "the body still calls the setup"
    body_keywords = {keyword.arg for keyword in setup_calls[0].keywords}
    assert {"from_tester", "import_roster"} <= body_keywords, (
        "the body passes both flags - the creation carries the door's origin"
    )


def test_the_validation_bridges_the_tournaments_own_roster() -> None:
    """The validation bridges the tournament's OWN roster (2026-12-21):
    the just-enrolled participants - the imported test players and the
    door's newcomers alike - never the static test list, so a prod
    validation never writes the test roster onto the platform's pins.
    A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the validation guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    validate = _cog_function(tree, "_step_validate")
    assert _calls_named(validate, "engine_live_roster"), (
        "the validation bridges the live tournament's enrolled roster"
    )
    assert not _calls_named(validate, "engine_roster"), (
        "the static test roster never rides the validation bridge"
    )


def test_the_register_doors_defer_before_their_slow_work() -> None:
    """The register door's slow clicks defer FIRST (2026-12-21): the
    withdrawal and the newcomer's landing both write BOTH stores before
    their answer - Discord's 3-second rule (and the platform's
    dead-letter) ate the confirmation until the click deferred and the
    answer rode the followup edit, the edit that rewrites the question
    (view=None - the button cannot ride a second click). A structural
    guard (the 6c2e218 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the register defer guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    for name, work in (("on_withdraw", "_withdraw_candidate"), ("_finish", "register_player")):
        step = _cog_function(builder, name)
        defers = _calls_named(step, "defer")
        assert defers, f"{name} acknowledges the click before its slow work"
        work_calls = _calls_of_name(step, work) or _calls_named(step, work)
        assert work_calls, f"{name} still runs its slow work ({work})"
        assert defers[0].lineno < work_calls[0].lineno, (
            f"{name} defers BEFORE the slow work (the 3-second rule)"
        )
        edits = _calls_named(step, "edit_message")
        assert [
            call
            for call in edits
            if isinstance(call.func.value, ast.Attribute) and call.func.value.attr == "followup"
        ], f"{name} rewrites the question through the followup edit"
        assert not [
            call
            for call in edits
            if isinstance(call.func.value, ast.Attribute) and call.func.value.attr == "response"
        ], f"{name} never answers a slow path through the raw response"


def test_the_elo_refresh_reads_the_phase_roster() -> None:
    """The elo refresh runs DURING the registrations (2026-12-21): the
    fetch list follows the phase - the CANDIDATES while the tournament
    enrolls, the enrolled participants once it runs. The enrolled-only
    read answered "create a tournament first" through the WHOLE
    enrollment (the owner's live report). A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the phase roster guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    door = _cog_function(tree, "_update_elo_handler")
    handler = _cog_function(door, "handler")
    assert _calls_named(handler, "engine_phase_roster"), (
        "the refresh fetches the phase's own roster (the candidates while enrolling)"
    )
    assert not _calls_named(handler, "engine_live_roster"), (
        "the enrolled-only read never rides the refresh door again"
    )


def test_the_refresh_resolves_the_linked_account() -> None:
    """The elo refresh follows the Discord account's OWN linked aoe2
    account (2026-12-21, the evening report): a seat that predates the
    register door's binding resolution read "Aramatu 0 (max 0)" while
    the linked account held the real level - the refresh resolves the
    platform binding for every bare seat (the same seam the door uses)
    and the rating pair carries the relic id to the seat. A structural
    guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the linked account guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    door = _cog_function(tree, "_update_elo_handler")
    handler = _cog_function(door, "handler")
    assert _calls_of_name(handler, "_bound_aoe2_profile"), (
        "the refresh resolves the linked aoe2 account for a bare seat"
    )
    pairs = [
        node
        for node in ast.walk(handler)
        if isinstance(node, ast.Dict)
        and any(isinstance(key, ast.Constant) and key.value == "profile_id" for key in node.keys)
        and any(isinstance(key, ast.Constant) and key.value == "discord_id" for key in node.keys)
    ]
    assert pairs, "the rating pair carries the resolved relic id to the seat"


def test_the_recognized_candidate_relands_their_application() -> None:
    """The register door heals the recognized candidate's platform
    application (2026-12-21): a CANDIDATE seat that predates the
    newcomer bridge (or lost its application to a withdrawal) re-lands
    its pending application at the door - the candidates pin and the
    preview read the same truth. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the recognized bridge guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    bridges = _calls_of_name(builder, "_bridge_applications")
    assert len(bridges) == 2, (
        "the door bridges BOTH stores for the newcomer AND the recognized candidate"
    )
    assert any(call.lineno < finish.lineno for call in bridges), (
        "the recognized candidate's bridge rides the recognition branch, before the consent flow"
    )
    assert len(_calls_of_name(builder, "_refresh_all_season_posts")) == 2, (
        "both bridges refresh the season pins on the spot"
    )


def test_the_newcomer_seat_carries_the_bound_profile() -> None:
    """The newcomer's platform binding seeds the engine seat
    (2026-12-21): a relic id bound in a previous season rides the
    registration, so the enrollment's own elo refresh fetches their
    live level instead of leaving the seat at 0. The binding is read
    at the DOOR (the evening refactoring, module-level helper - the
    same read guards the entrance). A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the bound profile guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    binder = _cog_function(tree, "_bound_aoe2_profile")
    assert _calls_named(binder, "list_bindings"), (
        "the player's platform binding is read at the door"
    )
    assert "aoe2" in _string_constants(binder), (
        "the seat requires the tournament's own game account (aoe2)"
    )
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    register_calls = _calls_named(finish, "engine_register_candidate")
    assert register_calls and any(
        keyword.arg == "profile" for keyword in register_calls[0].keywords
    ), "the registration carries the bound profile to the engine seat"


def test_the_registration_requires_the_bound_aoe2_profile() -> None:
    """The register door refuses the unbound player (2026-12-21, the
    evening direction): no seat without the tournament's own game
    account - an unbound player reads unknown to the elo refresh
    forever, so the door answers BEFORE the consent question (no
    consent stored for a seat that cannot land) with the honest line
    that points at the profile flow. A structural guard (the 2ca7c40
    precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the account guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    binds = _calls_of_name(builder, "_bound_aoe2_profile")
    assert binds, "the door resolves the player's aoe2 binding before any seat"
    refusals = [
        call
        for call in _calls_of_name(builder, "_tr")
        if call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == "pong.register.needs_profile"
    ]
    assert refusals, "the door refuses the player without a linked aoe2 profile"
    assert refusals[0].lineno > binds[0].lineno, (
        "the refusal follows the binding read (checked and empty)"
    )
    assert refusals[0].lineno < finish.lineno, (
        "the refusal rides BEFORE the consent flow - no consent stored for a seat that cannot land"
    )


def test_the_helper_teaches_the_linked_profile_step() -> None:
    """The helper's flow starts with the profile step (2026-12-21, the
    evening direction): the registration requires the aoe2 account
    linked first, so the pinned helper teaches the profile flow BEFORE
    the register step - the newcomer reads the requirement before they
    hit the door's refusal. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the helper profile guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    body = _cog_function(tree, "_refresh_helper")
    keys = [
        call.args[0].value
        for call in _calls_of_name(body, "_tr")
        if call.args and isinstance(call.args[0], ast.Constant)
    ]
    assert "pong.helper.flow_profile" in keys, (
        "the helper teaches the linked-profile step"
    )
    assert keys.index("pong.helper.flow_profile") < keys.index("pong.helper.flow_register"), (
        "the profile step comes before the register step"
    )


def test_the_settings_panel_titles_with_the_live_tournament() -> None:
    """The settings panel titles with the live tournament's OWN name
    (2026-12-21): a rename through the wizard reads on the pinned
    panel right away - the title never renders the empty constant the
    live report read. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the settings title guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    body = _cog_function(tree, "_settings_body")
    titles = [
        call
        for call in _calls_of_name(body, "_tr")
        if call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == "pong.settings.title"
    ]
    assert titles, "the settings panel renders the title key"
    tournament = [keyword for keyword in titles[0].keywords if keyword.arg == "tournament"]
    assert tournament and not isinstance(tournament[0].value, ast.Constant), (
        "the title carries the live tournament's name, never a bare constant"
    )


def test_the_renderer_never_receives_its_own_parameter_names() -> None:
    """The i18n seam's own parameters are never placeholder names (the
    2026-12-20 live crash): ``_tr(key, locale, **kwargs)`` renders the
    value's ``{name}`` placeholders from kwargs, so a placeholder named
    ``locale`` (or ``key``) collides with the seam's own parameter and
    the whole setup answer dies on a TypeError AFTER the engine already
    ran. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the renderer guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    offenders = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        function = call.func
        name = function.id if isinstance(function, ast.Name) else (
            function.attr if isinstance(function, ast.Attribute) else None
        )
        if name != "_tr":
            continue
        keywords = {keyword.arg for keyword in call.keywords}
        collision = keywords & {"key", "locale"}
        if collision:
            offenders.append((call.lineno, sorted(collision)))
    assert not offenders, (
        f"a _tr call passes the renderer's own parameter name as a "
        f"placeholder value: {offenders} - rename the placeholder"
    )


def test_the_helper_explains_the_candidate_seat() -> None:
    """The bot-commands helper (2026-12-19): the candidate/participant
    distinction is explained where the players read it - the flow
    section answers what a candidate seat is, what a participant is,
    and that the organizer's validation enrolls EVERY candidate at
    once (no selection). The registrations' close rides the same
    board, gated on the enrollment state. A structural guard
    (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the helper guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    helper = _cog_function(tree, "_refresh_helper")
    helper_constants = _string_constants(helper)
    for constant in (
        "pong.helper.flow_candidates_head",
        "pong.helper.flow_candidate",
        "pong.helper.flow_participant",
        "pong.helper.flow_selection",
        "pong.helper.reg_deadline",
        "registration_ends_at",
        "enrolling",
    ):
        assert constant in helper_constants, f"the helper board carries the {constant!r} line"

    tester = _cog_function(tree, "_refresh_tester_panel")
    tester_constants = _string_constants(tester)
    for constant in (
        "pong.tester.reg_ends",
        "registration_ends_at",
        "enrolling",
    ):
        assert constant in tester_constants, f"the tester panel carries the {constant!r} line"


def test_the_preview_names_its_unseeded_seats() -> None:
    """The projection never displays a bare (0) (the 2026-12-22
    report): a candidate registered after the last refresh holds no
    level, and the bare zero read like a real level while both
    players' linked accounts carried the live elo - the seat's line
    names the missing refresh, the footer counts the seats to seed
    before the opening.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the unseeded preview guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    body = _cog_function(tree, "_preview_body")
    assert _cog_function(body, "_elo_note") is not None, (
        "the projection renders each seat's level through the unseeded-aware note"
    )
    constants = _string_constants(body)
    assert "pong.engine.preview_unseeded" in constants, (
        "an unseeded seat says so instead of a bare (0)"
    )
    assert "pong.engine.preview_unseeded_hint" in constants, (
        "the preview counts the seats to seed before the opening"
    )
    assert not any(
        "current_elo" in ast.dump(node)
        for node in ast.walk(body)
        if isinstance(node, ast.JoinedStr)
    ), "no f-string renders the seat level outside the unseeded-aware note"


def test_the_validation_names_the_deleted_accounts() -> None:
    """The validate step surfaces the seats whose linked account left
    the player's bindings (the monkey-test report, 2026-12-22): the
    seat keeps the relic id the door resolved, the adoption bridge
    re-binds it at the validation - the organizer sees the line.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the deleted-accounts guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    validate = _cog_function(tree, "_step_validate")
    assert _calls_of_name(validate, "_unbound_seat_names"), (
        "the validate step names the seats whose linked account left the bindings"
    )
    assert "pong.engine.validate_unbound" in _string_constants(validate), (
        "the validate reply carries the deleted-accounts line"
    )
    helper = _cog_function(tree, "_unbound_seat_names")
    assert "registration_service" in _string_constants(helper), (
        "the helper reads the live bindings through the registration seam"
    )


def test_the_midrun_registration_lands_the_waitlist_seat() -> None:
    """A mid-run registration lands the WAITLIST (the owner's
    2026-12-28 evening direction): the platform's registry holds no
    mid-run entry door, so the consenting newcomer waits on the mod's
    own store - the door answers its own line, badges the DECLARED
    waitlist role (the platform cannot badge a late seat) and journals
    the waiting seat from the door that owns it; the platform's
    application bridge stays a CANDIDATE matter (the waiting seat
    never rides it). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the waitlist guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    # the waitlist role sync: the DECLARED pong_waitlist role follows
    # the seat's waiting state (best-effort, never the engine's answer)
    helper = _cog_function(tree, "_sync_waitlist_role")
    helper_keys = {key for key in _string_constants(helper) if isinstance(key, str)}
    assert "pong_waitlist" in helper_keys and "pong" in helper_keys, (
        "the waitlist role rides the declared logical key, never a display-name match"
    )
    assert not any(key.startswith("Pong ") or key.startswith("🔖") for key in helper_keys), (
        "the waitlist role never matches a display name"
    )
    assert _calls_named(helper, "resolve_role_id"), "the helper resolves the declared role"
    assert _calls_named(helper, "assign_platform_role"), "the waiting seat gains the role"
    assert _calls_named(helper, "remove_platform_role"), "the seated/departed seat drops it"

    # the consenting newcomer mid-run: the waitlist answer, the role
    # and the journal ride the door's own finish (the platform bridge
    # never sees a waiting seat)
    builder = _cog_function(tree, "_register_handler")
    finish = _cog_function(builder, "_finish")
    keys = _string_constants(finish)
    assert "pong.register.waitlisted" in keys, "the midrun join answers its waitlist line"
    assert "pong.journal.waitlisted" in keys, "the waiting seat journals its arrival"
    assert _calls_of_name(finish, "_sync_waitlist_role"), (
        "the waiting seat badges the declared waitlist role"
    )
    assert _calls_of_name(finish, "_post_admin_journal"), "the waiting seat posts its trace"
    # the waitlist branch never bridges the platform: the bridge rides
    # the CANDIDATE branch alone (the waiting seat never lands a
    # pending application)
    branches = [
        node
        for node in ast.walk(finish)
        if isinstance(node, ast.If)
        and any(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == "_bridge_applications"
            for call in ast.walk(node)
        )
    ]
    assert branches, "the candidate branch still bridges the platform"
    for branch in branches:
        assert "pong.register.candidate" in _string_constants(branch), (
            "the platform bridge rides the candidate branch alone, never the waitlist's"
        )


def test_the_departing_seat_reads_the_reentry_door() -> None:
    """A deferred mid-run departure returns on its own click (the owner's
    2026-12-28 evening direction): the departure's pending record holds
    until the round's pairing walks, and the register door offers the
    player their seat back - the re-entry cancels the departure, the
    seat keeps its exact place, the played round result counts, the
    member role follows and the journal reads the return from the
    door that owns it. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the re-entry guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    builder = _cog_function(tree, "_register_handler")
    handler = _cog_function(builder, "handler")
    reenter = _cog_function(handler, "on_reenter")
    assert _calls_named(reenter, "engine_register_candidate"), (
        "the re-entry rides the engine's own registration door (the pending clears there)"
    )
    keys = _string_constants(reenter)
    assert "pong.register.reentered" in keys, "the return answers its own line"
    assert "pong.register.departing" in keys, "the let-go answer names the holding exit"
    assert "pong.journal.readmitted" in keys, "the return journals its move"
    assert "pong.journal.at" in keys, "the return stamps the move"
    assert _calls_of_name(reenter, "_sync_season_roles"), (
        "the returning seat regains the member role"
    )
    assert _calls_of_name(reenter, "_post_admin_journal"), "the return posts its own trace"
    let_go = _cog_function(handler, "on_let_go")
    assert "pong.register.departing" in _string_constants(let_go), (
        "the let-go answer holds the departure"
    )


def test_the_withdrawal_and_the_manage_door_release_the_waitlist_seat() -> None:
    """The waitlist seat leaves on its own click too (the owner's
    2026-12-28 evening direction): the waiting entry lives on the mod's
    own store - the withdrawal answers its own line and drops the
    declared waitlist role (the platform never held the entry, so no
    application rides out), and the admin's forced departure answers
    its own done line for the waiting seat. A structural guard (the
    2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the waitlist exit guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    withdraw = _cog_function(tree, "_withdraw_candidate")
    keys = _string_constants(withdraw)
    assert "pong.register.withdrawn_waitlist" in keys, (
        "the waitlist withdrawal answers its own line"
    )
    assert _calls_of_name(withdraw, "_sync_waitlist_role"), (
        "the waitlist withdrawal drops the declared role"
    )

    forced = _cog_function(tree, "_force_depart_seat")
    forced_keys = _string_constants(forced)
    assert "pong.engine.manage_done_waitlist" in forced_keys, (
        "the forced waitlist departure answers its own done line"
    )
    assert _calls_of_name(forced, "_sync_waitlist_role"), (
        "the forced waitlist departure drops the declared role"
    )

    sweep = _cog_function(tree, "_sweep_departed_members")
    assert _calls_of_name(sweep, "_sync_waitlist_role"), (
        "the Discord-leave sweep drops the departed waitlist role too"
    )


def test_the_preview_names_the_late_waitlist() -> None:
    """The preview carries the mid-tournament waitlist (the owner's
    2026-12-28 evening direction): the projection seats the pairs and
    the replacements, and the players still WAITING on the mod's store
    read their own line under the rotation's waitlist - the organizer
    sees who waits and what the next round will do with them. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the preview waitlist guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    body = _cog_function(tree, "_preview_body")
    keys = _string_constants(body)
    assert "pong.engine.preview_waitlist" in keys, "the rotation's waitlist keeps its line"
    assert "pong.engine.preview_late" in keys, (
        "the mid-tournament waitlist carries its own line under it"
    )
    assert "late" in _string_constants(body), "the body reads the payload's late entries"


def test_the_opening_reads_the_fresh_admissions() -> None:
    """The opening journals the waitlist's effective entries (the owner's
    2026-12-28 evening direction): the pairing that seats the waiting
    pairs flips them to ADMITTED on the store - the opening reads the
    fresh admissions, swaps the declared waitlist role for the member
    one and journals each entry from the door that owns the seating.
    A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the admission guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    body = _cog_function(tree, "_open_round_body")
    assert _calls_named(body, "engine_phase_roster"), (
        "the opening reads the freshly admitted late seats off the phase roster"
    )
    assert _calls_of_name(body, "_sync_waitlist_role"), (
        "the admitted seat drops its declared waitlist role"
    )
    assert _calls_of_name(body, "_sync_season_roles"), (
        "the admitted seat gains the member role"
    )
    keys = _string_constants(body)
    assert "pong.journal.admitted" in keys, "the entry journals its effective admission"
    assert "pong.journal.at" in keys, "the admission stamps the move"
    assert _calls_of_name(body, "_post_admin_journal"), "the admission posts its own trace"


def test_the_fresh_admission_lands_the_platforms_players_list() -> None:
    """The seated waitlist pair joins the participants list (the owner's
    2026-12-31 report): the mid-tournament waitlist never rode the
    platform's registry (it freezes at the start), so the players' list
    stayed frozen for the whole tournament - the register door's bridge
    worked at the candidate moment, the validate and start bridges at
    the roster moments, and the admission at the pairing bridged
    NOTHING (only the roles synced). The opening now bridges every
    freshly admitted seat onto the platform as an ACCEPTED application
    and refreshes the season posts once for the batch. A structural
    guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the admission bridge guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    body = _cog_function(tree, "_open_round_body")
    assert _calls_of_name(body, "_bridge_applications"), (
        "the opening bridges the freshly admitted seats onto the platform"
    )
    bridges = [
        node
        for node in ast.walk(body)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_bridge_applications"
    ]
    assert any(
        any(
            keyword.arg == "accept" and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in call.keywords
        )
        for call in bridges
    ), "the admitted seat bridges as an ACCEPTED application (a participant)"
    keys = _string_constants(body)
    assert "display_name" in keys, (
        "the bridge carries the seat's own name (the whole entry, not the bare id)"
    )
    assert _calls_of_name(body, "_refresh_all_season_posts"), (
        "the players' list refreshes with the admission batch"
    )


def test_the_manage_door_reenters_the_departed_seat() -> None:
    """The player management door re-enters a mistaken departure (the owner's
    2026-12-28 evening arbitration): the select lists the DEPARTED seats too
    (the deferred ones read departing, the gone ones departed) and their
    confirmation re-enters on the engine's own registration seam - the
    exact seat when the round never walked, the waitlist anchored at the
    seed it left with otherwise - without the player's own click. The
    /logs stream names the ACTOR on both doors (the morning report: the
    departure read no admin). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the re-entry manage guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    builder = _cog_function(tree, "_manage_players_handler")
    handler = _cog_function(builder, "handler")
    assert _calls_named(handler, "engine_manage_roster"), (
        "the manage door reads the whole seat map (the departed seats ride it too)"
    )
    picked = _cog_function(handler, "_picked")
    picked_keys = _string_constants(picked)
    assert "departing" in picked_keys and "departed" in picked_keys, (
        "the departed seats ride the same select as the live ones"
    )
    assert "pong.engine.manage_reentry_ask" in picked_keys, (
        "the departed pick asks its own re-entry question"
    )
    assert _calls_of_name(picked, "_force_reenter_seat"), (
        "the departed confirmation rides the forced re-entry door"
    )

    reentry = _cog_function(tree, "_force_reenter_seat")
    assert _calls_named(reentry, "engine_register_candidate"), (
        "the re-entry rides the engine's own registration seam (the pending clears there)"
    )
    reentry_keys = _string_constants(reentry)
    assert "pong.engine.manage_done_reentered" in reentry_keys, (
        "the exact return answers its own done line"
    )
    assert "pong.engine.manage_done_returned" in reentry_keys, (
        "the waitlist return answers its own done line"
    )
    assert "pong.journal.readmitted" in reentry_keys, "the exact return journals its move"
    assert "pong.journal.reentry_waitlist" in reentry_keys, (
        "the waitlist return journals its own move"
    )
    assert "pong.journal.by" in reentry_keys, "the re-entry names the acting admin"
    assert "PONG MANAGE: admin %s reentered seat %s (%s) on guild %s" in reentry_keys, (
        "the /logs stream names the actor on the re-entry"
    )
    assert _calls_of_name(reentry, "_sync_waitlist_role"), (
        "the roles follow the outcome (the badge or the member seat)"
    )

    forced = _cog_function(tree, "_force_depart_seat")
    assert "PONG MANAGE: admin %s departed seat %s (%s) on guild %s" in _string_constants(forced), (
        "the /logs stream names the actor on the forced departure"
    )


def test_the_refit_replaces_the_unfilled_ghosts() -> None:
    """The pairing refits the unfilled ghosts away (the owner's 2026-12-28
    arbitration): a departed seat nobody replaces never keeps a table
    half-empty - the ghosts the waitlist could not fill leave the chain
    and the REAL seats re-pair into whole tables (an odd count keeps the
    bottom ghost as the parity seat). The pure rule rides pairing.py and
    the engine calls it at BOTH pairing doors, the opening and the
    projection. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    assert source.is_file(), "the refit guard needs the repo checkout"
    root = source.parents[5]
    pairing_tree = ast.parse(
        (root / "modules" / "mods" / "pong" / "src" / "pong" / "pairing.py")
        .read_text(encoding="utf-8")
    )
    refit = _cog_function(pairing_tree, "refit_unfilled_ghosts")
    assert refit is not None, "the pure refit rule rides pairing.py"

    engine_tree = ast.parse(
        (root / "modules" / "mods" / "pong" / "src" / "pong" / "engine.py")
        .read_text(encoding="utf-8")
    )
    imports = {
        alias.name
        for node in ast.walk(engine_tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if node.module and node.module.endswith("pairing")
    }
    assert "refit_unfilled_ghosts" in imports, "the engine imports the refit rule"
    calls = _calls_of_name(engine_tree, "refit_unfilled_ghosts")
    assert len(calls) == 2, "the refit rides BOTH pairing doors (the opening, the preview)"
    for call in calls:
        scope = next(
            node
            for node in ast.walk(engine_tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and call in set(ast.walk(node))
        )
        assert _calls_of_name(scope, "admit_waiting_pairs"), (
            "the refit rides the pairing block that admits the pairs (the ghosts fill first)"
        )


def test_the_matching_declaration_publishes_the_validation() -> None:
    """The other player's SAME score IS their validation (the owner's
    2026-12-28 evening direction): the engine answers the ``agreed``
    flag and the modal's landing rides the validated result's own
    publication - the salon reads the validated trio, the salon
    archives, the boards refresh and the journal follows - never a
    second declaration waiting for the opponent's validation. A
    structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the agreed-declaration guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    modal = next(
        node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "_ScoreModal"
    )
    on_submit = _cog_function(modal, "on_submit")
    agreed_reads = [
        call
        for call in ast.walk(on_submit)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "get"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "payload"
        and call.args
        and isinstance(call.args[0], ast.Constant)
        and call.args[0].value == "agreed"
    ]
    assert agreed_reads, "the modal must read the engine's agreed flag before publishing"
    branch = next(
        node
        for node in ast.walk(on_submit)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Call)
        and any(call is node.test for call in agreed_reads)
    )
    branch_keys = _string_constants(branch)
    assert "pong.table.declared_agrees" in branch_keys, (
        "the agreed receipt explains itself: the score joined the standing declaration"
    )
    assert _calls_of_name(branch, "_publish_validated_table"), (
        "the agreed declaration lands on the validated result's own publication"
    )

    publisher = _cog_function(tree, "_publish_validated_table")
    publisher_keys = _string_constants(publisher)
    assert "pong.table.validated" in publisher_keys, "the salon reads the validated line"
    assert "pong.table.validated_by" in publisher_keys, "the salon names the validator"
    assert "pong.table.validated_note" in publisher_keys, "the salon states the season record"
    assert "pong.journal.result_title" in publisher_keys, "the journal follows the validation"
    assert _calls_of_name(publisher, "_post_admin_journal"), (
        "the shared publication carries the journal line (the move and its trace stay together)"
    )
    assert _calls_of_name(publisher, "_archive_table_salon"), "the salon archives at once"
    assert _calls_of_name(publisher, "_refresh_caster_panel"), "the caster board refreshes"
    assert _calls_of_name(publisher, "_refresh_planning"), "the planning board refreshes"

    # the validate button lands on the SAME publication: one landing
    # for both doors, the shared seam keeps the feet together
    validate = _cog_function(_cog_function(tree, "_table_validate_handler"), "handler")
    assert _calls_of_name(validate, "_publish_validated_table"), (
        "the validate button rides the shared validated publication"
    )


def test_the_setup_hook_starts_the_retention_sweeper_inside_the_loop() -> None:
    """The retention sweeper starts from setup_hook, never register (2026-12-31).

    register() runs at bot BUILD time (create_bot, before bot.run()
    creates the event loop): a tasks.loop started there sits on a dead
    loop and never turns - the archived salons never swept themselves
    (the owner's 2026-12-31 report). The platform calls setup_hook
    from its own setup_hook, inside the RUNNING loop, so the sweeper
    starts there instead. A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the sweeper guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    hook = _cog_function(tree, "setup_hook")
    starts = _calls_of_name(hook, "_start_salon_sweeper")
    assert starts, (
        "the setup hook starts the retention sweeper (the one hook the "
        "platform runs inside the running event loop)"
    )
    assert isinstance(starts[0].args[0], ast.Name) and starts[0].args[0].id == "bot", (
        "the sweeper rides the hook's own bot"
    )
    assert isinstance(starts[0].args[1], ast.Name) and starts[0].args[1].id == "_SERVICE", (
        "the sweeper rides the service register() holds on the module"
    )
    register_fn = _cog_function(tree, "register")
    assert not _calls_of_name(register_fn, "_start_salon_sweeper"), (
        "the build-time start was the dead-loop bug: register runs before "
        "bot.run() creates the event loop, the sweeper never turned"
    )
    assert _calls_of_name(register_fn, "_sweep_handler"), (
        "the archives door still wires its handler at registration"
    )
    closer = _cog_function(tree, "close")
    assert _calls_named(closer, "cancel"), (
        "the close hook still cancels the sweeper (the lifecycle stays whole)"
    )


def test_the_archives_door_hands_the_two_hands() -> None:
    """The archives door opens a management menu, not the bare purge (the
    owner's 2026-12-31 split): the button stays one, the actions two. The
    expired cleanup rides the retention's own pass (force=False, the
    hourly sweeper's very call - only what the declared window already
    condemned goes, safe to click whenever), the purge keeps the
    confirmed whole-category sweep (force=True, the second look the
    owner asked for). A structural guard (the 2ca7c40 precedent).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the archives door guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    builder = _cog_function(tree, "_sweep_handler")
    handler = _cog_function(builder, "handler")
    assert _calls_of_name(handler, "_is_admin"), "the management menu keeps the admin guard"
    sweeps = [
        node
        for node in ast.walk(builder)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_sweep_archived_salons"
    ]
    forces = [
        keyword.value.value
        for call in sweeps
        for keyword in call.keywords
        if keyword.arg == "force" and isinstance(keyword.value, ast.Constant)
    ]
    assert len(forces) == 2 and forces.count(False) == 1 and forces.count(True) == 1, (
        "the two hands split the sweep: the expired cleanup rides the "
        "retention's own pass, the purge alone forces the whole category"
    )
    assert _calls_of_name(builder, "ConfirmationView"), (
        "the purge keeps its confirmation view (the destructive second look)"
    )
    keys = _string_constants(builder)
    for key in (
        "pong.engine.sweep_menu",
        "pong.settings.btn_sweep_due",
        "pong.settings.btn_sweep_purge",
        "pong.engine.sweep_due_done",
        "pong.engine.sweep_due_none",
        "pong.engine.sweep_confirm",
        "pong.journal.step_sweep_due",
        "pong.journal.step_sweep",
    ):
        assert key in keys, "the archives door reads its own line: " + key
    assert _calls_of_name(builder, "_refresh_settings_panel"), (
        "the expired cleanup refreshes the pinned settings panel"
    )
    assert _calls_of_name(builder, "_refresh_tester_panel"), (
        "the expired cleanup refreshes the pinned tester panel"
    )


def test_the_expired_cleanup_rides_the_retentions_own_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The expired cleanup answers the admin's click (2026-12-31): the menu
    holds two hands, the broom runs the retention's own pass on demand -
    force=False, only the expired salons go - and the answer counts them,
    journals the move and refreshes the pinned panels.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    swept: list[dict[str, Any]] = []
    journals: list[Any] = []

    async def _declared(bot: Any, guild_id: str, service: Any, key: str, default: str) -> str:
        return "7"

    async def _sweep(bot: Any, service: Any, guild: Any, *, now: int, force: bool) -> int:
        swept.append({"force": force})
        return 2

    async def _journal(bot: Any, guild_id: str, lines: Any) -> None:
        journals.append(lines)

    async def _quiet(bot: Any, guild_id: str, service: Any) -> None:
        return None

    monkeypatch.setattr(cogs, "_declared_setting", _declared)
    monkeypatch.setattr(cogs, "_sweep_archived_salons", _sweep)
    monkeypatch.setattr(cogs, "_post_admin_journal", _journal)
    monkeypatch.setattr(cogs, "_refresh_settings_panel", _quiet)
    monkeypatch.setattr(cogs, "_refresh_tester_panel", _quiet)

    class _Reply:
        def __init__(self) -> None:
            self.sent: list[str] = []
            self.views: list[Any] = []
            self.edited: list[str] = []

        async def send_message(self, content: str, **rest: Any) -> None:
            self.sent.append(content)
            self.views.append(rest.get("view"))

        async def defer(self, **_: Any) -> None:
            pass

        async def edit_message(self, message_id: Any, content: str = "", **_: Any) -> None:
            self.edited.append(content)

    reply = _Reply()
    interaction = SimpleNamespace(
        guild=SimpleNamespace(preferred_locale=None, id=99),
        user=SimpleNamespace(id=4243, guild_permissions=SimpleNamespace(administrator=True)),
        client=None,
        locale="en",
        response=reply,
        followup=reply,
    )
    handler = cogs._sweep_handler(None, None)
    asyncio.run(handler(interaction))
    assert len(reply.sent) == 1, "the door opens the menu on the admin's click"
    assert "retention" in reply.sent[0], "the menu states the declared window"
    view = reply.views[0]
    assert view is not None and len(view.children) == 2, "the menu hands the two actions"
    labels = [str(child.label) for child in view.children]
    assert "expired" in labels[0].lower(), "the first hand cleans the expired salons"
    assert "purge" in labels[1].lower(), "the second hand guards the whole-category purge"

    click = SimpleNamespace(
        guild=interaction.guild,
        user=SimpleNamespace(id=4243),
        client=None,
        locale="en",
        response=_Reply(),
        followup=reply,
        message=SimpleNamespace(id=77),
    )
    asyncio.run(view.children[0].callback(click))
    assert swept, "the broom click runs the sweep"
    assert swept[0]["force"] is False, (
        "the expired cleanup rides the retention's own pass, never the forced one"
    )
    assert reply.edited and "2" in reply.edited[0], (
        "the answer counts the swept salons"
    )
    assert journals, "the expired cleanup journals its move"
    assert "expired salons cleanup" in str(journals[0]), (
        "the journal names the expired cleanup's own step"
    )


def test_the_archives_door_denies_a_plain_member(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain member reads the denial and sweeps nothing (2026-12-31): the
    management menu keeps the engine's admin guard - the click answers the
    admin-only line and no salon ever goes.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    swept: list[dict[str, Any]] = []

    async def _sweep(bot: Any, service: Any, guild: Any, *, now: int, force: bool) -> int:
        swept.append({"force": force})
        return 0

    monkeypatch.setattr(cogs, "_sweep_archived_salons", _sweep)

    class _Response:
        def __init__(self) -> None:
            self.sent: list[str] = []

        def is_done(self) -> bool:
            return False

        async def send_message(self, content: str, **_: Any) -> None:
            self.sent.append(content)

        async def defer(self, **_: Any) -> None:
            pass

    class _Followup:
        def __init__(self) -> None:
            self.sent: list[str] = []

        async def send(self, content: str, **_: Any) -> None:
            self.sent.append(content)

    response = _Response()
    followup = _Followup()
    interaction = SimpleNamespace(
        guild=SimpleNamespace(preferred_locale=None),
        user=SimpleNamespace(
            id=4243,
            guild_permissions=SimpleNamespace(administrator=False, manage_guild=False),
        ),
        client=None,
        locale="en",
        response=response,
        followup=followup,
    )
    handler = cogs._sweep_handler(None, None)
    asyncio.run(handler(interaction))
    assert not swept, "a refused click sweeps nothing"
    assert len(response.sent) == 1, "the denial answers the click"
    assert "admin" in response.sent[0].lower(), (
        "the denial reads the engine's own admin line"
    )
    assert not followup.sent, "no counted reply for a refused click"


class _RoundReply:
    """The round doors' fused reply stub (the 2027-01-01 behavioral seam)."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.views: list[Any] = []
        self.edited: list[str] = []

    async def send_message(self, content: str, **rest: Any) -> None:
        self.sent.append(content)
        self.views.append(rest.get("view"))

    async def defer(self, **_: Any) -> None:
        pass

    async def edit_message(self, message_id: Any, content: str = "", **_: Any) -> None:
        self.edited.append(content)


def _round_manage_service(
    overview: list[dict[str, Any]], closes: list[dict[str, Any]]
) -> Any:
    """A stubbed grpc service for the round management door (behavioral)."""

    async def _live(guild_id: str) -> dict[str, Any]:
        return {"_id": "tournament:99:live", "state": "running"}

    async def _rounds_overview(guild_id: str) -> list[dict[str, Any]]:
        return overview

    async def _close_round(
        guild_id: str, admin_id: str, now: int, round_index: int | None = None
    ) -> dict[str, Any]:
        closes.append({"round_index": round_index, "admin": admin_id})
        return {"round": int(round_index or 0), "tables": [], "tournament_locale": "en"}

    return SimpleNamespace(
        engine_live=_live,
        engine_rounds_overview=_rounds_overview,
        engine_close_round=_close_round,
    )


def _after_settled_service(
    closes: list[dict[str, Any]],
    round_state: dict[str, Any] | None,
    latest: dict[str, Any] | None,
    opened: list[dict[str, Any]],
) -> Any:
    """A stubbed grpc service for the settled table's own tail (behavioral)."""

    async def _round_state(guild_id: str, round_id: str) -> dict[str, Any] | None:
        return round_state

    async def _close_round(
        guild_id: str, admin_id: str, now: int, round_index: int | None = None
    ) -> dict[str, Any]:
        closes.append({"round_index": round_index, "admin": admin_id})
        return {"round": int(round_index or 0), "tables": [], "tournament_locale": "en"}

    async def _latest_round(guild_id: str) -> dict[str, Any] | None:
        return latest

    async def _live(guild_id: str) -> dict[str, Any]:
        return {"_id": "tournament:99:live", "state": "running"}

    async def _open_round(
        guild_id: str,
        tournament_id: str,
        now: int,
        move_policy: str | None = None,
        deadline: int | None = None,
    ) -> dict[str, Any]:
        opened.append({"tournament_id": tournament_id, "now": now})
        return {
            "_id": "tournament:99:round:4",
            "round": 4,
            "tournament_locale": "en",
            "tables": [
                {"index": 1, "name": "R4-T2", "channel_id": "", "players": []},
                {"index": 2, "name": "R4-T3", "channel_id": "777", "players": []},
            ],
            "pending": [],
            "waitlist": [],
        }

    async def _record_channels(
        guild_id: str, round_id: str, mapping: dict[str, str]
    ) -> dict[str, Any]:
        return {
            "_id": round_id,
            "round": 4,
            "tournament_locale": "en",
            "tables": [],
            "pending": [],
            "waitlist": [],
        }

    return SimpleNamespace(
        engine_round_state=_round_state,
        engine_close_round=_close_round,
        engine_latest_round=_latest_round,
        engine_live=_live,
        engine_open_round=_open_round,
        engine_record_channels=_record_channels,
    )


def test_the_round_manage_door_reads_the_engine_not_the_latest_round() -> None:
    """The merged round management door (2027-01-01) reads the OVERVIEW.

    The owner's incident: a round opened while the previous one never
    closed - the recap never posted, the old close door could only
    read the LATEST round. A structural guard: the selector reads
    ``engine_rounds_overview`` (every standing round with its own
    state), the picked round's close carries the round's own index,
    the pursued wave rides the shared body, and the old doors'
    latest-only read never comes back.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs as pong_cog

    source = Path(pong_cog.__file__ or "")
    if not source.is_file():
        root = default_repo_root()
        assert root is not None, "the round manage guard needs the repo checkout"
        source = root / "modules" / "mods" / "pong" / "cogs" / "pong" / "__init__.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))

    builder = _cog_function(tree, "_round_manage_handler")
    assert _calls_named(builder, "engine_rounds_overview"), (
        "the selector reads the engine's own overview, never the latest round alone"
    )
    keys = _string_constants(builder)
    for key in (
        "pong.engine.round_manage_title",
        "pong.engine.round_manage_pick",
        "pong.engine.round_manage_new",
        "pong.engine.round_manage_option",
    ):
        assert key in keys, "the selector reads its own line: " + key
    actions = _cog_function(tree, "_send_round_manage_actions")
    assert _calls_of_name(actions, "ConfirmationView"), "the close keeps its confirmation"
    assert _calls_of_name(actions, "_finalize_round"), (
        "the manual close lands on the shared finalize feet (the recap, the archives)"
    )
    close_calls = _calls_named(actions, "engine_close_round")
    assert close_calls, "the close calls the engine's door"
    assert any(
        keyword.arg == "round_index" for call in close_calls for keyword in call.keywords
    ), "the close names the PICKED round, not the latest"
    action_keys = _string_constants(actions)
    for key in (
        "pong.engine.round_manage_pursue",
        "pong.engine.round_manage_close",
        "pong.engine.round_manage_line",
        "pong.engine.close_confirm",
        "pong.engine.close_done",
        "pong.engine.round_waved",
        "pong.engine.round_waved_none",
        "pong.journal.step_wave",
    ):
        assert key in action_keys, "the picked round's hands read their line: " + key
    tail = _cog_function(tree, "_after_table_settled")
    assert _calls_of_name(tail, "_finalize_round"), "the auto-close lands on the same feet"
    assert _calls_named(tail, "engine_close_round"), "the round closes itself"
    publish = _cog_function(tree, "_publish_validated_table")
    assert _calls_of_name(publish, "_after_table_settled"), (
        "the validate/agreed landing rides the settled tail"
    )
    finalize = _cog_function(tree, "_finalize_round")
    assert _calls_of_name(finalize, "_post_round_recap"), (
        "the shared finalize posts the recap (the orphan incident never returns)"
    )
    wave = _cog_function(tree, "_wave_round_body")
    wave_keys = {
        keyword.arg
        for call in _calls_of_name(wave, "_provision_table_salons")
        for keyword in call.keywords
    }
    assert "skip_provisioned" in wave_keys, "the wave never re-pins a seated table"
    assert not _calls_of_name(wave, "_announce_round"), (
        "the wave never re-announces: the round's own announcement stands"
    )


def test_the_round_manage_selector_offers_every_standing_round(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The selector lists every round still standing, each with its own state.

    The 2027-01-01 incident: the orphan round 2 stayed open while round
    3 played. The selector reads the overview (latest first) and keeps
    the CLOSED rounds out; the new round rides as its own option. The
    picked standing round answers with its own hands: a PARTIAL round
    (pending tables) carries the pursue wave beside the close, a
    complete one carries the close alone - and the close opens the
    confirmation view that names the picked round.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    finalized: list[Any] = []
    journals: list[Any] = []

    async def _finalize(bot: Any, service: Any, guild: Any, closed: Any, locale: str) -> int:
        finalized.append(closed)
        return 0

    async def _journal(bot: Any, guild_id: str, lines: Any) -> None:
        journals.append(lines)

    monkeypatch.setattr(cogs, "_finalize_round", _finalize)
    monkeypatch.setattr(cogs, "_post_admin_journal", _journal)

    overview = [
        {
            "round": 1,
            "round_id": "r1",
            "tournament_id": "t",
            "closed_at": 500,
            "complete": True,
            "tables": [{"name": "R1-T1", "settled": True}],
            "pending": [],
            "waitlist": 0,
        },
        {
            "round": 2,
            "round_id": "r2",
            "tournament_id": "t",
            "closed_at": 0,
            "complete": True,
            "tables": [{"name": "R2-T1", "settled": True}],
            "pending": [],
            "waitlist": 0,
        },
        {
            "round": 3,
            "round_id": "r3",
            "tournament_id": "t",
            "closed_at": 0,
            "complete": False,
            "tables": [{"name": "R3-T1", "settled": False}],
            "pending": [{"name": "R3-T2", "feeders": ["R2-T3"]}],
            "waitlist": 0,
        },
    ]
    closes: list[dict[str, Any]] = []
    service = _round_manage_service(overview, closes)
    reply = _RoundReply()
    interaction = SimpleNamespace(
        guild=SimpleNamespace(preferred_locale=None, id=99),
        user=SimpleNamespace(id=4243, guild_permissions=SimpleNamespace(administrator=True)),
        client=None,
        locale="en",
        response=reply,
        followup=reply,
    )
    handler = cogs._round_manage_handler(None, service)
    asyncio.run(handler(interaction))
    assert len(reply.sent) == 1, "the door opens the selector on the admin's click"
    select = reply.views[0].children[0]
    values = [str(option.value) for option in select.options]
    assert values == ["round:3", "round:2", "new"], (
        "the standing rounds read latest first, the closed round stays out, "
        "the new round rides as its own option"
    )

    # the COMPLETE round carries the close hand alone (the picked value
    # rides the select's own slot: discord.py's values property has no
    # setter, the dispatch owns the write)
    select._values = ["round:2"]
    complete_pick = SimpleNamespace(
        guild=interaction.guild,
        user=interaction.user,
        client=None,
        locale="en",
        response=_RoundReply(),
    )
    asyncio.run(select.callback(complete_pick))
    complete_actions = complete_pick.response.views[0]
    assert len(complete_actions.children) == 1, (
        "a complete round carries the close hand alone"
    )
    close_labels = [str(child.label) for child in complete_actions.children]
    assert "close" in close_labels[0].lower(), "the hand names the close"

    # the PARTIAL round carries the pursue wave beside the close
    select._values = ["round:3"]
    partial_pick = SimpleNamespace(
        guild=interaction.guild,
        user=interaction.user,
        client=None,
        locale="en",
        response=_RoundReply(),
    )
    asyncio.run(select.callback(partial_pick))
    partial_actions = partial_pick.response.views[0]
    assert len(partial_actions.children) == 2, (
        "a partial round carries the pursue wave beside the close"
    )
    partial_labels = [str(child.label) for child in partial_actions.children]
    assert "pursue" in partial_labels[0].lower(), "the first hand pursues the opening"
    assert "close" in partial_labels[1].lower(), "the second hand guards the close"
    assert "3" in partial_pick.response.sent[0], (
        "the picked round's line names its own round"
    )

    # the close hand opens the confirmation that names the picked round
    close_click = SimpleNamespace(
        guild=interaction.guild,
        user=interaction.user,
        client=None,
        locale="en",
        response=_RoundReply(),
        message=SimpleNamespace(id=55),
    )
    asyncio.run(partial_actions.children[1].callback(close_click))
    assert len(close_click.response.sent) == 1, "the close asks its confirmation"
    assert "3" in close_click.response.sent[0], "the confirmation names the picked round"
    confirmation = close_click.response.views[0]
    assert type(confirmation).__name__ == "ConfirmationView", (
        "the close rides the confirmation view (the destructive second look)"
    )
    assert not closes and not finalized, "nothing closes before the confirmation"


def test_the_completed_round_closes_itself_and_journals_the_bot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The settled table's own tail closes the round BY ITSELF (2027-01-01).

    The orphan-recap incident never returns: a round whose every table
    carries a validated result closes on the validation's own landing -
    the engine's close names the round's index, the shared finalize
    posts the recap and archives the salons, and the journal names the
    bot (the auto-close's own step). The wave stays quiet: the latest
    round holds no pending table here.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    closes: list[dict[str, Any]] = []
    finalized: list[Any] = []
    journals: list[Any] = []

    async def _finalize(bot: Any, service: Any, guild: Any, closed: Any, locale: str) -> int:
        finalized.append(closed)
        return 0

    async def _journal(bot: Any, guild_id: str, lines: Any) -> None:
        journals.append(lines)

    monkeypatch.setattr(cogs, "_finalize_round", _finalize)
    monkeypatch.setattr(cogs, "_post_admin_journal", _journal)

    complete_round = {
        "_id": "tournament:99:round:3",
        "round": 3,
        "closed_at": 0,
        "tournament_locale": "en",
        "tables": [
            {"name": "R3-T1", "result": {"status": "validated"}},
            {"name": "R3-T2", "result": {"status": "validated"}},
        ],
    }
    service = _after_settled_service(closes, complete_round, None, [])
    payload = {"round": 3, "round_id": "tournament:99:round:3", "table": "R3-T2"}
    guild = SimpleNamespace(id=99)
    asyncio.run(cogs._after_table_settled(None, service, guild, payload, "en"))
    assert closes == [{"round_index": 3, "admin": "auto"}], (
        "the round closes itself, naming its own index"
    )
    assert finalized and int(finalized[0].get("round") or 0) == 3, (
        "the auto-close lands on the shared finalize feet (the recap, the archives)"
    )
    assert journals and any("auto-closed" in str(lines).lower() for lines in journals), (
        "the journal names the auto-close's own step"
    )


def test_the_settled_feeder_seats_the_next_tables_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The settled table's own tail waves the progressive round (2027-01-01).

    The feeders that settled seat the next tables BY THEMSELVES: the
    wave provisions only the fresh seats (``skip_provisioned`` - the
    seated tables keep their salon and their pinned intro), records
    the channels, refreshes the boards and journals its move. Nothing
    re-announces: the round's own announcement stands.
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    closes: list[dict[str, Any]] = []
    opened: list[dict[str, Any]] = []
    journals: list[Any] = []
    provisions: list[dict[str, Any]] = []

    async def _provision(
        bot: Any,
        service: Any,
        guild: Any,
        round_document: Any,
        locale: str,
        *,
        skip_provisioned: bool = False,
    ) -> tuple[dict[str, str], int]:
        provisions.append({"skip_provisioned": skip_provisioned})
        return {"R4-T2": "555"}, 0

    async def _journal(bot: Any, guild_id: str, lines: Any) -> None:
        journals.append(lines)

    async def _quiet(bot: Any, guild_id: str, service: Any) -> None:
        return None

    async def _quiet_tutorial(bot: Any, guild_id: str) -> None:
        return None

    monkeypatch.setattr(cogs, "_provision_table_salons", _provision)
    monkeypatch.setattr(cogs, "_post_admin_journal", _journal)
    monkeypatch.setattr(cogs, "_refresh_planning", _quiet)
    monkeypatch.setattr(cogs, "_refresh_settings_panel", _quiet)
    monkeypatch.setattr(cogs, "_refresh_tester_panel", _quiet)
    monkeypatch.setattr(cogs, "_refresh_helper", _quiet)
    monkeypatch.setattr(cogs, "_refresh_caster_panel", _quiet)
    monkeypatch.setattr(cogs, "_refresh_tutorial", _quiet_tutorial)

    incomplete_round = {
        "_id": "tournament:99:round:3",
        "round": 3,
        "closed_at": 0,
        "tournament_locale": "en",
        "tables": [
            {"name": "R3-T1", "result": {"status": "validated"}},
            {"name": "R3-T2", "result": {}},
        ],
    }
    latest = {
        "_id": "tournament:99:round:4",
        "round": 4,
        "closed_at": 0,
        "pending": [{"position": 1, "name": "R4-T2", "feeders": ["R3-T2"]}],
    }
    service = _after_settled_service(closes, incomplete_round, latest, opened)
    payload = {"round": 3, "round_id": "tournament:99:round:3", "table": "R3-T1"}
    guild = SimpleNamespace(id=99)
    asyncio.run(cogs._after_table_settled(None, service, guild, payload, "en"))
    assert not closes, "an incomplete round never closes itself"
    assert opened, "the wave rides the standing round's own opening"
    assert provisions and provisions[0]["skip_provisioned"] is True, (
        "the wave provisions only the fresh seats (the seated tables keep their salon)"
    )
    assert journals and any("wave" in str(lines).lower() for lines in journals), (
        "the journal names the wave's own step"
    )
