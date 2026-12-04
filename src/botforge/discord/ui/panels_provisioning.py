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

    async def ensure_category(self, name: str, overwrites: Any = None) -> str:
        """Return the category id, creating it when missing.

        ``overwrites`` ride the CREATION call itself (owner 2026-12-03):
        a private category is BORN private — the bot's allow and the
        @everyone deny land with the category, never after (a
        create-then-restrict window leaves the bot locked outside its
        own category).
        """
        category = discord.utils.get(self._guild.categories, name=name)
        if category is not None:
            return str(category.id)
        creation_overwrites = {"overwrites": overwrites} if overwrites else {}
        try:
            created = await self._guild.create_category(
                name,
                reason="botforge: panels provisioning",
                **creation_overwrites,
            )
        except discord.Forbidden:
            if overwrites is None:
                raise
            logger.warning(
                "panels provisioning: category %s refused its creation overwrites"
                " — created plain, the private band applies right after",
                name,
                exc_info=True,
            )
            created = await self._guild.create_category(
                name,
                reason="botforge: panels provisioning",
            )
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


async def _apply_access(  # noqa: C901 - the band
    guild: discord.Guild, channel: Any, decl: ChannelDecl, category_access: str = "public"
) -> None:
    """Apply the channel's access band - a PUT only on a REAL diff.

    The bot's own member always carries an explicit allow (view, send,
    manage) — without it a ``view_channel=False`` for @everyone locks
    the bot out of the very channel it provisioned, and every surface
    (pins, syncs, dashboards) degrades with 403s.

    The reconcile is DIFF-driven (owner 2026-11-26): a healthy channel
    answers ZERO Discord calls - the current overwrite already IS the
    desired one; only a drifted one pays the PUT.
    """
    if channel is None:
        return
    try:
        me = guild.me
        if me is not None:
            desired = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_messages=True,
                manage_threads=True,
                read_message_history=True,
                embed_links=True,
                attach_files=True,
            )
            if not _overwrite_matches(channel.overwrites_for(me), desired):
                await channel.set_permissions(
                    me,
                    overwrite=desired,
                    reason="botforge: the bot operates its own channel",
                )
        policy = getattr(decl, "policy", None)
        if policy is not None:
            # the DECLARED policy (the salons-as-data gating, #216
            # tranche I): @everyone's view is data, the view roles are
            # data — the roles resolve by their provisioned display
            # name (the mod's roles are provisioned from the same
            # declaration)
            if not getattr(policy, "everyone_view", True):
                desired = discord.PermissionOverwrite(view_channel=False)
                if not _overwrite_matches(channel.overwrites_for(guild.default_role), desired):
                    await channel.set_permissions(
                        guild.default_role,
                        overwrite=desired,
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
                desired = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=not getattr(policy, "everyone_post", False),
                    read_message_history=True,
                )
                if not _overwrite_matches(channel.overwrites_for(role), desired):
                    await channel.set_permissions(
                        role,
                        overwrite=desired,
                        reason="botforge: the declared policy grants the view role",
                    )
        elif decl.access == "readonly":
            # a readonly channel inside a PRIVATE category keeps the
            # view deny: an @everyone overwrite without view_channel=False
            # detaches the channel from its category's deny — a "menu"
            # channel would open to everyone (owner 2026-12-04: the
            # games/mods symmetry — private category, private channels).
            if category_access == "admin":
                desired = discord.PermissionOverwrite(
                    view_channel=False, send_messages=False, add_reactions=True
                )
            else:
                desired = discord.PermissionOverwrite(send_messages=False, add_reactions=True)
            if not _overwrite_matches(channel.overwrites_for(guild.default_role), desired):
                await channel.set_permissions(
                    guild.default_role, overwrite=desired, reason="botforge: readonly menu channel"
                )
        elif decl.access == "admin":
            desired = discord.PermissionOverwrite(view_channel=False)
            if not _overwrite_matches(channel.overwrites_for(guild.default_role), desired):
                await channel.set_permissions(
                    guild.default_role, overwrite=desired, reason="botforge: admin channel"
                )
    except Exception:
        logger.warning(
            "panels provisioning: access apply failed (%s) — best-effort",
            decl.key,
            exc_info=True,
        )


async def _fetch_channel_map(guild: discord.Guild) -> dict[str, Any]:
    """ONE fetch of the guild's channels, id -> channel (owner 2026-11-26).

    "Tu peux faire un single fetch channels, tu compares avec la db,
    tu sais ce qu'il manque en moins de temps qu'il ne faut pour te
    le dire" - the reconcile reads THIS map, never a per-channel
    cache lookup, never a per-channel HTTP call.
    """
    try:
        return {str(c.id): c for c in await guild.fetch_channels()}
    except discord.HTTPException:
        logger.warning("panels provisioning: the channels fetch failed - falling back to the cache")
        return {str(c.id): c for c in guild.channels}


def _overwrite_matches(current: discord.PermissionOverwrite, desired: discord.PermissionOverwrite) -> bool:
    """Whether the stored overwrite already IS the desired one - no PUT then."""
    try:
        return bool(current._values == desired._values)
    except Exception:
        return False  # unknown shape: apply (the heal path)


