"""The repair plan's guards (owner 2026-11-27).

No autoheal (owner: "si on a cassé des trucs, on clique sur réparer"):
the repair button opens a MODAL, the admin picks the perimeter - the
roles to recreate, the channels to repair, the forums to refresh, the
provider data to update. The mod and the game repairs ride the same
runner; the scope decides the options, the plan decides the run.
"""

from __future__ import annotations

import asyncio
from typing import Any

import discord
import pytest

import botforge.discord.admin_tree as tree


class _Bot:
    """A stand-in client: no wiring, every service a Mock-free stub."""

    def __init__(self, *, mods: tuple[str, ...] = ()) -> None:
        self.mods = mods
        self.guilds: list[Any] = []


def test_the_repair_sections_offer_forums_and_data_only() -> None:
    """The game repair's plan (owner 2026-11-30: the ROLES and the
    CHANNELS carry NO select - a select caps at 25, they are the
    repair's base plan): the forums carry the scope's forum channels
    plus the heavy matchs pass (UNselected - owner: "trop lourd"), the
    data select rides the bot admins only."""
    bot = _Bot()

    async def _tr(key: str, **kwargs: Any) -> str:
        return f"[{key}]"

    specs = [
        type(
            "Spec",
            (),
            {
                "scope": "games/aoe2",
                "category_key": "ui.games.aoe2.name",
                "channels": (
                    type("Decl", (), {"key": "general", "kind": "text", "label_key": "k1", "access": "readonly"})(),
                    type("Decl", (), {"key": "civs", "kind": "forum", "label_key": "k2", "access": "readonly"})(),
                    type("Decl", (), {"key": "joueurs", "kind": "forum", "label_key": "k3", "access": "readonly"})(),
                ),
            },
        )()
    ]
    monkey = pytest.MonkeyPatch()
    monkey.setattr(tree, "_scope_specs_of", lambda scope: specs)
    try:
        sections = asyncio.run(tree._repair_sections(bot, "games/aoe2", True, _tr))
    finally:
        monkey.undo()
    assert "roles" not in sections and "channels" not in sections, (
        "the roles and the channels carry NO select (owner 2026-11-30)"
    )
    forums = {o["value"]: o for o in sections["forums"]}
    assert forums["civs"]["selected"], "the entity forums heal by default"
    assert forums["joueurs"]["selected"], "the players' posts are checked by default"
    assert not forums["__matchs__"]["selected"], "the heavy matchs pass stays UNselected"
    assert [o["value"] for o in sections["data"]] == ["civs", "maps"]
    assert not any(o["selected"] for o in sections["data"]), "the data refresh is a CHOICE"

    plain = asyncio.run(tree._repair_sections(bot, "games/aoe2", False, _tr))
    assert "data" not in plain, "the provider data rides the BOT ADMINS only"


def test_the_mod_repair_runs_its_base_plan_with_no_picks() -> None:
    """The mod repair rides the SAME runner (owner: "le repair d'un
    mod et d'un jeu doit fonctionner de manière identique") - and a
    mod has NOTHING to pick: the base plan (channels + roles) IS the
    repair, no select opens."""
    bot = _Bot(mods=("kingdom",))
    bot.registry = type("Registry", (), {"enabled": lambda self: ["kingdom"]})()

    async def _tr(key: str, **kwargs: Any) -> str:
        return f"[{key}]"

    monkey = pytest.MonkeyPatch()
    monkey.setattr(
        tree,
        "_scope_specs_of",
        lambda scope: [
            type(
                "Spec",
                (),
                {
                    "scope": "mods/kingdom",
                    "category_key": "cat",
                    "channels": (
                        type("Decl", (), {"key": "c", "kind": "text", "label_key": "k", "access": "readonly"})(),
                    ),
                },
            )()
        ],
    )
    try:
        sections = asyncio.run(tree._repair_sections(bot, "mods/kingdom", False, _tr))
    finally:
        monkey.undo()
    assert sections == {}, "a mod repair has no picks - the base plan runs"
    monkey2 = pytest.MonkeyPatch()
    monkey2.setattr(
        tree,
        "_scope_specs_of",
        lambda scope: [type("Spec", (), {"scope": "mods/kingdom"})()],
    )
    try:
        plan = tree._base_plan(bot, "mods/kingdom")
    finally:
        monkey2.undo()
    assert plan["roles"] == ["mod:kingdom"], "the mod's roles recreate"
    assert plan["channels"] == ["mods/kingdom"]


