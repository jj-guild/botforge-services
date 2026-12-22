"""Kingdom Taverne immersion — the engine (Drasah 26/10, ported 20/12).

The door is a ROLE and the world is MEMBER overwrites: entering gives
the invisible « 🍺 Dans la Taverne » role (the band of the private
Taverne category) and poses member-level view denies on every other
category — the insider sees ONLY the Taverne, a door closing on the
court. Leaving removes the role FIRST (atomic: a hard failure leaves
him coherently inside) and restores the court.

The lessons of the reference ride along, made SURGICAL (Drasah 22/12,
the blank report: the categories vanished one by one, a write storm
per enter):
- the DECLARED role deny (tavern_inside on every group) is the PRIMARY
  mechanism — zero writes, the whole category vanishes at the grant;
- a member deny is posed ONLY where Discord forces it: a member whose
  OTHER roles carry an explicit view ALLOW on the target (a lord on
  the player categories) still sees it through the union — for him,
  and him only, the member deny closes the door;
- the entry SNAPSHOTs any pre-existing member overwrite (a realm view
  allow) and the exit restores it — set_permissions REPLACES the whole
  row;
- the sweep reads the member ids FROM the overwrites themselves (the
  members intent may be absent) — insiders re-denied, everyone else
  swept clean of stale denies.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import discord

logger = logging.getLogger("kingdom.tavern_immersion")

_MEMBER_SNAPSHOT: dict[tuple[Any, Any], Any] = {}


def immersion_targets(guild: Any, taverne_category_id: Any) -> list[Any]:
    """Every hide-able target outside the Taverne: the other categories
    plus the un-synced (or category-less) channels."""
    targets: list[Any] = []
    for category in list(getattr(guild, "categories", []) or []):
        if getattr(category, "id", None) != taverne_category_id:
            targets.append(category)
    channels: list[Any] = [
        *(getattr(guild, "text_channels", []) or []),
        *(getattr(guild, "voice_channels", []) or []),
        *(getattr(guild, "forums", []) or []),
    ]
    for channel in channels:
        parent = getattr(channel, "category", None)
        if parent is not None and getattr(parent, "id", None) == taverne_category_id:
            continue
        if parent is not None and getattr(channel, "permissions_synced", True):
            continue  # the category deny covers the synced channels
        targets.append(channel)
    return targets


def role_allow_conflict(target: Any, member: Any) -> bool:
    """Whether the member still sees the target through a role ALLOW.

    The DECLARED role deny hides the whole category at the grant — but
    Discord unions role overwrites: a member whose other roles carry an
    explicit view ALLOW on the target keeps seeing it. Only that case
    needs the member deny. permissions_for computes the union already
    (mock- and prod-compatible); an unreadable computation errs on the
    SAFE side (pose the deny — never leave a lord seeing the court).
    """
    compute = getattr(target, "permissions_for", None)
    if compute is not None:
        try:
            return bool(compute(member).view_channel)
        except Exception:
            return True
    return True


def member_overwrite(target: Any, member: Any) -> Any:
    """The MEMBER overwrite of one target (mock- and prod-compatible)."""
    lookup = getattr(target, "permission_overwrite_for", None)
    if lookup is not None:
        return lookup(member)
    for key, candidate in (getattr(target, "overwrites", None) or {}).items():
        if getattr(key, "id", None) == getattr(member, "id", None) and candidate is not None:
            return candidate
    return None


async def deny_member_view(target: Any, member: Any) -> None:
    """Member-level view deny — overrides every role ALLOW (the fix).

    The entry SNAPSHOTs any pre-existing member overwrite first: writing
    the deny REPLACES the whole row (a realm view allow would be
    destroyed and lost forever).
    """
    overwrite = member_overwrite(target, member)
    if overwrite is not None and overwrite.view_channel is False:
        return  # already converged
    if overwrite is not None:
        key = (getattr(target, "id", None), getattr(member, "id", None))
        if key not in _MEMBER_SNAPSHOT:
            _MEMBER_SNAPSHOT[key] = overwrite
    try:
        await target.set_permissions(
            member, overwrite=discord.PermissionOverwrite(view_channel=False)
        )
    except Exception:
        logger.warning(
            "taverne: member deny failed on %r for %s",
            str(getattr(target, "name", "?")),
            getattr(member, "id", "?"),
            exc_info=True,
        )


async def clear_member_view_deny(target: Any, member: Any) -> bool:
    """Drop OUR member deny — RESTORING what was there before it.

    Writing None alone deletes the whole row — including the member
    ALLOW that granted the realm view. The entry-time snapshot is
    restored; with NO snapshot (a restart mid-stay — the blank incident,
    Drasah 22/12) the row falls back to None and the caller MUST re-pose
    the realm allow (the realm overwrites are the source of truth).
    Returns True when the clear fell back — never a silent loss.
    """
    overwrite = member_overwrite(target, member)
    if overwrite is None or overwrite.view_channel is not False:
        return False
    key = (getattr(target, "id", None), getattr(member, "id", None))
    snapshot = _MEMBER_SNAPSHOT.pop(key, None)
    try:
        await target.set_permissions(member, overwrite=snapshot)
    except Exception:
        logger.warning(
            "taverne: member deny cleanup failed on %r for %s",
            str(getattr(target, "name", "?")),
            getattr(member, "id", "?"),
            exc_info=True,
        )
    return snapshot is None


def member_overwrite_ids(target: Any, bot_id: Any) -> list[int]:
    """The member ids of one target's overwrites (never the bot's own)."""
    ids: list[int] = []
    for key in (getattr(target, "overwrites", None) or {}):
        if getattr(key, "id", None) == bot_id:
            continue  # the bot's own member overwrite is never immersion state
        ids.append(int(getattr(key, "id", 0)))
    return ids


async def enter_tavern(guild: Any, member: Any, role: Any, taverne_category_id: Any) -> None:
    """Give the door role, then close ONLY the doors Discord keeps open.

    taverne-immersion-v2 (Drasah 22/12): the role grant hides every
    category at once (the declared deny) — the member layer is surgical,
    posed solely on the targets the member still sees through a role
    allow. A blank costs ZERO writes; a lord pays the strict minimum.
    """
    await member.add_roles(role, reason="taverne-immersion-v2: entrée")
    for target in immersion_targets(guild, taverne_category_id):
        if role_allow_conflict(target, member):
            await deny_member_view(target, member)


async def exit_tavern(
    guild: Any,
    member: Any,
    role: Any,
    taverne_category_id: Any,
    restore: Any = None,
) -> None:
    """Close the door FIRST (the role, retried), then restore the court.

    The role is the ONLY truth of « inside » — removing it first makes
    the exit atomic: a hard failure leaves the player COHERENTLY inside
    (role + denies intact), never half out.

    The restore callback (the cog's restore_realm_member_allow_safe)
    re-poses the realm member allow when a snapshotless clear dropped
    the row — the blank incident (Drasah 22/12, the kingdom lost at the
    taverne door) never again. Best effort: a failed restore never
    breaks the exit.
    """
    for attempt in range(3):
        try:
            await member.remove_roles(role, reason="taverne-immersion-v2: sortie")
            break
        except Exception:
            if attempt == 2:
                raise
            await asyncio.sleep(2.0 * (attempt + 1))
    fell_back = False
    for target in immersion_targets(guild, taverne_category_id):
        if await clear_member_view_deny(target, member):
            fell_back = True
    if fell_back and restore is not None:
        try:
            await restore(guild, member)
        except Exception:
            logger.warning("taverne: the realm allow restore failed", exc_info=True)


async def sweep_member_denies(
    guild: Any, role: Any, taverne_category_id: Any, restore: Any = None
) -> int:
    """Heal the member layer from the overwrites themselves.

    The members intent may be absent — the sweep reads the member ids
    from the targets' own overwrites: every role holder re-denied,
    every other member swept clean of stale denies (a half-done exit).
    Best effort, converged-skip keeps the steady state at zero writes.
    """
    bot_id = getattr(getattr(guild, "me", None), "id", None)
    targets = immersion_targets(guild, taverne_category_id)
    resolved: dict[int, Any] = {}
    for target in targets:
        for user_id in member_overwrite_ids(target, bot_id):
            if user_id in resolved:
                continue
            member = getattr(guild, "get_member", lambda _uid: None)(user_id)
            if member is None:
                try:
                    fetch_member = getattr(guild, "fetch_member", None)
                    member = await fetch_member(user_id) if fetch_member else None
                except Exception:
                    member = None
            if member is not None:
                resolved[user_id] = member
    writes = 0
    for target in targets:
        for user_id in member_overwrite_ids(target, bot_id):
            member = resolved.get(user_id)
            if member is None:
                continue  # unresolvable — leave the overwrite untouched
            before = member_overwrite(target, member)
            if role in list(getattr(member, "roles", []) or []):
                if role_allow_conflict(target, member):
                    await deny_member_view(target, member)
            else:
                if await clear_member_view_deny(target, member) and restore is not None:
                    # a snapshotless clear dropped the row — the realm
                    # allow is rebuilt from the realm's own member list
                    try:
                        await restore(guild, member)
                    except Exception:
                        logger.warning(
                            "taverne: the sweep's realm allow restore failed", exc_info=True
                        )
            if member_overwrite(target, member) is not before:
                writes += 1
    return writes
