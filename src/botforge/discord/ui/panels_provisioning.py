"""Panels provisioning: apply the channel-tree rules to a guild.

The declarative counterpart of the SDK: the scopes registered at
boot (games, mods, their games/mods) are provisioned here —
categories with slash names, channels in the canonical order,
guild-locale naming, read-only menu channels, admin channels for
the bot-admins. Idempotent and heal-safe: the resolution matches
channels by their stable registry keys (never by the translated
displayed name), so a rename heals to the right channel.

The heavy lifting (create, overwrites, position) reuses the
existing channels platform — this module only owns the tree rules.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import discord

from botforge.discord.ui.panels import ChannelDecl, ScopeSpec, registered_scopes

logger = logging.getLogger("botforge.discord.panels_provisioning")

_POSITION_BANDS = {
    "general": 0,
    "discussions": 1,
    "data": 2,
    "decisions": 3,
    "admin": 4,
}
# the declared CATEGORY order (#483): bot, games, games/<game>, mods,
# mods/<mod> — the guild's sidebar reads platform-first, whatever the
# registration or the creation order was


async def _spec_subject_ids(
    guild: discord.Guild, spec: Any, field: str, subjects: str
) -> tuple[str, ...]:
    """Return one spec's resolved subject ids.

    The build-time resolved field wins (mod scopes resolve their keys
    through the persisted mapping); the live platform-side resolution
    of the declared subjects is the fallback.
    """
    resolved = tuple(getattr(spec, field, ()) or ())
    if resolved:
        return resolved
    return await resolve_subject_ids(guild, tuple(getattr(spec, subjects, ()) or ()))


def _dedupe_ids(*groups: tuple[str, ...]) -> tuple[str, ...]:
    """Merge resolved id tuples, order-preserving, duplicates dropped."""
    seen: list[str] = []
    for group in groups:
        for role_id in group or ():
            if str(role_id) not in seen:
                seen.append(str(role_id))
    return tuple(seen)


async def resolve_subject_ids(guild: discord.Guild, subjects: tuple[str, ...]) -> tuple[str, ...]:
    """Resolve the access contract's subjects against the LIVE guild.

    The platform-side resolver (the one vocabulary — see the panels
    module docstring): ``all``/``bot`` carry no role id (the band and
    the bot's own allow handle them), ``bot-admins`` resolves the
    platform's provisioned role. NOTHING ELSE resolves here — a
    display name is NEVER a config key (renamable by definition); a
    mod's role subjects resolve at build time through the persisted
    role mapping (the key -> role id resolver) and ride the
    resolved-id fields. An unknown platform subject is a drift: it
    logs loudly and grants nothing.
    """
    from botforge.core.services.roles import ADMIN_ROLE_NAME

    ids: list[str] = []
    for subject in subjects or ():
        name = str(subject)
        if name in ("all", "bot"):
            continue
        if name != "bot-admins":
            logger.warning(
                "panels provisioning: the platform access subject %r is not a "
                "known platform key — use role KEYS in the mod's own declaration",
                name,
            )
            continue
        role = discord.utils.get(guild.roles, name=ADMIN_ROLE_NAME)
        if role is None:
            logger.debug("panels provisioning: the bot-admins role is not provisioned yet")
            continue
        ids.append(str(role.id))
    return tuple(ids)


def _category_rank(scope: str) -> tuple[int, str]:
    """Rank one scope's category in the declared order (stable within)."""
    if scope == "bot":
        return (0, "")
    if scope == "games":
        return (1, "")
    if scope.startswith("games/"):
        return (2, scope)
    if scope == "mods":
        return (3, "")
    if scope.startswith("mods/"):
        return (4, scope)
    return (5, scope)


def _band(decl: ChannelDecl) -> int:
    """Return the canonical position band of one channel declaration."""
    if decl.key == "general":
        return _POSITION_BANDS["general"]
    if decl.key == "discussions":
        return _POSITION_BANDS["discussions"]
    if decl.key == "admin":
        return _POSITION_BANDS["admin"]
    if decl.key == "decisions":
        return _POSITION_BANDS["decisions"]
    return _POSITION_BANDS["data"]


def _sorted_channels(spec: ScopeSpec) -> tuple[ChannelDecl, ...]:
    """Sort a scope's channels into the canonical order."""
    return tuple(sorted(spec.channels, key=lambda c: (_band(c), c.position or 0, c.key)))


class _Platform:
    """Thin idempotent create-if-missing over the raw guild."""

    def __init__(self, guild: discord.Guild) -> None:
        self._guild = guild

    def _category(self, category_id: str) -> discord.CategoryChannel | None:
        """Return the category channel (typed), None when absent."""
        if not category_id.isdigit():
            return None
        channel = self._guild.get_channel(int(category_id))
        if isinstance(channel, discord.CategoryChannel):
            return channel
        return None

    async def ensure_category(self, name: str) -> str:
        """Return the category id, creating it when missing."""
        category = discord.utils.get(self._guild.categories, name=name)
        if category is not None:
            return str(category.id)
        created = await self._guild.create_category(name, reason="botforge: panels provisioning")
        return str(created.id)

    async def ensure_channel(self, name: str, category_id: str) -> str:
        """Return the text channel id, creating it when missing."""
        category = self._category(category_id)
        # category-scoped FIRST (two scopes may declare the same channel
        # NAME — the games and mods catalogs are both "catalogue": a
        # name match in ANOTHER folder is not this channel); a stray
        # channel with no folder is still ADOPTED (moved into place)
        channel = discord.utils.get(
            self._guild.text_channels, name=name, category=(category or None)
        ) or discord.utils.get(
            self._guild.text_channels, name=name, category=None
        )
        if channel is not None:
            if category is not None and channel.category_id != category.id:
                try:
                    await channel.edit(category=category, reason="botforge: panels provisioning (adopt)")
                except discord.HTTPException:
                    logger.warning(
                        "panels provisioning: moving %s into its folder failed — kept in place",
                        name,
                        exc_info=True,
                    )
            return str(channel.id)
        created = await self._guild.create_text_channel(
            name, category=category, reason="botforge: panels provisioning"
        )
        return str(created.id)

    async def reorder_channels(self, category_id: str, ordered_ids: list[str]) -> None:
        """Apply a category's declared channel order to the Discord sidebar.

        Discord lists a category's channels by their STORED position —
        a channel adopted by name or a legacy rename keeps the position
        history gave it, so the sidebar can contradict the declared
        tree. The provisioning's canonical order is the contract: each
        pass re-pins the resolved ids to their declared index (a move
        only when the position already differs — idempotent).
        """
        if self._category(category_id) is None:
            return
        for index, channel_id in enumerate(ordered_ids):
            if not channel_id.isdigit():
                continue
            channel = self._guild.get_channel(int(channel_id))
            if channel is None:
                continue
            if getattr(channel, "position", None) == index:
                continue
            try:
                await channel.edit(
                    position=index,
                    reason="botforge: panels provisioning (the declared order)",
                )
            except discord.HTTPException:
                logger.warning(
                    "panels provisioning: reordering %s at index %s failed — best-effort",
                    channel_id,
                    index,
                    exc_info=True,
                )

    async def ensure_forum(self, name: str, category_id: str) -> str:
        """Return the forum id, creating it when missing."""
        category = self._category(category_id)
        # category-scoped first (see ensure_channel); a stray forum is
        # still adopted (moved into its folder)
        forum = discord.utils.get(
            self._guild.forums, name=name, category=(category or None)
        ) or discord.utils.get(self._guild.forums, name=name, category=None)
        if forum is not None:
            if category is not None and forum.category_id != category.id:
                try:
                    await forum.edit(category=category, reason="botforge: panels provisioning (adopt)")
                except discord.HTTPException:
                    logger.warning(
                        "panels provisioning: moving %s into its folder failed — kept in place",
                        name,
                        exc_info=True,
                    )
            return str(forum.id)
        created = await self._guild.create_forum(
            name, category=category, reason="botforge: panels provisioning"
        )
        return str(created.id)


def _category_denies_everyone(channel: Any) -> bool:
    """Return True when the channel's LIVE category gates @everyone's view.

    The room follows its front door (the machine-room rule, completed):
    a channel-level ``@everyone`` overwrite NULLIFIES the category's
    one in Discord's resolution — a readonly room inside a gated
    folder otherwise pierces the gate and shows the whole category to
    every passer-by. Reading the LIVE state (never a declaration)
    keeps the band self-consistent in BOTH directions: gate the
    category and the rooms' public bands gate with it; restore the
    category and the next pass writes the plain band back.
    """
    category = getattr(channel, "category", None)
    if category is None:
        return False
    default_role = getattr(getattr(category, "guild", None), "default_role", None)
    if default_role is None:
        return False
    overwrite = None
    lookup = getattr(category, "permission_overwrite_for", None)
    if callable(lookup):
        # the in-memory test stand-in (discord.py computes from its own
        # gateway cache, absent in the mock)
        overwrite = lookup(default_role)
    else:
        overwrites_for = getattr(category, "overwrites_for", None)
        if callable(overwrites_for):
            try:
                overwrite = overwrites_for(default_role)
            except Exception:  # pragma: no cover — defensive (gateway cache)
                overwrite = None
    return overwrite is not None and getattr(overwrite, "view_channel", None) is False


def _folder_denies_everyone(folder: Any, guild: discord.Guild) -> bool:
    """Return True when the category's OWN band denies @everyone's view.

    _category_denies_everyone answers for a ROOM — it reads the room's
    PARENT folder's gate. The 19/12 boot's every gate alarm was the
    shape error: the convergence check and the verify passed the
    CATEGORY itself, whose own category is always None — every folder
    read as ungated, deny or not. This check reads the folder's OWN
    overwrites, through the LIVE guild's @everyone role (a fetched
    channel may carry no guild of its own).
    """
    default_role = getattr(guild, "default_role", None)
    if default_role is None:
        return False
    overwrite = None
    lookup = getattr(folder, "permission_overwrite_for", None)
    if callable(lookup):
        # the in-memory test stand-in (discord.py computes from its own
        # gateway cache, absent in the mock)
        overwrite = lookup(default_role)
    else:
        overwrites_for = getattr(folder, "overwrites_for", None)
        if callable(overwrites_for):
            try:
                overwrite = overwrites_for(default_role)
            except Exception:  # pragma: no cover — defensive (gateway cache)
                overwrite = None
    return overwrite is not None and getattr(overwrite, "view_channel", None) is False


def _undeclared_folder_role_allows(
    folder: Any, guild: discord.Guild, declared: set[str]
) -> list[str]:
    """Name every live FOLDER-level role view allow that is not DECLARED.

    The mirror of _undeclared_role_allows at the door itself (Drasah
    19/12): a category-level role allow beats every salon deny — a
    stale key from a previous band publishes the whole folder.
    """
    strays: list[str] = []
    overwrites = getattr(folder, "overwrites", None)
    if not isinstance(overwrites, dict):
        return strays
    everyone_id = getattr(getattr(guild, "default_role", None), "id", None)
    for target, overwrite in overwrites.items():
        if not isinstance(target, discord.Role):
            continue
        if getattr(target, "id", None) == everyone_id:
            continue
        if getattr(overwrite, "view_channel", None) is not True:
            continue
        if str(getattr(target, "id", "")) in declared:
            continue
        strays.append(
            f"an undeclared role view allow ({getattr(target, 'name', '?')}, "
            f"id {getattr(target, 'id', '?')})"
        )
    return strays


def _everyone_overwrite(channel: Any, guild: discord.Guild) -> Any:
    """Return the channel's LIVE @everyone overwrite, None when it has none.

    The room-pierce read (Drasah 19/12): a channel-level @everyone
    overwrite NULLIFIES its folder's gate — the verify must see the
    overwrite itself, present or absent, not the computed seam.
    """
    default_role = getattr(guild, "default_role", None)
    if default_role is None:
        return None
    overwrites = getattr(channel, "overwrites", None)
    if isinstance(overwrites, dict):
        wanted = getattr(default_role, "id", None)
        for target, overwrite in overwrites.items():
            if getattr(target, "id", None) == wanted:
                return overwrite
        return None
    overwrites_for = getattr(channel, "overwrites_for", None)
    if callable(overwrites_for):
        try:
            return overwrites_for(default_role)
        except Exception:  # pragma: no cover — defensive (gateway cache)
            return None
    return None


async def _allow_bot_member(channel: discord.abc.GuildChannel) -> None:
    """Grant the bot's own member its explicit operating allow.

    Without it a ``view_channel=False`` for @everyone locks
    the bot out of the very channel it provisioned, and every surface
    (pins, syncs, dashboards) degrades with 403s.
    """
    me = channel.guild.me
    if me is None:
        return
    await channel.set_permissions(
        me,
        overwrite=discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            manage_messages=True,
            manage_threads=True,
            read_message_history=True,
            embed_links=True,
            attach_files=True,
        ),
        reason="botforge: the bot operates its own channel",
    )


