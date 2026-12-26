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

import discord
import pytest

from botforge.core.services.i18n import MessageCatalog
from botforge.discord.ui.panels import (
    ChannelDecl,
    ScopeSpec,
    register_scope,
    registered_scopes,
)
from botforge.discord.ui.panels_provisioning import (
    _Platform,
    _sorted_channels,
    provision_scope,
)
from botforge.discord.ui.panels_scopes import scopes_from_config
from tests.mocks.discord_mock import (
    MockCategoryChannel,
    MockGuild,
    MockRole,
    MockTextChannel,
)

CONFIG_DIR = str(Path(__file__).resolve().parents[3] / "config")

# scopes-kingdom-seuls-v1 (Drasah 08/12): the platform folders are no
# longer declared in config/views.yaml on this branch — the fixtures
# below rebuild the RETIRED declarations inline so the provisioning
# contract keeps its coverage (the shapes are the 2026-12-08 removals).


def _decl(
    key: str,
    label_key: str,
    kind: str = "text",
    access: str = "admin",
    position: int | None = None,
) -> ChannelDecl:
    return ChannelDecl(
        key=key, label_key=label_key, kind=kind, access=access, position=position
    )


def _scope(
    scope: str,
    category_key: str,
    *,
    read: tuple[str, ...] = ("bot-admins",),
    write: tuple[str, ...] = ("bot-admins",),
    position: int = 10,
    channels: tuple[ChannelDecl, ...] = (),
) -> ScopeSpec:
    return ScopeSpec(
        scope=scope,
        category_key=category_key,
        category_read=read,
        category_write=write,
        category_admin_only="all" not in read and bool(category_key),
        position=position,
        channels=channels,
    )


ROOT_SCOPE = ScopeSpec(
    scope="root",
    # the old config's root folder: no category — its channels live
    # uncategorised at the guild root (the parser renders the same
    # empty category_key)
    category_key="",
    channels=(
        _decl("general", "ui.panels.channels.general", access="readonly", position=0),
        _decl("discussions", "ui.panels.channels.discussions", access="public", position=1),
    ),
)
BOT_SCOPE = _scope(
    "bot",
    "ui.panels.categories.bot",
    position=10,
    channels=(
        _decl("general", "ui.panels.channels.general", position=0),
        _decl("logs", "ui.panels.channels.logs", position=1),
        _decl("decisions", "ui.panels.channels.decisions", position=2),
        _decl("admin", "ui.panels.channels.admin", position=3),
    ),
)
GAMES_SCOPE = _scope(
    "games",
    "ui.panels.categories.games",
    position=20,
    channels=(
        _decl("general", "ui.panels.channels.general", position=0),
        _decl("admin", "ui.panels.channels.admin", position=1),
        _decl("catalog", "ui.panels.channels.catalog", kind="forum", position=2),
    ),
)
AOE2_SCOPE = _scope(
    "games/aoe2",
    "ui.panels.categories.games_aoe2",
    read=("all",),
    write=("all",),
    position=30,
    channels=(
        _decl("general", "ui.panels.channels.general", access="readonly", position=0),
        _decl("joueurs", "ui.panels.channels.joueurs", kind="forum", access="public", position=1),
        _decl("civs", "ui.panels.channels.civs", kind="forum", access="readonly", position=2),
        _decl("maps", "ui.panels.channels.maps", kind="forum", access="readonly", position=3),
        _decl("map-pools", "ui.panels.channels.map_pools", kind="forum", access="readonly", position=4),
        _decl("admin", "ui.panels.channels.admin", position=5),
    ),
)
MODS_SCOPE = _scope(
    "mods",
    "ui.panels.categories.mods",
    position=40,
    channels=(
        _decl("general", "ui.panels.channels.general", position=0),
        _decl("admin", "ui.panels.channels.admin", position=1),
        _decl("catalog", "ui.panels.channels.mods_catalog", kind="forum", position=2),
    ),
)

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


