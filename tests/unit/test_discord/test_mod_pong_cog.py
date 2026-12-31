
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
    # (the label follows the live answer), the round lifecycle, the
    # purge, the probes
    assert action_is_wired("panel:mod:pong:settings", "engine_setup")
    assert action_is_wired("panel:mod:pong:settings", "engine_round")
    assert action_is_wired("panel:mod:pong:settings", "engine_close")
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
            "engine_round",
            "engine_close",
            "engine_start",
            "engine_sweep",
        ]
        assert len(_view_buttons("panel:mod:pong:settings")) == 5, (
            "the DECLARED settings panel rides ONE action row (the declared views' "
            "cap, platform #506); the configure door and the elo refresh ride the "
            "dynamic view only, the handbook rides the configure wizard's field"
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


def test_the_settings_panel_hides_the_round_button_while_a_round_runs() -> None:
    """The panel's ROUND door disappears while the current round still runs.

    The owner's 2026-12-15 direction: no second opening by mistake -
    the refresh renders the panel WITHOUT the round button while the
    round is open and unsettled (the engine's RoundIncomplete door
    guards the race anyway); the button returns once the round closes
    or every table settles. The owner's 2026-12-20 reconfigure
    direction, amended 2026-12-28: the panel carries EIGHT doors -
    the configure door first (it never hides), the draw preview
    SECOND (the look before the opening click), the players
    management door last (the second row's own close, the 2026-12-28
    mid-tournament departures).
    """
    load_mod_package("pong", default_repo_root())
    from botforge.mods.pong import cogs

    full = cogs._settings_panel_view("en", include_round=True)
    assert len(full.children) == 8, "the idle panel carries its eight doors (two rows)"
    running = cogs._settings_panel_view("en", include_round=False)
    assert len(running.children) == 7, "the running round leaves no opening door"
    # the doors read by their ACTIONS, never their labels: the test
    # environment renders the mod's catalog empty, so a label-based
    # order check compares empty strings (the round 27 lesson - the
    # vacuous guard). The round door hides, the six other doors stay
    # in order - the configure door first, the preview BEFORE the
    # round (2026-12-20), the elo door last (the second row)
    full_actions = [_door_action(child) for child in full.children]
    slim_actions = [_door_action(child) for child in running.children]
    assert full_actions[0] == "engine_setup", "the configure door rides the panel first"
    assert full_actions.index("engine_preview") < full_actions.index("engine_round"), (
        "the draw preview rides before the round's opening door"
    )
    assert full_actions[-1] == "engine_manage", (
        "the players management door closes the second row (2026-12-28)"
    )
    assert full_actions[-2] == "engine_update_elo", "the elo refresh keeps its second-row seat"
    assert slim_actions == [action for action in full_actions if action != "engine_round"], (
        "the hidden door is the round's, the seven other doors stay in order"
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

    assert not swept and not journals, "the broom and the journal wait for the click"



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