def test_the_repair_modal_wraps_every_select_in_a_label() -> None:
    """A bare select inside a modal is silently rejected by the API -
    every select rides its Label wrapper (the modal constraint)."""
    sections = {
        "forums": [{"value": "civs", "label": "Civs", "selected": True}],
        "data": [{"value": "civs", "label": "Civs data", "selected": False}],
    }
    texts = {"title": "Repair", "label:forums": "Forums", "label:data": "Data"}
    modal = tree.RepairModal("games/aoe2", sections, texts)
    labels = [c for c in modal.children if isinstance(c, discord.ui.Label)]
    assert len(labels) == 2, "every select rides its Label wrapper"
    for label in labels:
        assert isinstance(label.component, discord.ui.Select)


def test_the_repair_runner_executes_the_chosen_plan_only() -> None:
    """The plan decides the run: the chosen sections run, the rest
    never fires - nothing heals silently (owner 2026-11-27)."""
    calls: dict[str, Any] = {}

    async def _fake_recreate_roles(bot: Any, guild_id: str, values: list[str]) -> int:
        calls["roles"] = list(values)
        return 2

    async def _fake_refresh(bot: Any, kinds: list[str]) -> list[str]:
        calls["data"] = list(kinds)
        return ["civs"]

    async def _fake_repair_players(bot: Any, guild_id: str, full: bool) -> dict[str, int]:
        calls["players"] = full
        return {"posts": 3, "cards": 5}

    async def _fake_syncs(guild_id: str, bot: Any, scope: str) -> int:
        calls["syncs"] = scope
        return 4

    def _say(key: str, **values: Any) -> str:
        return f"[{key}]"

    def _translate(key: str, locale: str) -> str:
        return f"[{key}]"

    _say.translate = _translate  # type: ignore[attr-defined]

    bot = _Bot()
    monkey = pytest.MonkeyPatch()
    monkey.setattr(tree, "_recreate_scope_roles", _fake_recreate_roles)
    monkey.setattr(tree, "_refresh_game_data", _fake_refresh)
    monkey.setattr(tree, "_ensure_scope_pins", _fake_ensure(0))
    monkey.setattr(tree, "_ensure_scope_roles", _fake_ensure(0))
    monkey.setattr(tree, "_scope_specs_of", lambda scope: [])
    monkey.setattr("botforge.discord.live_activity.repair_players_forum", _fake_repair_players)
    monkey.setattr("botforge.discord.scope_surfaces.run_scope_syncs", _fake_syncs)
    try:
        _answer, report = asyncio.run(
            tree.run_scope_repair(
                bot,
                "42",
                "games/aoe2",
                {"data": ["civs"], "roles": ["admin"], "forums": ["civs", "joueurs", "__matchs__"]},
                say=_say,
            )
        )
    finally:
        monkey.undo()
    assert calls["data"] == ["civs"]
    assert calls["roles"] == ["admin"]
    assert calls["players"] is True, "the matchs pass rides the HEAVY arm"
    assert calls.get("syncs") == "games/aoe2"
    # the plan's steps SPEAK - the display strings ride the report
    displays = [getattr(step, "display", step) for step in report.steps]
    assert any("repair_data_done" in str(d) for d in displays)
    assert any("repair_roles_done" in str(d) for d in displays)
    assert any("repair_matchs_done" in str(d) for d in displays)


def _fake_ensure(count: int) -> Any:
    async def _ensure(bot: Any, guild_id: str, scope: str) -> int:
        return count

    return _ensure


def test_the_dm_admin_sync_buttons_are_gone() -> None:
    """The DM sync moved into the aoe2 repair (owner 2026-11-27) - the
    buttons and the section are deleted, a stale wire degrades to the
    language section."""
    import botforge.discord.admin_dm_panel as panel

    assert not hasattr(panel, "ContentRefreshButton"), "the civs sync button is gone"
    assert not hasattr(panel, "MapsSyncButton"), "the maps sync button is gone"
    assert not hasattr(panel, "_open_sync"), "the sync sub-view is gone"
    assert "sync-aoe2" not in panel.DmOpenButton.SECTIONS, "the DM menu lost the sync section"