class TestRootScope:
    @pytest.mark.asyncio
    async def test_the_root_scope_creates_uncategorised_channels(self) -> None:
        guild = MockGuild()
        resolved = await provision_scope(guild, ROOT_SCOPE, "fr", _translate)
        assert set(resolved) == {"general", "discussions"}
        general = next(c for c in guild.text_channels if c.name == "🛡️ général")
        assert general.category is None
        assert len(guild.categories) == 0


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
    async def test_provisioning_is_idempotent(self) -> None:
        guild = MockGuild()
        first = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        second = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        assert first == second
        assert len(guild.channels) == 5  # category + 4 channels (main's bot/general), no duplicates

    @pytest.mark.asyncio
    async def test_the_games_scope_creates_the_forums(self) -> None:
        guild = MockGuild()
        resolved = await provision_scope(guild, AOE2_SCOPE, "en", _translate)
        assert resolved["civs"] and resolved["maps"] and resolved["map-pools"]
        forums = {f.name: f for f in guild.forums}
        # EN locale + main's #405 players forum
        assert set(forums) == {"🏛️ civs", "🌍 maps", "🧱 map pools", "👥 players"}
        for forum in forums.values():
            assert forum.category is not None
            assert forum.category.name == "⚔️ Age of Empires II"  # main's long label



class TestPlatformScopes:
    def test_registration_is_idempotent(self) -> None:
        register_scope(BOT_SCOPE)
        register_scope(AOE2_SCOPE)
        register_scope(BOT_SCOPE)
        register_scope(AOE2_SCOPE)
        keys = [spec.scope for spec in registered_scopes()]
        assert keys.count("bot") == 1
        assert keys.count("games/aoe2") == 1

    def test_the_branch_config_declares_the_aoe2_folder_only(self) -> None:
        # scopes-kingdom-seuls-v1 (Drasah 08/12) retired the platform
        # folders; aoe2-retour-testing-v1 (Drasah 08/12) restores the
        # ONE game folder the testing guild runs — sunk to the tail
        # (position 90), per-guild by construction (grants + the
        # console's category convergence, #507 interim)
        scopes = scopes_from_config(CONFIG_DIR)
        assert set(scopes) == {"games/aoe2"}
        assert scopes["games/aoe2"].position == 90
        assert scopes["games/aoe2"].category_bottom is True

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


_READONLY_ROOM_SCOPE = None
def _readonly_room_scope() -> Any:
    """A gated folder with one readonly room - the machine-room fixture.

    The platform's games scope no longer carries a readonly room on
    main's owner shape (2026-12-03: the platform scopes are private,
    their rooms admin-banded), so the gate tests build their own scope.
    """
    from botforge.discord.ui.panels import ChannelDecl, ScopeSpec

    return ScopeSpec(
        scope="games",
        category_key="ui.panels.categories.games",
        channels=(ChannelDecl(key="general", label_key="ui.panels.channels.general", access="readonly"),),
        category_admin_only=True,
    )


_READONLY_ROOM_SCOPE = _readonly_room_scope()


