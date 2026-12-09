"""adm-audit-v1 — the ADM's machine dump: faithful, ordered, read-only.

Drasah 09/12, la règle d'or de l'ADM : le simulateur n'invente rien —
chaque salon, rôle et gate affiché doit venir du dump machine du
Discord déployé. Ce test verrouille la promesse : ordre réel (les
positions), gates résolues (les overwrites par cible), et strictement
AUCUNE écriture sur la guilde.
"""

from __future__ import annotations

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
        assert audit["meta"]["installed_mods"] == ["kingdom"]
        assert audit["meta"]["machine_room"] == {"id": 3002, "name": "Kingdom"}
        assert [r["name"] for r in audit["roles"]] == ["bot-admins", "kingdom"]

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
