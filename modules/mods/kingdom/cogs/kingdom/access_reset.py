"""Discord adapter for the shared temporary-access reset seam.

One implementation serves the per-player admin button and the season
close. The engine documents are read through the mod's service stack;
Discord writes stay in this cog layer. Membership roles ride the core
``SeasonEnrollment`` contract first, then any remaining carrier is
collected here (ghosts and inconsistent dual-role states included).

Nothing in this module reads or writes season data. The season close
calls it BEFORE the engine wipe so a failed deletion keeps the references
needed by the next attempt. ``enregistre``, admin roles, persistent realm
shells and every season document are explicitly out of scope.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from botforge.mods.kingdom.access_reset import AccessResetReport

logger = logging.getLogger("kingdom.access_reset")

MOD = "kingdom"
SEASON_ROLE_KEYS = ("kingdom_king", "kingdom_lord", "tavern_inside", "candidate", "member")
MEMBERSHIP_ROLE_KEYS = ("candidate", "member")
BATTLE_ROLE_PREFIXES = ("Bataille ", "Battle ")
TEMPORARY_CHANNEL_SLUGS = frozenset({"expedition", "exploration"})


def _carries(member: Any, role: Any) -> bool:
    """Whether the member currently carries the role id."""
    role_id = str(getattr(role, "id", "") or "")
    return any(str(getattr(candidate, "id", "") or "") == role_id for candidate in getattr(member, "roles", []) or [])


async def _role_id(bot: Any, guild_id: str, key: str) -> str:
    """Resolve one declared role through the persisted mapping."""
    service = getattr(bot, "mod_roles_service", None)
    if service is None:
        return ""
    try:
        resolved = await service.resolve_role_id(guild_id, MOD, key)
    except Exception:
        logger.warning("kingdom: access reset role %s unresolved", key, exc_info=True)
        return ""
    return str(resolved or "") if str(resolved or "").isdigit() else ""


async def resolve_guild_members(
    guild: Any,
    member_ids: Iterable[str] = (),
    *,
    fetch_all: bool = False,
) -> dict[str, Any]:
    """Resolve members by fetch, never by an empty cache alone.

    A full fetch is attempted for global resets and the King/Lord
    convergence. When Discord refuses it (members intent or permissions),
    the cached members and the explicit ids remain as a degraded fallback;
    every missing explicit id still gets its own ``fetch_member`` call.
    """
    members: dict[str, Any] = {}

    def remember(member: Any) -> None:
        if member is None or bool(getattr(member, "bot", False)):
            return
        user_id = str(getattr(member, "id", "") or "")
        if user_id.isdigit():
            members[user_id] = member

    for member in list(getattr(guild, "members", None) or []):
        remember(member)
    if fetch_all:
        fetch_members = getattr(guild, "fetch_members", None)
        if fetch_members is not None:
            try:
                async for member in fetch_members(limit=1000):
                    remember(member)
            except Exception:
                logger.warning(
                    "kingdom: full member fetch refused on guild %s — explicit ids still fetch",
                    getattr(guild, "id", "?"),
                    exc_info=True,
                )
    for raw_id in member_ids:
        user_id = str(raw_id or "")
        if not user_id.isdigit() or user_id in members:
            continue
        member = None
        get_member = getattr(guild, "get_member", None)
        if get_member is not None:
            member = get_member(int(user_id))
        if member is None:
            fetch_member = getattr(guild, "fetch_member", None)
            if fetch_member is not None:
                try:
                    member = await fetch_member(int(user_id))
                except Exception:
                    logger.info(
                        "kingdom: member %s unresolvable on guild %s",
                        user_id,
                        getattr(guild, "id", "?"),
                        exc_info=True,
                    )
        remember(member)
    return members


async def _read_resources(stack: Any, report: AccessResetReport) -> tuple[set[str], list[Any], list[Any], list[Any]]:
    """Read member ids and temporary-resource refs through service contracts."""
    member_ids: set[str] = set()
    attacks: list[Any] = []
    ffas: list[Any] = []
    kingdoms: list[Any] = []
    if stack is None:
        report.record_warning("service", MOD, "engine stack unavailable")
        return member_ids, attacks, ffas, kingdoms

    realms_service = getattr(stack, "realms", None)
    if realms_service is not None:
        try:
            for realm in await realms_service.realms():
                member_ids.add(str(getattr(realm, "king_id", "") or ""))
                member_ids.update(str(item) for item in getattr(realm, "member_ids", []) or [])
        except Exception as exc:
            report.record_warning("realms", MOD, str(exc))
    kingdoms_service = getattr(stack, "kingdoms", None)
    if kingdoms_service is not None:
        try:
            for lord in await kingdoms_service.lords():
                member_ids.add(str(getattr(lord, "id", "") or ""))
        except Exception as exc:
            report.record_warning("lords", MOD, str(exc))
        try:
            kingdoms = list(await kingdoms_service.kingdoms())
            for kingdom in kingdoms:
                expedition = dict(getattr(kingdom, "expedition", None) or {})
                member_ids.add(str(expedition.get("chef_lord_id", "") or ""))
                member_ids.update(str(item) for item in expedition.get("crew", []) or [])
                member_ids.update(str(item) for item in expedition.get("locked", []) or [])
        except Exception as exc:
            report.record_warning("kingdoms", MOD, str(exc))
    attacks_service = getattr(stack, "attacks", None)
    if attacks_service is not None:
        try:
            attacks = list(await attacks_service.attacks())
            for attack in attacks:
                member_ids.add(str(getattr(attack, "attacker_lord_id", "") or ""))
                member_ids.add(str(getattr(attack, "defender_lord_id", "") or ""))
        except Exception as exc:
            report.record_warning("attacks", MOD, str(exc))
    ffa_service = getattr(stack, "ffa", None)
    list_all = getattr(ffa_service, "list_all", None)
    if list_all is not None:
        try:
            ffas = list(await list_all())
            for ffa in ffas:
                for field in ("participants", "ranking", "no_shows", "result_ranking"):
                    member_ids.update(str(item) for item in getattr(ffa, field, []) or [])
                member_ids.add(str(getattr(ffa, "host_lord_id", "") or ""))
        except Exception as exc:
            report.record_warning("ffa", MOD, str(exc))
    member_ids.discard("")
    return member_ids, attacks, ffas, kingdoms


async def _core_enrollment_reset(
    bot: Any,
    guild_id: str,
    user_id: str | None,
    report: AccessResetReport,
) -> None:
    """Reset Candidate/Member through the core season-enrollment seam."""
    try:
        from botforge.core.services.season_enrollment import SeasonEnrollment
        from botforge.core.services.season_stack import season_stack_for

        season_stack = season_stack_for(bot, MOD, guild_id)
        enrollment = getattr(season_stack, "enrollment", None)
        if season_stack is None or enrollment is None:
            report.record_warning("enrollment", guild_id, "core season stack unavailable; direct collection active")
            return

        async def active_season(_guild_id: str) -> str:
            season = await season_stack.active_season()
            return str(getattr(season, "id", season) or "") if season is not None else ""

        facade = SeasonEnrollment(enrollment, getattr(bot, "mod_roles_service", None), active_season)
        if user_id is not None:
            removed = await facade.reset_candidate(guild_id, "", user_id)
        else:
            removed = await facade.reset_candidates(guild_id, "")
        report.record_roles("enrollment-core", removed)
    except Exception as exc:
        report.record_warning("enrollment", guild_id, f"core seam failed; direct collection active: {exc}")


def _resource_channel_ids(attacks: list[Any], ffas: list[Any], kingdoms: list[Any]) -> set[int]:
    """Collect every recorded temporary channel id before any wipe."""
    ids: set[int] = set()
    for attack in attacks:
        score = dict(getattr(attack, "score", None) or {})
        for key in ("room_channel_id", "attack_channel_id"):
            try:
                channel_id = int(score.get(key) or 0)
            except (TypeError, ValueError):
                channel_id = 0
            if channel_id:
                ids.add(channel_id)
    for ffa in ffas:
        try:
            channel_id = int(getattr(ffa, "salon_id", None) or 0)
        except (TypeError, ValueError):
            channel_id = 0
        if channel_id:
            ids.add(channel_id)
    for kingdom in kingdoms:
        expedition = dict(getattr(kingdom, "expedition", None) or {})
        try:
            channel_id = int(expedition.get("salon_id") or 0)
        except (TypeError, ValueError):
            channel_id = 0
        if channel_id:
            ids.add(channel_id)
    return ids


def _temporary_channels(guild: Any, channel_ids: set[int]) -> dict[int, Any]:
    """Resolve recorded channels plus the fixed-name FFA/boat orphans."""
    from .common import slug

    channels: dict[int, Any] = {}
    for channel_id in channel_ids:
        channel = getattr(guild, "get_channel", lambda _cid: None)(channel_id)
        if channel is not None:
            channels[int(channel_id)] = channel
    for channel in [
        *(getattr(guild, "text_channels", None) or []),
        *(getattr(guild, "voice_channels", None) or []),
    ]:
        try:
            channel_id = int(getattr(channel, "id", 0) or 0)
        except (TypeError, ValueError):
            continue
        if channel_id in channels:
            continue
        if slug(str(getattr(channel, "name", "") or "")) in TEMPORARY_CHANNEL_SLUGS:
            channels[channel_id] = channel
    return channels


async def _delete_channel(channel: Any, report: AccessResetReport, category: str) -> None:
    """Delete one temporary channel and report the actual Discord result."""
    channel_id = str(getattr(channel, "id", "?") or "?")
    try:
        await channel.delete()
        report.channel_deletions += 1
        logger.info("kingdom: access reset deleted %s channel %s", category, channel_id)
    except Exception as exc:
        report.record_error(category, channel_id, exc)


async def _delete_role(role: Any, report: AccessResetReport) -> None:
    """Delete one dynamic battle role, best-effort per element."""
    role_id = str(getattr(role, "id", "?") or "?")
    try:
        await role.delete()
        report.role_deletions += 1
    except Exception as exc:
        report.record_error("battle-role", role_id, exc)


async def _clear_member_denies(guild: Any, member: Any, report: AccessResetReport) -> None:
    """Lift the Taverne/expedition member-deny layer and restore realm allows."""
    from botforge.mods.kingdom.tavern_immersion import (
        clear_member_view_deny,
        immersion_targets,
        member_overwrite,
    )
    from .tavern import _taverne_category_id

    try:
        category_id = await _taverne_category_id(guild)
    except Exception:
        category_id = None
    fell_back = False
    member_id = str(getattr(member, "id", "?") or "?")
    for target in immersion_targets(guild, category_id):
        try:
            overwrite = member_overwrite(target, member)
            if overwrite is None or getattr(overwrite, "view_channel", None) is not False:
                continue
            fell_back = await clear_member_view_deny(target, member) or fell_back
            report.overwrite_clears += 1
        except Exception as exc:
            report.record_error("immersion-overwrite", f"{getattr(target, 'id', '?')}/{member_id}", exc)
    if fell_back:
        try:
            from .realms import restore_realm_member_allow_safe

            await restore_realm_member_allow_safe(guild, member)
        except Exception as exc:
            report.record_error("realm-restore", member_id, exc)


async def _clear_channel_overwrite(channel: Any, member: Any, report: AccessResetReport) -> None:
    """Remove one member's row from a shared temporary channel."""
    member_id = str(getattr(member, "id", "") or "")
    overwrites = getattr(channel, "overwrites", None) or {}
    present = any(str(getattr(target, "id", "") or "") == member_id for target in overwrites)
    if not present:
        return
    try:
        await channel.set_permissions(member, overwrite=None)
        report.overwrite_clears += 1
    except Exception as exc:
        report.record_error(
            "temporary-overwrite",
            f"{getattr(channel, 'id', '?')}/{member_id}",
            exc,
        )