async def _apply_policy_overwrites(
    guild: discord.Guild, channel: discord.abc.GuildChannel, decl: ChannelDecl, policy: Any
) -> None:
    """Apply the DECLARED policy (the salons-as-data gating, #216 tranche I).

    @everyone's view is data, the view roles are data — the roles
    resolve by their provisioned display name (the mod's roles are
    provisioned from the same declaration).
    """
    if not getattr(policy, "everyone_view", True):
        await channel.set_permissions(
            guild.default_role,
            overwrite=discord.PermissionOverwrite(view_channel=False),
            reason="botforge: the declared policy gates @everyone",
        )
    # the view roles ride as RESOLVED IDS (the persisted
    # mapping is the resolver — a renamed role keeps its grant;
    # never a name lookup at apply time)
    for role_id in getattr(decl, "view_role_ids", ()) or ():
        role = guild.get_role(int(role_id)) if str(role_id).isdigit() else None
        if role is None:
            logger.warning(
                "panels provisioning: the view role id %r is not resolved — skipped",
                role_id,
            )
            continue
        await channel.set_permissions(
            role,
            overwrite=discord.PermissionOverwrite(
                view_channel=True,
                send_messages=not getattr(policy, "everyone_post", False),
                read_message_history=True,
            ),
            reason="botforge: the declared policy grants the view role",
        )


async def _apply_access(guild: discord.Guild, channel_id: str, decl: ChannelDecl) -> None:
    """Apply the channel's access band (overwrites, best-effort).

    The bot's own member always carries an explicit operating allow
    first, then the declared policy (or the legacy access band) rides.
    """
    channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if channel is None:
        return
    try:
        await _allow_bot_member(channel)
        policy = getattr(decl, "policy", None)
        if policy is not None:
            await _apply_policy_overwrites(guild, channel, decl, policy)
        elif decl.access == "readonly":
            # the room follows its front door: an explicit readonly
            # overwrite on the channel NULLIFIES the category's gate in
            # Discord's resolution — when the live category denies
            # @everyone's view, the readonly band carries that deny too
            deny_view = _category_denies_everyone(channel)
            overwrite = discord.PermissionOverwrite(
                send_messages=False,
                add_reactions=True,
                **({"view_channel": False} if deny_view else {}),
            )
            await channel.set_permissions(
                guild.default_role, overwrite=overwrite, reason="botforge: readonly menu channel"
            )
        elif decl.access == "admin":
            overwrite = discord.PermissionOverwrite(view_channel=False)
            await channel.set_permissions(
                guild.default_role, overwrite=overwrite, reason="botforge: admin channel"
            )
    except Exception:
        logger.warning(
            "panels provisioning: access apply failed (%s) — best-effort",
            decl.key,
            exc_info=True,
        )


