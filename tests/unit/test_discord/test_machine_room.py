"""machine-room-v1 — the service channels fold into the installed mod's home.

Drasah 08/12, la règle d'or : sur une guilde où un mod est installé,
le home du mod EST la machine room — le 🛡-bot-admins et le 🛖-home
naissent dedans et s'y replient à chaque résolution (le heal rattrape
ce qu'un opérateur a supprimé autour d'eux). Sans mod installé, le
fallback racine d'avant le seam reste la loi.
"""

from __future__ import annotations

import types
from typing import Any

import pytest

from botforge.core.models.channel import ChannelModel
from tests.mocks.discord_mock import MockCategoryChannel, MockGuild, MockTextChannel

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
    """Every machine-room test resolves from an empty store unless set."""
    _STORED.clear()
    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.stored_channel_id", _fake_stored_id
    )


class _Registry:
    """enabled() answers the installed mods, the real shape."""

    def __init__(self, mods: tuple[str, ...]) -> None:
        self._mods = {name: object() for name in mods}

    def enabled(self) -> dict[str, Any]:
        return self._mods


class _Bot:
    """A bot stub: registry + a single reachable guild."""

    def __init__(self, guild: MockGuild, mods: tuple[str, ...]) -> None:
        self.registry = _Registry(mods)
        self._guild = guild

    def get_guild(self, guild_id: int) -> MockGuild:
        return self._guild


class TestTheMachineRoom:
    @pytest.mark.asyncio
    async def test_the_home_category_resolves_by_its_stored_id(self) -> None:
        from botforge.discord.machine_room import machine_room_category

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)

        room = await machine_room_category(bot, guild)  # type: ignore[arg-type]
        assert room is home

    @pytest.mark.asyncio
    async def test_without_an_installed_mod_the_room_is_none(self) -> None:
        from botforge.discord.machine_room import machine_room_category

        guild = MockGuild()
        bot = _Bot(guild, mods=())
        room = await machine_room_category(bot, guild)  # type: ignore[arg-type]
        assert room is None


class TestTheFold:
    @pytest.mark.asyncio
    async def test_a_drifted_service_channel_folds_into_the_room(self) -> None:
        from botforge.discord.machine_room import fold_into_machine_room

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        drifted = MockTextChannel(name="🛡-bot-admins", guild=guild, category=None)
        guild._channels[drifted.id] = drifted
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)

        moved = await fold_into_machine_room(bot, guild, drifted)  # type: ignore[arg-type]
        assert moved is True
        assert drifted.category is home
        assert drifted in home.channels

    @pytest.mark.asyncio
    async def test_a_channel_already_inside_the_room_is_a_no_op(self) -> None:
        from botforge.discord.machine_room import fold_into_machine_room

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        inside = MockTextChannel(name="🛡-bot-admins", guild=guild, category=home)
        home.add_channel(inside)
        guild._channels[inside.id] = inside
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)

        moved = await fold_into_machine_room(bot, guild, inside)  # type: ignore[arg-type]
        assert moved is False

    @pytest.mark.asyncio
    async def test_the_admin_platform_creates_the_channel_inside_the_room(self) -> None:
        from botforge.discord.roles_platform import DiscordAdminChannelPlatform

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)

        platform = DiscordAdminChannelPlatform(bot)  # type: ignore[arg-type]
        channel_id = await platform.create_channel(str(guild.id), "🛡-bot-admins", "test")
        channel = guild.get_channel(int(channel_id))
        assert channel is not None and channel.category is home

    @pytest.mark.asyncio
    async def test_the_home_platform_creates_the_channel_inside_the_room(self) -> None:
        from botforge.discord.home_platform import DiscordHomeChannelPlatform

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)

        platform = DiscordHomeChannelPlatform(bot)  # type: ignore[arg-type]
        channel_id = await platform.create_channel(str(guild.id), "🛖-home", "test")
        channel = guild.get_channel(int(channel_id))
        assert channel is not None and channel.category is home