def test_the_dm_sync_stats_button_opens_a_label_wrapped_game_modal() -> None:
    """The DM admin's player-stats sync (owner 2026-12-01, generalized):
    the panel carries the GENERIC sync button (scope "all" - every
    player, every server) - it opens a modal whose games select rides
    a Label (the modal constraint: a bare select is silently
    rejected), required with a min of ONE game."""
    import discord

    from botforge.discord.sync_stats import SyncScope, SyncStatsButton, SyncStatsModal

    # the wire: the DM panel rides the ALL scope
    button = SyncStatsButton("Sync player stats", SyncScope("all"))
    assert button.custom_id == "sync:stats:all"
    # the modal: the select rides a LABEL, one game is the floor
    modal = SyncStatsModal(
        "Player stats sync",
        "Games to sync",
        [discord.SelectOption(label="Age of Empires II", value="aoe2")],
        SyncScope("all"),
    )
    labels = [item for item in modal.children if isinstance(item, discord.ui.Label)]
    assert labels, "the modal's select rides a Label - a bare select is rejected (50035)"
    assert labels[0].component is modal.games, "the label carries the games select"
    assert modal.games.min_values == 1, "a choice is the point: at least one game"
    # the panel row carries the button
    import botforge.discord.admin_dm_panel as panel_mod
    import botforge.discord.sync_stats as sync_mod

    assert not hasattr(panel_mod, "DmSyncStatsButton"), "the DM-only class is gone - one component"
    assert hasattr(sync_mod, "register_sync_stats_items"), "the generic registration stands"
    from botforge.core.services.i18n import MessageCatalog

    catalog = MessageCatalog("config")
    for locale in ("fr", "en"):
        for key in ("admin_dm.menu_btn_sync", "ui.sync_stats.button",
                    "ui.sync_stats.modal_title", "ui.sync_stats.games_label",
                    "replies.sync_stats.done", "replies.sync_stats.summary",
                    "replies.sync_stats.skipped", "replies.sync_stats.no_game"):
            rendered = catalog.render(key, locale)
            assert rendered != key, f"{locale}.{key} never resolves - the raw key would hit the view"
        rendered = catalog.render("replies.sync_stats.done", locale, game="aoe2", accounts=2, histories=1)
        assert "2" in rendered and "1" in rendered, "the counts ride the report"


def test_the_refresh_game_data_runs_the_civs_and_the_maps() -> None:
    """The migrated sync: the civs ride the factions (techtree), the
    maps ride the maps (Liquipedia) - through the game service."""
    calls: list[tuple[str, str]] = []

    class _Client:
        def __init__(self, uri: str) -> None:
            del uri

        async def sync_content(self, game: str, what: str, timeout_s: float = 900.0) -> dict[str, Any]:
            calls.append((game, what))
            # the maps pass carries its counts - the repair's step says
            # how many of the catalog were enriched (owner 2026-11-30)
            counts = {"maps_enriched": 6, "maps_total": 12} if what == "maps" else {}
            return {"ok": True, "counts": counts}

    bot = _Bot()
    monkey = pytest.MonkeyPatch()
    monkey.setattr("botforge.game_aoe2.client.GameDataClient", _Client)
    monkey.setenv("GAME_AOE2_URI", "127.0.0.1:1")
    monkey.setattr(
        "botforge.core.services.entity_forum.sync_entity_forum",
        _fake_mirror("civs"),
    )
    monkey.setattr("botforge.discord.maps_forum.sync_maps_forum", _fake_mirror("maps"))
    try:
        done = asyncio.run(tree._refresh_game_data(bot, ["civs", "maps"]))
    finally:
        monkey.undo()
    assert done == ["civs", "maps (6/12)"], "a partial maps pass says its counts"
    assert ("aoe2", "factions") in calls and ("aoe2", "maps") in calls


def _fake_mirror(tag: str) -> Any:
    async def _mirror(guild_id: str, *args: Any, **kwargs: Any) -> int:
        del guild_id, args, kwargs
        return 1 if tag else 0

    return _mirror


