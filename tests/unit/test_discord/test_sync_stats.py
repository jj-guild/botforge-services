"""The GENERIC player-stats sync (owner 2026-12-01): one component, three scopes.

Every game's admin surface carries the SAME button - the scope
decides whose accounts sync (the displayed player, the guild's
present players, every server) and the modal's games select carries
every game by design. These tests pin the wire ids, the scope's
profile resolution and the injection into every game's admin menu.
"""

import asyncio
from types import SimpleNamespace
from typing import Any

import discord

from botforge.discord.sync_stats import (
    SyncScope,
    SyncStatsButton,
    SyncStatsModal,
    _scoped_profiles,
    game_sync_options,
)


class _Registration:
    """A registration seam double: bindings per user, per game."""

    def __init__(self) -> None:
        self.per_user: dict[str, list[dict[str, Any]]] = {
            "1": [
                {"game_key": "aoe2", "profile_id": "111", "user_id": "1"},
                {"game_key": "aoe2", "profile_id": "222", "user_id": "1"},
                {"game_key": "other", "profile_id": "333", "user_id": "1"},
            ],
            "2": [{"game_key": "aoe2", "profile_id": "444", "user_id": "2"}],
        }

    async def list_bindings(self, user_id: str) -> list[dict[str, Any]]:
        return list(self.per_user.get(user_id, []))

    async def list_bindings_for_game(self, game_key: str) -> list[dict[str, Any]]:
        return [b for bs in self.per_user.values() for b in bs if b["game_key"] == game_key]


class _Client:
    """A client double: one guild, its members."""


def test_the_wire_ids_carry_the_three_scopes() -> None:
    """One wire, three scopes: the custom id IS the scope - the game
    scopes carry their game then their target, the all scope carries
    nothing (it alone opens the games modal)."""
    assert SyncScope("player", "aoe2", "1234").custom_id == "sync:stats:player:aoe2:1234"
    assert SyncScope("guild", "aoe2", "1556420786720473178").custom_id == (
        "sync:stats:guild:aoe2:1556420786720473178"
    )
    assert SyncScope("all").custom_id == "sync:stats:all"
    # an unknown kind degrades to all, a non-numeric target drops
    assert SyncScope.from_match("bogus", "aoe2", "12").custom_id == "sync:stats:all"
    assert SyncScope.from_match("player", "aoe2", "abc").target == ""
    # the all scope never carries a game - a stale wire value drops
    assert SyncScope.from_match("all", "aoe2", "12").game == ""
    # the buttons carry their scope
    button = SyncStatsButton("Sync player stats", SyncScope("guild", "aoe2", "42"))
    assert button.custom_id == "sync:stats:guild:aoe2:42"
    assert button.scope == SyncScope("guild", "aoe2", "42")


def test_the_modal_select_rides_a_label_and_caps_at_twenty_five() -> None:
    """The modal constraint (50035): a bare select is silently rejected
    - the Label wrapper is required, one game is the floor, Discord's
    25 options cap the picker."""
    options = [discord.SelectOption(label=f"game {i}", value=f"g{i}") for i in range(30)]
    modal = SyncStatsModal("Player stats sync", "Games to sync", options, SyncScope("all"))
    labels = [item for item in modal.children if isinstance(item, discord.ui.Label)]
    assert labels and labels[0].component is modal.games, "the select rides a Label"
    assert modal.games.min_values == 1, "a choice is the point: at least one game"
    assert len(modal.games.options) == 25, "the picker never carries more than 25"
    assert modal.scope == SyncScope("all"), "the modal carries the button's scope"


def test_the_player_scope_reads_the_displayed_players_bindings() -> None:
    """The player scope syncs ONE player's accounts, on the picked game
    only - the other games' bindings never ride."""
    profiles = asyncio.run(
        _scoped_profiles(_Registration(), SyncScope("player", "aoe2", "1"), "aoe2", _Client())
    )
    assert profiles == ["111", "222"]


def test_the_guild_scope_filters_the_bindings_down_to_the_present_players() -> None:
    """The guild scope (owner 2026-12-01): ONLY the accounts of the
    players PRESENT in the clicked guild - a member who left never
    rides, an unreadable roster syncs NOBODY (fail-closed)."""

    class _GuildClient:
        def __init__(self, members: dict[int, str]) -> None:
            self._members = members

        def get_guild(self, guild_id: int) -> Any:
            return SimpleNamespace(id=guild_id) if guild_id == 42 else None

        async def _members_of(self, guild: Any) -> dict[int, str]:
            return self._members

    import botforge.discord.member_cache as cache

    client = _GuildClient({1: "alice"})
    monkey = None
    original = cache.guild_members
    cache.guild_members = lambda guild: client._members_of(guild)  # type: ignore[assignment]
    try:
        profiles = asyncio.run(
            _scoped_profiles(_Registration(), SyncScope("guild", "aoe2", "42"), "aoe2", client)
        )
    finally:
        cache.guild_members = original  # type: ignore[assignment]
        del monkey
    assert profiles == ["111", "222"], "user 2 is NOT present - his account never rides"
    # an unknown guild syncs nobody (fail-closed)
    profiles = asyncio.run(
        _scoped_profiles(_Registration(), SyncScope("guild", "aoe2", "999"), "aoe2", client)
    )
    assert profiles == []


def test_the_all_scope_reads_every_binding_of_the_game() -> None:
    """The all scope (the DM admin's safety net): every player's
    accounts on the picked game, every server."""
    profiles = asyncio.run(_scoped_profiles(_Registration(), SyncScope("all"), "aoe2", _Client()))
    assert sorted(profiles) == ["111", "222", "444"]