async def _ensure_scope_category(
    guild: discord.Guild,
    platform: _Platform,
    scope: str,
    name: str,
) -> str:
    """Resolve (or create) the scope's category by stored id, then name.

    The stored id wins: a label refresh (an emoji added to the label)
    renames the category in place — never a duplicate. Without a
    stored id the name resolves or creates, and the caller persists.
    """
    stored = await stored_channel_id(str(guild.id), scope, "category")
    if stored and stored.isdigit():
        category = guild.get_channel(int(stored))
        if isinstance(category, discord.CategoryChannel):
            if category.name != name:
                await category.edit(name=name, reason="botforge: panels provisioning (label refresh)")
            return stored
    return await platform.ensure_category(name)


async def move_category_bottom(guild: discord.Guild, category_id: str) -> bool:
    """Sink ONE category to the sidebar's very end (category-bottom, Drasah 20/11).

    Idempotent: the position assertion costs NOTHING when the category
    already sits last (a converged guild skips the bulk edit entirely —
    the fix-reset-429 lesson). Best-effort: a failed move logs and lets
    the next pass retry.
    """
    if not category_id.isdigit():
        return False
    category = guild.get_channel(int(category_id))
    if not isinstance(category, discord.CategoryChannel):
        return False
    # guild.categories is Discord's own sorted sidebar — last means last
    categories = list(guild.categories or [])
    if not categories or categories[-1].id == category.id:
        return False
    try:
        await category.move(end=True, reason="botforge: the declared folder sinks last")
    except discord.HTTPException:
        logger.warning(
            "panels provisioning: sinking category %s to the bottom failed — best-effort",
            category_id,
            exc_info=True,
        )
        return False
    return True


async def _push_mod_bottoms(mod_name: str, definition: Any, push: Any) -> None:
    """Push one mod's declared bottom GROUPS (the home is NOT pushed here).

    sidebar-contract-v2 (Drasah 24/11) : the mod's bottom GROUPS close
    the playable structure (admin last) — the player seams (a realm
    band) ride just above the groups, so the group folders must come
    FIRST in the declared tail or the two contracts fight forever (the
    live 24/11 incident : every 5 minutes the pins pass and the band
    pass swapped the sidebar back and forth). Group order is the
    channels' own declaration order.
    """
    # the mod's declared bottom GROUPS (the group contract's tail band,
    # position >= 90), in the channels' own declaration order, deduplicated
    for channel in getattr(definition, "channel_categories", ()) or ():
        if not getattr(channel, "group_bottom", False):
            continue
        group = str(getattr(channel, "group", "") or "")
        if group:
            await push(f"mod/{mod_name}", f"cat:{group}")


async def _bottom_category_ids(bot: discord.Client, guild: discord.Guild) -> list[str]:
    """Every DECLARED bottom folder's stored category id, in declaration order.

    sidebar-contract-v3 (Drasah 08/12, la règle d'or de la queue) : the
    tail closes the sidebar as « the playable structure, then the
    plumbing, then the reserves » — each enabled mod's declared bottom
    GROUPS first (admin last of the playable structure), then the
    platform plumbing scopes (config/views.yaml, e.g. the aoe2 game
    folder), then every mod's HOME at the VERY end (the home reserve
    is the curtain: the Kingdom home closes the sidebar, the game
    folders sit just above it — never under it).
    The order is stable across passes, so the assertion converges
    instead of flip-flopping (two folders each sinking ``end=True`` in
    an unordered pass would swap forever — the fix-reset-429 lesson),
    and it leaves the slots JUST ABOVE the groups free for the player
    seams (a realm band) — the two contracts no longer overlap.
    """
    gid = str(guild.id)
    ids: list[str] = []
    async def _push(scope: str, key: str) -> None:
        stored = await stored_channel_id(gid, scope, key)
        if stored and str(stored).isdigit():
            ids.append(str(stored))
    registry = getattr(bot, "registry", None)
    enabled = registry.enabled() if registry is not None and hasattr(registry, "enabled") else {}
    for mod_name, definition in (enabled or {}).items():
        await _push_mod_bottoms(mod_name, definition, _push)
    for spec in registered_scopes():
        if getattr(spec, "category_bottom", False):
            await _push(spec.scope, "category")
    # the mod HOMES close the sidebar (the home is core law, owner
    # 2026-12-04: position 90, always in the tail — and LAST, v3)
    for mod_name in (enabled or {}):
        await _push(f"mod/{mod_name}", "category")
    # dedup KEEPING the first occurrence (declaration order wins)
    seen: set[str] = set()
    ordered: list[str] = []
    for cid in ids:
        if cid not in seen:
            seen.add(cid)
            ordered.append(cid)
    return ordered


async def enforce_bottom_categories(bot: discord.Client) -> int:
    """Assert EVERY declared bottom folder sinks last (the 5-min idiom).

    A category founded later (a realm's habitat) lands below the plumbing
    folders until the next assertion — the mods' refresh cadence calls
    this pass so the sidebar contract (the declaration) heals by itself,
    exactly like the pins. Convergence is ORDER-AWARE: the declared
    bottoms must close the sidebar in declaration order; when they
    already do, the pass costs ZERO Discord API calls (a converged
    guild is a cheap no-op).
    """
    from botforge.core.services.reinit_guard import reinit_in_progress

    moved = 0
    for guild in list(getattr(bot, "guilds", []) or []):
        if await reinit_in_progress(str(guild.id)):
            continue  # a REINIT owns the provisioning — the bottom waits
        try:
            wanted = await _bottom_category_ids(bot, guild)
        except Exception:
            logger.warning("panels provisioning: the bottom pass read failed", exc_info=True)
            continue
        if not wanted:
            continue
        live = [str(c.id) for c in (guild.categories or [])]
        if live[-len(wanted):] == wanted:
            continue  # converged — the declared tails already close the sidebar
        for cid in wanted:
            if await move_category_bottom(guild, cid):
                moved += 1
    return moved


def _category_matches(channel: Any, category_id: str) -> bool:
    """Whether a live channel lives in the scope's declared folder.

    A scope without a category (the guild root) accepts anything; a
    scoped channel found in ANOTHER folder is not this scope's channel
    (the merlin case: the mods catalog's stored id pointed at the
    games forum — a valid forum, in the wrong folder).
    """
    if not category_id:
        return True
    return str(getattr(channel, "category_id", "") or "") == category_id


def _kind_matches(channel: Any, kind: str) -> bool:
    """Whether a live channel's Discord type matches the declared kind."""
    import discord

    if kind == "forum":
        return isinstance(channel, discord.ForumChannel)
    if kind == "text":
        return isinstance(channel, discord.TextChannel) and not isinstance(channel, discord.ForumChannel)
    return True


async def _decl_category(
    guild: discord.Guild,
    platform: _Platform,
    spec: ScopeSpec,
    decl: ChannelDecl,
    category_id: str,
    group_categories: dict[str, str],
    resolved: dict[str, str],
    group_view_roles: dict[str, tuple[str, ...]] | None = None,
) -> str:
    """Resolve one channel's category: its declared group's, or the scope's.

    The group categories are created lazily (once per group) and ride
    the resolved dict — ``persist_resolutions`` stores them under
    ``tree:<scope>:cat:<group>``. A group declared admin-only gates its
    category (bot allow + @everyone deny + the group's view roles);
    a group declared bottom sinks its category last (category-bottom).
    """
    group_name = str(getattr(decl, "group", "") or "")
    if not group_name:
        return category_id
    channel_category = group_categories.get(group_name, "")
    if not channel_category:
        channel_category = await _ensure_group_category(
            guild,
            platform,
            spec.scope,
            group_name,
            admin_only=bool(getattr(decl, "group_admin_only", False)),
            bottom=bool(getattr(decl, "group_bottom", False)),
            view_role_ids=tuple((group_view_roles or {}).get(group_name, ())),
        )
        group_categories[group_name] = channel_category
        resolved[f"cat:{group_name}"] = channel_category
    return channel_category