def test_the_repair_selects_are_not_required() -> None:
    """Discord REJECTS a required select carrying min_values=0 (50035:
    "Components marked as required cannot have a min_values of 0") -
    the plan is the admin's choice, every select is optional."""
    sections = {"channels": [{"value": "games/aoe2", "label": "AoE2", "selected": True}]}
    texts = {"title": "Repair", "label:channels": "Channels"}
    modal = tree.RepairModal("games/aoe2", sections, texts)
    for child in modal.children:
        if isinstance(child, discord.ui.Label) and isinstance(child.component, discord.ui.Select):
            assert child.component.required is False, "the plan's selects are optional"
            assert child.component.min_values == 0


def test_the_repair_view_puts_a_blank_line_between_the_items() -> None:
    """The plan renders as ONE text block with a BLANK LINE between the
    items (owner 2026-12-01: "mets des retours à la ligne entre les
    items") - a TextDisplay per step renders crammed on some clients."""
    view = tree._repair_view(["step one", "step two"], "running", "## Title")

    def _texts(children: Any) -> list[str]:
        out: list[str] = []
        for child in children:
            content = getattr(child, "content", "")
            if content:
                out.append(content)
            out.extend(_texts(getattr(child, "children", ()) or ()))
        return out

    texts = _texts(view.children)
    assert texts == ["## Title\n\n✅ step one\n\n✅ step two\n\nrunning"], (
        "one text block carries the whole plan, a blank line between the items"
    )


def test_the_live_dashboard_is_grayed_and_its_command_never_registers() -> None:
    """No realtime feed rides the delivery (owner 2026-12-02: the in-house
    handshakes): the Live button renders GRAYED (the declared disabled
    flag) and the /live command never registers - a dead command never
    lists; the manual sync buttons take the relay."""
    from botforge.discord.home import register_live_command
    from botforge.discord.views_declared import _parse_button, load_views_config

    raw = load_views_config()
    buttons = [
        _parse_button("menu:games:aoe2", b)
        for b in (raw.get("menu:games:aoe2") or {}).get("buttons") or []
    ]
    live = next(b for b in buttons if b.target == "panel:game:aoe2:live")
    assert live.disabled is True, "the Live button renders GRAYED (no realtime feed)"

    class _Tree:
        def __init__(self) -> None:
            self.commands: list[str] = []

        def command(self, **kwargs: Any) -> Any:
            def _decorator(func: Any) -> Any:
                self.commands.append(str(kwargs.get("name", "?")))
                return func

            return _decorator

    from botforge.discord.home import live_dashboard_enabled

    tree = _Tree()
    register_live_command(tree, games=("aoe2",), enabled=live_dashboard_enabled())  # type: ignore[arg-type]
    assert live_dashboard_enabled() is False, "the declared flag is off (no realtime feed)"
    assert tree.commands == [], "the /live command never registers while the provider is off"


def test_the_channels_only_repair_still_syncs_the_scope_mirrors() -> None:
    """A channels-only repair creates the catalog posts (the merlin
    finding: the games catalog forum stayed EMPTY with aoe2 installed -
    the scope's own catalog channel is never in the forums' select, so
    the mirror syncs must ride the channels pass itself)."""
    calls: dict[str, Any] = {}

    async def _fake_syncs(guild_id: str, bot: Any, scope: str) -> int:
        calls["syncs"] = scope
        return 2

    def _say(key: str, **values: Any) -> str:
        return f"[{key}]"

    def _translate(key: str, locale: str) -> str:
        return f"[{key}]"

    _say.translate = _translate  # type: ignore[attr-defined]

    monkey = pytest.MonkeyPatch()
    monkey.setattr(tree, "_ensure_scope_pins", _fake_ensure(0))
    monkey.setattr(tree, "_ensure_scope_roles", _fake_ensure(0))
    monkey.setattr(tree, "_scope_specs_of", lambda scope: [])
    monkey.setattr("botforge.discord.scope_surfaces.run_scope_syncs", _fake_syncs)
    try:
        _answer, report = asyncio.run(
            tree.run_scope_repair(
                _Bot(),
                "42",
                "games",
                {"channels": ["games"]},
                say=_say,
            )
        )
    finally:
        monkey.undo()
    assert calls.get("syncs") == "games", "the mirror syncs ride the channels pass"
    displays = [getattr(step, "display", step) for step in report.steps]
    assert any("repair_forums" in str(d) for d in displays), "the posts' count speaks"