async def _ensure_scope_category(
    guild: discord.Guild,
    platform: _Platform,
    scope: str,
    name: str,
    category_access: str = "public",
) -> str:
    """Resolve (or create) the scope's category by stored id, then name.

    The stored id wins: a label refresh (an emoji added to the label)
    renames the category in place — never a duplicate. Without a
    stored id the name resolves or creates, and the caller persists.
    The category's ACCESS band rides along (owner 2026-12-03): the
    platform scopes (bot, games, mods) are private bot-admins
    (``category_access: admin`` — @everyone loses the view), the
    game/mod scopes stay public; the channels inside carry their own
    band whatever the category says.
    """
    stored = await stored_channel_id(str(guild.id), scope, "category")
    resolved = ""
    if stored and stored.isdigit():
        category = guild.get_channel(int(stored))
        if isinstance(category, discord.CategoryChannel):
            if category.name != name:
                await category.edit(name=name, reason="botforge: panels provisioning (label refresh)")
            resolved = stored
    overwrites = None
    if category_access == "admin":
        overwrites = _private_category_overwrites(guild)
    if not resolved:
        resolved = await platform.ensure_category(name, overwrites)
    if category_access == "admin" and resolved.isdigit():
        category = guild.get_channel(int(resolved))
        if isinstance(category, discord.CategoryChannel):
            # the adopted/existing path heals in place (the creation
            # path was born private already); idempotent.
            await _apply_private_category_band(guild, category, scope)
    return resolved


def _private_category_overwrites(guild: discord.Guild) -> dict[Any, Any]:
    """Return the private category's creation overwrites: the bot in, everyone out.

    The bot's allow is VIEW only: the API refuses (50013) a self-grant
    of management permissions (manage_channels/roles/threads) without
    Administrator — the merlin evidence 2026-12-04: the fresh admin
    channel accepted view/send/manage_messages self-overwrites while
    the creation call carrying manage_channels/roles was refused. The
    view allow is what keeps the bot inside; channel management rides
    the bot's guild-wide manage_channels.
    """
    overwrites: dict[Any, Any] = {guild.default_role: discord.PermissionOverwrite(view_channel=False)}
    me = guild.me
    if me is not None:
        overwrites[me] = discord.PermissionOverwrite(view_channel=True)
    return overwrites


async def _apply_private_category_band(
    guild: discord.Guild, category: discord.CategoryChannel, scope: str
) -> None:
    """Make a category private (bot-admins) without locking the bot out.

    The BOT's allow lands FIRST (owner 2026-12-03): the @everyone deny
    on the category locks out every member of the category — the bot
    included — before the per-channel allows exist; without it every
    channel inside answers 50001 and the whole provisioning degrades.
    """
    try:
        me = guild.me
        if me is not None:
            me_allow = _private_category_overwrites(guild)[me]
            if not _overwrite_matches(category.overwrites_for(me), me_allow):
                await category.set_permissions(
                    me,
                    overwrite=me_allow,
                    reason="botforge: the bot operates its private category",
                )
        desired = discord.PermissionOverwrite(view_channel=False)
        if not _overwrite_matches(category.overwrites_for(guild.default_role), desired):
            await category.set_permissions(
                guild.default_role,
                overwrite=desired,
                reason="botforge: private platform category",
            )
    except Exception:
        logger.warning(
            "panels provisioning: category access apply failed (%s) — best-effort",
            scope,
            exc_info=True,
        )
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
    """Push one mod's declared bottom folders (groups first, then home).

    sidebar-contract-v2 (Drasah 24/11) : the mod's bottom GROUPS close
    the playable structure (admin last), THEN the home — the player
    seams (a realm band) ride just above the groups, so the group
    folders must come FIRST in the declared tail or the two contracts
    fight forever (the live 24/11 incident : every 5 minutes the pins
    pass and the band pass swapped the sidebar back and forth).
    Group order is the channels' own declaration order.
    """
    # the mod's declared bottom GROUPS (the group contract's tail band,
    # position >= 90), in the channels' own declaration order, deduplicated
    for channel in getattr(definition, "channel_categories", ()) or ():
        if not getattr(channel, "group_bottom", False):
            continue
        group = str(getattr(channel, "group", "") or "")
        if group:
            await push(f"mod/{mod_name}", f"cat:{group}")
    # the mod's HOME is core law (owner 2026-12-04): every home is the
    # machine room — position 90, ALWAYS in the tail, never mod-declared
    await push(f"mod/{mod_name}", "category")


