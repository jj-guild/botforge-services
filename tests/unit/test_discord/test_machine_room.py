"""machine-room-v1 — the service channels fold into the installed mod's home.

Drasah 08/12, la règle d'or : sur une guilde où un mod est installé,
le home du mod EST la machine room — le 🛡-bot-admins et le 🛖-home
naissent dedans et s'y replient à chaque résolution (le heal rattrape
ce qu'un opérateur a supprimé autour d'eux). Sans mod installé, le
fallback racine d'avant le seam reste la loi.
"""

from __future__ import annotations

from typing import Any

import pytest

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
