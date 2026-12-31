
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
    # eight sites, its own helper refresh landing the tutorial too
    assert len(helper_calls) == 8, (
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