async def _bottom_category_ids(bot: discord.Client, guild: discord.Guild) -> list[str]:
    """Every DECLARED bottom folder's stored category id, in declaration order.

    sidebar-contract-v2 (Drasah 24/11) : the tail closes the sidebar as
    « the playable structure, then the reserves » — each enabled mod's
    declared bottom GROUPS first (admin last of the playable structure),
    then the mod home (the reserve), then the platform plumbing scopes
    (config/views.yaml, e.g. the game data folders) at the VERY end.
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
    moved = 0
    for guild in list(getattr(bot, "guilds", []) or []):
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


async def _apply_category_access(
    guild: discord.Guild,
    category_id: str,
    view_role_ids: tuple[str, ...] = (),
    write_role_ids: tuple[str, ...] = (),
    deny_role_ids: tuple[str, ...] = (),
) -> None:
    """Apply the scope category's access contract (best-effort).

    The bot's own member always carries an explicit allow — without it
    the category's ``view_channel=False`` for @everyone locks the bot
    out of the folder it provisioned (the same lesson as the channels).
    The subjects ride as RESOLVED IDS (the persisted mapping is the
    resolver — a renamed role keeps its grant): the read subjects get
    the view grant, the write subjects the send grant (a write subject
    always sees what it may post in), the deny subjects the explicit
    view deny (the inverse audience — it wins over the read band).
    """
    category = guild.get_channel(int(category_id)) if category_id.isdigit() else None
    if category is None:
        return
    try:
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
    except Exception:
        logger.warning(
            "panels provisioning: the category gate apply failed — best-effort",
            exc_info=True,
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
    touched = 0
    for spec in registered_scopes():
        if spec.scope.startswith("mod/") or not spec.category_key:
            continue
        touched += await _gate_platform_spec(guild, spec, private)
    return touched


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
                if existing != name:
                    await channel.edit(
                        name=name, reason="botforge: panels provisioning (label refresh)"
                    )
                await _apply_access(guild, stored, decl)
                resolved[decl.key] = stored
                return stored
            if channel is not None:
                logger.warning(
                    "panels provisioning: stored channel %s/%s has the wrong kind "
                    "(declared %s, found %s) — recreating",
                    spec.scope,
                    decl.key,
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


async def _apply_scope_category_contract(
    guild: discord.Guild, spec: ScopeSpec, category_id: str
) -> None:
    """Apply the scope category's own contract (best-effort).

    The machine-room rule: an admin-only folder's front door hides from
    @everyone, the rooms' bands stay untouched; a bottom folder sinks
    last (Drasah 20/11).
    """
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
    if getattr(spec, "category_bottom", False) and category_id:
        await move_category_bottom(guild, category_id)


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
    # the SINGLE fetch (owner 2026-11-26): one HTTP call maps the whole
    # guild, the diff against the stored resolutions says what is
    # missing in no time - the healthy channels cost ZERO Discord calls
    channel_map = await _fetch_channel_map(guild)
    resolved: dict[str, str] = {}
    category_id = ""
    if spec.category_key:
        category_name = translate(spec.category_key, locale)
        category_id = await _ensure_scope_category(
            guild, platform, spec.scope, category_name, spec.category_access
        )
        resolved["category"] = category_id
        await _apply_scope_category_contract(guild, spec, category_id)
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
        try:
            stored = await stored_channel_id(str(guild.id), spec.scope, decl.key)
            if stored and stored.isdigit():
                channel = channel_map.get(stored)
                if (
                    channel is not None
                    and _kind_matches(channel, decl.kind)
                    and _category_matches(channel, channel_category)
                ):
                    existing = getattr(channel, "name", "")
                    if existing != name:
                        await channel.edit(
                            name=name, reason="botforge: panels provisioning (label refresh)"
                        )
                    await _apply_access(guild, channel, decl, spec.category_access)
                    resolved[decl.key] = stored
                    continue
                # a stored channel of the WRONG kind (a corrupted
                # provisioning, a manual conversion): it is treated as
                # absent — a fresh channel of the declared kind replaces
                # it and its stored id is overwritten (self-healing)
                if channel is not None:
                    logger.warning(
                        "panels provisioning: stored channel %s/%s has the wrong kind "
                        "(declared %s, found %s) — recreating",
                        spec.scope,
                        decl.key,
                        decl.kind,
                        type(channel).__name__,
                    )
            if decl.kind == "forum":
                channel_id = await platform.ensure_forum(name, channel_category)
            else:
                channel_id = await platform.ensure_channel(name, channel_category)
        except discord.HTTPException:
            logger.warning(
                "panels provisioning: channel %s/%s failed — best-effort, skipped",
                spec.scope,
                decl.key,
                exc_info=True,
            )
            continue
        await _apply_access(guild, channel_map.get(str(channel_id)), decl)
        resolved[decl.key] = channel_id
    # the DECLARED order lands in Discord (#483): a channel moved by
    # hand (or recreated after a drift) returns to its declared
    # position at the next ensure — the resolution owns the ids
    await _land_channel_order(platform, spec, category_id, resolved)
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


async def provision_all(
    guild: discord.Guild, locale: str, translate: Callable[[str, str], str]
) -> None:
    """Provision every registered scope folder (boot pass, best-effort).

    Every resolution is persisted under its stable key — the stored
    channel ids the syncs resolve by (never by name).
    """
    categories: list[tuple[str, str]] = []
    for spec in registered_scopes():
        try:
            resolved = await provision_scope(guild, spec, locale, translate)
            await persist_resolutions(str(guild.id), spec.scope, resolved)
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
