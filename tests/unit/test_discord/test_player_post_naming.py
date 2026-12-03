"""The profile post's naming contract (#482): the pseudo, the admin view.

The post's title is ONE source of truth — the identity's own pseudo
(what ``panel:profile`` renders), never a linked account's alias. The
players forum's admin menu carries the rename button (targeted at the
displayed player, the gate re-checked at click time), the profile's
button order, and its own ``:admin`` view id.
"""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from typing import Any


class _User:
    def __init__(self, display_name: str) -> None:
        self.display_name = display_name


class _Identity:
    def __init__(self, names: dict[str, str]) -> None:
        self._names = names

    async def get_user(self, user_id: str) -> _User | None:
        """Serve the stored pseudo; None when the id is unknown."""
        name = self._names.get(user_id)
        return _User(name) if name else None


class _Registration:
    def __init__(self, bindings: list[dict[str, Any]]) -> None:
        self._bindings = bindings

    async def list_bindings_for_game(self, game: str) -> list[dict[str, Any]]:
        """Serve the canned aoe2 bindings."""
        del game
        return self._bindings


def _bot(identity: Any, registration: Any, discord_name: str = "A Discord Name") -> Any:
    return SimpleNamespace(
        identity_service=identity,
        registration_service=registration,
        get_guild=lambda _gid: SimpleNamespace(id=42),
        get_user=lambda uid: SimpleNamespace(display_name=discord_name, name=discord_name),
    )


def _patch_members(monkeypatch: Any, member_names: dict[int, str]) -> None:
    async def _fake_members(guild: Any) -> dict[int, str]:
        del guild
        return member_names

    monkeypatch.setattr("botforge.discord.member_cache.guild_members", _fake_members)

    async def _fake_avatar(guild: Any, user_id: str) -> str:
        del guild, user_id
        return ""

    monkeypatch.setattr("botforge.discord.live_activity._member_avatar", _fake_avatar)


BINDINGS = [
    {
        "user_id": "867534391436378123",
        "profile_id": "848567",
        "profile": {"profile_name": "Merlin Pinpin", "country": "fr"},
    },
    {
        "user_id": "867534391436378123",
        "profile_id": "17190369",
        "profile": {"profile_name": "JeanJack", "country": "fr"},
    },
]


def test_the_post_title_is_the_identity_pseudo_never_an_account_alias(monkeypatch: Any) -> None:
    """One source of truth: the pseudo (`Merlin`), not `JeanJack`."""
    import botforge.discord.live_activity as feed

    _patch_members(monkeypatch, {867534391436378123: "whatever"})
    bot = _bot(
        _Identity({"discord:867534391436378123": "Merlin"}),
        _Registration(BINDINGS),
    )
    users = asyncio.run(feed._guild_users(bot, "42"))
    entry = users["867534391436378123"]
    assert entry["name"] == "Merlin", f"the identity pseudo titles the post — got {entry['name']!r}"
    assert "JeanJack" not in entry["name"] and "Merlin Pinpin" not in entry["name"]


def test_an_unresolved_pseudo_falls_to_the_discord_name_never_an_alias(monkeypatch: Any) -> None:
    """A pseudo the identity cannot resolve floors on the DISCORD name —
    the linked account's alias NEVER lands in the title (#482)."""
    import botforge.discord.live_activity as feed

    _patch_members(monkeypatch, {867534391436378123: "whatever"})
    bot = _bot(_Identity({}), _Registration(BINDINGS), discord_name="A Discord Name")
    users = asyncio.run(feed._guild_users(bot, "42"))
    entry = users["867534391436378123"]
    assert entry["name"] == "A Discord Name", f"the Discord name floors the title — got {entry['name']!r}"
    assert "JeanJack" != entry["name"] and "Merlin Pinpin" != entry["name"]


def test_the_rename_button_targets_the_displayed_player() -> None:
    """The custom_id carries the target; the wire rebuilds it (#482)."""
    from botforge.discord.home import ProfileRenameButton

    bare = ProfileRenameButton("Changer de pseudo")
    targeted = ProfileRenameButton("Changer de pseudo", target="867534391436378123")
    assert bare.item.custom_id == "home:profile:rename", "the profile panel's own rename stays bare"
    assert targeted.item.custom_id == "home:profile:rename:867534391436378123"
    template = re.compile(r"home:profile:rename(?::(?P<target>\d+))?")
    assert template.fullmatch(bare.item.custom_id), "the bare id still matches the template"
    assert template.fullmatch(targeted.item.custom_id), "the targeted id matches the template"


def test_the_admin_menu_carries_the_rename_in_the_profiles_order(monkeypatch: Any) -> None:
    """The players forum's admin menu: add, rename, remove, sync — the
    profile's own order — and its own :admin view id."""
    from botforge.discord.home import _player_menu_bar

    async def _tr_fake(interaction: Any, key: str, fallback: str = "") -> str:
        del interaction
        return fallback

    monkeypatch.setattr("botforge.discord.home.tr", _tr_fake)

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=99),
        client=SimpleNamespace(messages=None, status_service=SimpleNamespace(bot_admins=("99",))),
    )
    view = asyncio.run(_player_menu_bar(interaction, "867534391436378123"))
    rows = [r for r in view.children if hasattr(r, "children")]
    ids = [getattr(item, "custom_id", "") for item in rows[0].children]
    assert ids[0] == "home:profile:add:867534391436378123"
    assert ids[1] == "home:profile:rename:867534391436378123", "the rename rides second, as on panel:profile"
    assert ids[2] == "home:profile:remove:867534391436378123"
    texts = [getattr(item, "content", "") for item in view.children if hasattr(item, "content")]
    assert any("panel:player:aoe2:867534391436378123:admin" in str(t) for t in texts), (
        "the admin menu carries its OWN id (#482) — never the card's"
    )