class TestCategoryGate:
    """The machine-room rule (Drasah 18/11): a scope's category may
    declare itself staff-only — the folder's front door hides from
    @everyone, and the rooms' public bands follow the door (a plain
    readonly band would pierce the gate — an explicit channel
    overwrite nullifies the category's in Discord's resolution)."""

    def test_the_games_scope_declares_the_gate(self) -> None:
        assert GAMES_SCOPE.category_admin_only is True
        assert ROOT_SCOPE.category_admin_only is False
        # main's owner shape (2026-12-03): the platform scopes (bot,
        # games, mods) are private bot-admins - the admin spelling rides
        # category_access, the gate is the same
        assert BOT_SCOPE.category_admin_only is True

    @pytest.mark.asyncio
    async def test_a_gated_scope_denies_everyone_on_its_category(self) -> None:
        guild = MockGuild()
        await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
        assert guild.categories
        category = guild.categories[0]
        assert isinstance(category, MockCategoryChannel)
        everyone = category.permission_overwrite_for(guild.default_role)
        assert everyone is not None
        assert everyone.view_channel is False
        # the bot operates its own category — including creating and
        # purging the rooms inside a private folder (#413)
        me = category.permission_overwrite_for(guild.me)
        assert me is not None
        assert me.view_channel is True
        assert me.manage_channels is True

    @pytest.mark.asyncio
    async def test_an_open_scope_keeps_its_category_public(self) -> None:
        guild = MockGuild()
        # main's owner shape gates the platform scopes (bot included) -
        # the ROOT scope stays the open counterexample
        await provision_scope(guild, ROOT_SCOPE, "fr", _translate)
        assert not guild.categories
    @pytest.mark.asyncio
    async def test_the_gate_grants_the_resolved_view_roles(self) -> None:
        from botforge.discord.ui.panels import ScopeSpec

        role = MockRole(name="Kingdom Admin")
        guild = MockGuild()
        guild._roles[role.id] = role
        spec = ScopeSpec(
            scope="mod/test",
            category_key="Test Home",
            category_admin_only=True,
            category_view_role_ids=(str(role.id),),
        )
        await provision_scope(guild, spec, "fr", _translate)
        assert guild.categories
        grant = guild.categories[0].permission_overwrite_for(role)
        assert grant is not None
        assert grant.view_channel is True

    @pytest.mark.asyncio
    async def test_an_admin_only_group_gates_its_own_category(self) -> None:
        """A channel group declared admin_only gates its category too —
        not only its channels (the console's blocker, #413)."""
        from botforge.discord.ui.panels import ChannelDecl, ScopeSpec

        role = MockRole(name="Kingdom Admin")
        guild = MockGuild()
        guild._roles[role.id] = role
        spec = ScopeSpec(
            scope="mod/test",
            category_key="Test Home",
            channels=(
                ChannelDecl(
                    key="settings",
                    label_key="settings",
                    group="Admin",
                    group_admin_only=True,
                    access="admin",
                    view_role_ids=(str(role.id),),
                ),
            ),
        )
        await provision_scope(guild, spec, "fr", _translate)
        admin_cat = next(c for c in guild.categories if c.name == "Admin")
        everyone = admin_cat.permission_overwrite_for(guild.default_role)
        assert everyone is not None
        assert everyone.view_channel is False
        me = admin_cat.permission_overwrite_for(guild.me)
        assert me is not None
        assert me.view_channel is True
        assert me.manage_channels is True
        grant = admin_cat.permission_overwrite_for(role)
        assert grant is not None
        assert grant.view_channel is True

    @pytest.mark.asyncio
    async def test_an_open_group_keeps_its_category_public(self) -> None:
        from botforge.discord.ui.panels import ChannelDecl, ScopeSpec

        guild = MockGuild()
        spec = ScopeSpec(
            scope="mod/test",
            category_key="Test Home",
            channels=(ChannelDecl(key="general", label_key="general", group="Public"),),
        )
        await provision_scope(guild, spec, "fr", _translate)
        public_cat = next(c for c in guild.categories if c.name == "Public")
        assert public_cat.permission_overwrite_for(guild.default_role) is None

    @pytest.mark.asyncio
    async def test_install_gates_and_uninstall_restores_platform_categories(self) -> None:
        """The install rule: installing a mod gates every platform scope's
        category (bot allow with manage_channels + @everyone deny); the
        uninstall of the last mod restores the normal (public) rights."""
        from botforge.discord.ui.panels_provisioning import set_platform_categories_private

        register_scope(BOT_SCOPE)
        register_scope(GAMES_SCOPE)
        guild = MockGuild()
        await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
        for scope, spec in (("bot", BOT_SCOPE), ("games", GAMES_SCOPE)):
            cat = next(c for c in guild.categories if c.name == _translate(spec.category_key, "fr"))
            _STORED[f"{scope}:category"] = str(cat.id)
        n = await set_platform_categories_private(guild, True)
        assert n >= 2
        for cat in guild.categories:
            everyone = cat.permission_overwrite_for(guild.default_role)
            me = cat.permission_overwrite_for(guild.me)
            assert everyone is not None and everyone.view_channel is False
            assert me is not None and me.view_channel is True and me.manage_channels is True
        await set_platform_categories_private(guild, False)
        for cat in guild.categories:
            everyone = cat.permission_overwrite_for(guild.default_role)
            assert everyone is None or everyone.view_channel is not False

    @pytest.mark.asyncio
    async def test_install_gates_categories_without_stored_ids_by_name(self) -> None:
        """The name fallback: a guild whose ids were never persisted still
        gets gated — the platform categories resolve by their translated
        name (the fr/en renders of the declared category key) when the
        stored id is missing (the Kingdoms - Tests guild case)."""
        from botforge.discord.ui.panels_provisioning import set_platform_categories_private

        register_scope(BOT_SCOPE)
        guild = MockGuild()
        await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        assert _STORED == {}, "no stored id: the resolution was never persisted"
        n = await set_platform_categories_private(guild, True)
        assert n >= 1
        cat = next(
            c for c in guild.categories if c.name == _translate(BOT_SCOPE.category_key, "fr")
        )
        everyone = cat.permission_overwrite_for(guild.default_role)
        me = cat.permission_overwrite_for(guild.me)
        assert everyone is not None and everyone.view_channel is False
        assert me is not None and me.view_channel is True and me.manage_channels is True
        await set_platform_categories_private(guild, False)
        assert cat.permission_overwrite_for(guild.default_role) is None

    @pytest.mark.asyncio
    async def test_the_rooms_follow_the_front_door_of_the_gate(self) -> None:
        """The room follows its folder (machine-room, completed): a
        readonly room inside a gated category carries the @everyone
        view deny too — an explicit channel overwrite NULLIFIES the
        category's in Discord's resolution, so a plain readonly band
        would pierce the gate and show the whole folder to passers-by
        (the games/aoe2 case: a brand-new member saw a staff-only
        category with its public rooms)."""
        guild = MockGuild()
        await provision_scope(guild, _READONLY_ROOM_SCOPE, "fr", _translate)
        general = discord.utils.get(guild.text_channels, category=guild.categories[0])
        assert general is not None
        overwrite = general.permission_overwrite_for(guild.default_role)
        assert overwrite is not None
        assert overwrite.view_channel is False
        assert overwrite.send_messages is False
        assert overwrite.add_reactions is True

    @pytest.mark.asyncio
    async def test_an_open_folder_keeps_the_plain_readonly_band(self) -> None:
        """The reverse direction: a PUBLIC category's readonly rooms keep
        the plain band (send denied, view open) — the rule adds nothing
        to an open folder."""
        from botforge.discord.ui.panels_provisioning import _restore_category_access

        guild = MockGuild()
        await provision_scope(guild, _READONLY_ROOM_SCOPE, "fr", _translate)
        general = discord.utils.get(guild.text_channels, category=guild.categories[0])
        assert general is not None
        # the uninstall restore lifts the front door…
        await _restore_category_access(guild, str(guild.categories[0].id))
        # …and the next band pass reads the live state: plain readonly again
        decl = next(d for d in _sorted_channels(_readonly_room_scope()) if d.key == "general")
        from botforge.discord.ui.panels_provisioning import _apply_access

        await _apply_access(guild, str(general.id), decl)
        overwrite = general.permission_overwrite_for(guild.default_role)
        assert overwrite is not None
        assert overwrite.view_channel is not False
        assert overwrite.send_messages is False

    @pytest.mark.asyncio
    async def test_an_admin_only_group_gate_covers_its_readonly_rooms(self) -> None:
        """A gated GROUP category gates its readonly rooms too — the door
        of a staff room inside a staff folder stays shut on both levels."""
        from botforge.discord.ui.panels import ChannelDecl, ScopeSpec

        guild = MockGuild()
        spec = ScopeSpec(
            scope="mod/test",
            category_key="Test Home",
            channels=(
                ChannelDecl(
                    key="logs",
                    label_key="logs",
                    group="Machine",
                    group_admin_only=True,
                    access="readonly",
                ),
            ),
        )
        await provision_scope(guild, spec, "fr", _translate)
        machine_cat = next(c for c in guild.categories if c.name == "Machine")
        room = next(ch for ch in guild.text_channels if ch.category is machine_cat)
        overwrite = room.permission_overwrite_for(guild.default_role)
        assert overwrite is not None
        assert overwrite.view_channel is False
        assert overwrite.send_messages is False

    @pytest.mark.asyncio
    async def test_the_install_pass_heals_the_pierced_rooms(self) -> None:
        """The install rule heals rooms provisioned BEFORE the rule (the
        pierced-bands era): gating the categories re-reads the live
        door and re-writes each room's band gated; the uninstall
        restore writes the plain bands back."""
        from botforge.discord.ui.panels import register_scope
        from botforge.discord.ui.panels_provisioning import set_platform_categories_private

        # main's platform games scope carries no readonly room anymore -
        # the fixture overrides the registry so the heal pass re-bands
        # OUR readonly room, not the platform's admin one
        register_scope(_READONLY_ROOM_SCOPE)
        guild = MockGuild()
        await provision_scope(guild, _READONLY_ROOM_SCOPE, "fr", _translate)
        general = discord.utils.get(guild.text_channels, category=guild.categories[0])
        assert general is not None
        cat_id = str(guild.categories[0].id)
        _STORED["games:category"] = cat_id
        _STORED["games:general"] = str(general.id)
        # the pre-rule pierced band: readonly WITHOUT the view deny
        general._permissions[(guild.default_role.id, True)] = None
        n = await set_platform_categories_private(guild, True)
        assert n >= 1
        overwrite = general.permission_overwrite_for(guild.default_role)
        assert overwrite is not None and overwrite.view_channel is False
        await set_platform_categories_private(guild, False)
        overwrite = general.permission_overwrite_for(guild.default_role)
        assert overwrite is not None and overwrite.view_channel is not False


