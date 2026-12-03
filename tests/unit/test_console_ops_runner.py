"""Regression tests for the headless console ops runner (issue #424).

Each test pins one live-discovered bug of the merlin incident
(2026-11-19): the install must provision through the SHARED machinery
(folder + conventions, never bare channels at the guild root), and the
tree ensure must resolve the server's language from Discord's own
``guild.preferred_locale`` — never from a db the reset just wiped.
"""

from __future__ import annotations

from typing import Any

import pytest

import botforge.discord.console_ops_runner as runner


class _FakeState:
    def __init__(self, client: Any) -> None:
        self._client = client

    def _get_client(self) -> Any:
        return self._client


class _FakeGuild:
    """The two attributes the runner reads: id and the Discord locale."""

    def __init__(self, guild_id: int, preferred_locale: str = "fr") -> None:
        self.id = guild_id
        self.preferred_locale = preferred_locale
        self._state = _FakeState(client=object())


class _FakeAccess:
    """A GuildAccessService stand-in: one guild, granted sets fixed."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._games: list[str] = []
        self._mods: list[str] = []
        self.grants: dict[str, Any] | None = None

    async def enabled_mods(self, guild_id: str) -> list[str]:
        return self._mods

    async def enabled_games(self, guild_id: str) -> list[str]:
        return self._games

    async def set_grants(
        self, guild_id: str, games: list[str], mods: list[str]
    ) -> dict[str, Any]:
        self.grants = {"mods": mods, "games": games}
        return self.grants


@pytest.fixture(autouse=True)
def _fake_wirings(monkeypatch: Any) -> dict[str, Any]:
    """Wire the runner against stubs — no Mongo, no Redis, no Discord."""
    channel_service = type("ChannelServiceStub", (), {})()
    monkeypatch.setattr(
        runner,
        "build_console_wirings",
        lambda client: {
            "registry": type("RegistryStub", (), {"enabled": staticmethod(lambda: ("kingdom",))})(),
            "channel_service": channel_service,
            "mod_roles_service": type("RolesServiceStub", (), {})(),
            "propagate": lambda registry, games, all_mods, mods, game_keys: (game_keys, mods),
        },
    )
    monkeypatch.setattr(
        "botforge.core.services.guild_access.GuildAccessService", _FakeAccess
    )
    monkeypatch.setattr("botforge.core.models.db.get_async_database", lambda: object())
    return {"channel_service": channel_service}


@pytest.mark.asyncio
async def test_install_provisions_through_the_shared_machinery(
    monkeypatch: Any, _fake_wirings: dict[str, Any]
) -> None:
    """Regression: the install provisioned via the bare ChannelService.

    The legacy path created the declared channels at the guild ROOT with
    no folder (the merlin hierarchy bug). The provision must ride the
    SAME machinery as the console modal — provision_mod_roles then
    provision_mod_channels through the _ProvisioningSeam — and the
    ChannelService's setup_mod_channels must never be called.
    """
    calls: list[tuple[str, str]] = []
    locale_answers: list[str] = []

    async def _fake_roles(bot: Any, guild_id: str, mod_name: str) -> int:
        calls.append(("roles", mod_name))
        return 0

    async def _fake_channels(bot: Any, guild_id: str, mod_name: str) -> int:
        calls.append(("channels", mod_name))
        locale_answers.append(await bot.logs_service.get_locale(guild_id))
        return 3

    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_roles", _fake_roles)
    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_channels", _fake_channels)

    legacy: list[str] = []

    async def _setup_mod_channels(guild_id: str, mod_name: str) -> None:
        legacy.append(mod_name)

    _fake_wirings["channel_service"].setup_mod_channels = _setup_mod_channels  # type: ignore[attr-defined]

    report = await runner.apply_install_for_guild(
        _FakeGuild(1, preferred_locale="fr"), mods=["kingdom"], games=["aoe2"]
    )

    assert ("roles", "kingdom") in calls
    assert ("channels", "kingdom") in calls
    assert legacy == []  # the legacy bare-channel path is never taken
    assert locale_answers == ["fr"]  # the seam carries the guild's language
    assert "3 channel(s) provisioned in its folder" in report


@pytest.mark.asyncio
async def test_ensure_tree_uses_the_guild_preferred_locale(monkeypatch: Any) -> None:
    """Regression: the locale used to come from a db the reset wiped.

    The canonical signal is Discord's own ``guild.preferred_locale`` —
    a freshly reset guild has no stored locale left, so the tree must
    resolve the language from the live guild object (here 'fr').
    """
    seen: dict[str, Any] = {}

    class _Spec:
        scope = "bot"

    monkeypatch.setattr(
        "botforge.discord.ui.panels_scopes.register_platform_scopes", lambda: None
    )
    monkeypatch.setattr(
        "botforge.discord.ui.panels.registered_scopes", lambda: (_Spec(),)
    )

    async def _fake_provision_scope(
        guild: Any, spec: Any, locale: str, translate: Any
    ) -> dict[str, str]:
        seen["locale"] = locale
        seen["translate"] = translate
        return {"general": "42"}

    persisted: list[tuple[str, str, dict[str, str]]] = []

    async def _fake_persist(guild_id: str, scope: str, resolved: dict[str, str]) -> None:
        persisted.append((guild_id, scope, resolved))

    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.provision_scope", _fake_provision_scope
    )
    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.persist_resolutions", _fake_persist
    )

    report = await runner.apply_ensure_tree_for_guild(_FakeGuild(1556, preferred_locale="fr"))

    assert seen["locale"] == "fr"  # guild.preferred_locale, never the wiped db
    assert persisted == [("1556", "bot", {"general": "42"})]
    assert "bot: 1 channel(s) ensured." in report


@pytest.mark.asyncio
async def test_ensure_tree_skips_ungranted_game_scopes(monkeypatch: Any) -> None:
    """A game scope without its grant is skipped, never provisioned."""

    class _Spec:
        def __init__(self, scope: str) -> None:
            self.scope = scope

    monkeypatch.setattr(
        "botforge.discord.ui.panels_scopes.register_platform_scopes", lambda: None
    )
    monkeypatch.setattr(
        "botforge.discord.ui.panels.registered_scopes",
        lambda: (_Spec("bot"), _Spec("games/aoe2")),
    )

    provisioned: list[str] = []

    async def _fake_provision_scope(
        guild: Any, spec: Any, locale: str, translate: Any
    ) -> dict[str, str]:
        provisioned.append(spec.scope)
        return {}

    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.provision_scope", _fake_provision_scope
    )
    async def _fake_persist_none(guild_id: str, scope: str, resolved: dict[str, str]) -> None:
        del guild_id, scope, resolved

    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.persist_resolutions", _fake_persist_none
    )

    report = await runner.apply_ensure_tree_for_guild(_FakeGuild(1, preferred_locale="en"))

    assert provisioned == ["bot"]  # games/aoe2 is not granted — skipped
    assert "games/aoe2: skipped (game not granted)." in report
