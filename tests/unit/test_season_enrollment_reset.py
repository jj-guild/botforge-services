"""Regression tests for the core per-player and global membership resets."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from botforge.core.services.season_enrollment import SeasonEnrollment


class _Enrollment:
    _mod = "kingdom"

    def __init__(self, applications: list[Any] | None = None) -> None:
        self.applications = list(applications or [])

    async def list_applications(self, guild_id: str) -> list[Any]:
        del guild_id
        return list(self.applications)


class _Roles:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def resolve_role_id(self, guild_id: str, mod: str, key: str) -> str:
        del guild_id, mod
        return {"candidate": "10", "member": "11"}[key]

    async def assign_platform_role(
        self, guild_id: str, user_id: str, role_id: str, mod: str, key: str
    ) -> None:
        del guild_id, role_id, mod
        self.calls.append(("grant", user_id, key))

    async def remove_platform_role(
        self, guild_id: str, user_id: str, role_id: str, mod: str, key: str
    ) -> None:
        del guild_id, role_id, mod
        self.calls.append(("revoke", user_id, key))


def _facade(applications: list[Any] | None = None) -> tuple[SeasonEnrollment, _Enrollment, _Roles]:
    enrollment = _Enrollment(applications)
    roles = _Roles()

    async def active_season(guild_id: str) -> str:
        del guild_id
        return "season-1"

    return SeasonEnrollment(enrollment, roles, active_season), enrollment, roles


async def test_reset_candidate_drops_both_roles_without_touching_the_application() -> None:
    application = SimpleNamespace(user_id="42", state="accepted")
    facade, enrollment, roles = _facade([application])

    removed = await facade.reset_candidate("guild", "season-1", "42")

    assert removed == 2
    assert sorted(roles.calls) == [("revoke", "42", "candidate"), ("revoke", "42", "member")]
    assert enrollment.applications == [application]


async def test_reset_candidates_deduplicates_users_and_heals_dual_role_states() -> None:
    facade, _enrollment, roles = _facade(
        [
            SimpleNamespace(user_id="42", state="pending"),
            SimpleNamespace(user_id="42", state="accepted"),
            SimpleNamespace(user_id="43", state="accepted"),
        ]
    )

    removed = await facade.reset_candidates("guild", "season-1")

    assert removed == 4
    assert sorted(roles.calls) == [
        ("revoke", "42", "candidate"),
        ("revoke", "42", "member"),
        ("revoke", "43", "candidate"),
        ("revoke", "43", "member"),
    ]


async def test_accept_keeps_its_candidate_to_member_transition() -> None:
    application = SimpleNamespace(
        guild_id="guild",
        user_id="42",
        state="accepted",
    )

    class _AcceptingEnrollment(_Enrollment):
        async def accept(self, application_id: str, now: int = 0, reason: str = "") -> Any:
            del application_id, now, reason
            return application

    enrollment = _AcceptingEnrollment()
    roles = _Roles()

    async def active_season(guild_id: str) -> str:
        del guild_id
        return "season-1"

    facade = SeasonEnrollment(enrollment, roles, active_season)
    await facade.accept("application-1")

    assert sorted(roles.calls) == [("grant", "42", "member"), ("revoke", "42", "candidate")]