@pytest.mark.asyncio
async def test_the_home_policy_follows_the_machine_room_door() -> None:
    """The home is public by design — but folded into a gated folder
    (machine-room-v1) its read-only band must NOT pierce the door: the
    @everyone overwrite leaves the view UNSET so the room inherits the
    category's deny. An open folder keeps the plain public band."""
    from botforge.discord.pinned_views import apply_read_only_policy
    from botforge.discord.ui.panels_provisioning import _restore_category_access

    guild = MockGuild()
    await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
    category = guild.categories[0]
    home = MockTextChannel(name="🏛-home", guild=guild, category=category)
    guild._channels[home.id] = home
    await apply_read_only_policy(guild, home, "home", "1")
    # the owner rule (19/12): inside the gated folder the room carries
    # NO @everyone overwrite at all — pure sync with the door
    assert home.permission_overwrite_for(guild.default_role) is None
    # the reverse: the door restored, the band re-opens — WITHOUT any view
    # bit: a public room needs no allow, and a channel-level @everyone
    # overwrite would pierce a gated folder whatever the bit says
    await _restore_category_access(guild, str(category.id))
    await apply_read_only_policy(guild, home, "home", "1")
    overwrite = home.permission_overwrite_for(guild.default_role)
    assert overwrite is not None
    assert overwrite.view_channel is None