async def _ensure_group_category(
    guild: discord.Guild,
    platform: _Platform,
    scope: str,
    group_name: str,
    admin_only: bool = False,
    bottom: bool = False,
    view_role_ids: tuple[str, ...] = (),
) -> str:
    """Resolve (or create) one GROUP category of a scope (the mods' structure).

    Stored under ``cat:<group>`` inside the scope — the group's
    channels keep their own resolution keys; a label refresh renames
    in place, never a duplicate. A group declared admin-only carries
    the gate on its category (bot allow + @everyone deny + view roles),
    exactly like a gated scope category; a group declared bottom sinks
    its category last, exactly like a bottom scope folder.
    """
    storage_key = f"cat:{group_name}"
    category_id = ""
    stored = await stored_channel_id(str(guild.id), scope, storage_key)
    if stored and stored.isdigit():
        category = guild.get_channel(int(stored))
        if isinstance(category, discord.CategoryChannel):
            if category.name != group_name:
                await category.edit(
                    name=group_name, reason="botforge: panels provisioning (label refresh)"
                )
            category_id = stored
    if not category_id:
        for category in guild.categories:
            if category.name == group_name:
                category_id = str(category.id)
                break
    if not category_id:
        category_id = await platform.ensure_category(group_name)
    if admin_only and category_id:
        await _apply_category_access(guild, category_id, view_role_ids)
    if bottom and category_id:
        await move_category_bottom(guild, category_id)
    return category_id


async def _fresh_category(guild: discord.Guild, category_id: str) -> discord.CategoryChannel | None:
    """Resolve the LIVE category, past the gateway cache when needed.

    A REINIT's delete storm leaves stale ids in the gateway cache —
    the fresh fetch (best-effort) finds the recreated folder, or None
    when the folder is truly gone (the next provisioning pass
    re-creates it, and its gate rides the same pass).
    """
    category = guild.get_channel(int(category_id)) if category_id.isdigit() else None
    if isinstance(category, discord.CategoryChannel):
        return category
    try:
        fetched = await guild.fetch_channel(int(category_id))
    except Exception:
        return None
    return fetched if isinstance(fetched, discord.CategoryChannel) else None


async def _live_channel(guild: discord.Guild, channel_id: int) -> discord.abc.GuildChannel | None:
    """Resolve the LIVE channel, past the lagging gateway cache.

    The boot storm's own writes race the gateway cache — the cached
    object still shows the pre-write state seconds after the API call
    landed (the false "did not converge" alarms of the 19/12 boot).
    The fresh REST read answers the truth; the test stand-ins carry
    no fetch_channel — their cached object IS the truth (the mock
    reads are immediate, no gateway lag).
    """
    fetch = getattr(guild, "fetch_channel", None)
    if not callable(fetch):
        return guild.get_channel(channel_id)
    try:
        fetched: discord.abc.GuildChannel | None = await fetch(channel_id)
        return fetched
    except discord.NotFound:
        return None  # the API says gone — the truth
    except Exception:
        # an unreadable LIVE state (the storm's rate limits) never
        # fakes a divergence — the cache answers as the last resort
        return guild.get_channel(channel_id)


async def _live_category(guild: discord.Guild, category_id: str) -> discord.CategoryChannel | None:
    """Resolve the LIVE category (see _live_channel), typed as a folder."""
    if not category_id.isdigit():
        return None
    live = await _live_channel(guild, int(category_id))
    return live if isinstance(live, discord.CategoryChannel) else None


async def _apply_category_access_band(
    guild: discord.Guild,
    category: discord.CategoryChannel,
    view_role_ids: tuple[str, ...] = (),
    write_role_ids: tuple[str, ...] = (),
    deny_role_ids: tuple[str, ...] = (),
) -> None:
    """Write one gated category's overwrites (the raw band, no swallow)."""
    me = guild.me
    if me is not None:
        await category.set_permissions(
            me,
            overwrite=discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_messages=True,
                manage_threads=True,
                # without manage_channels on the category a private
                # folder locks the bot out of creating/purging the
                # rooms inside it (the console's blocker, #413)
                manage_channels=True,
                read_message_history=True,
            ),
            reason="botforge: the bot operates its own category",
        )
    await category.set_permissions(
        guild.default_role,
        overwrite=discord.PermissionOverwrite(view_channel=False),
        reason="botforge: the declared category gate hides @everyone",
    )
    for role_id in _dedupe_ids(view_role_ids, write_role_ids) or ():
        role = guild.get_role(int(role_id)) if str(role_id).isdigit() else None
        if role is None:
            logger.warning(
                "panels provisioning: the category view role id %r is not resolved — skipped",
                role_id,
            )
            continue
        in_write = str(role_id) in {str(r) for r in (write_role_ids or ())}
        await category.set_permissions(
            role,
            overwrite=discord.PermissionOverwrite(
                view_channel=True,
                read_message_history=True,
                # a write subject may post in the folder; a pure read
                # subject never gains the send (the band decides)
                send_messages=in_write,
            ),
            reason="botforge: the declared category access grants the subject",
        )
    for role_id in deny_role_ids or ():
        role = guild.get_role(int(role_id)) if str(role_id).isdigit() else None
        if role is None:
            logger.warning(
                "panels provisioning: the category deny role id %r is not resolved — skipped",
                role_id,
            )
            continue
        await category.set_permissions(
            role,
            overwrite=discord.PermissionOverwrite(view_channel=False),
            reason="botforge: the declared category access denies the subject",
        )
    # CONVERGENT (Drasah 19/12, the week-long leak): the band is the WHOLE
    # truth of the folder — the stale keys from previous bands go.
    wanted_ids = {str(role_id) for role_id in _dedupe_ids(view_role_ids, write_role_ids) or ()}
    wanted_ids.update(str(role_id) for role_id in (deny_role_ids or ()))
    await _converge_category_band(guild, category, wanted_ids)


async def _converge_category_band(
    guild: discord.Guild, category: discord.CategoryChannel, wanted_ids: set[str]
) -> None:
    """Take back every role overwrite the DECLARED band does not carry.

    The week-long leak (Drasah 19/12): the band application was
    ADDITIVE — the pre-fix king/lord allows stayed glued through every
    pass because nothing took keys back. The band is the WHOLE truth of
    the folder: every undeclared role overwrite goes, allow or deny
    alike; member grants and the @everyone band ride above.
    """
    everyone_id = getattr(guild.default_role, "id", None)
    overwrites = getattr(category, "overwrites", None)
    if not isinstance(overwrites, dict):
        return
    for target in list(overwrites):
        if not isinstance(target, discord.Role):
            continue  # member grants (the bot's own fold lives in wanted via me)
        if getattr(target, "id", None) == everyone_id:
            continue  # the @everyone band rides above
        if str(getattr(target, "id", "")) in wanted_ids:
            continue
        try:
            await category.set_permissions(
                target,
                overwrite=None,
                reason="botforge: the declared band converges — the stale keys go",
            )
        except Exception:
            logger.warning(
                "panels provisioning: the stale role overwrite removal failed "
                "(%s, id %s) — best-effort",
                getattr(target, "name", "?"),
                getattr(target, "id", "?"),
                exc_info=True,
            )