class TestTheConsoleFold:
    """The console's machine-room pass: after provisioning persisted the
    home category, the routed logs and home surfaces fold back in. The bare
    console client carries NO registry — the pass attaches it (the 09/12
    incident: install ran, the room resolved as None, nothing folded). The
    home folds through ITS OWN managed-channel seam (adoption by the
    declared name, creation in the room, apply_policy fold) — the
    console never re-implements a weaker heal."""

    @pytest.fixture
    def documents(self, monkeypatch: Any) -> dict[str, Any]:
        docs: dict[str, Any] = {}

        class _FakeDatabase:
            async def find_channel(self, guild_id: str, category: str) -> Any:
                return docs.get(f"{guild_id}:{category}")

            async def get_policy(self, guild_id: str, category: str) -> Any:
                return None

            async def set_policy(self, guild_id: str, category: str, policy: Any) -> None:
                return None

            async def upsert_channel(self, channel: Any) -> None:
                docs[channel.id] = channel

            async def delete_channel(self, guild_id: str, category: str) -> bool:
                return docs.pop(f"{guild_id}:{category}", None) is not None

        monkeypatch.setattr("botforge.core.models.db.get_async_database", lambda: object())
        monkeypatch.setattr(
            "botforge.discord.logs_platform.MongoLogsDatabase", lambda database: _FakeDatabase()
        )
        return docs

    @staticmethod
    def _doc(guild_id: str, category: str, channel_id: str, name: str) -> ChannelModel:
        return ChannelModel(
            _id=f"{guild_id}:{category}",
            guild_id=guild_id,
            platform="discord",
            category=category,
            channel_id=channel_id,
            name=name,
        )

    def _home_service(self, bot: Any) -> Any:
        """The home's OWN managed-channel seam, wired on the mocks."""
        from botforge.core.services.managed_channel import ManagedChannelService
        from botforge.discord.home_platform import DiscordHomeChannelPlatform
        from botforge.discord.logs_platform import MongoLogsDatabase

        return ManagedChannelService(
            platform=DiscordHomeChannelPlatform(bot),
            database=MongoLogsDatabase(object()),
            category="bot_home",
            name="🏛-home",
            state=None,
        )

    @pytest.mark.asyncio
    async def test_the_routed_logs_surface_folds_and_the_home_retires(
        self, documents: dict[str, Any]
    ) -> None:
        """machine-room-v2 (Drasah 20/12): the logs fold, the home RETIRES —
        deleted, never folded (a folded home's public band pierces the
        room's gate; the mod's own home menu serves the guild)."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        logs = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        home_channel = MockTextChannel(name="🏛-home", guild=guild, category=None)
        guild._channels[logs.id] = logs
        guild._channels[home_channel.id] = home_channel
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        documents[str(guild.id) + ":bot_logs"] = self._doc(
            str(guild.id), "bot_logs", str(logs.id), "🤖-bot-logs"
        )
        documents[str(guild.id) + ":bot_home"] = self._doc(
            str(guild.id), "bot_home", str(home_channel.id), "🏛-home"
        )

        report = await _fold_machine_room_surfaces(guild, bot.registry, self._home_service(bot))
        assert logs.category is home
        assert home_channel.id not in guild._channels, "the home must NOT EXIST under a machine room"
        assert str(guild.id) + ":bot_home" not in documents, "no later resolve resurrects it"
        assert "logs" in report and "home (retired" in report

    @pytest.mark.asyncio
    async def test_a_lost_logs_routing_adopts_the_declared_channel(self, documents: dict[str, Any]) -> None:
        """The orphaned 🤖-bot-logs (no stored document) is adopted by its
        platform-declared name, re-routed onto the LogService, then folded."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        orphan = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        guild._channels[orphan.id] = orphan
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        report = await _fold_machine_room_surfaces(guild, bot.registry)
        assert orphan.category is home
        assert "adopted" in report

    @pytest.mark.asyncio
    async def test_without_a_machine_room_nothing_folds(self, documents: dict[str, Any]) -> None:
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        logs = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        guild._channels[logs.id] = logs
        bot = _Bot(guild, mods=())
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]
        documents[str(guild.id) + ":bot_logs"] = self._doc(
            str(guild.id), "bot_logs", str(logs.id), "🤖-bot-logs"
        )

        report = await _fold_machine_room_surfaces(guild, bot.registry)
        assert logs.category is None
        assert "nothing folded" in report

    @pytest.mark.asyncio
    async def test_a_stale_logs_document_adopts_the_live_declared_channel(
        self, documents: dict[str, Any]
    ) -> None:
        """A routing document pointing at a DEAD channel (the salon was
        recreated around a reinit) heals like a lost one: the live channel
        carrying the declared name is adopted and re-routed."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        live = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        guild._channels[live.id] = live
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        documents[str(guild.id) + ":bot_logs"] = self._doc(
            str(guild.id), "bot_logs", "999000999", "🤖-bot-logs"
        )

        report = await _fold_machine_room_surfaces(guild, bot.registry)
        assert live.category is home
        assert "adopted" in report
        assert documents[str(guild.id) + ":bot_logs"].channel_id == str(live.id)

    @pytest.mark.asyncio
    async def test_a_stale_home_document_and_the_live_channel_retire(
        self, documents: dict[str, Any]
    ) -> None:
        """machine-room-v2: the retirement finds the live channel (the
        declared name or its legacy spellings), DELETES it, and clears
        the stale document — no rename, no fold, no resurrection."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        live = MockTextChannel(name="🏛-botforge-home", guild=guild, category=None)
        guild._channels[live.id] = live
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        documents[str(guild.id) + ":bot_home"] = self._doc(
            str(guild.id), "bot_home", "999000999", "🏛-botforge-home"
        )

        report = await _fold_machine_room_surfaces(guild, bot.registry, self._home_service(bot))
        assert live.id not in guild._channels, "the home must NOT EXIST under a machine room"
        assert str(guild.id) + ":bot_home" not in documents
        assert "home (retired" in report

    @pytest.mark.asyncio
    async def test_without_a_home_nothing_is_created(
        self, documents: dict[str, Any]
    ) -> None:
        """machine-room-v2: the retirement never CREATES — a guild without
        a home keeps none; the logs still fold, nothing degrades."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        logs = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        guild._channels[logs.id] = logs
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        report = await _fold_machine_room_surfaces(guild, bot.registry, self._home_service(bot))
        assert next((c for c in guild.text_channels if c.name == "🏛-home"), None) is None
        assert "retired" not in report
        assert "logs (adopted+folded)" in report

    @pytest.mark.asyncio
    async def test_an_unwired_home_service_degrades_loud(
        self, documents: dict[str, Any]
    ) -> None:
        """Without the home seam the pass never skips silently: the console
        operator gets the WHY (the logs still fold)."""
        from botforge.discord.console_ops_runner import _fold_machine_room_surfaces

        guild = MockGuild()
        home = MockCategoryChannel(name="Kingdom", guild=guild)
        guild._channels[home.id] = home
        logs = MockTextChannel(name="🤖-bot-logs", guild=guild, category=None)
        guild._channels[logs.id] = logs
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = str(home.id)
        guild._state = types.SimpleNamespace(_get_client=lambda: bot)  # type: ignore[assignment]

        report = await _fold_machine_room_surfaces(guild, bot.registry)
        assert logs.category is home
        assert "unwired" in report