def test_the_games_picker_carries_every_game() -> None:
    """The select carries EVERY game by design (owner 2026-12-01): the
    picker answers "which games", the scope answers "which players" -
    aoe2 always stands first."""
    options = asyncio.run(game_sync_options())
    assert options and options[0].value == "aoe2", "aoe2 heads the picker"
    assert options[0].default, "aoe2 is preselected - one click runs"


def test_every_game_admin_menu_carries_the_guild_scoped_button() -> None:
    """The GENERIC injection (owner 2026-12-01, rescoped 2026-12-02):
    EVERY game's admin menu carries the button - the guild scope of
    THAT game, a DIRECT run (never a game picker); the GLOBAL bot
    admin menu is the modal's other home beside the DM panel."""
    import re

    source = open("src/botforge/discord/views_routing.py", encoding="utf-8").read()
    pattern = re.compile(r"\^menu:game:\(\?P<game>\[a-z0-9_-\]\+\):admin\$")
    assert pattern.search(source), "the routing matches the game admin menus"
    assert 'SyncScope("guild", _game_admin["game"], guild_id)' in source, (
        "the game admin menu's button carries ITS OWN game"
    )
    assert 'SyncScope("all")' in source and '"menu:admin"' in source, (
        "the global bot admin menu opens the games modal"
    )
    # the factory registers ONE dynamic item for the three scopes
    factory = open("src/botforge/discord/bot/factory.py", encoding="utf-8").read()
    assert "register_sync_stats_items" in factory, "the generic registration stands at boot"
    assert "PlayerSyncStatsButton" not in factory, "the player-only button is gone"


def test_the_game_scopes_run_directly_and_only_all_opens_the_modal() -> None:
    """(owner 2026-12-02) In a game's scope the click RUNS the game's
    sync - never a game picker; only the all scope (the bot admin
    menu, the DM panel) opens the games modal."""
    import inspect

    from botforge.discord import sync_stats

    source = inspect.getsource(sync_stats.SyncStatsButton.callback)
    assert "_run_guarded" in source, "the game scopes run their game's sync directly"
    assert "send_modal" in source, "the all scope still opens the modal"
    run_source = inspect.getsource(sync_stats.SyncStatsButton._run_guarded)
    assert "sync_game_stats" in run_source, "the direct run rides the same seam"
    assert "sync_game_stats(game, profiles)" in run_source or "await sync_game_stats" in run_source


def test_the_seam_names_the_game_and_stays_typed() -> None:
    """The seam (rule 4): the discord layer never touches a provider -
    the game service owns the call, one seam per game key; an unwired
    game names its error, never a crash."""
    from botforge.discord.sync_stats import sync_game_stats

    empty = asyncio.run(sync_game_stats("aoe2", []))
    assert empty == {"ok": True, "synced": 0, "histories": 0, "error": ""}, "no profile - a no-op"
    import os

    uri = os.environ.pop("GAME_OTHER_URI", None)
    del uri
    unwired = asyncio.run(sync_game_stats("other", ["123"]))
    assert unwired["ok"] is False and "not wired" in unwired["error"]
    os.environ["GAME_BOGUS_URI"] = "127.0.0.1:1"
    try:
        unknown = asyncio.run(sync_game_stats("bogus", ["123"]))
    finally:
        del os.environ["GAME_BOGUS_URI"]
    assert unknown["ok"] is False and "no stats client" in unknown["error"]


def test_the_bot_admin_gate_reads_the_real_service_shape() -> None:
    """The merlin 2026-12-02 refusal: ``status_service.bot_admins`` IS
    the tuple of operator ids - a ``.user_ids`` read on it crashed to
    empty and EVERY operator was denied the sync modal (the owner read
    "cette synchro est réservée aux opérateurs" while being one)."""
    from botforge.core.services.status import BotAdmins, parse_bot_admins
    from botforge.discord.sync_stats import _bot_admin_ids

    # the REAL parser's shape: a tuple of ids
    parsed = parse_bot_admins("867534391436378123, 99")
    assert isinstance(parsed, BotAdmins) and parsed.user_ids == ("867534391436378123", "99")

    def _interaction(admins: object) -> Any:
        return SimpleNamespace(
            user=SimpleNamespace(id=867534391436378123),
            client=SimpleNamespace(status_service=SimpleNamespace(bot_admins=admins)),
        )

    # the service exposes the TUPLE (status.py: bot_admins property)
    assert _bot_admin_ids(_interaction(("867534391436378123",))) == {"867534391436378123"}
    # no status service at all: nobody passes, nobody crashes
    assert _bot_admin_ids(SimpleNamespace(user=SimpleNamespace(id=1), client=SimpleNamespace())) == set()


def test_the_player_scope_button_carries_its_own_label_key() -> None:
    """The player panel's bar speaks of the DISPLAYED player's stats
    (owner 2026-12-02) - its own label key, never "des joueurs"."""
    from botforge.core.services.i18n import MessageCatalog
    from botforge.discord.sync_stats import BUTTON_LABEL_KEY, BUTTON_PLAYER_LABEL_KEY, scope_label_key

    assert scope_label_key("player") == BUTTON_PLAYER_LABEL_KEY == "ui.sync_stats.button_player"
    assert scope_label_key("guild") == scope_label_key("all") == BUTTON_LABEL_KEY
    catalog = MessageCatalog("config")
    for locale in ("fr", "en"):
        for key in (BUTTON_LABEL_KEY, BUTTON_PLAYER_LABEL_KEY):
            assert catalog.render(key, locale) != key, f"{locale}.{key} never resolves"
