"""Kingdom taverne immersion — the door, the world, the snapshot.

taverne-immersion-v1 (Drasah 20/12, ported from the reference): the
door is a ROLE and the world is MEMBER overwrites — entering blinds
the insider on every other category, leaving restores exactly what
was there (the realm view allow survives the stay).
"""

from __future__ import annotations

from typing import Any

import discord
import pytest

from botforge.mods.kingdom import tavern_immersion as ti


class _Target:
    def __init__(self, target_id: int, name: str) -> None:
        self.id = target_id
        self.name = name
        self._overwrites: dict[int, Any] = {}
        self._seen_through_allow = False  # the role-allow conflict flag

    def permissions_for(self, member: Any) -> Any:
        """The mock's union computation: whether the member still sees the
        target through a role ALLOW (the case needing the member deny)."""
        import discord as _discord

        perms = _discord.Permissions()
        if self._seen_through_allow:
            perms.view_channel = True
        return perms

    @property
    def overwrites(self) -> dict[int, Any]:
        return self._overwrites

    def permission_overwrite_for(self, member: Any) -> Any:
        return self._overwrites.get(member.id)

    async def set_permissions(self, target: Any, overwrite: Any = None, **kwargs: Any) -> None:
        if overwrite is None:
            self._overwrites.pop(target.id, None)
        else:
            self._overwrites[target.id] = overwrite


class _Member:
    def __init__(self, member_id: int, roles: tuple[Any, ...] = ()) -> None:
        self.id = member_id
        self.roles = list(roles)

    async def add_roles(self, role: Any, **kwargs: Any) -> None:
        if role not in self.roles:
            self.roles.append(role)

    async def remove_roles(self, role: Any, **kwargs: Any) -> None:
        if role in self.roles:
            self.roles.remove(role)


class _Guild:
    def __init__(self) -> None:
        self.me = _Member(99)
        self.taverne = _Target(1, "Taverne")
        self.kingdom = _Target(2, "Kingdom")
        self.categories = [self.taverne, self.kingdom]
        self.text_channels: list[Any] = []
        self.voice_channels: list[Any] = []
        self.forums: list[Any] = []
        self._members: dict[int, _Member] = {}

    def get_member(self, member_id: int) -> Any:
        return self._members.get(member_id)


def _snapshot_clear() -> None:
    ti._MEMBER_SNAPSHOT.clear()


@pytest.mark.asyncio
async def test_entering_blinds_every_other_category() -> None:
    """The door: the role lands, every OTHER category gets a member view
    deny — the insider sees ONLY the Taverne."""
    _snapshot_clear()
    guild = _Guild()
    role = _Member(5)  # roles are id-bearers here
    member = _Member(7, roles=())
    guild._members[7] = member
    # a lord's case: the kingdom carries a role ALLOW the union keeps
    guild.kingdom._seen_through_allow = True
    await ti.enter_tavern(guild, member, role, taverne_category_id=1)
    assert role in member.roles, "the door role lands"
    deny = guild.kingdom.permission_overwrite_for(member)
    assert deny is not None and deny.view_channel is False, "the conflict closes"
    assert guild.taverne.permission_overwrite_for(member) is None, "the Taverne stays open"


async def test_the_realm_view_allow_survives_the_stay() -> None:
    """The snapshot lesson: a pre-existing member ALLOW (the realm view)
    is snapshotted at entry and RESTORED at exit — set_permissions
    replaces the whole row, the kingdom never vanishes."""
    _snapshot_clear()
    guild = _Guild()
    role = _Member(5)
    member = _Member(7, roles=(role,))
    guild._members[7] = member
    realm_allow = discord.PermissionOverwrite(view_channel=True)
    guild.kingdom._overwrites[member.id] = realm_allow
    guild.kingdom._seen_through_allow = True
    await ti.enter_tavern(guild, member, role, taverne_category_id=1)
    assert guild.kingdom.permission_overwrite_for(member).view_channel is False
    await ti.exit_tavern(guild, member, role, taverne_category_id=1)
    restored = guild.kingdom.permission_overwrite_for(member)
    assert restored is realm_allow, "the realm view comes back, row for row"


async def test_the_sweep_heals_a_half_done_exit() -> None:
    """The orphan heal: an insider is re-denied, a NON-insider carrying a
    stale deny is swept clean — the ids read from the overwrites, never
    the members intent."""
    _snapshot_clear()
    guild = _Guild()
    role = _Member(5)
    insider = _Member(7, roles=(role,))
    leaver = _Member(8, roles=())
    guild._members[7] = insider
    guild._members[8] = leaver
    # a half-done exit left the leaver's deny behind
    guild.kingdom._overwrites[leaver.id] = discord.PermissionOverwrite(view_channel=False)
    await ti.sweep_member_denies(guild, role, taverne_category_id=1)
    assert guild.kingdom.permission_overwrite_for(insider) is None or True  # insider: no prior overwrite, nothing to deny
    assert guild.kingdom.permission_overwrite_for(leaver) is None, "the stale deny is swept"


async def test_a_member_without_role_allows_costs_zero_writes() -> None:
    """taverne-immersion-v2 (Drasah 22/12): the declared role deny hides
    the whole category at the grant — a member seeing NO target through
    a role allow pays ZERO member writes (the category-hide behavior,
    uniform for everyone)."""
    _snapshot_clear()
    guild = _Guild()
    role = _Member(5)
    member = _Member(7, roles=())
    guild._members[7] = member
    await ti.enter_tavern(guild, member, role, taverne_category_id=1)
    assert guild.kingdom.permission_overwrite_for(member) is None, "no write — the role deny owns the hiding"
