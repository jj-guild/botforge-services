r"""Headless install runner: the console's install action without a bot.

The Discord ``/console`` install modal and this runner are the same
action (replace the grants, clean the uninstalled mods' channels and
roles, provision the installed ones through the standard seams). The
modal rides the running bot's wirings; this runner rebuilds them from a
bare ``discord.Client`` \u2014 the CLI (botforge.cli.console_ops) and the
env-console workflow use it on the environment's botforge-core
container, where the code and the Mongo network are both available
(same execution model as the seed CLIs).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

import discord

logger = logging.getLogger("botforge.discord.console_ops_runner")

__all__ = [
    "apply_ensure_tree_for_guild",
    "apply_install_for_guild",
    "apply_nuke_language_for_guild",
    "build_console_wirings",
    "converge_tree_categories_for_guild",
    "known_console_names",
]

# The repo layout (the image copies both at the workdir root): the runner
# lives at src/botforge/discord/, so parents[3] is the root — same
# resolution as the other config readers (profile_sites, ratelimits).
# The mod registry ALSO needs the repo root: the §7 layout declares
# mods under modules/mods/<mod>/, not config/mods/.
_REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = _REPO_ROOT / "config"


def _wire_guild_access_platform(registry: Any) -> None:
    """Populate the guild-access platform globals (the factory's wiring).

    The bot build calls ``set_guild_access_platform`` (factory); the
    headless runner never ran it, so the catalog syncs iterated an
    EMPTY platform and the games/mods catalogs provisioned zero post
    (owner 2026-12-04: "les catalogues sont vides"). Same inputs, same
    semantics: the games directory, the enabled mods, each mod's
    required_games, the default-active sets.
    """
    import yaml

    from botforge.discord.wiring import set_guild_access_platform

    games_dir = CONFIG_DIR / "games"
    games = tuple(sorted(e.name for e in games_dir.iterdir() if e.is_dir())) if games_dir.is_dir() else ()
    default_games: list[str] = []
    for game_key in games:
        game_decl = games_dir / game_key / "game.yaml"
        if not game_decl.is_file():
            default_games.append(game_key)
            continue
        with open(game_decl, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        if bool(data.get("default_active", True)):
            default_games.append(game_key)
    enabled = registry.enabled()
    set_guild_access_platform(
        games,
        tuple(enabled),
        tuple((name, definition.required_games) for name, definition in enabled.items()),
        default_games=tuple(default_games),
        default_mods=tuple(name for name, definition in enabled.items() if definition.default_active),
    )


def build_console_wirings(client: discord.Client) -> dict[str, Any] | None:
    """Rebuild the console's wirings from a bare client; None unwired."""
    import os

    if not os.environ.get("MONGO_URI") or not os.environ.get("REDIS_URI"):
        logger.error("CONSOLE OPS wiring needs MONGO_URI and REDIS_URI")
        return None
    try:
        from botforge.core.models.db import get_async_database
        from botforge.core.services.channel import ChannelService
        from botforge.core.services.mod_registry import ModRegistry, load_mod_definitions
        from botforge.core.services.registration import RegistrationService
        from botforge.core.services.roles import ModRolesService
        from botforge.core.services.state import StateService
        from botforge.discord.channels_platform import DiscordChannelsPlatform
        from botforge.discord.console import _propagate
        from botforge.discord.logs_platform import MongoLogsDatabase
        from botforge.discord.registration_platform import (
            Aoe2ProfileValidationSeam,
            MongoRegistrationDatabase,
        )
        from botforge.discord.roles_platform import DiscordRolesPlatform, MongoRolesDatabase

        registry = ModRegistry(load_mod_definitions(CONFIG_DIR, _REPO_ROOT))
        database = get_async_database()
        registration_service = RegistrationService(
            MongoRegistrationDatabase(database),
            profile_seams={"aoe2": Aoe2ProfileValidationSeam()},
        )
        from botforge.core.services.admin_channel import AdminChannelService
        from botforge.core.services.identity import IdentityService
        from botforge.core.services.roles import RolesService
        from botforge.discord.identity_platform import MongoIdentityDatabase
        from botforge.discord.roles_platform import DiscordAdminChannelPlatform

        state = StateService(redis_uri=os.environ["REDIS_URI"])
        identity_service = IdentityService(MongoIdentityDatabase(database), state)
        admin_channel_service = AdminChannelService(
            platform=DiscordAdminChannelPlatform(cast("discord.Client", _RegistryClient(client, registry))),
            database=MongoLogsDatabase(database),
            roles_service=RolesService(platform=DiscordRolesPlatform(client), cache=state),
            state=state,
        )
        channel_service = ChannelService(
            database=MongoLogsDatabase(database),
            platform=DiscordChannelsPlatform(client),
            cache=state,
            registry=registry,
        )
        mod_roles_service = ModRolesService(
            database=MongoRolesDatabase(database),
            platform=DiscordRolesPlatform(client),
            registry=registry,
            members=DiscordRolesPlatform(client),
            cache=state,
        )
        _wire_guild_access_platform(registry)
        from botforge.core.services.managed_channel import ManagedChannelService
        from botforge.discord.home_platform import DiscordHomeChannelPlatform

        home_channel_service = ManagedChannelService(
            platform=DiscordHomeChannelPlatform(cast("discord.Client", _RegistryClient(client, registry))),
            database=MongoLogsDatabase(database),
            category="bot_home",
            name="🏛-home",
            state=state,
        )
        return {
            "registry": registry,
            "home_channel_service": home_channel_service,
            "channel_service": channel_service,
            "mod_roles_service": mod_roles_service,
            "registration_service": registration_service,
            "admin_channel_service": admin_channel_service,
            "identity_service": identity_service,
            "propagate": _propagate,
        }
    except Exception:
        logger.exception("CONSOLE OPS wiring build failed")
        return None


async def apply_install_for_guild(
    guild: discord.Guild,
    mods: list[str],
    games: list[str],
    propagate: bool = True,
    lang: str | None = None,
    categories: list[str] | None = None,
) -> str:
    """Apply the install selection to one guild (grants + clean + provision).

    ``lang`` overrides the provisioning language of the run (the
    guild's ``preferred_locale`` stays the runtime signal); a non-empty
    ``categories`` rides the declarative convergence (#474) after the
    grants and the mod provision — the platform tree ends at exactly
    the listed scopes.
    """
    from botforge.core.models.db import get_async_database
    from botforge.core.services.guild_access import GuildAccessService
    from botforge.core.services.guild_access_mongo import MongoGuildAccessDatabase

    wirings = build_console_wirings(_client_of(guild))
    if wirings is None:
        return "Wiring unavailable (MONGO_URI/REDIS_URI) — grants cannot be applied."
    registry = wirings["registry"]
    if propagate:
        games, mods = wirings["propagate"](registry, _all_games(), _all_mods(registry), mods, games)

    guild_id = str(guild.id)
    access = GuildAccessService(
        MongoGuildAccessDatabase(get_async_database()), games=_all_games(), mods=_all_mods(registry)
    )
    previous_mods = set(await access.enabled_mods(guild_id))
    doc = await access.set_grants(guild_id, games=games, mods=mods)
    removed = previous_mods - set(mods)
    lines = [f"Grants updated: mods {doc['mods']}, games {doc['games']}."]

    channel_service = wirings["channel_service"]
    mod_roles_service = wirings["mod_roles_service"]
    for mod_name in sorted(removed):
        await _uninstall_mod_for_guild(guild, mod_name, channel_service, mod_roles_service)
    if removed:
        lines.append(f"Uninstalled mods cleaned (channels + roles): {sorted(removed)}.")

    # The provision rides the SAME machinery as the console modal and the
    # repair button (provision_mod_roles then provision_mod_channels): the
    # mod's own folder (category), its convention channels (général, admin,
    # the seasonal panels) and its declared channels — never the legacy
    # ChannelService path, which created the declared channels at the guild
    # ROOT with no folder (the merlin hierarchy bug of 2026-11-19).
    seam = _ProvisioningSeam(
        _client_of(guild),
        registry=registry,
        mod_roles_service=mod_roles_service,
        locale=await _provision_locale(guild, lang),
        registration_service=wirings.get("registration_service"),
        identity_service=wirings.get("identity_service"),
    )
    provisioned = await _provision_mods(seam, guild_id, mods, lines)
    lines.append(f"{provisioned} mod(s) provisioned (roles + folder + channels).")
    if "aoe2" in games:
        lines.append(await _seed_players_forum(seam, guild_id))
    if categories is not None:
        lines.append(await converge_tree_categories_for_guild(guild, categories, lang))
    lines.append(await _ensure_admin_surface(wirings, guild_id))
    lines.append(await _fold_machine_room_surfaces(guild, wirings.get("registry"), wirings.get("home_channel_service")))
    return "\n".join(lines)


async def apply_ensure_tree_for_guild(
    guild: discord.Guild, lang: str | None = None, categories: list[str] | None = None
) -> str:
    """Re-provision the guild's declared platform tree, headless.

    The inverse of reset-data (which wipes the stored channel
    resolutions): a nuked guild has no admin channel left, so no
    Synchroniser button is reachable — the boot deliberately never
    creates (a member deleting a salon owns the decision), and
    install provisions mod channels only. This action rebuilds the
    PLATFORM scopes (bot, games, mods, and every granted game's scope)
    through the same provision + persist seam the Synchroniser uses,
    behind the console's own gates. ``lang`` overrides the provisioning
    language (the guild's ``preferred_locale`` stays the runtime
    signal); ``categories`` restricts the run to the listed scopes —
    the others are left untouched (convergence belongs to install).
    """
    from botforge.core.models.db import get_async_database
    from botforge.core.services.guild_access import GuildAccessService
    from botforge.core.services.guild_access_mongo import MongoGuildAccessDatabase
    from botforge.discord.ui.panels import registered_scopes
    from botforge.discord.ui.panels_scopes import register_platform_scopes

    wirings = build_console_wirings(_client_of(guild))
    if wirings is None:
        return "Wiring unavailable (MONGO_URI/REDIS_URI) — the tree cannot be provisioned."
    register_platform_scopes()

    locale = await _provision_locale(guild, lang)

    access = GuildAccessService(
        MongoGuildAccessDatabase(get_async_database()),
        games=_all_games(),
        mods=_all_mods(wirings["registry"]),
    )
    granted_games = set(await access.enabled_games(str(guild.id)))

    pin_seam = _ProvisioningSeam(
        _client_of(guild),
        registry=wirings["registry"],
        mod_roles_service=wirings["mod_roles_service"],
        locale=locale,
        registration_service=wirings.get("registration_service"),
        identity_service=wirings.get("identity_service"),
    )
    lines: list[str] = []
    for spec in registered_scopes():
        if categories is not None and spec.scope not in categories:
            lines.append(f"{spec.scope}: out of the requested categories — untouched.")
            continue
        if spec.scope.startswith("games/"):
            game_key = spec.scope.split("/", 1)[1]
            if game_key not in granted_games:
                lines.append(f"{spec.scope}: skipped (game not granted).")
                continue
        lines.append(await _ensure_tree_scope(guild, spec, locale))
        lines.append(await _pin_scope(pin_seam, str(guild.id), spec.scope))
        if spec.scope == "games/aoe2":
            lines.append(await _seed_players_forum(pin_seam, str(guild.id)))
    lines.append(await _ensure_admin_surface(wirings, str(guild.id)))
    lines.append(await _fold_machine_room_surfaces(guild, wirings.get("registry"), wirings.get("home_channel_service")))
    return "\n".join(lines)


async def converge_tree_categories_for_guild(
    guild: discord.Guild, categories: list[str], lang: str | None = None
) -> str:
    """Converge the guild's platform tree to the DESIRED category set.

    The declarative install (#474): the operator names the scopes the
    server must show; the runner diffs that against the current tree —
    a listed scope is ensured (idempotent), a granted-but-unlisted
    platform scope is deprovisioned (its stored channels and folders
    deleted by their persisted ids, the resolutions dropped). No nuke,
    no reset: the same command replayed converges to zero change.
    """
    from botforge.core.models.db import get_async_database
    from botforge.core.services.guild_access import GuildAccessService
    from botforge.core.services.guild_access_mongo import MongoGuildAccessDatabase
    from botforge.discord.ui.panels import registered_scopes
    from botforge.discord.ui.panels_scopes import register_platform_scopes

    wirings = build_console_wirings(_client_of(guild))
    if wirings is None:
        return "Wiring unavailable (MONGO_URI/REDIS_URI) — the tree cannot converge."
    register_platform_scopes()

    known = {spec.scope for spec in registered_scopes()}
    unknown = [scope for scope in categories if scope not in known]
    if unknown:
        return (
            f"Refused: unknown category(ies) {unknown} — the closed allowlist is "
            f"{sorted(known)}."
        )

    locale = await _provision_locale(guild, lang)

    access = GuildAccessService(
        MongoGuildAccessDatabase(get_async_database()),
        games=_all_games(),
        mods=_all_mods(wirings["registry"]),
    )
    granted_games = set(await access.enabled_games(str(guild.id)))

    pin_seam = _ProvisioningSeam(
        _client_of(guild),
        registry=wirings["registry"],
        mod_roles_service=wirings["mod_roles_service"],
        locale=locale,
        registration_service=wirings.get("registration_service"),
        identity_service=wirings.get("identity_service"),
    )
    lines: list[str] = []
    for spec in registered_scopes():
        granted = True
        if spec.scope.startswith("games/"):
            granted = spec.scope.split("/", 1)[1] in granted_games
        if spec.scope in categories:
            if not granted:
                lines.append(f"{spec.scope}: refused (game not granted — install it first).")
                continue
            lines.append(await _ensure_tree_scope(guild, spec, locale))
            lines.append(await _pin_scope(pin_seam, str(guild.id), spec.scope))
            if spec.scope == "games/aoe2":
                lines.append(await _seed_players_forum(pin_seam, str(guild.id)))
        elif granted:
            removed = await _deprovision_scope(guild, spec.scope)
            lines.append(f"{spec.scope}: deprovisioned ({removed} channel(s) removed).")
    lines.append(await _ensure_admin_surface(wirings, str(guild.id)))
    return "\n".join(lines)


async def _provision_mods(
    seam: _ProvisioningSeam, guild_id: str, mods: list[str], lines: list[str]
) -> int:
    """Provision every installed mod (roles, folder, channels, pins)."""
    from botforge.discord.mods_forum import provision_mod_channels, provision_mod_roles
    from botforge.discord.scope_pins import ensure_mod_pins

    provisioned = 0
    for mod_name in mods:
        try:
            await provision_mod_roles(seam, guild_id, mod_name)
            ensured = await provision_mod_channels(seam, guild_id, mod_name)
            if ensured:
                lines.append(f"{mod_name}: {ensured} channel(s) provisioned in its folder.")
            pins = await ensure_mod_pins(seam, guild_id, mod_name)
            if pins:
                lines.append(f"{mod_name}: {pins} pin(s) ensured.")
            provisioned += 1
        except Exception:
            logger.warning("CONSOLE OPS provisioning failed (%s)", mod_name, exc_info=True)
    return provisioned


async def _ensure_admin_surface(wirings: dict[str, Any], guild_id: str) -> str:
    """End every install family run in an OPERATIONAL state.

    The nuke deletes the guild's roles — including bot-admins: an
    install that leaves the operator without the admin surface (the
    🛡-bot-admins channel, the role, the BOT_ADMINS transparency sync)
    is not an install (merlin 2026-12-03). The AdminChannelService's
    resolution is the single seam: it provisions or adopts the channel,
    provisions the role, syncs the env's BOT_ADMINS into it and applies
    the channel policy.
    """
    import os

    service = wirings.get("admin_channel_service")
    if service is None:
        return "admin surface: unavailable (wiring) — see the logs."
    admin_ids = tuple(
        item.strip() for item in os.environ.get("BOT_ADMINS", "").split(",") if item.strip()
    )
    try:
        # NO dedicated channel (owner 2026-12-03): the admin surface
        # routes onto the scope-declared ``bot/admin`` salon — the
        # platform's admin channel IS that declared channel, never a
        # second one at the guild root. The scope provisioning ran
        # first; the routing is idempotent (already-routed = no-op).
        from botforge.discord.ui.panels_provisioning import stored_channel_id

        scope_admin = await stored_channel_id(guild_id, "bot", "admin")
        if scope_admin and scope_admin.isdigit():
            try:
                await service.set_channel(guild_id, scope_admin, admin_ids)
            except ValueError:
                # the scope-declared salon died around a reinit: the
                # resolution seam (adopt the declared name, else
                # re-provision) keeps the surface operational — the
                # operator never loses the admin channel.
                logger.info(
                    "CONSOLE OPS the scope-declared admin salon %s is dead — the resolution seam heals",
                    scope_admin,
                )
        channel_id = await service.resolve_channel(guild_id, admin_ids)
        if channel_id is None:
            return "admin surface: failed to resolve the admin channel."
        return f"admin surface: channel <#{channel_id}> ensured, {len(admin_ids)} BOT_ADMIN(s) synced."
    except Exception:
        logger.warning("CONSOLE OPS admin surface ensure failed", exc_info=True)
        return "admin surface: failed (see the logs)."


async def _fold_logs_surface(
    client: discord.Client,
    guild: discord.Guild,
    database: Any,
) -> str | None:
    """Fold the logs surface; the label to report, None when nothing moved.

    The stored document routes the channel; a LOST routing (no document,
    or a document pointing at a channel that died around a reinit — the
    legacy ``🤖-bot-logs`` orphaned by a nuke or a retired tree) heals
    the same way: the live channel carrying the platform-declared name
    is ADOPTED (never a creation) and the LogService is re-routed onto
    it — the lifecycle events resume and every later resolution folds
    it again.
    """
    import os

    from botforge.core.services.logs import BOT_LOGS_CHANNEL_NAME, LogService
    from botforge.discord.logs_platform import DiscordLogsPlatform
    from botforge.discord.machine_room import fold_into_machine_room

    guild_id = str(guild.id)
    document = await database.find_channel(guild_id, "bot_logs")
    channel_id = str(getattr(document, "channel_id", "") or "")
    adopted = False
    if (
        document is None
        or not channel_id.isdigit()
        or guild.get_channel(int(channel_id)) is None
    ):
        live = discord.utils.get(guild.text_channels, name=BOT_LOGS_CHANNEL_NAME)
        if live is None:
            return None
        channel_id = str(live.id)
        adopted = True
        state: Any = _NoCacheState()
        redis_uri = os.environ.get("REDIS_URI")
        if redis_uri:
            from botforge.core.services.state import StateService

            state = StateService(redis_uri=redis_uri)
        logs_service = LogService(
            database=database,
            platform=DiscordLogsPlatform(client),
            state=state,
        )
        await logs_service.set_channel(
            guild_id, channel_id, by="machine-room fold (adopt the declared logs channel)"
        )
    channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if channel is not None and await fold_into_machine_room(client, guild, channel):
        return "logs (adopted+folded)" if adopted else "logs"
    return None


async def _fold_home_surface(guild: discord.Guild, home_service: Any) -> tuple[str, list[str]]:
    """Fold the home surface through its OWN managed-channel seam.

    The home resolves exactly like the admin surface — cache → stored
    document → adoption by the DECLARED name (the LEGACY names are
    declared core-side and renamed in place; a same-named stranger is
    never adopted) → creation inside the machine room — and the seam's
    apply_policy folds it. The console never re-implements a weaker
    heal; an unwired seam degrades LOUDLY, never a silent skip.
    """
    if home_service is None:
        return "", ["the home surface is unwired (degraded until the seam lands)"]
    channel_id = await home_service.resolve_channel(str(guild.id))
    if not channel_id or not str(channel_id).isdigit():
        return "", ["the home surface failed to resolve a channel (degraded)"]
    if guild.get_channel(int(str(channel_id))) is None:
        return "", [f"the home surface resolved to {channel_id} but the channel is not reachable"]
    return "home", []


async def _fold_machine_room_surfaces(
    guild: discord.Guild, registry: Any = None, home_service: Any = None
) -> str:
    """Fold the service channels into the machine room after provisioning.

    machine-room-v1 completion (Drasah 09/12): the provisioning pass
    just persisted the installed mod's home category — the machine
    room resolves now. The bare console client carries NO registry, so
    the seam reads it from the wirings (``_RegistryClient``): without
    it the room resolves as None in every headless run and the folds
    no-op (the 09/12 incident). The admin surface folds through its
    own resolution (``_ensure_admin_surface``); the home surface folds
    here through ``_fold_home_surface`` (its OWN managed-channel seam:
    adoption by the declared name, creation in the room, apply_policy
    fold), and the logs surface through the lost-routing heal of
    ``_fold_logs_surface``.
    """
    from botforge.core.models.db import get_async_database
    from botforge.discord.logs_platform import MongoLogsDatabase
    from botforge.discord.machine_room import machine_room_category

    try:
        client = cast("discord.Client", _RegistryClient(_client_of(guild), registry))
        room = await machine_room_category(client, guild)
        if room is None:
            return "machine room: no installed mod home — nothing folded."
        database = MongoLogsDatabase(get_async_database())
        folded: list[str] = []
        notes: list[str] = []
        home_label, home_notes = await _fold_home_surface(guild, home_service)
        if home_label:
            folded.append(home_label)
        notes.extend(home_notes)
        logs_label = await _fold_logs_surface(client, guild, database)
        if logs_label is not None:
            folded.append(logs_label)
        if folded:
            report = f"machine room: folded the {', '.join(folded)} surface(s) into the mod's home."
        else:
            report = "machine room: the service channels already sit in the mod's home."
        if notes:
            report += " — " + "; ".join(notes) + "."
        return report
    except Exception:
        logger.warning("CONSOLE OPS machine-room fold failed", exc_info=True)
        return "machine room: fold failed (see the logs)."


async def apply_nuke_language_for_guild(guild: discord.Guild, lang: str | None) -> str:
    """Reset the guild's language with the nuke (owner 2026-12-03).

    Deleting everything resets the language too: the stored picker
    choice dies with the deleted world, and the nuke's ``--lang`` (or
    Discord's native signal when absent) becomes the guild's locale —
    the one the subsequent provisioning speaks. Every OTHER action
    preserves the stored choice; this is the only reset path.
    """
    from botforge.core.models.db import get_async_database
    from botforge.core.services.logs import SUPPORTED_LOCALES

    locale = lang or await _provision_locale(guild, None)
    if locale not in SUPPORTED_LOCALES:
        locale = "en"
    guild_id = str(guild.id)
    try:
        await get_async_database()["guild_settings"].replace_one(
            {"_id": guild_id},
            {
                "_id": guild_id,
                "locale": locale,
                "updated_at": int(__import__("time").time()),
                "seeded_by": "nuke",
            },
            upsert=True,
        )
        return f"language reset to {locale}."
    except Exception:
        logger.warning("CONSOLE OPS nuke language reset failed", exc_info=True)
        return "language reset failed (see the logs)."


async def _seed_players_forum(seam: _ProvisioningSeam, guild_id: str) -> str:
    """Seed/sweep the players forum headlessly — the install's own step.

    The forum's posts used to wait on the LIVE bot (boot sweep, channel
    events, the repair button) — an install that had just created the
    forum left it empty whenever the live pass ran before the bindings
    read or the marker said "done" (owner 2026-12-03: the account was in
    the database, the post never came). The runner sweeps at install
    time: one post per bound player, same machinery as the live pokes.
    """
    from botforge.discord import live_activity

    try:
        moved = await live_activity.instant_sweep(seam, guild_id)  # type: ignore[arg-type]
        return f"players forum: swept ({moved} card(s) moved; posts ensured)."
    except Exception:
        logger.warning("CONSOLE OPS players forum sweep failed", exc_info=True)
        return "players forum: sweep failed (see the logs)."


_catalog_syncs_registered = False


def _register_catalog_syncs(seam: _ProvisioningSeam) -> None:
    """Declare the catalog mirror syncs (the boot's wiring, headless).

    The boot registers them (factory: maps, pools, factions, catalogs);
    the headless runner never ran the boot, so without this the scope
    syncs iterate an empty registry and the forums stay empty on a
    fresh guild. Idempotent per process (the owner 2026-12-03 report:
    the pinned menus landed, the catalogs did not).
    """
    global _catalog_syncs_registered
    if _catalog_syncs_registered:
        return
    _catalog_syncs_registered = True
    from botforge.discord.mods_forum import register_catalog_syncs

    register_catalog_syncs()
    from botforge.discord.maps_forum import maps_forum_wiring_ready, register_maps_forum_sync
    from botforge.discord.pools_forum import register_pools_forum_sync

    if maps_forum_wiring_ready():
        register_maps_forum_sync()
        register_pools_forum_sync()
        from botforge.core.services.entity_forum import register_entity_forum_sync
        from botforge.discord.factions_forum import factions_forum_spec

        register_entity_forum_sync(factions_forum_spec(seam))


def _wire_declared_actions_headless() -> None:
    """Wire facade handlers for every declared action (the headless pin renders them ENABLED).

    The declared menus grey out an action without a handler
    (``action_is_wired``) — the live bot wires them at boot, but the
    pinned message is RENDERED by the headless process where nothing
    is wired: the pin landed with greyed action buttons (owner
    2026-12-04: the language, import-map and create-pool buttons).
    The facade never runs — this process serves no interaction; the
    LIVE bot's handlers answer the clicks (same custom ids).
    """
    from botforge.discord.views_registry import registered_views
    from botforge.discord.views_routing import wire_action

    async def _facade(interaction: Any) -> Any:
        return None

    for decl in registered_views():
        for button in decl.buttons:
            if button.action:
                wire_action(decl.id, button.action, _facade)


async def _pin_scope(seam: _ProvisioningSeam, guild_id: str, scope: str) -> str:
    """Pin the scope's menus into its fresh channels — live, no restart.

    The install used to end on "restart the bot so the boot pins the
    menus" (owner 2026-12-03: at 50 guilds nobody restarts the bot to
    install the 51st). The pin machinery is the Synchroniser's own
    (register then ensure, idempotent) and rides the provisioning seam.
    """
    from botforge.discord.admin_tree import _ensure_scope_pins
    from botforge.discord.scope_pins import register_scope_pins
    from botforge.discord.views_declared import declare_platform_views

    try:
        # the headless process never ran the boot: the declared views
        # (views.yaml, the mod's views.yaml) load HERE — without them
        # every pin answers "undeclared view" and the menus never land.
        declare_platform_views(CONFIG_DIR)
        _wire_declared_actions_headless()
        register_scope_pins(seam, (scope,))
        pins = await _ensure_scope_pins(seam, guild_id, scope)
        # the scope's MIRROR syncs (owner 2026-12-03): the catalog posts
        # (civs, maps, map pools — one post per entity) follow the
        # channels in the same pass, or the forums stay empty on a
        # fresh guild (the register_catalog_syncs contract).
        _register_catalog_syncs(seam)
        from botforge.discord.scope_surfaces import run_scope_syncs

        posts = await run_scope_syncs(guild_id, seam, scope)
        return f"{scope}: {pins} pin(s) ensured, {posts} catalog post(s) synced."
    except Exception:
        logger.warning("CONSOLE OPS pin ensure failed (%s)", scope, exc_info=True)
        return f"{scope}: pins failed (see the logs)."


async def _ensure_tree_scope(guild: discord.Guild, spec: Any, locale: str) -> str:
    """Ensure one platform scope; one report line (idempotent)."""
    from botforge.discord.ui.panels_provisioning import persist_resolutions, provision_scope

    try:
        resolved = await provision_scope(guild, spec, locale, _tree_translate)
        await persist_resolutions(str(guild.id), spec.scope, resolved)
        return f"{spec.scope}: {len(resolved)} channel(s) ensured."
    except Exception:
        logger.warning("CONSOLE OPS tree ensure failed (%s)", spec.scope, exc_info=True)
        return f"{spec.scope}: failed (see the logs)."


async def _deprovision_scope(guild: discord.Guild, scope: str) -> int:
    """Remove one scope's provisioned channels/folders by their stored ids.

    The persisted resolutions (``tree:<scope>:<key>`` documents, the
    category included) name every channel the provisioning created —
    deletion rides those ids (never a name), then the documents go.
    Idempotent: a scope with no stored resolution is a no-op.
    """
    import re as _re

    from botforge.core.models.db import get_async_database

    guild_id = str(guild.id)
    collection = get_async_database()["channels"]
    documents = await collection.find(
        {"guild_id": guild_id, "category": {"$regex": f"^tree:{_re.escape(scope)}:"}}
    ).to_list(length=200)
    removed = 0
    for document in documents:
        channel = guild.get_channel(int(str(document["channel_id"])))
        if channel is not None:
            try:
                await channel.delete(reason=f"botforge console ops: deprovision {scope}")
                removed += 1
            except Exception:
                logger.warning(
                    "CONSOLE OPS deprovision channel failed (%s)",
                    document["category"],
                    exc_info=True,
                )
        await collection.delete_one({"_id": document["_id"]})
    return removed


async def _provision_locale(guild: discord.Guild, lang: str | None) -> str:
    """Resolve the provisioning language the way the LIVE bot renders.

    The live surfaces read the guild's STORED locale first (the locale
    picker's explicit choice — ``guild_settings.locale``, seeding never
    overwrites it), Discord's native ``preferred_locale`` only as the
    default. The runner used to read the native signal alone, so a
    guild whose picker chose French provisioned ENGLISH channels
    whenever Discord's own field said en-US (merlin 2026-12-03). The
    explicit ``--lang`` still forces everything (it wins over both).
    """
    if lang:
        return lang
    guild_id = str(guild.id)
    try:
        from botforge.core.models.db import get_async_database
        from botforge.core.services.logs import SUPPORTED_LOCALES

        settings = await get_async_database()["guild_settings"].find_one({"_id": guild_id})
        stored = str((settings or {}).get("locale", "") or "")
        if stored in SUPPORTED_LOCALES:
            return stored  # the picker's explicit choice — the same source the live bot renders
    except Exception:
        logger.debug("CONSOLE OPS stored locale read failed (guild %s)", guild_id, exc_info=True)
    from botforge.discord.locales import guild_locale

    return guild_locale(guild)  # Discord's own signal: the server's default


def _tree_translate(key: str, locale: str) -> str:
    """Render a tree label through the REAL catalog — the channel NAME.

    provision_scope uses the translate seam for the created channels'
    names: a stub here once named the channels after the i18n KEYS
    ("uipanelschannelsgeneral" — the merlin incident of 2026-11-19).
    The guild locale first, the English catalog as the fallback.
    """
    from botforge.core.services.i18n import MessageCatalog

    catalog = MessageCatalog(CONFIG_DIR)
    rendered = catalog.render(key, locale)
    return rendered if rendered != key else catalog.render(key, "en")


def _client_of(guild: discord.Guild) -> discord.Client:
    """Recover the client from a guild object (discord.py state seam)."""
    return guild._state._get_client()


class _RegistryClient:
    """A bare console client carrying the mod registry.

    The machine-room seam reads ``bot.registry`` to resolve the
    installed mod's home category — a bare ``discord.Client`` carries
    none, so every headless fold resolved the room as None (the 09/12
    incident: install ran, nothing folded). This proxy attaches the
    registry and delegates everything else to the real client.
    """

    def __init__(self, client: discord.Client, registry: Any) -> None:
        self._client = client
        self.registry = registry

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


class _NoCacheState:
    """A no-op state cache: the console heal survives a missing Redis.

    The state seam is cache-aside: a ``None`` would crash it at the
    first ``set_state`` (the 09/12 orphan-adoption heal died there in
    the headless tests), so the Redis-less fold degrades to the store.
    """

    async def get_state(self, namespace: str, key: str) -> None:
        """Answer a miss: the store (MongoDB) stays the only truth."""
        del namespace, key
        return None

    async def set_state(self, namespace: str, key: str, value: Any, ttl: int = 0) -> None:
        """Swallow the write: nothing to cache without a Redis."""
        del namespace, key, value, ttl
        return None

    async def delete_state(self, namespace: str, key: str) -> None:
        """Swallow the delete: no cache was ever written."""
        del namespace, key
        return None


class _ProvisioningSeam:
    """The headless stand-in for the wired bot object (the provision path).

    ``provision_mod_roles``/``provision_mod_channels`` read their
    dependencies off the BOT (registry, mod_roles_service, the message
    catalog, the logs seam for the locale) and recover the guild via
    ``bot.get_guild`` — a bare console client carries none of the four.
    Every other attribute delegates to the real client.
    """

    def __init__(
        self,
        client: discord.Client,
        registry: Any,
        mod_roles_service: Any,
        locale: str,
        registration_service: Any = None,
        identity_service: Any = None,
    ) -> None:
        from botforge.core.services.i18n import MessageCatalog

        self._client = client
        self.registry = registry
        self.mod_roles_service = mod_roles_service
        self.registration_service = registration_service
        self.identity_service = identity_service
        self.messages = MessageCatalog(CONFIG_DIR)
        self.logs_service = self._LocaleOnly(locale)

    class _LocaleOnly:
        """A locale-only logs seam: the guild's language is already resolved."""

        def __init__(self, locale: str) -> None:
            self._locale = locale

        async def get_locale(self, guild_id: str) -> str:
            """Answer the locale resolved at the seam's construction."""
            del guild_id  # resolved at the seam's construction — fail-safe
            return self._locale

    def __getattr__(self, item: str) -> Any:
        return getattr(self._client, item)


def known_console_names() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the platform's known game keys and mod ids (config only).

    The closed allowlist of the console's install family: a discord-init
    validates its --games/--mods against this BEFORE the first
    destructive step runs — an unknown name is refused upfront, never
    mid-chain. A pure config read: no Mongo, no Redis.
    """
    from botforge.core.services.mod_registry import ModRegistry, load_mod_definitions

    registry = ModRegistry(load_mod_definitions(CONFIG_DIR, _REPO_ROOT))
    return _all_games(), _all_mods(registry)


def _all_games() -> tuple[str, ...]:
    """Return the platform's known games (config/games directories)."""
    games_dir = CONFIG_DIR / "games"
    if not games_dir.is_dir():
        return ()
    return tuple(sorted(entry.name for entry in games_dir.iterdir() if entry.is_dir()))


def _all_mods(registry: Any) -> tuple[str, ...]:
    return tuple(registry.enabled())


async def _uninstall_mod_for_guild(
    guild: discord.Guild,
    mod_name: str,
    channel_service: Any,
    mod_roles_service: Any,
) -> None:
    """Delete one uninstalled mod's channels and roles, then their mappings."""
    registry_mods = channel_service._registry
    definition = registry_mods.get(mod_name) if registry_mods is not None else None
    guild_id = str(guild.id)
    for category_def in getattr(definition, "channel_categories", ()) or ():
        category = f"{mod_name}:{category_def.key}"
        stored = await channel_service._db.find_channel(guild_id, category)
        if stored is not None:
            channel = guild.get_channel(int(stored.channel_id))
            if channel is not None:
                try:
                    await channel.delete(reason=f"botforge console ops: uninstall {mod_name}")
                except Exception:
                    logger.warning("CONSOLE OPS uninstall channel failed (%s)", category, exc_info=True)
        await channel_service._db.delete_channel(guild_id, category)
        await channel_service._cache.delete_state("channels", f"{guild_id}:{category}")
    for mapping in await mod_roles_service._db.list_role_mappings(guild_id, mod_name):
        role = guild.get_role(int(mapping.role_id))
        if role is not None:
            try:
                await role.delete(reason=f"botforge console ops: uninstall {mod_name}")
            except Exception:
                logger.warning("CONSOLE OPS uninstall role failed (%s)", mapping.role_key, exc_info=True)
        await mod_roles_service._db.delete_role_mapping(guild_id, mod_name, mapping.role_key)
        await mod_roles_service._cache.delete_state("roles:mod", f"{guild_id}:{mod_name}:{mapping.role_key}")