async def _apply_category_access(
    guild: discord.Guild,
    category_id: str,
    view_role_ids: tuple[str, ...] = (),
    write_role_ids: tuple[str, ...] = (),
    deny_role_ids: tuple[str, ...] = (),
) -> None:
    """Apply the scope category's access contract (best-effort, convergent).

    The bot's own member always carries an explicit allow — without it
    the category's ``view_channel=False`` for @everyone locks the bot
    out of the folder it provisioned (the same lesson as the channels).
    The subjects ride as RESOLVED IDS (the persisted mapping is the
    resolver — a renamed role keeps its grant): the read subjects get
    the view grant, the write subjects the send grant (a write subject
    always sees what it may post in), the deny subjects the explicit
    view deny (the inverse audience — it wins over the read band).

    The gate is a STATE, never a lost event (the divider-gating
    lesson): a swallowed failure — a 404 on a stale category id
    mid-REINIT storm, an API refusal — must not leave the folder
    published. The band is verified against the LIVE category
    afterwards; when the @everyone deny is missing the category is
    re-resolved FRESH (past the gateway cache) and the gate re-runs
    once. A folder whose band lands costs zero extra calls.
    """
    category = await _fresh_category(guild, category_id)
    if category is None:
        return
    for _ in (1, 2):
        try:
            await _apply_category_access_band(
                guild, category, view_role_ids, write_role_ids, deny_role_ids
            )
        except discord.NotFound:
            # the delete storm's stale id — re-resolve the LIVE folder
            category = await _fresh_category(guild, category_id)
            if category is None:
                logger.warning(
                    "panels provisioning: the gated category %s is gone — "
                    "the next provisioning pass re-gates it",
                    category_id,
                )
                return
            continue
        except Exception:
            logger.warning(
                "panels provisioning: the category gate apply failed — best-effort",
                exc_info=True,
            )
            return
        live = await _live_category(guild, category_id)
        if live is not None and _folder_denies_everyone(live, guild):
            logger.debug(
                "panels provisioning: the category gate converged (%s, %s)",
                category_id,
                getattr(live, "name", "?"),
            )
            return  # converged — the gate holds on the live folder
        # the band landed on a stale object (or the deny was lost since)
        category = await _fresh_category(guild, category_id)
        if category is None:
            return
    live = await _live_category(guild, category_id)
    logger.warning(
        "panels provisioning: the category gate for %s (%s) did not converge — "
        "the next pass re-asserts it",
        category_id,
        getattr(live, "name", "?"),
    )

def _group_view_role_map(spec: ScopeSpec) -> dict[str, tuple[str, ...]]:
    """Map each declared group to the union of its view subjects.

    The access contract's group-level read subjects ride each channel
    (``group_view_role_ids``) and union with the channels' own resolved
    view ids — the group's front door grants both.
    """
    out: dict[str, tuple[str, ...]] = {}
    for decl in spec.channels:
        gname = str(getattr(decl, "group", "") or "")
        if gname:
            out[gname] = tuple(
                dict.fromkeys(
                    out.get(gname, ())
                    + tuple(getattr(decl, "view_role_ids", ()) or ())
                    + tuple(getattr(decl, "group_view_role_ids", ()) or ())
                )
            )
    return out


async def _restore_category_access(guild: discord.Guild, category_id: str) -> None:
    """Remove a category's gate overwrites (back to normal rights).

    The uninstall counterpart of the gate: @everyone's deny and the
    bot's explicit allow are both dropped — the folder returns to the
    guild's default permissions.
    """
    category = guild.get_channel(int(category_id)) if category_id.isdigit() else None
    if category is None:
        return
    try:
        await category.set_permissions(
            guild.default_role,
            overwrite=None,
            reason="botforge: restore normal rights (mod uninstalled)",
        )
        me = guild.me
        if me is not None:
            await category.set_permissions(
                me, overwrite=None, reason="botforge: restore normal rights (mod uninstalled)"
            )
    except Exception:
        logger.warning(
            "panels provisioning: the category gate restore failed — best-effort",
            exc_info=True,
        )


def _category_label_names(spec: ScopeSpec) -> set[str]:
    """Render a scope's category label in every locale — the name fallback.

    The stored id is the primary resolution, but a guild provisioned
    before its ids were persisted (or with an unwired Mongo at the
    time) has live categories with NO stored id — the translated name
    (fr and en renders of the declared category key) finds them.
    """
    names: set[str] = set()
    try:
        from botforge.core.services.i18n import MessageCatalog
        from botforge.core.services.mod_layout import default_repo_root

        root = default_repo_root()
        if root is None:
            return names
        catalog = MessageCatalog(str(root / "config"))
        for locale in ("fr", "en"):
            rendered = str(catalog.render(spec.category_key, locale))
            if rendered and rendered != spec.category_key:
                names.add(rendered)
    except Exception:
        logger.warning(
            "panels provisioning: category label render failed (scope %s) — stored ids only",
            spec.scope,
            exc_info=True,
        )
    return names


async def _platform_category_candidates(guild: discord.Guild, spec: ScopeSpec) -> list[str]:
    """Resolve one platform scope's category ids: stored id first, then name.

    The name fallback (the fr/en renders of the declared category key)
    covers guilds whose ids were never persisted — the Kingdoms - Tests
    case: the categories exist, the stored ids are missing.
    """
    candidates: list[str] = []
    stored = await stored_channel_id(str(guild.id), spec.scope, "category")
    if stored and str(stored).isdigit():
        candidates.append(str(stored))
    for name in _category_label_names(spec):
        category = discord.utils.get(guild.categories, name=name)
        if category is not None:
            candidates.append(str(category.id))
    return list(dict.fromkeys(candidates))


async def set_platform_categories_private(guild: discord.Guild, private: bool) -> int:
    """Gate (or restore) every PLATFORM scope's category — the install rule.

    Installing a mod makes the bot's own folders staff-only (the
    machine-room rule extended: while a mod is installed, the platform
    plumbing hides from players — the mod's declared categories carry
    their own permissions). Uninstalling the last mod restores the
    normal (public) rights. Mod scopes (``mod/<name>``) are never
    touched here — they keep their own declared gates. Returns how many
    categories were touched.
    """
    from botforge.core.services.provision_lease import (
        acquire_provision_lease,
        release_provision_lease,
    )

    token = await acquire_provision_lease(str(guild.id), "provision:platform-gate")
    try:
        touched = 0
        for spec in registered_scopes():
            if spec.scope.startswith("mod/") or not spec.category_key:
                continue
            touched += await _gate_platform_spec(guild, spec, private)
        return touched
    finally:
        await release_provision_lease(str(guild.id), token)


async def _gate_platform_spec(guild: discord.Guild, spec: Any, private: bool) -> int:
    """Gate (or restore) ONE platform scope's category; heal its rooms' bands."""
    touched = 0
    seen: set[str] = set()
    candidates = await _platform_category_candidates(guild, spec)
    view_role_ids = await _spec_subject_ids(guild, spec, "category_view_role_ids", "category_read")
    write_role_ids = await _spec_subject_ids(
        guild, spec, "category_write_role_ids", "category_write"
    )
    deny_role_ids = await resolve_subject_ids(guild, tuple(getattr(spec, "category_deny", ()) or ()))
    for category_id in candidates:
        if category_id in seen:
            continue
        category = guild.get_channel(int(category_id)) if category_id.isdigit() else None
        if not isinstance(category, discord.CategoryChannel):
            continue
        seen.add(category_id)
        if private:
            await _apply_category_access(guild, category_id, view_role_ids, write_role_ids, deny_role_ids)
        else:
            await _restore_category_access(guild, category_id)
        touched += 1
    if not touched:
        return 0
    # the rooms follow the front door (machine-room, completed): an
    # already-provisioned guild keeps the pierced bands from the era
    # before the rule (a readonly room shows the whole gated folder
    # to @everyone) — re-applying each band reads the LIVE category
    # state, so the rooms gate with the folder on install and
    # return to their plain bands on the uninstall restore
    for decl in getattr(spec, "channels", ()) or ():
        try:
            stored = await stored_channel_id(str(guild.id), spec.scope, decl.key)
        except Exception:
            stored = ""
        if stored and str(stored).isdigit():
            await _apply_access(guild, str(stored), decl)
    return touched