@pytest.mark.asyncio
async def test_a_stale_category_id_retries_the_gate() -> None:
    """A 404 mid-REINIT storm (the stale gateway id) must not swallow the
    gate: the band re-resolves the LIVE category and re-runs — the deny
    lands instead of leaving the folder published."""
    from botforge.discord.ui.panels_provisioning import _apply_category_access

    guild = MockGuild()
    category = MockCategoryChannel(name="staff", guild=guild)
    guild._channels[category.id] = category
    calls = {"n": 0}
    set_permissions = category.set_permissions

    from types import SimpleNamespace

    async def _storm_once(target: Any, overwrite: Any = None, **kwargs: Any) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise discord.NotFound(SimpleNamespace(status=404), {"code": 10003})
        await set_permissions(target, overwrite=overwrite, **kwargs)

    category.set_permissions = _storm_once  # type: ignore[method-assign]
    await _apply_category_access(guild, str(category.id))
    assert calls["n"] >= 2
    everyone = category.permission_overwrite_for(guild.default_role)
    assert everyone is not None
    assert everyone.view_channel is False


@pytest.mark.asyncio
async def test_a_lost_category_gate_is_reasserted() -> None:
    """The gate is a state, not an event: a lost @everyone deny (a manual
    permission edit, a swallowed storm failure) is re-written by the next
    gate pass — the folder never stays published by accident."""
    from botforge.discord.ui.panels_provisioning import _apply_category_access

    guild = MockGuild()
    category = MockCategoryChannel(name="staff", guild=guild)
    guild._channels[category.id] = category
    await _apply_category_access(guild, str(category.id))
    # the manual loss: someone lifted @everyone's deny
    category._permissions[(guild.default_role.id, True)] = None
    await _apply_category_access(guild, str(category.id))
    everyone = category.permission_overwrite_for(guild.default_role)
    assert everyone is not None
    assert everyone.view_channel is False

@pytest.mark.asyncio
async def test_the_sweep_deletes_the_orphaned_declared_shell() -> None:
    """provision-lease-v1: the declaration wins — a channel carrying a
    declared label but not being the live resolution (the REINIT
    shells) is swept; the live placement is untouched."""
    from botforge.discord.ui.panels_provisioning import _sweep_declared_orphans

    guild = MockGuild()
    resolved = await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
    label = _translate(GAMES_SCOPE.channels[0].label_key, "fr")
    # the REAL prod shape: the live guild slugs the name (spaces to dashes)
    orphan = MockTextChannel(name=label.lower().replace(" ", "-"), guild=guild)
    guild._channels[orphan.id] = orphan
    deleted: list[int] = []

    async def _delete(**kwargs: Any) -> None:
        del kwargs
        deleted.append(orphan.id)

    orphan.delete = _delete  # type: ignore[method-assign]
    swept = await _sweep_declared_orphans(guild, GAMES_SCOPE, resolved, "fr", _translate)
    assert swept >= 1
    assert deleted == [orphan.id]
    # the live resolution survives the sweep
    live = guild.get_channel(int(resolved[GAMES_SCOPE.channels[0].key]))
    assert live is not None