async def _remove_roles(
    bot: Any,
    guild: Any,
    members: dict[str, Any],
    scope: str,
    report: AccessResetReport,
) -> None:
    """Remove every temporary role in ONE call per member."""
    guild_id = str(getattr(guild, "id", "") or "")
    roles: list[tuple[str, Any]] = []
    for key in SEASON_ROLE_KEYS:
        resolved = await _role_id(bot, guild_id, key)
        role = getattr(guild, "get_role", lambda _rid: None)(int(resolved)) if resolved else None
        if role is not None:
            roles.append((key, role))
        elif resolved:
            report.record_warning("role-resolve", key, "declared role not found on the guild")
    for role in list(getattr(guild, "roles", None) or []):
        if str(getattr(role, "name", "") or "").startswith(BATTLE_ROLE_PREFIXES):
            roles.append(("battle", role))

    for member_id, member in members.items():
        carried = [(key, role) for key, role in roles if _carries(member, role)]
        if not carried:
            continue
        try:
            await member.remove_roles(
                *(role for _key, role in carried),
                reason=f"kingdom: temporary access reset ({scope})",
            )
            for key, _role in carried:
                report.record_roles(key)
        except Exception as exc:
            report.record_error("roles", member_id, exc)


async def _delete_battle_roles(
    guild: Any,
    attacks: list[Any],
    report: AccessResetReport,
) -> None:
    """Delete recorded and orphaned dynamic battle roles after member removal."""
    roles = {
        str(getattr(role, "id", "") or ""): role
        for role in list(getattr(guild, "roles", None) or [])
        if str(getattr(role, "name", "") or "").startswith(BATTLE_ROLE_PREFIXES)
    }
    for attack in attacks:
        score = dict(getattr(attack, "score", None) or {})
        try:
            role_id = str(int(score.get("room_role_id") or 0))
        except (TypeError, ValueError):
            role_id = ""
        role = None
        if role_id.isdigit() and int(role_id):
            role = getattr(guild, "get_role", lambda _rid: None)(int(role_id))
        if role is not None:
            roles[str(getattr(role, "id", role_id))] = role
    for role in roles.values():
        await _delete_role(role, report)


