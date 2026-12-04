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
            "registration_service": type("RegistrationServiceStub", (), {})(),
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


class _FakeChannel:
    def __init__(self, channel_id: str) -> None:
        self.id = int(channel_id)
        self.deleted = False

    async def delete(self, reason: str = "") -> None:
        self.deleted = True


class _FakeGuildWithChannels(_FakeGuild):
    """A guild carrying live channels the deprovision may delete."""

    def __init__(self, guild_id: int) -> None:
        super().__init__(guild_id, preferred_locale="en")
        self.channels: dict[str, _FakeChannel] = {}

    def get_channel(self, channel_id: int) -> _FakeChannel | None:
        return next((c for c in self.channels.values() if c.id == channel_id), None)


class _FakeChannelsCollection:
    """The `channels` collection stand-in: tree:<scope> resolution docs."""

    def __init__(self) -> None:
        self.documents: list[dict[str, Any]] = []

    def find(self, query: dict[str, Any]) -> Any:
        import re as _re

        regex = _re.compile(query["category"]["$regex"])
        matches = [
            doc
            for doc in self.documents
            if doc["guild_id"] == query["guild_id"] and regex.match(doc["category"])
        ]

        class _Cursor:
            def __init__(self, rows: list[dict[str, Any]]) -> None:
                self._rows = rows

            async def to_list(self, length: int) -> list[dict[str, Any]]:
                return self._rows

        return _Cursor(matches)

    async def delete_one(self, spec: dict[str, Any]) -> None:
        self.documents = [doc for doc in self.documents if doc["_id"] != spec["_id"]]


@pytest.mark.asyncio
async def test_install_lang_forces_the_provisioning_language(monkeypatch: Any) -> None:
    """--lang=fr renders the run's channels in French on any-locale guild."""
    seam_locales: list[str] = []

    async def _fake_channels(bot: Any, guild_id: str, mod_name: str) -> int:
        seam_locales.append(await bot.logs_service.get_locale(guild_id))
        return 1

    async def _fake_roles(bot: Any, guild_id: str, mod_name: str) -> int:
        return 0

    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_roles", _fake_roles)
    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_channels", _fake_channels)

    await runner.apply_install_for_guild(
        _FakeGuild(1, preferred_locale="en"), mods=["kingdom"], games=["aoe2"], lang="fr"
    )
    assert seam_locales == ["fr"]  # --lang wins over the guild's own locale


@pytest.mark.asyncio
async def test_categories_converge_ensure_and_deprovision(monkeypatch: Any) -> None:
    """The desired-state diff: listed scopes ensured, surplus removed."""

    class _Spec:
        def __init__(self, scope: str) -> None:
            self.scope = scope

    monkeypatch.setattr(
        "botforge.discord.ui.panels_scopes.register_platform_scopes", lambda: None
    )
    monkeypatch.setattr(
        "botforge.discord.ui.panels.registered_scopes",
        lambda: (_Spec("bot"), _Spec("games"), _Spec("mods")),
    )

    ensured: list[str] = []

    async def _fake_provision_scope(
        guild: Any, spec: Any, locale: str, translate: Any
    ) -> dict[str, str]:
        ensured.append(spec.scope)
        return {"general": "1"}

    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.provision_scope", _fake_provision_scope
    )

    async def _fake_persist(guild_id: str, scope: str, resolved: dict[str, str]) -> None:
        del guild_id, scope, resolved

    monkeypatch.setattr(
        "botforge.discord.ui.panels_provisioning.persist_resolutions", _fake_persist
    )

    collection = _FakeChannelsCollection()
    collection.documents = [
        {"_id": "1:tree:mods:category", "guild_id": "1", "category": "tree:mods:category", "channel_id": "77"},
    ]
    monkeypatch.setattr("botforge.core.models.db.get_async_database", lambda: {"channels": collection})

    guild = _FakeGuildWithChannels(1)
    guild.channels["77"] = _FakeChannel("77")

    report = await runner.converge_tree_categories_for_guild(guild, ["bot", "games"])

    assert ensured == ["bot", "games"]  # the listed scopes are ensured
    assert guild.channels["77"].deleted  # the surplus mods scope goes
    assert collection.documents == []  # and its resolutions with it
    assert "mods: deprovisioned (1 channel(s) removed)." in report