@pytest.mark.asyncio
async def test_the_manual_salons_are_never_swept() -> None:
    """The MANUAL salons (the Panthéon) are the operator's — the sweep
    never touches them, even when they carry a declared label."""
    from botforge.discord.ui.panels import ChannelDecl, ScopeSpec
    from botforge.discord.ui.panels_provisioning import _sweep_declared_orphans

    spec = ScopeSpec(
        scope="mod/test",
        category_key="Test Home",
        channels=(ChannelDecl(key="pantheon", label_key="panthéon", manual=True),),
    )
    guild = MockGuild()
    pantheon = MockTextChannel(name="panthéon", guild=guild)
    guild._channels[pantheon.id] = pantheon

    async def _delete(**kwargs: Any) -> None:
        raise AssertionError("the manual salon must never be swept")

    pantheon.delete = _delete  # type: ignore[method-assign]
    swept = await _sweep_declared_orphans(
        guild, spec, {"pantheon": ""}, "fr", lambda key, locale: key
    )
    assert swept == 0


@pytest.mark.asyncio
async def test_the_verify_reports_a_lost_gate() -> None:
    """provision-lease-v1: a pass ends VERIFIED — a lost @everyone deny
    on a gated scope's category is reported, and a converged guild
    reports nothing."""
    from botforge.discord.ui.panels import register_scope
    from botforge.discord.ui.panels_provisioning import verify_provisioning

    register_scope(GAMES_SCOPE)
    guild = MockGuild()
    resolved = await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
    _STORED["games:category"] = resolved["category"]
    _STORED["games:general"] = resolved["general"]
    assert await verify_provisioning(guild, "fr", _translate) == []
    # the lost gate: someone lifted @everyone's deny
    guild.categories[0]._permissions[(guild.default_role.id, True)] = None
    divergences = await verify_provisioning(guild, "fr", _translate)
    assert any("gate is missing" in item for item in divergences)


@pytest.mark.asyncio
async def test_the_static_pins_stand_down_during_a_reinit(monkeypatch: Any) -> None:
    """A guarded guild heals nothing — the pins pass skips instead of
    re-creating the very surfaces the nuke just deleted."""
    import botforge.core.services.reinit_guard as guard
    from botforge.discord.static_pins import ensure_static_pin

    async def _guarded(guild_id: str) -> bool:
        return True

    monkeypatch.setattr(guard, "reinit_in_progress", _guarded)

    class _Spec:
        key = "test:pin"

        async def resolve_channel(self, guild_id: str) -> str | None:
            raise AssertionError("the guard must skip BEFORE any resolution")

    assert await ensure_static_pin(None, _Spec(), "1") is False  # type: ignore[arg-type]

@pytest.mark.asyncio
async def test_the_boot_pass_gates_platform_categories_when_a_mod_is_installed(monkeypatch: Any) -> None:
    """The install rule is state-driven, not only event-driven: at boot,
    every guild with a mod installed gets the platform categories gated
    (the install event may predate the stored ids — the name fallback
    resolves them). A guild with no mod keeps the normal rights."""
    from types import SimpleNamespace

    import botforge.discord.wiring as wiring_mod
    from botforge.discord.bot import factory
    from botforge.discord.ui import panels_provisioning

    guild = MockGuild()
    bot = SimpleNamespace(guilds=[guild])

    class _Access:
        def __init__(self, mods: tuple[str, ...]) -> None:
            self._mods = mods

        async def enabled_mods(self, guild_id: str) -> tuple[str, ...]:
            return self._mods

    calls: list[tuple[str, bool]] = []

    async def _fake_gate(g: Any, private: bool) -> int:
        calls.append((str(g.id), private))
        return 1

    monkeypatch.setattr(panels_provisioning, "set_platform_categories_private", _fake_gate)
    monkeypatch.setattr(wiring_mod, "build_guild_access_service", lambda: _Access(("kingdom",)))
    await factory._boot_gate_platform_categories(bot)
    assert calls == [(str(guild.id), True)]

    monkeypatch.setattr(wiring_mod, "build_guild_access_service", lambda: _Access(()))
    calls.clear()
    await factory._boot_gate_platform_categories(bot)
    assert calls == []