async def _provision_one_channel(
    guild: discord.Guild,
    platform: _Platform,
    spec: ScopeSpec,
    decl: Any,
    name: str,
    channel_category: str,
    resolved: dict[str, str],
) -> str | None:
    """Resolve (or create) ONE declared channel; return its id (None = skipped).

    A stored channel of the WRONG kind (a corrupted provisioning, a
    manual conversion) is treated as absent — a fresh channel of the
    declared kind replaces it and its stored id is overwritten
    (self-healing).
    """
    try:
        stored = await stored_channel_id(str(guild.id), spec.scope, decl.key)
        if stored and stored.isdigit():
            channel = guild.get_channel(int(stored))
            if (
                channel is not None
                and _kind_matches(channel, decl.kind)
                and _category_matches(channel, channel_category)
            ):
                existing = getattr(channel, "name", "")
                if existing != name and existing != _discord_slug(name):
                    await channel.edit(
                        name=name, reason="botforge: panels provisioning (label refresh)"
                    )
                await _apply_access(guild, stored, decl)
                resolved[decl.key] = stored
                return stored
            if channel is not None:
                mismatch = (
                    "kind"
                    if not _kind_matches(channel, decl.kind)
                    else "category"
                )
                logger.warning(
                    "panels provisioning: stored channel %s/%s no longer matches "
                    "the declaration (mismatch: %s, declared %s, found %s) — recreating",
                    spec.scope,
                    decl.key,
                    mismatch,
                    decl.kind,
                    type(channel).__name__,
                )
        if decl.kind == "forum":
            return await platform.ensure_forum(name, channel_category)
        return await platform.ensure_channel(name, channel_category)
    except discord.HTTPException:
        logger.warning(
            "panels provisioning: channel %s/%s failed — best-effort, skipped",
            spec.scope,
            decl.key,
            exc_info=True,
        )
        return None


async def provision_scope(
    guild: discord.Guild,
    spec: ScopeSpec,
    locale: str,
    translate: Callable[[str, str], str],
) -> dict[str, str]:
    """Provision one scope folder; return key -> channel id.

    ``translate`` renders a label key in the guild's locale
    (``MessageCatalog.render``-shaped callable).
    """
    platform = _Platform(guild)
    resolved: dict[str, str] = {}
    category_id = ""
    if spec.category_key:
        category_name = translate(spec.category_key, locale)
        category_id = await _ensure_scope_category(guild, platform, spec.scope, category_name)
        resolved["category"] = category_id
        # the scope category's own gate (the machine-room rule): the
        # folder's front door hides from @everyone, the rooms' bands
        # stay untouched
        if getattr(spec, "category_admin_only", False) and category_id:
            await _apply_category_access(
                guild,
                category_id,
                await _spec_subject_ids(guild, spec, "category_view_role_ids", "category_read"),
                await _spec_subject_ids(guild, spec, "category_write_role_ids", "category_write"),
                await resolve_subject_ids(
                    guild, tuple(getattr(spec, "category_deny", ()) or ())
                ),
            )
        # category-bottom (Drasah 20/11): the declared folder sinks last
        if getattr(spec, "category_bottom", False) and category_id:
            await move_category_bottom(guild, category_id)
    # the GROUP categories (the mods' salons-as-data structure, #216
    # tranche I): a channel declaring a group lives in the group's own
    # category — created lazily, stored under cat:<group>, the channel
    # resolution keys stay tree:<scope>:<key> (the doors keep working)
    group_categories: dict[str, str] = {}
    # each group's view roles = the union of its channels' resolved view
    # role ids (the gate on the group's category grants them all)
    group_view_roles = _group_view_role_map(spec)
    # an empty category_key is the guild root: its channels live uncategorised
    for decl in _sorted_channels(spec):
        name = translate(decl.label_key, locale)
        channel_category = await _decl_category(
            guild,
            platform,
            spec,
            decl,
            category_id,
            group_categories,
            resolved,
            group_view_roles=group_view_roles,
        )
        channel_id = await _provision_one_channel(
            guild, platform, spec, decl, name, channel_category, resolved
        )
        if channel_id is None:
            continue
        await _apply_access(guild, channel_id, decl)
        resolved[decl.key] = channel_id
    # the DECLARED order lands in Discord (#483): a channel moved by
    # hand (or recreated after a drift) returns to its declared
    # position at the next ensure — the resolution owns the ids
    await _land_channel_order(platform, spec, category_id, resolved)
    # the GROUP categories land their declared order too (the mods'
    # salons-as-data structure): the same #483 rule, one category at
    # a time — the machinery is shared, never forked
    for group_category_id in group_categories.values():
        await _land_channel_order(platform, spec, group_category_id, resolved)
    return resolved


async def _land_channel_order(
    platform: _Platform,
    spec: ScopeSpec,
    category_id: str,
    resolved: dict[str, str],
) -> None:
    """Move the scope's channels back to their declared positions.

    The declared order is the only truth (#483): when the category's
    channels sit out of order (a hand move in Discord, a recreated
    channel), the ensure lands them back — zero Discord calls when
    the order already matches.
    """
    category = platform._category(category_id) if category_id else None
    if category is None:
        return
    desired = [resolved[decl.key] for decl in _sorted_channels(spec) if resolved.get(decl.key)]
    owned = {str(channel.id) for channel in category.channels}
    desired_ids = [cid for cid in desired if cid in owned]
    current = [str(channel.id) for channel in sorted(category.channels, key=lambda c: getattr(c, "position", 0))]
    ours = [cid for cid in current if cid in set(desired_ids)]
    if ours == desired_ids:
        return
    for channel in sorted(category.channels, key=lambda c: getattr(c, "position", 0)):
        cid = str(channel.id)
        if cid not in set(desired_ids):
            continue
        target = desired_ids.index(cid)
        if getattr(channel, "position", 0) == target:
            continue
        try:
            await channel.edit(position=target, reason="botforge: panels provisioning (declared order)")
        except discord.HTTPException:
            logger.warning(
                "panels provisioning: repositioning %s/%s failed — best-effort",
                spec.scope,
                cid,
                exc_info=True,
            )


async def _land_category_order(guild: discord.Guild, categories: list[tuple[str, str]]) -> None:
    """Move the categories back to their declared order (#483).

    ``categories`` carries (scope, category id) pairs in registration
    order; the declared rank (bot, games, games/<game>, mods,
    mods/<mod>) decides the sidebar, stable within a rank.
    """
    owned = {
        category_id: scope
        for scope, category_id in categories
        if category_id and str(category_id).isdigit()
    }
    by_id = {str(channel.id): channel for channel in guild.categories}
    specs = {spec.scope: spec for spec in registered_scopes()}
    ranked = sorted(
        owned.items(),
        key=lambda item: (
            int(getattr(specs.get(item[1]), "position", 50) or 50),
            *_category_rank(item[1]),
        ),
    )
    desired = [category_id for category_id, _scope in ranked if category_id in by_id]
    current = [str(channel.id) for channel in sorted(guild.categories, key=lambda c: getattr(c, "position", 0))]
    ours = [cid for cid in current if cid in set(desired)]
    if ours == desired:
        return
    for category_id in desired:
        channel = by_id[category_id]
        target = desired.index(category_id)
        if getattr(channel, "position", 0) == target:
            continue
        try:
            await channel.edit(position=target, reason="botforge: panels provisioning (declared order)")
        except discord.HTTPException:
            logger.warning(
                "panels provisioning: repositioning the category %s failed — best-effort",
                category_id,
                exc_info=True,
            )


