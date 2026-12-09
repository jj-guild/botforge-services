"""adm-audit-v2 — the ADM's machine dump: faithful, ordered, read-only.

Drasah 09/12, la règle d'or de l'ADM : le simulateur n'invente rien —
chaque salon, rôle et gate affiché doit venir du dump machine du
Discord déployé. Ce test verrouille la promesse : ordre réel (les
positions), gates résolues (les overwrites par cible), le CONTENU
(messages, embeds, composants, forums) et strictement AUCUNE écriture
sur la guilde.
"""

from __future__ import annotations

import datetime
from typing import Any

import pytest

from tests.mocks.discord_mock import (
    MockCategoryChannel,
    MockGuild,
    MockMember,
    MockRole,
    MockTextChannel,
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
    """Every adm-audit test resolves from an empty store unless set."""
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


async def _build_guild() -> MockGuild:
    """A Kingdom-flavoured guild: roles, two categories, gates, a member."""
    import discord

    guild = MockGuild()
    bot_admins = MockRole(name="bot-admins", id=2001, position=5)
    kingdom = MockRole(name="kingdom", id=2002, position=3)
    guild._roles[bot_admins.id] = bot_admins
    guild._roles[kingdom.id] = kingdom

    aoe2 = MockCategoryChannel(name="AoE2", id=3001, guild=guild, position=5)
    home = MockCategoryChannel(name="Kingdom", id=3002, guild=guild, position=90)
    guild._channels[aoe2.id] = aoe2
    guild._channels[home.id] = home

    joueurs = MockTextChannel(name="joueurs", id=4001, guild=guild, category=aoe2, position=0)
    aoe2.add_channel(joueurs)
    guild._channels[joueurs.id] = joueurs
    root = MockTextChannel(name="general", id=4002, guild=guild, position=1)
    guild._channels[root.id] = root

    await aoe2.set_permissions(guild.default_role, discord.PermissionOverwrite(view_channel=False))
    await aoe2.set_permissions(bot_admins, discord.PermissionOverwrite(view_channel=True))
    await joueurs.set_permissions(guild.default_role, discord.PermissionOverwrite(view_channel=False))
    member = MockMember(id=5001, name="drasah", guild=guild)
    guild._members[member.id] = member
    await joueurs.set_permissions(member, discord.PermissionOverwrite(view_channel=True))
    return guild


def _gates(entries: list[dict[str, Any]]) -> dict[tuple[str, str], Any]:
    """Index one dump's overwrites by (kind, name) for compact asserts."""
    return {(o["kind"], o["name"]): o["view_channel"] for o in entries}


class _AsyncIter:
    """A minimal async iterator over a fixed list."""

    def __init__(self, items: list[Any]) -> None:
        self._items = items
        self._index = 0

    def __aiter__(self) -> _AsyncIter:
        return self

    async def __anext__(self) -> Any:
        if self._index >= len(self._items):
            raise StopAsyncIteration
        item = self._items[self._index]
        self._index += 1
        return item


class _FakeAuthor:
    def __init__(self, name: str, cid: int, bot: bool = False) -> None:
        self.name = name
        self.id = cid
        self.bot = bot

    def __str__(self) -> str:
        return self.name


class _FakeComponentItem:
    def __init__(self, label: str, disabled: bool = False) -> None:
        self.type = "Button"
        self.label = label
        self.disabled = disabled
        self.custom_id = f"console:{label}"
        self.emoji = "🔎"


class _FakeRow:
    def __init__(self, items: list[Any]) -> None:
        self.type = "ActionRow"
        self.children = items


class _FakeMessage:
    def __init__(self, cid: int, content: str, *, pinned: bool = False) -> None:
        self.id = cid
        self.content = content
        self.author = _FakeAuthor("Drasah-Kingdoms", 9001, bot=True)
        self.created_at = datetime.datetime(2026, 12, 9, 3, 45, 9, tzinfo=datetime.UTC)
        self.pinned = pinned
        self.type = "default"
        self.edited_at = None
        self.embeds = []
        self.components = []
        self.attachments = []
        self.reactions = []


class _FakeChannel:
    """A content-bearing channel: history, tags and forum posts."""

    def __init__(
        self,
        name: str,
        cid: int,
        messages: list[Any] | None = None,
        *,
        ctype: str = "text",
        tags: list[Any] | None = None,
        threads: list[Any] | None = None,
    ) -> None:
        self.id = cid
        self.name = name
        self.type = ctype
        self.position = 0
        self.category_id = None
        self.topic = "the pinned panels live here"
        self.nsfw = False
        self.description = "" if ctype != "forum" else "the forum's description"
        self.overwrites = {}
        self._messages = list(messages or [])
        self.available_tags = list(tags or [])
        self.threads = list(threads or [])

    def history(self, limit: int | None = None, oldest_first: bool = True) -> _AsyncIter:
        del limit, oldest_first
        return _AsyncIter(self._messages)


class _FakeTag:
    def __init__(self, name: str, cid: int) -> None:
        self.name = name
        self.id = cid
        self.emoji = "🏷️"


class _FakeThread:
    def __init__(self, name: str, cid: int, messages: list[Any]) -> None:
        self.id = cid
        self.name = name
        self.type = "public_thread"
        self.position = 0
        self.topic = ""
        self.nsfw = False
        self.description = ""
        self.overwrites = {}
        self.archived = False
        self.locked = False
        self.owner_id = 9001
        self._messages = messages

    def history(self, limit: int | None = None, oldest_first: bool = True) -> _AsyncIter:
        del limit, oldest_first
        return _AsyncIter(self._messages)


class TestTheDump:
    @pytest.mark.asyncio
    async def test_the_dump_orders_channels_and_resolves_the_gates(self) -> None:
        from botforge.discord.adm_audit import build_adm_audit

        guild = await _build_guild()
        bot = _Bot(guild, mods=("kingdom",))
        _STORED["mod/kingdom:category"] = "3002"

        audit = await build_adm_audit(guild, bot)  # type: ignore[arg-type]

        assert [c["name"] for c in audit["categories"]] == ["AoE2", "Kingdom"]
        assert [c["name"] for c in audit["root_channels"]] == ["general"]
        aoe2 = audit["categories"][0]
        assert [c["name"] for c in aoe2["channels"]] == ["joueurs"]
        category_gates = _gates(aoe2["overwrites"])
        assert category_gates[("everyone", "@everyone")] is False
        assert category_gates[("role", "bot-admins")] is True
        channel_gates = _gates(aoe2["channels"][0]["overwrites"])
        assert channel_gates[("everyone", "@everyone")] is False
        assert channel_gates[("member", "drasah")] is True
        assert audit["meta"]["source"] == "adm-audit-v2"
        assert "simulation" in audit["meta"]["usage"]["purpose"]
        assert any("merge categories" in line for line in audit["meta"]["usage"]["how_to_read"])
        assert audit["meta"]["installed_mods"] == ["kingdom"]
        assert audit["meta"]["machine_room"] == {"id": 3002, "name": "Kingdom"}
        assert [r["name"] for r in audit["roles"]] == ["bot-admins", "kingdom"]
        assert all("color" in role for role in audit["roles"])
        assert audit["meta"]["emojis"] == []

    @pytest.mark.asyncio
    async def test_the_dump_is_strictly_read_only(self) -> None:
        from botforge.discord.adm_audit import build_adm_audit

        guild = await _build_guild()
        bot = _Bot(guild, mods=("kingdom",))

        before = {
            cid: sorted(
                (key, str(overwrite))
                for key, overwrite in (getattr(c, "_permissions", None) or {}).items()
            )
            for cid, c in guild._channels.items()
        }
        await build_adm_audit(guild, bot)  # type: ignore[arg-type]
        await build_adm_audit(guild, bot)  # type: ignore[arg-type]
        after = {
            cid: sorted(
                (key, str(overwrite))
                for key, overwrite in (getattr(c, "_permissions", None) or {}).items()
            )
            for cid, c in guild._channels.items()
        }
        assert before == after
        assert sorted(guild._channels) == sorted(before)

    @pytest.mark.asyncio
    async def test_the_json_roundtrip_carries_the_whole_dump(self) -> None:
        import json

        from botforge.discord.adm_audit import adm_audit_json, build_adm_audit

        guild = await _build_guild()
        bot = _Bot(guild, mods=("kingdom",))
        audit = await build_adm_audit(guild, bot)  # type: ignore[arg-type]

        assert json.loads(adm_audit_json(audit)) == audit

    @pytest.mark.asyncio
    async def test_the_dump_carries_the_channel_content(self) -> None:
        from botforge.discord.adm_audit import build_adm_audit

        pinned = _FakeMessage(6001, "🍺 La Taverne — le panneau épinglé", pinned=True)
        pinned.components = [_FakeRow([_FakeComponentItem("Boire une bière")])]
        plain = _FakeMessage(6002, "un simple message")
        guild = await _build_guild()
        guild._channels[4002] = _FakeChannel(  # type: ignore[assignment]
            "general", 4002, [pinned, plain]
        )
        bot = _Bot(guild, mods=("kingdom",))

        audit = await build_adm_audit(guild, bot)  # type: ignore[arg-type]

        [root] = audit["root_channels"]
        assert root["topic"] == "the pinned panels live here"
        messages = root["messages"]
        assert [m["id"] for m in messages] == [6001, 6002]
        assert messages[0]["pinned"] is True
        assert messages[0]["author"] == {"id": 9001, "name": "Drasah-Kingdoms", "bot": True}
        assert messages[0]["components"] == [
            {
                "type": "ActionRow",
                "items": [
                    {
                        "type": "Button",
                        "label": "Boire une bière",
                        "emoji": "🔎",
                        "custom_id": "console:Boire une bière",
                    }
                ],
            }
        ]
        assert messages[1]["pinned"] is False
        assert "embeds" not in messages[1]

    @pytest.mark.asyncio
    async def test_the_dump_carries_the_component_v2_layout(self) -> None:
        from botforge.discord.adm_audit import build_adm_audit

        class _Media:
            def __init__(self, url: str) -> None:
                self.url = url

        class _GalleryItem:
            def __init__(self, url: str) -> None:
                self.type = "media_gallery_item"
                self.media = _Media(url)

        class _Gallery:
            def __init__(self, url: str) -> None:
                self.type = "media_gallery"
                self.items = [_GalleryItem(url)]

        class _Text:
            def __init__(self, content: str) -> None:
                self.type = "text_display"
                self.content = content

        class _Container:
            def __init__(self, children: list[Any]) -> None:
                self.type = "container"
                self.children = children
                self.accent_color = 0x2F3136

        panel = _FakeMessage(6003, "")
        panel.components = [
            _Container(
                [
                    _Gallery("https://cdn.example/lieux.png"),
                    _Text("⚔️ Devenez seigneur"),
                    _FakeRow([_FakeComponentItem("Postuler")]),
                ]
            )
        ]
        guild = await _build_guild()
        guild._channels[4002] = _FakeChannel(  # type: ignore[assignment]
            "general", 4002, [panel]
        )
        bot = _Bot(guild, mods=("kingdom",))

        audit = await build_adm_audit(guild, bot)  # type: ignore[arg-type]

        [root] = audit["root_channels"]
        [container] = root["messages"][0]["components"]
        assert container["type"] == "container"
        assert container["accent_color"] == 0x2F3136
        gallery, text, row = container["items"]
        assert gallery["type"] == "media_gallery"
        assert gallery["items"][0]["media"]["url"] == "https://cdn.example/lieux.png"
        assert text["type"] == "text_display"
        assert text["content"] == "⚔️ Devenez seigneur"
        assert row["items"][0]["label"] == "Postuler"
        assert row["items"][0]["custom_id"] == "console:Postuler"

    @pytest.mark.asyncio
    async def test_the_dump_carries_the_forum_tags_and_posts(self) -> None:
        from botforge.discord.adm_audit import build_adm_audit

        post_message = _FakeMessage(7001, "le premier message du post")
        thread = _FakeThread("un post épinglé", 8001, [post_message])
        forum = _FakeChannel(
            "joueurs-forum", 4101, [], ctype="forum", tags=[_FakeTag("saison-1", 11)], threads=[thread]
        )
        guild = await _build_guild()
        guild._channels[4002] = forum  # type: ignore[assignment]
        bot = _Bot(guild, mods=("kingdom",))

        audit = await build_adm_audit(guild, bot)  # type: ignore[arg-type]

        [root] = audit["root_channels"]
        assert root["type"] == "forum"
        assert root["description"] == "the forum's description"
        assert root["tags"] == [{"id": 11, "name": "saison-1", "emoji": "🏷️"}]
        [dumped_post] = root["threads"]
        assert dumped_post["id"] == 8001
        assert dumped_post["thread_meta"] == {"archived": False, "locked": False, "owner_id": 9001}
        assert [m["id"] for m in dumped_post["messages"]] == [7001]


class TestTheParts:
    def test_one_small_dump_stays_a_single_part(self) -> None:
        from botforge.discord.adm_audit import _audit_parts

        audit = {
            "meta": {"source": "adm-audit-v2", "guild_name": "g"},
            "roles": [{"id": 1, "name": "r"}],
            "categories": [
                {"id": 3001, "name": "AoE2", "channels": [{"id": 4001, "name": "joueurs"}]}
            ],
            "root_channels": [],
        }
        [part] = _audit_parts(audit)
        assert part["meta"]["part"] == 1
        assert part["meta"]["of"] == 1
        assert part["roles"] == [{"id": 1, "name": "r"}]
        assert part["categories"] == audit["categories"]

    def test_an_oversized_dump_splits_without_losing_a_channel(self, monkeypatch: Any) -> None:
        from botforge.discord import adm_audit as mod

        monkeypatch.setattr(mod, "_PART_MAX_BYTES", 900)
        big_channel = {
            "id": 4001,
            "name": "joueurs",
            "messages": [{"id": i, "content": "x" * 60} for i in range(20)],
        }
        audit = {
            "meta": {"source": "adm-audit-v2", "guild_name": "g"},
            "roles": [{"id": 1, "name": "r"}],
            "categories": [
                {"id": 3001, "name": "AoE2", "channels": [dict(big_channel)]},
                {"id": 3002, "name": "Kingdom", "channels": [{**dict(big_channel), "id": 4002}]},
            ],
            "root_channels": [],
        }
        parts = mod._audit_parts(audit)
        assert len(parts) >= 2
        total = parts[0]["meta"]["of"]
        assert total == len(parts)
        assert [p["meta"]["part"] for p in parts] == list(range(1, total + 1))
        for part in parts:
            assert len(mod.adm_audit_json(part).encode("utf-8")) <= 900
            assert part["meta"]["of"] == total
        assert parts[0]["roles"] == [{"id": 1, "name": "r"}]
        assert all("roles" not in p for p in parts[1:])
        by_channel: dict[int, list[int]] = {}
        for part in parts:
            for category in part["categories"]:
                for channel in category["channels"]:
                    by_channel.setdefault(channel["id"], []).extend(
                        message["id"] for message in channel.get("messages") or []
                    )
        assert set(by_channel) == {4001, 4002}
        assert all(sorted(ids) == list(range(20)) for ids in by_channel.values())

    def test_a_single_giant_channel_splits_its_messages(self, monkeypatch: Any) -> None:
        from botforge.discord import adm_audit as mod

        monkeypatch.setattr(mod, "_PART_MAX_BYTES", 700)
        audit = {
            "meta": {"source": "adm-audit-v2", "guild_name": "g"},
            "roles": [],
            "categories": [],
            "root_channels": [
                {
                    "id": 4002,
                    "name": "general",
                    "messages": [{"id": i, "content": "y" * 80} for i in range(10)],
                }
            ],
        }
        parts = mod._audit_parts(audit)
        assert len(parts) >= 2
        chunks = [root.get("messages_chunk") for p in parts for root in p["root_channels"]]
        assert all(chunk is not None for chunk in chunks)
        assert [chunk[0] for chunk in chunks] == list(range(1, len(chunks) + 1))
        assert {chunk[1] for chunk in chunks} == {len(chunks)}
        for part in parts:
            assert len(mod.adm_audit_json(part).encode("utf-8")) <= 700
        dumped = [m["id"] for p in parts for root in p["root_channels"] for m in root["messages"]]
        assert dumped == list(range(10))


class TestTheConsoleAction:
    def test_registration_is_idempotent(self) -> None:
        from botforge.discord import console
        from botforge.discord.adm_audit import register_console_audit

        try:
            register_console_audit()
            register_console_audit()
            action = console.console_action("adm-audit")
            assert action is not None
            assert action.key == "adm-audit"
            assert action.item_cls.__name__ == "AdmAuditButton"
        finally:
            console._ACTIONS.pop("adm-audit", None)