async def _reset_access(
    bot: Any,
    guild: Any,
    stack: Any,
    *,
    user_id: str | None = None,
) -> AccessResetReport:
    """The shared idempotent reset, per player or for the whole season."""
    scope = "player" if user_id is not None else "season-close"
    report = AccessResetReport(scope=scope)
    guild_id = str(getattr(guild, "id", "") or "")
    member_ids, attacks, ffas, kingdoms = await _read_resources(stack, report)
    if user_id is not None:
        member_ids = {str(user_id)}
    channel_ids = _resource_channel_ids(attacks, ffas, kingdoms)
    channels = _temporary_channels(guild, channel_ids)

    if user_id is None:
        for channel in channels.values():
            await _delete_channel(channel, report, "temporary-channel")

    await _core_enrollment_reset(bot, guild_id, user_id, report)
    members = await resolve_guild_members(guild, member_ids, fetch_all=user_id is None)
    if user_id is not None and str(user_id) not in members:
        report.record_error("member", str(user_id), "member could not be resolved on this guild")
        return report
    report.member_count = len(members)

    for member in members.values():
        await _clear_member_denies(guild, member, report)
        if user_id is not None:
            for channel in channels.values():
                await _clear_channel_overwrite(channel, member, report)
    await _remove_roles(bot, guild, members, scope, report)

    if user_id is None:
        await _delete_battle_roles(guild, attacks, report)

    try:
        from .conscription_gate import run_conscription_gate_pass

        await run_conscription_gate_pass(bot, guild_id)
    except Exception as exc:
        report.record_error("conscription", guild_id, exc)
    try:
        from .season_roles import sync_season_roles

        await sync_season_roles(bot, guild)
    except Exception as exc:
        report.record_error("season-roles", guild_id, exc)
    logger.info("kingdom: access reset %s — %s", scope, report.to_dict())
    return report


async def reset_player_access(bot: Any, guild: Any, stack: Any, user_id: str) -> AccessResetReport:
    """Reset ONE player's Discord accesses without touching season data."""
    return await _reset_access(bot, guild, stack, user_id=str(user_id))


async def reset_season_access(bot: Any, guild: Any, stack: Any) -> AccessResetReport:
    """Reset every temporary Discord access before the season data wipe."""
    return await _reset_access(bot, guild, stack)


__all__ = [
    "AccessResetReport",
    "reset_player_access",
    "reset_season_access",
    "resolve_guild_members",
]