def _discord_slug(name: str) -> str:
    """Return the Discord channel-name form of a declared label.

    The live guild slugs every channel name it stores (lowercase,
    spaces to dashes) — the DECLARED labels carry the authored form
    (spaces, the display casing). Every name comparison against the
    live tree must accept BOTH forms (the test stand-ins keep the
    raw label, the live guild keeps the slug).
    """
    return name.strip().lower().replace(" ", "-")

async def _sweep_declared_orphans(
    guild: discord.Guild,
    spec: ScopeSpec,
    resolved: dict[str, str],
    locale: str,
    translate: Callable[[str, str], str],
) -> int:
    """Delete the declared-named shells living outside their declared place.

    provision-lease-v1 (the orphan report, Drasah 19/12): a REINIT
    storm can kill a channel's category under it — the provisioning
    re-creates the channel in a fresh folder and the OLD shell stays
    at the root, renamed to the declared label and never adopted
    ("a same-named stranger is never adopted"). The declaration
    wins: every channel carrying a DECLARED label but not being the
    scope's live resolution is swept. Two guards: the MANUAL salons
    (the Panthéon) are the operator's and are never touched, and a
    decl with no live resolution keeps its only copy.
    """
    keep = {str(value) for value in resolved.values() if value}
    # a label shell lives at the ROOT or inside THIS scope's own
    # folders — a same-labelled room inside ANOTHER scope's folder is
    # that scope's resolution, never this scope's orphan (the 19/12
    # boot: the mod/kingdom sweep ate games/aoe2's general and admin)
    own_folders = set(keep)
    for decl in spec.channels:
        group = str(getattr(decl, "group", "") or "")
        if not group:
            continue
        stored_group = await stored_channel_id(str(guild.id), spec.scope, f"cat:{group}")
        if stored_group and str(stored_group).isdigit():
            own_folders.add(str(stored_group))
    swept = 0
    for decl in spec.channels:
        if getattr(decl, "manual", False):
            continue
        live_id = resolved.get(decl.key)
        if not live_id:
            continue
        label = str(translate(decl.label_key, locale))
        if not label:
            continue
        swept += await _sweep_label_shells(guild, spec, label, keep, own_folders)
    if swept:
        logger.info(
            "panels provisioning: swept %d orphaned shell(s) (scope %s)",
            swept,
            spec.scope,
        )
    return swept


async def _sweep_label_shells(
    guild: discord.Guild,
    spec: ScopeSpec,
    label: str,
    keep: set[str],
    own_folders: set[str],
) -> int:
    """Delete the label's orphaned shells (one declared label's walk)."""
    swept = 0
    for channel in list(getattr(guild, "channels", ()) or []):
        if isinstance(channel, discord.CategoryChannel):
            continue
        if str(channel.id) in keep:
            continue
        if str(getattr(channel, "name", "")) not in (label, _discord_slug(label)):
            continue
        category = getattr(channel, "category", None)
        if category is not None and str(category.id) not in own_folders:
            # another scope's room carries this label — the shell walk
            # never crosses a foreign folder's front door
            logger.debug(
                "panels provisioning: the %s sweep skips %s (%s) — it lives in another scope's folder",
                spec.scope,
                str(getattr(channel, "name", "?")),
                str(channel.id),
            )
            continue
        try:
            await channel.delete(
                reason="botforge: provision-lease-v1 — the declaration wins, sweeping the orphaned shell"
            )
            swept += 1
            logger.debug(
                "panels provisioning: swept the orphaned shell %s (%s, scope %s)",
                str(getattr(channel, "name", "?")),
                str(channel.id),
                spec.scope,
            )
        except Exception:
            logger.warning(
                "panels provisioning: the orphan sweep failed (%s/%s) — best-effort",
                spec.scope,
                label,
                exc_info=True,
            )
    return swept


async def verify_provisioning(
    guild: discord.Guild, locale: str, translate: Callable[[str, str], str]
) -> list[str]:
    """Re-read the live tree and report every divergence (the pass's proof).

    provision-lease-v1: a provisioning pass ends VERIFIED — a silent
    best-effort is how the gates stayed lost for days. Every gated
    scope's category must deny @everyone's view on the live folder,
    and every stored resolution must still live in its declared
    place (its group's folder, the scope's folder, or the root for a
    root scope). The verify is the ALARM, not the healer — the
    convergent gate re-asserts itself on its next pass.
    """
    del translate
    divergences: list[str] = []
    guild_id = str(guild.id)
    for spec in registered_scopes():
        if getattr(spec, "category_admin_only", False):
            divergences.extend(await _verify_scope_gate(guild_id, spec, guild))
        divergences.extend(await _verify_scope_group_gates(guild_id, spec, guild))
        divergences.extend(await _verify_scope_rooms(guild_id, spec, guild))
        divergences.extend(await _verify_scope_placements(guild_id, spec, guild))
    return divergences


async def _verify_scope_gate(guild_id: str, spec: ScopeSpec, guild: discord.Guild) -> list[str]:
    """Check the gated scope's live category still denies @everyone's view."""
    stored_category = await stored_channel_id(guild_id, spec.scope, "category")
    if stored_category and str(stored_category).isdigit():
        category = await _live_category(guild, str(stored_category))
        if category is None:
            return []
        divergences: list[str] = []
        if not _folder_denies_everyone(category, guild):
            divergences.append(f"{spec.scope}: the category gate is missing on the live folder")
        declared = {str(r) for r in (getattr(spec, "category_view_role_ids", ()) or ())}
        declared.update(str(r) for r in (getattr(spec, "category_write_role_ids", ()) or ()))
        for stray in _undeclared_folder_role_allows(category, guild, declared):
            divergences.append(f"{spec.scope}: the category carries {stray}")
        return divergences
    return []


async def _verify_scope_group_gates(guild_id: str, spec: ScopeSpec, guild: discord.Guild) -> list[str]:
    """Check every GATED GROUP folder's live category still denies @everyone.

    The owner's invariant (Drasah 19/12): the machine rooms are
    staff-only — a group folder gates its category (the parser derives
    it from the access contract) and the verify watches every gated
    door, not only the home's.
    """
    divergences: list[str] = []
    groups = sorted(
        {
            str(getattr(decl, "group", "") or "")
            for decl in spec.channels
            if str(getattr(decl, "group", "") or "") and getattr(decl, "group_admin_only", False)
        }
    )
    for group in groups:
        stored = await stored_channel_id(guild_id, spec.scope, f"cat:{group}")
        if not stored or not str(stored).isdigit():
            continue
        folder = await _live_category(guild, str(stored))
        if folder is None:
            continue
        if not _folder_denies_everyone(folder, guild):
            divergences.append(
                f"{spec.scope}: the {group} group's category gate is missing on the live folder"
            )
        declared: set[str] = set()
        for decl in spec.channels:
            if str(getattr(decl, "group", "") or "") != group:
                continue
            declared.update(str(r) for r in (getattr(decl, "group_view_role_ids", ()) or ()))
        for stray in _undeclared_folder_role_allows(folder, guild, declared):
            divergences.append(f"{spec.scope}: the {group} group's category carries {stray}")
    return divergences