class TestSidebarOrder:
    """conscription-4-salons (Drasah 20/11): the sidebar IS the journey —
    the declared order is applied to Discord's stored positions, so an
    adopted channel (renamed in place, history's order) ends up where
    the tree rules say, not where chance left it."""

    @pytest.mark.asyncio
    async def test_provisioning_reorders_adopted_channels(self) -> None:
        guild = MockGuild()
        expected = [_translate(d.label_key, "fr") for d in _sorted_channels(BOT_SCOPE)]
        assert len(expected) >= 2
        # history's order: the channels exist, REVERSED (an adopted
        # channel keeps the position it was born with)
        for index, name in enumerate(reversed(expected)):
            stray = MockTextChannel(name=name, guild=guild, position=index)
            guild._channels[stray.id] = stray
        resolved = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        in_folder = sorted(
            (c for c in guild.text_channels if c.category is not None),
            key=lambda c: getattr(c, "position", 0),
        )
        assert [c.name for c in in_folder] == expected
        assert all(int(resolved[d.key]) for d in _sorted_channels(BOT_SCOPE))

    @pytest.mark.asyncio
    async def test_the_order_pass_is_idempotent_repin(self) -> None:
        guild = MockGuild()
        first = await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        positions = {
            key: getattr(guild.get_channel(int(cid)), "position", None)
            for key, cid in first.items()
            if key != "category"
        }
        await provision_scope(guild, BOT_SCOPE, "fr", _translate)
        positions_again = {
            key: getattr(guild.get_channel(int(cid)), "position", None)
            for key, cid in first.items()
            if key != "category"
        }
        assert positions == positions_again

    @pytest.mark.asyncio
    async def test_reorder_channels_moves_only_the_drifted(self) -> None:
        guild = MockGuild()
        platform: Any = _Platform(guild)
        category_id = await platform.ensure_category("parcours")
        stay = MockTextChannel(name="stay", guild=guild, category=None)
        move = MockTextChannel(name="move", guild=guild, category=None)
        guild._channels[stay.id] = stay
        guild._channels[move.id] = move
        stay.position = 0
        move.position = 1
        # already in order: no edit at all
        await platform.reorder_channels(category_id, [str(stay.id), str(move.id)])
        await platform.reorder_channels(category_id, [str(move.id), str(stay.id)])
        assert move.position == 0
        assert stay.position == 1


class _TailGroupChannel:
    """A mod channel category whose group is declared in the tail band."""

    def __init__(self, group: str) -> None:
        self.group = group
        self.group_bottom = True


class _TailModDefinition:
    channel_categories = (_TailGroupChannel("admin"),)


class _TailRegistry:
    def enabled(self) -> dict[str, Any]:
        return {"kingdom": _TailModDefinition()}


class _TailBot:
    registry = _TailRegistry()


class _TailGuild:
    id = 1556380699282636850


class TestTheTailContract:
    """sidebar-contract-v3 (Drasah 08/12, la règle d'or de la queue).

    La queue ferme la sidebar comme « la structure jouable, puis la
    plomberie, puis les réserves » : les groupes bottom du mod (admin),
    puis les scopes plateforme bottom (le dossier aoe2), puis le home
    du mod en TOUT DERNIER — la réserve Kingdom referme la sidebar, le
    dossier de jeu vit juste devant, jamais dessous.
    """

    @pytest.mark.asyncio
    async def test_the_home_reserve_closes_the_sidebar_behind_the_plumbing(self) -> None:
        from botforge.discord.ui.panels_provisioning import _bottom_category_ids

        register_scope(scopes_from_config(CONFIG_DIR)["games/aoe2"])
        _STORED["mod/kingdom:cat:admin"] = "901"
        _STORED["games/aoe2:category"] = "902"
        _STORED["mod/kingdom:category"] = "903"
        ids = await _bottom_category_ids(_TailBot(), _TailGuild())  # type: ignore[arg-type]
        assert ids == ["901", "902", "903"], (
            "the tail closes as admin group, plumbing, then the home reserve LAST"
        )


@pytest.mark.asyncio
async def test_the_sweep_never_crosses_a_foreign_folder() -> None:
    """The 19/12 boot's lesson: the mod/kingdom sweep ate games/aoe2's
    general and admin — a declared label inside ANOTHER scope's folder is
    that scope's room, never this scope's orphan."""
    from botforge.discord.ui.panels_provisioning import _sweep_declared_orphans

    guild = MockGuild()
    resolved = await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
    label = _translate(GAMES_SCOPE.channels[0].label_key, "fr")
    foreign = MockCategoryChannel(name="foreign", guild=guild)
    guild._channels[foreign.id] = foreign
    stranger = MockTextChannel(name=label.lower().replace(" ", "-"), guild=guild, category=foreign)
    guild._channels[stranger.id] = stranger

    async def _delete(**kwargs: Any) -> None:
        raise AssertionError("a foreign folder's room is never this scope's shell")

    stranger.delete = _delete  # type: ignore[method-assign]
    swept = await _sweep_declared_orphans(guild, GAMES_SCOPE, resolved, "fr", _translate)
    assert swept == 0


