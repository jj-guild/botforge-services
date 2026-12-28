"""Regression tests for the shared per-player and season-close access reset."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import botforge.mods.kingdom.cogs.access_reset as access_reset


class _Role:
    def __init__(self, role_id: int, name: str) -> None:
        self.id = role_id
        self.name = name
        self.deleted = False

    async def delete(self) -> None:
        self.deleted = True


class _Member:
    def __init__(self, user_id: int, roles: list[_Role]) -> None:
        self.id = user_id
        self.roles = list(roles)
        self.bot = False
        self.remove_calls: list[tuple[tuple[_Role, ...], str]] = []

    async def remove_roles(self, *roles: _Role, reason: str = "") -> None:
        self.remove_calls.append((roles, reason))
        removed = {role.id for role in roles}
        self.roles = [role for role in self.roles if role.id not in removed]


class _Channel:
    def __init__(
        self,
        channel_id: int,
        name: str,
        *,
        overwrites: dict[Any, Any] | None = None,
        fail_delete: bool = False,
    ) -> None:
        self.id = channel_id
        self.name = name
        self.overwrites = dict(overwrites or {})
        self.fail_delete = fail_delete
        self.deleted = False

    async def delete(self) -> None:
        if self.fail_delete:
            raise RuntimeError("delete refused")
        self.deleted = True

    async def set_permissions(self, member: _Member, overwrite: Any = None) -> None:
        del overwrite
        self.overwrites = {
            target: value
            for target, value in self.overwrites.items()
            if getattr(target, "id", None) != member.id
        }


class _Guild:
    def __init__(
        self,
        members: list[_Member],
        roles: list[_Role],
        channels: list[_Channel],
    ) -> None:
        self.id = 999
        self._all_members = list(members)
        self.members = list(members)
        self.roles = list(roles)
        self.text_channels = list(channels)
        self.voice_channels: list[_Channel] = []
        self.categories: list[Any] = []
        self.forums: list[Any] = []
        self.fetch_members_list = list(members)
        self.fetch_error = False

    def get_member(self, user_id: int) -> _Member | None:
        return next((member for member in self.members if member.id == user_id), None)

    async def fetch_member(self, user_id: int) -> _Member:
        member = next((item for item in self._all_members if item.id == user_id), None)
        if member is None:
            raise LookupError(user_id)
        return member

    async def fetch_members(self, limit: int = 1000) -> Any:
        del limit
        if self.fetch_error:
            raise RuntimeError("members intent missing")
        for member in self.fetch_members_list:
            yield member

    def get_role(self, role_id: int) -> _Role | None:
        return next((role for role in self.roles if role.id == role_id), None)

    def get_channel(self, channel_id: int) -> _Channel | None:
        return next(
            (channel for channel in [*self.text_channels, *self.voice_channels] if channel.id == channel_id),
            None,
        )


class _RolesService:
    def __init__(self, ids: dict[str, int]) -> None:
        self.ids = ids

    async def resolve_role_id(self, guild_id: str, mod: str, key: str) -> str:
        del guild_id, mod
        return str(self.ids.get(key, ""))


def _bot(guild: _Guild, ids: dict[str, int]) -> Any:
    return SimpleNamespace(
        mod_roles_service=_RolesService(ids),
        get_guild=lambda guild_id: guild if int(guild_id) == guild.id else None,
    )


def _read(value: Any) -> Any:
    async def read() -> Any:
        return value

    return read


def _stack(
    *,
    realms: list[Any] | None = None,
    lords: list[Any] | None = None,
    kingdoms: list[Any] | None = None,
    attacks: list[Any] | None = None,
    ffas: list[Any] | None = None,
) -> Any:
    return SimpleNamespace(
        realms=SimpleNamespace(realms=_read(list(realms or []))),
        kingdoms=SimpleNamespace(
            lords=_read(list(lords or [])),
            kingdoms=_read(list(kingdoms or [])),
        ),
        attacks=SimpleNamespace(attacks=_read(list(attacks or []))),
        ffa=SimpleNamespace(list_all=_read(list(ffas or []))),
    )


@pytest.fixture
def clean_seams(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    calls: dict[str, list[Any]] = {"core": [], "gate": [], "sync": [], "denies": []}

    async def fake_core(bot: Any, guild_id: str, user_id: str | None, report: Any) -> None:
        del bot, guild_id, report
        calls["core"].append(user_id)

    async def fake_denies(guild: Any, member: Any, report: Any) -> None:
        del guild, report
        calls["denies"].append(member.id)

    async def fake_gate(bot: Any, guild_id: str = "") -> int:
        del bot
        calls["gate"].append(guild_id)
        return 0

    async def fake_sync(bot: Any, guild: Any) -> int:
        del bot
        calls["sync"].append(guild.id)
        return 0

    monkeypatch.setattr(access_reset, "_core_enrollment_reset", fake_core)
    monkeypatch.setattr(access_reset, "_clear_member_denies", fake_denies)
    from botforge.mods.kingdom.cogs import conscription_gate, season_roles

    monkeypatch.setattr(conscription_gate, "run_conscription_gate_pass", fake_gate)
    monkeypatch.setattr(season_roles, "sync_season_roles", fake_sync)
    return calls


def _ids() -> dict[str, int]:
    return {
        "kingdom_king": 1,
        "kingdom_lord": 2,
        "tavern_inside": 3,
        "candidate": 4,
        "member": 5,
        "enregistre": 90,
        "kingdom_admin": 91,
    }


async def test_player_reset_removes_only_temporary_access_in_one_role_call(clean_seams: dict[str, list[Any]]) -> None:
    ids = _ids()
    roles = [_Role(role_id, key) for key, role_id in ids.items()]
    battle = _Role(200, "Bataille map")
    roles.append(battle)
    member = _Member(42, roles)
    channel = _Channel(500, "🧭 exploration", overwrites={member: "deny"})
    guild = _Guild([member], roles, [channel])

    report = await access_reset.reset_player_access(_bot(guild, ids), guild, _stack(), "42")

    assert report.ok, report.errors
    assert len(member.remove_calls) == 1
    assert {role.id for role in member.roles} == {90, 91}
    assert report.removed_role_count == 6
    assert channel.overwrites == {}
    assert not channel.deleted
    assert clean_seams["core"] == ["42"]
    assert clean_seams["denies"] == [42]
    assert clean_seams["gate"] == [str(guild.id)]
    assert clean_seams["sync"] == [guild.id]


async def test_season_reset_deletes_recorded_and_orphan_temporary_resources(clean_seams: dict[str, list[Any]]) -> None:
    ids = _ids()
    king_role = _Role(1, "kingdom_king")
    tavern_role = _Role(3, "tavern_inside")
    registered = _Role(90, "enregistre")
    admin = _Role(91, "kingdom_admin")
    battle = _Role(200, "Bataille map")
    roles = [king_role, tavern_role, registered, admin, battle]
    first = _Member(1, [king_role, tavern_role, registered])
    second = _Member(2, [battle, admin])
    attack = SimpleNamespace(
        score={"room_channel_id": 100, "attack_channel_id": 101, "room_role_id": 200},
        attacker_lord_id="1",
        defender_lord_id="2",
    )
    ffa = SimpleNamespace(
        salon_id="102",
        participants=["2"],
        ranking=[],
        no_shows=[],
        result_ranking=[],
        host_lord_id="",
    )
    kingdom = SimpleNamespace(
        expedition={"salon_id": 103, "chef_lord_id": "1", "crew": ["2"], "locked": []}
    )
    channels = [
        _Channel(100, "room"),
        _Channel(101, "attack"),
        _Channel(102, "ffa"),
        _Channel(103, "boat"),
        _Channel(104, "🗺️ Expédition"),
    ]
    guild = _Guild([first, second], roles, channels)
    stack = _stack(attacks=[attack], ffas=[ffa], kingdoms=[kingdom])

    report = await access_reset.reset_season_access(_bot(guild, ids), guild, stack)

    assert report.ok, report.errors
    assert all(channel.deleted for channel in channels)
    assert battle.deleted
    assert report.channel_deletions == 5
    assert report.role_deletions == 1
    assert {role.id for role in first.roles} == {90}
    assert {role.id for role in second.roles} == {91}
    assert clean_seams["core"] == [None]


async def test_season_reset_reports_a_failed_delete_and_continues(clean_seams: dict[str, list[Any]]) -> None:
    ids = _ids()
    role = _Role(1, "kingdom_king")
    member = _Member(1, [role])
    broken = _Channel(100, "room", fail_delete=True)
    healthy = _Channel(101, "🧭 exploration")
    guild = _Guild([member], [role], [broken, healthy])
    attack = SimpleNamespace(
        score={"room_channel_id": 100, "attack_channel_id": 0, "room_role_id": 0},
        attacker_lord_id="1",
        defender_lord_id="",
    )

    report = await access_reset.reset_season_access(
        _bot(guild, ids), guild, _stack(attacks=[attack])
    )

    assert not report.ok
    assert any("temporary-channel:100" in error for error in report.errors)
    assert healthy.deleted
    assert member.roles == []


async def test_immersion_cleanup_restores_the_realm_allow(monkeypatch: pytest.MonkeyPatch) -> None:
    import discord

    from botforge.mods.kingdom.access_reset import AccessResetReport
    from botforge.mods.kingdom.cogs import realms as realms_cog
    from botforge.mods.kingdom.cogs import tavern as tavern_cog

    member = _Member(42, [])

    class _Target:
        def __init__(self) -> None:
            self.id = 1
            self.overwrites = {member: discord.PermissionOverwrite(view_channel=False)}

        def permission_overwrite_for(self, target: _Member) -> Any:
            return self.overwrites.get(target)

        async def set_permissions(self, target: _Member, overwrite: Any = None) -> None:
            if overwrite is None:
                self.overwrites.pop(target, None)
            else:
                self.overwrites[target] = overwrite

    target = _Target()
    guild = _Guild([member], [], [])
    guild.categories = [target]
    restored: list[int] = []

    async def category_id(guild: Any) -> int:
        del guild
        return 999

    async def restore(guild: Any, target_member: _Member) -> None:
        del guild
        restored.append(target_member.id)

    monkeypatch.setattr(tavern_cog, "_taverne_category_id", category_id)
    monkeypatch.setattr(realms_cog, "restore_realm_member_allow_safe", restore)
    report = AccessResetReport(scope="player")

    await access_reset._clear_member_denies(guild, member, report)

    assert report.overwrite_clears == 1
    assert target.overwrites == {}
    assert restored == [42]


async def test_member_resolution_fetches_past_an_empty_cache() -> None:
    role = _Role(1, "kingdom_king")
    orphan = _Member(42, [role])
    guild = _Guild([], [role], [])
    guild.fetch_members_list = [orphan]

    members = await access_reset.resolve_guild_members(guild, fetch_all=True)

    assert members == {"42": orphan}


async def test_member_resolution_falls_back_to_explicit_fetch_when_full_fetch_is_refused() -> None:
    role = _Role(1, "kingdom_king")
    orphan = _Member(42, [role])
    guild = _Guild([orphan], [role], [])
    guild.members = []
    guild.fetch_error = True

    members = await access_reset.resolve_guild_members(guild, ["42"], fetch_all=True)

    assert members == {"42": orphan}