async def _verify_scope_rooms(guild_id: str, spec: ScopeSpec, guild: discord.Guild) -> list[str]:
    """Check no gated folder's room carries a piercing @everyone overwrite.

    A channel-level @everyone overwrite NULLIFIES its folder's gate —
    an explicit view allow publishes the room, and even a mute band
    with the bit unset inherits the public default (the 19/12 blank
    leak). The verify names every pierced room LOUD: the room's
    @everyone overwrite must either be absent (pure sync) or DENY the
    view.
    """
    divergences: list[str] = []
    for decl in _sorted_channels(spec):
        in_gated_group = bool(getattr(decl, "group_admin_only", False))
        in_gated_home = getattr(spec, "category_admin_only", False) and not str(
            getattr(decl, "group", "") or ""
        )
        if not (in_gated_group or in_gated_home):
            continue
        stored = await stored_channel_id(guild_id, spec.scope, decl.key)
        if not stored or not str(stored).isdigit():
            continue
        channel = await _live_channel(guild, int(stored))
        if channel is None:
            continue  # the placements check reports the loss
        overwrite = _everyone_overwrite(channel, guild)
        if overwrite is not None and getattr(overwrite, "view_channel", None) is not False:
            divergences.append(
                f"{spec.scope}/{decl.key}: the room carries an @everyone overwrite "
                "that pierces its folder's gate"
            )
        # the ROLE vector (the category sync, Drasah 19/12): a channel-level
        # ROLE allow also beats the folder's @everyone deny — every live role
        # grant on a gated room must be DECLARED
        declared = {str(r) for r in (getattr(decl, "view_role_ids", ()) or ())}
        for stray in _undeclared_role_allows(channel, guild, declared):
            divergences.append(f"{spec.scope}/{decl.key}: {stray}")
    return divergences


def _undeclared_role_allows(
    channel: Any, guild: discord.Guild, declared: set[str]
) -> list[str]:
    """Name every live role view allow the gated room is not DECLARED to carry.

    A channel-level ROLE allow also beats the folder's @everyone deny —
    anything outside the room's access contract (a stale role, a manual
    grant) publishes the room to that role's holders and is named LOUD.
    """
    strays: list[str] = []
    overwrites = getattr(channel, "overwrites", None)
    if not isinstance(overwrites, dict):
        return strays
    everyone_id = getattr(getattr(guild, "default_role", None), "id", None)
    for target, target_overwrite in overwrites.items():
        if not isinstance(target, discord.Role):
            continue  # member grants (the bot's own) ride elsewhere
        if getattr(target, "id", None) == everyone_id:
            continue  # the @everyone band, checked separately
        if getattr(target_overwrite, "view_channel", None) is not True:
            continue
        if str(getattr(target, "id", "")) in declared:
            continue
        strays.append(
            "the room carries an undeclared role view allow "
            f"({getattr(target, 'name', '?')}, id {getattr(target, 'id', '?')})"
        )
    return strays


async def _verify_scope_placements(guild_id: str, spec: ScopeSpec, guild: discord.Guild) -> list[str]:
    """Check every stored resolution still lives in its declared folder."""
    divergences: list[str] = []
    for decl in _sorted_channels(spec):
        stored = await stored_channel_id(guild_id, spec.scope, decl.key)
        if not stored or not str(stored).isdigit():
            continue
        channel: discord.abc.GuildChannel | None = guild.get_channel(int(stored))
        if channel is None:
            # the gateway cache lags the storm's own writes — consult
            # the LIVE tree before declaring the resolution lost
            channel = await _live_channel(guild, int(stored))
        if channel is None:
            divergences.append(f"{spec.scope}/{decl.key}: the resolved channel is gone from the live tree")
            continue
        group = str(getattr(decl, "group", "") or "")
        if group:
            expected = await stored_channel_id(guild_id, spec.scope, f"cat:{group}")
        elif getattr(spec, "category_key", ""):
            expected = await stored_channel_id(guild_id, spec.scope, "category")
        else:
            expected = None
        wanted = int(expected) if expected and str(expected).isdigit() else None
        if getattr(channel, "category_id", None) != wanted:
            divergences.append(f"{spec.scope}/{decl.key}: lives outside its declared folder")
    return divergences


async def provision_all(
    guild: discord.Guild, locale: str, translate: Callable[[str, str], str]
) -> None:
    """Provision every registered scope folder (boot pass, best-effort).

    Every resolution is persisted under its stable key — the stored
    channel ids the syncs resolve by (never by name).

    provision-lease-v1: the pass rides the guild's provisioning
    lease (one writer per guild, every process — the REINIT races
    die at the root), sweeps the declared-named orphan shells (the
    declaration wins) and ends VERIFIED: every divergence is
    reported LOUD (a silent best-effort is how the gates stayed
    lost for days).
    """
    from botforge.core.services.provision_lease import (
        acquire_provision_lease,
        release_provision_lease,
    )

    token = await acquire_provision_lease(str(guild.id), "provision:all")
    try:
        categories: list[tuple[str, str]] = []
        for spec in registered_scopes():
            try:
                resolved = await provision_scope(guild, spec, locale, translate)
                await persist_resolutions(str(guild.id), spec.scope, resolved)
                await _sweep_declared_orphans(guild, spec, resolved, locale, translate)
                if resolved.get("category"):
                    categories.append((spec.scope, str(resolved["category"])))
            except Exception:
                logger.warning(
                    "panels provisioning failed (scope %s, guild %s) — best-effort",
                    spec.scope,
                    guild.id,
                    exc_info=True,
                )
        # the declared CATEGORY order (#483): bot, games, games/<game>, mods,
        # mods/<mod> — the guild's sidebar reads platform-first, whatever
        # the creation order was
        await _land_category_order(guild, categories)
        divergences = await verify_provisioning(guild, locale, translate)
        if divergences:
            logger.error(
                "panels provisioning: DID NOT CONVERGE (guild %s) — %s",
                guild.id,
                "; ".join(divergences),
            )
        else:
            logger.info(
                "panels provisioning: converged (guild %s) — every scope verified",
                guild.id,
            )
    finally:
        await release_provision_lease(str(guild.id), token)


async def persist_resolutions(guild_id: str, scope: str, resolved: dict[str, str]) -> None:
    """Persist one scope's resolved channel ids under their stable keys.

    ``tree:<scope>:<channel key>`` — the channels registry documents
    them; the syncs and the pins resolve by these stored ids, never by
    the translated name. Best-effort: a failed write logs and moves on
    (the next boot re-resolves).
    """
    try:
        from botforge.core.models.db import get_async_database

        collection = get_async_database()["channels"]
        for key, channel_id in resolved.items():
            await collection.replace_one(
                {"_id": f"{guild_id}:tree:{scope}:{key}"},
                {
                    "_id": f"{guild_id}:tree:{scope}:{key}",
                    "guild_id": guild_id,
                    "platform": "discord",
                    "category": f"tree:{scope}:{key}",
                    "channel_id": channel_id,
                    "name": key,
                },
                upsert=True,
            )
    except Exception:
        logger.warning(
            "panels provisioning: resolution persist failed (scope %s, guild %s) — best-effort",
            scope,
            guild_id,
            exc_info=True,
        )


async def stored_channel_id(guild_id: str, scope: str, channel_key: str) -> str | None:
    """Resolve one tree channel by its stored id (never by name).

    The syncs' resolution contract: the provisioning stored the id at
    creation time; a miss (virgin guild, unwired Mongo) returns None
    and the caller falls back to the provisioning.
    """
    try:
        from botforge.core.models.db import get_async_database

        document = await get_async_database()["channels"].find_one(
            {"_id": f"{guild_id}:tree:{scope}:{channel_key}"}
        )
        return str(document["channel_id"]) if document and document.get("channel_id") else None
    except Exception:
        return None


__all__ = [
    "persist_resolutions",
    "provision_all",
    "provision_scope",
    "stored_channel_id",
]