@pytest.mark.asyncio
async def test_the_verify_reports_a_room_that_pierces_its_folder() -> None:
    """The owner's invariant (Drasah 19/12): a gated folder's rooms never
    pierce the door — a channel-level @everyone overwrite that does not
    DENY the view (an allow, or a mute band with the bit unset) publishes
    the room to every passer-by. The verify names it LOUD."""
    from botforge.discord.ui.panels import register_scope
    from botforge.discord.ui.panels_provisioning import verify_provisioning

    register_scope(GAMES_SCOPE)
    guild = MockGuild()
    resolved = await provision_scope(guild, GAMES_SCOPE, "fr", _translate)
    _STORED["games:category"] = resolved["category"]
    _STORED["games:general"] = resolved["general"]
    assert await verify_provisioning(guild, "fr", _translate) == []
    # the pierced band: a policy pass wrote a view-unset overwrite on a
    # room inside the gated folder
    general = guild.get_channel(int(resolved["general"]))
    general._permissions[(guild.default_role.id, True)] = discord.PermissionOverwrite(
        send_messages=False
    )
    divergences = await verify_provisioning(guild, "fr", _translate)
    assert any("pierces its folder" in item for item in divergences)


@pytest.mark.asyncio
async def test_the_verify_reports_a_lost_group_gate() -> None:
    """The group folders gate their category (the parser derives the flag
    from the access contract) — the verify watches every gated door, not
    only the home's."""
    from botforge.discord.ui.panels import ChannelDecl, ScopeSpec, register_scope
    from botforge.discord.ui.panels_provisioning import verify_provisioning

    spec = ScopeSpec(
        scope="mod/test",
        category_key="Test Home",
        category_read=("bot-admins",),
        category_write=("bot-admins",),
        position=10,
        channels=(
            ChannelDecl(
                key="desk",
                label_key="desk",
                kind="text",
                access="admin",
                group="staff",
                group_admin_only=True,
                group_view_role_ids=("1",),
            ),
        ),
    )
    register_scope(spec)
    guild = MockGuild()
    resolved = await provision_scope(guild, spec, "fr", _translate)
    assert resolved.get("cat:staff"), "the group folder must resolve"
    _STORED["mod/test:category"] = resolved["category"]
    _STORED["mod/test:cat:staff"] = resolved["cat:staff"]
    _STORED["mod/test:desk"] = resolved["desk"]
    assert not any(
        "group's category gate" in item
        for item in await verify_provisioning(guild, "fr", _translate)
    )
    # the lost group gate: someone lifted the folder's deny
    folder = guild.get_channel(int(resolved["cat:staff"]))
    folder._permissions[(guild.default_role.id, True)] = None
    divergences = await verify_provisioning(guild, "fr", _translate)
    assert any("group's category gate" in item for item in divergences)


@pytest.mark.asyncio
async def test_the_category_band_converges_away_stale_role_keys() -> None:
    """The band is the WHOLE truth of the folder (Drasah 19/12, the
    week-long leak): an additive band never takes keys back — the
    pre-fix king/lord allows stayed glued through every pass. Every
    undeclared role overwrite goes."""
    from botforge.discord.ui.panels_provisioning import _apply_category_access_band

    guild = MockGuild()
    stale = MockRole(name="stale_key", id=101)
    kept = MockRole(name="kept_key", id=102)

    class _Folder(MockCategoryChannel):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            self._ow: dict[Any, Any] = {}

        @property
        def overwrites(self) -> dict[Any, Any]:
            return dict(self._ow)

        async def set_permissions(
            self, target: Any, overwrite: Any = None, **kwargs: Any
        ) -> None:
            if overwrite is None:
                self._ow.pop(target, None)
            else:
                self._ow[target] = overwrite

    folder = _Folder(name="staff", guild=guild)
    folder._ow[stale] = discord.PermissionOverwrite(view_channel=True)
    await _apply_category_access_band(guild, folder, (str(kept.id),), (str(kept.id),), ())
    assert stale not in folder._ow, "the stale key must be taken back"
    assert any(
        getattr(target, "id", None) == kept.id for target in folder._ow
    ), "the declared key stays"
