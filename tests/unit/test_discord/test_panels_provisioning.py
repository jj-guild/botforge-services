"""Unit tests for the Panels SDK provisioning — the tree rules + adoption.

These pin the channel-tree contract of docs/architecture/channel-tree.md
(the botforge repo): the scope folders provisioned in the guild's
locale, the canonical order, the read-only menu channels, the admin
visibility — and the legacy adoption (rename + move in place, ids
unchanged, so the managed services and their pins survive).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from botforge.core.services.i18n import MessageCatalog
from botforge.discord.ui.panels_provisioning import (
    _Platform,
    _private_category_overwrites,
    _sorted_channels,
    provision_scope,
)
from botforge.discord.ui.panels_scopes import register_platform_scopes, scopes_from_config
from tests.mocks.discord_mock import (
    MockGuild,
    MockTextChannel,
)

CONFIG_DIR = str(Path(__file__).resolve().parents[3] / "config")

_SCOPES = scopes_from_config(CONFIG_DIR)
AOE2_SCOPE = _SCOPES["games/aoe2"]
BOT_SCOPE = _SCOPES["bot"]
GAMES_SCOPE = _SCOPES["games"]
MODS_SCOPE = _SCOPES["mods"]
ROOT_SCOPE = _SCOPES["root"]

_STORED: dict[str, str] = {}


def _fake_stored_id(guild_id: str, scope: str, key: str) -> Any:
    """Awaitable stand-in for stored_channel_id (no Mongo in tests)."""

    class _Awaitable:
        def __await__(self):
            if False:  # pragma: no cover — keeps this a generator
                yield
            return _STORED.get(f"{scope}:{key}")

    return _Awaitable()


@pytest.fixture(autouse=True)
def _no_mongo_stored_ids(monkeypatch: Any) -> None:
    """Every provisioning test resolves from an empty store unless set."""
    _STORED.clear()
    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.stored_channel_id", _fake_stored_id
    )


def _translate(key: str, locale: str) -> str:
    """Render through the real catalog (the FR naming is the contract)."""
    catalog = MessageCatalog(CONFIG_DIR)
    rendered = catalog.render(key, locale)
    return rendered if rendered != key else catalog.render(key, "en")


class TestPrivateCategoryOverwrites:
    def test_the_creation_allow_is_view_only(self) -> None:
        """The API refuses a self-grant of management perms (50013, merlin 2026-12-04)."""
        guild = MockGuild()
        overwrites = _private_category_overwrites(guild)
        allow = overwrites[guild.me]
        assert allow.view_channel is True
        assert allow.manage_channels is None
        assert allow.manage_roles is None
        assert allow.manage_threads is None
        assert overwrites[guild.default_role].view_channel is False


class TestCanonicalOrder:
    def test_the_canonical_order_sorts_the_bands(self) -> None:
        decls = _sorted_channels(AOE2_SCOPE)
        keys = [d.key for d in decls]
        assert keys[0] == "general"
        assert keys[-1] == "admin"  # the grouping folder closes on admin
        assert keys.index("civs") < keys.index("admin")

    def test_the_bot_scope_orders_decisions_before_admin(self) -> None:
        # #483: décisions lands BEFORE admin (the owner amendment)
        assert [d.key for d in _sorted_channels(BOT_SCOPE)] == [
            "general",
            "logs",
            "decisions",
            "admin",
        ]


class _RefusedCategoryGuild(MockGuild):
    """A guild whose API refuses creation overwrites (the merlin 50013)."""

    async def create_category(self, name: str, **kwargs: Any) -> Any:
        import discord

        if kwargs.get("overwrites") is not None:
            raise discord.Forbidden(_FakeHTTPResponse(), {"code": 50013, "message": "Missing Permissions"})
        return await super().create_category(name)


class _FakeHTTPResponse:
    status = 403
    reason = "Forbidden"


class TestProvisioning:
    @pytest.mark.asyncio
    async def test_a_scope_provisions_category_and_channels(self) -> None:
        guild = MockGuild()
        resolved = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        assert set(resolved) == {"category", "general", "logs", "admin", "decisions"}
        names = {c.name for c in guild.text_channels}
        assert "📜 logs" in names
        assert "⚖️ décisions" in names  # emoji + translated at creation (FR guild)
        logs = next(c for c in guild.text_channels if c.name == "📜 logs")
        assert logs.category is not None
        assert logs.category.name == "🤖 bot"

    @pytest.mark.asyncio
    async def test_a_refused_creation_falls_back_plain_then_the_band_heals(self) -> None:
        guild = _RefusedCategoryGuild()
        resolved = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        assert resolved["category"]
        category = guild.get_channel(int(resolved["category"]))
        assert category is not None
        me_overwrite = category.overwrites_for(guild.me)
        assert me_overwrite.view_channel is True
        assert category.overwrites_for(guild.default_role).view_channel is False

    @pytest.mark.asyncio
    async def test_provisioning_is_idempotent(self) -> None:
        guild = MockGuild()
        first = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        second = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        assert first == second
        assert len(guild.channels) == 5  # category + 4 channels, no duplicates

    @pytest.mark.asyncio
    async def test_the_games_scope_creates_the_forums(self) -> None:
        guild = MockGuild()
        resolved = await provision_scope(guild, AOE2_SCOPE, "en", _translate)
        assert resolved["civs"] and resolved["maps"] and resolved["map-pools"]
        forums = {f.name: f for f in guild.forums}
        assert set(forums) == {"🏛️ civs", "🌍 maps", "🧱 map pools", "👥 players"}  # EN locale: emoji + translated
        for forum in forums.values():
            assert forum.category is not None
            assert forum.category.name == "⚔️ Age of Empires II"  # the LONG game label (owner 2026-12-03)



class TestPlatformScopes:
    def test_registration_is_idempotent(self) -> None:
        register_platform_scopes()
        register_platform_scopes()
        from botforge.discord.ui.panels import registered_scopes

        keys = [spec.scope for spec in registered_scopes()]
        assert keys.count("bot") == 1
        assert keys.count("games/aoe2") == 1

    def test_every_decl_carries_a_label_key(self) -> None:
        for spec in (BOT_SCOPE, AOE2_SCOPE):
            for decl in spec.channels:
                assert decl.label_key.startswith("ui.panels.")



class TestAdoptionSeams:
    @pytest.mark.asyncio
    async def test_ensure_channel_moves_a_stray_channel_into_the_folder(self) -> None:
        guild = MockGuild()
        platform: Any = _Platform(guild)
        stray = MockTextChannel(name="discussions", guild=guild)
        guild._channels[stray.id] = stray
        category_id = await platform.ensure_category("games")
        channel_id = await platform.ensure_channel("discussions", category_id)
        assert channel_id == str(stray.id)
        assert stray.category is not None
        assert stray.category.name == "games"

    @pytest.mark.asyncio
    async def test_a_readonly_channel_in_a_private_category_stays_private(self) -> None:
        """An @everyone overwrite without the view deny detaches the channel from its private category."""
        guild = MockGuild()
        resolved = await provision_scope(guild, MODS_SCOPE, "fr", _translate)
        resolved = await provision_scope(guild, MODS_SCOPE, "fr", _translate)  # the access lands on the ensure pass
        catalog = guild.get_channel(int(resolved["catalog"]))
        assert catalog is not None
        assert catalog.overwrites_for(guild.default_role).view_channel is False


class TestDeclaredOrder:
    """The tree's order is data (#483): the declaration decides, Discord obeys."""

    def test_the_declaration_index_is_the_position_floor(self) -> None:
        """The loader carries the declaration order into every channel."""
        aoe2 = scopes_from_config(CONFIG_DIR)["games/aoe2"]
        positions = {decl.key: decl.position for decl in aoe2.channels}
        assert positions["general"] == 0
        assert positions["joueurs"] == 1, "the owner amendment: joueurs leads the forums"
        assert positions["civs"] == 2
        assert positions["maps"] == 3
        assert positions["map-pools"] == 4

    def test_the_aoe2_forums_declared_order(self) -> None:
        """general, the forums (joueurs, civs, maps, pools), admin."""
        assert [d.key for d in _sorted_channels(_SCOPES["games/aoe2"])] == [
            "general",
            "joueurs",
            "civs",
            "maps",
            "map-pools",
            "admin",
        ]

    def test_the_category_rank_is_the_declared_default(self) -> None:
        """bot, games, games/<game>, mods, mods/<mod> — the sidebar's order."""
        from botforge.discord.ui.panels_provisioning import _category_rank

        assert _category_rank("bot") < _category_rank("games")
        assert _category_rank("games") < _category_rank("games/aoe2")
        assert _category_rank("games/aoe2") < _category_rank("mods")
        assert _category_rank("mods") < _category_rank("mods/kingdom")

    @pytest.mark.asyncio
    async def test_a_moved_channel_lands_back_at_its_declared_position(self) -> None:
        """A hand move in Discord heals at the next ensure (#483)."""
        from botforge.discord.ui.panels_provisioning import provision_scope as _provision

        guild = MockGuild()
        resolved = await _provision(guild, AOE2_SCOPE, "fr", _translate)
        category = next(c for c in guild.categories if str(c.id) == resolved["category"])
        order_before = [str(channel.id) for channel in category.channels]
        assert order_before[0] == resolved["general"]
        assert order_before[1] == resolved["joueurs"], "the declared order provisions in place"
        # a hand move: the players forum dragged to the bottom
        players = next(c for c in category.channels if str(c.id) == resolved["joueurs"])
        players.position = 99  # dragged away from its declared place
        await _provision(guild, AOE2_SCOPE, "fr", _translate)
        order_after = sorted(category.channels, key=lambda c: getattr(c, "position", 0))
        keys_after = [
            next(k for k, cid in resolved.items() if cid == str(channel.id))
            for channel in order_after
            if str(channel.id) in set(resolved.values())
        ]
        assert keys_after[0] == "general"
        assert keys_after[-1] == "admin", "the admin channel returns to its declared last place"