@pytest.mark.asyncio
async def test_categories_refuse_unknown_scopes(monkeypatch: Any) -> None:
    """A closed allowlist: an unknown scope name is refused upfront."""

    class _Spec:
        scope = "bot"

    monkeypatch.setattr(
        "botforge.discord.ui.panels_scopes.register_platform_scopes", lambda: None
    )
    monkeypatch.setattr(
        "botforge.discord.ui.panels.registered_scopes", lambda: (_Spec(),)
    )

    report = await runner.converge_tree_categories_for_guild(_FakeGuild(1), ["bot", "nope/void"])
    assert report.startswith("Refused: unknown category(ies)")
    assert "nope/void" in report


@pytest.mark.asyncio
async def test_install_seeds_the_players_forum(monkeypatch: Any) -> None:
    """Regression: an install that grants aoe2 seeds the forum itself.

    The forum's posts used to wait on the LIVE bot (boot sweep, channel
    events) — an install that had just created the forum left it empty
    even with the player's account bound in the database (merlin
    2026-12-03). The runner sweeps at install time.
    """
    swept: list[str] = []

    async def _fake_instant_sweep(bot: Any, guild_id: str) -> int:
        swept.append(guild_id)
        assert getattr(bot, "registration_service", None) is not None
        return 2

    async def _fake_roles(bot: Any, guild_id: str, mod_name: str) -> int:
        return 0

    async def _fake_channels(bot: Any, guild_id: str, mod_name: str) -> int:
        return 0

    monkeypatch.setattr("botforge.discord.live_activity.instant_sweep", _fake_instant_sweep)
    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_roles", _fake_roles)
    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_channels", _fake_channels)

    report = await runner.apply_install_for_guild(
        _FakeGuild(1, preferred_locale="fr"), mods=[], games=["aoe2"]
    )

    assert swept == ["1"]  # the sweep ran headless, through the seam
    assert "players forum: swept (2 card(s) moved; posts ensured)." in report


class _FakeSettingsCollection:
    """The guild_settings collection stand-in (one stored locale)."""

    def __init__(self, stored: str) -> None:
        self._stored = stored

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        if query.get("_id") == "1556":
            return {"_id": "1556", "locale": self._stored}
        return None


@pytest.mark.asyncio
async def test_the_stored_locale_wins_over_the_native_one(monkeypatch: Any) -> None:
    """Regression: the picker's stored choice is the provisioning language.

    The runner used to read Discord's native ``preferred_locale`` alone
    — a guild whose picker chose French provisioned English channels
    whenever Discord's own field said en (merlin 2026-12-03). The
    stored ``guild_settings.locale`` (the same source the live bot
    renders) wins; the native signal is only the fallback.
    """
    monkeypatch.setattr(
        "botforge.core.models.db.get_async_database",
        lambda: {"guild_settings": _FakeSettingsCollection("fr")},
    )

    locale = await runner._provision_locale(_FakeGuild(1556, preferred_locale="en"), None)
    assert locale == "fr"  # the stored picker choice wins

    # the explicit --lang still forces everything
    assert await runner._provision_locale(_FakeGuild(1556, preferred_locale="en"), "fr") == "fr"
    assert await runner._provision_locale(_FakeGuild(1556, preferred_locale="en"), "en") == "en"


@pytest.mark.asyncio
async def test_the_native_locale_is_the_fallback(monkeypatch: Any) -> None:
    """No stored setting (a fresh reset): Discord's own signal answers."""
    monkeypatch.setattr(
        "botforge.core.models.db.get_async_database",
        lambda: {"guild_settings": _FakeSettingsCollection("")},
    )
    locale = await runner._provision_locale(_FakeGuild(1556, preferred_locale="fr"), None)
    assert locale == "fr"


@pytest.mark.asyncio
async def test_the_nuke_resets_the_language(monkeypatch: Any) -> None:
    """Regression (owner 2026-12-03): deleting everything resets the lang.

    The nuke's --lang (or the native signal when absent) becomes the
    guild's stored locale; every other action preserves the stored
    choice. The resolved locale provisions the categories, channels
    and posts of everything that follows.
    """
    written: dict[str, Any] = {}

    class _Settings:
        async def replace_one(self, spec: dict[str, Any], doc: dict[str, Any], upsert: bool = False) -> None:
            written.update(doc)

    monkeypatch.setattr("botforge.core.models.db.get_async_database", lambda: {"guild_settings": _Settings()})
    monkeypatch.setattr(
        "botforge.core.models.db.get_async_database",
        lambda: {"guild_settings": _Settings()},
    )

    # --lang forces the nuke's language
    report = await runner.apply_nuke_language_for_guild(_FakeGuild(1, preferred_locale="en"), "fr")
    assert report == "language reset to fr."
    assert written["locale"] == "fr"
    assert written["seeded_by"] == "nuke"

    # no --lang: the native Discord signal answers
    report = await runner.apply_nuke_language_for_guild(_FakeGuild(1, preferred_locale="fr"), None)
    assert report == "language reset to fr."


@pytest.mark.asyncio
async def test_the_install_ends_with_the_admin_surface_operational(
    monkeypatch: Any, _fake_wirings: dict[str, Any]
) -> None:
    """Regression (merlin 2026-12-03): the nuke deletes the bot-admins role.

    An install must end in an OPERATIONAL state: the 🛡-bot-admins
    channel resolved, the role provisioned, the env's BOT_ADMINS synced
    into it — the operator keeps his admin surface after a reinit.
    """
    resolved: list[tuple[str, tuple[str, ...]]] = []

    class _FakeAdminChannelService:
        async def resolve_channel(self, guild_id: str, admin_ids: tuple[str, ...]) -> str:
            resolved.append((guild_id, admin_ids))
            return "999"

    monkeypatch.setattr(
        runner,
        "build_console_wirings",
        lambda client: {
            "registry": type("RegistryStub", (), {"enabled": staticmethod(lambda: ())})(),
            "channel_service": type("ChannelServiceStub", (), {})(),
            "mod_roles_service": type("RolesServiceStub", (), {})(),
            "registration_service": type("RegistrationServiceStub", (), {})(),
            "admin_channel_service": _FakeAdminChannelService(),
            "propagate": lambda registry, games, all_mods, mods, game_keys: (game_keys, mods),
        },
    )
    monkeypatch.setenv("BOT_ADMINS", "867534391436378123")

    async def _fake_roles(bot: Any, guild_id: str, mod_name: str) -> int:
        return 0

    async def _fake_channels(bot: Any, guild_id: str, mod_name: str) -> int:
        return 0

    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_roles", _fake_roles)
    monkeypatch.setattr("botforge.discord.mods_forum.provision_mod_channels", _fake_channels)

    report = await runner.apply_install_for_guild(_FakeGuild(1556), mods=[], games=[])

    assert resolved == [("1556", ("867534391436378123",))]  # the transparency sync rode the install
    assert "admin surface: channel <#999> ensured, 1 BOT_ADMIN(s) synced." in report


class TestGuildAccessPlatformWiring:
    def test_the_headless_wiring_populates_the_platform(self) -> None:
        """The catalogs sync over the platform globals (owner 2026-12-04: empty)."""
        from botforge.discord import wiring

        definition = type("Def", (), {"required_games": ("aoe2",), "default_active": True})()
        registry = type("Registry", (), {"enabled": lambda self: {"kingdom": definition}})()

        runner._wire_guild_access_platform(registry)  # type: ignore[arg-type]
        games, mods = wiring.guild_access_platform()
        try:
            assert "aoe2" in games
            assert mods == ("kingdom",)
        finally:
            wiring.set_guild_access_platform((), (), (), default_games=(), default_mods=())


class TestHeadlessActionWiring:
    def test_the_headless_pin_renders_declared_actions_enabled(self) -> None:
        """A pin built headless carries enabled action buttons (the live bot serves the clicks)."""
        from botforge.discord.views_declared import declare_platform_views
        from botforge.discord.views_routing import action_is_wired

        declare_platform_views(runner.CONFIG_DIR)
        runner._wire_declared_actions_headless()

        assert action_is_wired("menu:admin", "set-language")
        assert action_is_wired("menu:game:aoe2:admin", "import-map")
        assert action_is_wired("menu:game:aoe2:admin", "create-pool")
