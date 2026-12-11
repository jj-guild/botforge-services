

"""The pong mod's Discord cog (§7 cogs): the mod's only Discord layer.

Owner direction 2026-11-24 (D-PONG-037): the mod ships NO slash command —
the Discord surface is the core commands (/home + /admin) plus the
platform's auto-generated menus (menu:mod:pong / menu:mod:pong:admin,
botforge-services#377). The mod's declared actions (config/mods/pong.views.yaml)
are wired here at boot through wire_action (the views themselves re-declare
through the cog's setup_hook: the platform's config merge misses a modular
mod's views file today, and the registry is last-wins); every player-facing string
renders from the mod's own i18n catalog (no raw UI strings). The service
is reached the §7 way only: mod_service("pong") (the contract, never the
domain internals).

The v0 season engine adds five ADMIN actions on
menu:mod:pong:admin — setup (the live tournament plus the test roster's
bulk import, D-PONG-052), validate (the candidates' deliberate
enrollment), start (the registry freezes and seeds, D-PONG-038),
round (round 1 opens seed-adjacent; every later opening asks the
admin which movement rides - the NORMAL montante/descendante over the
whole chain, the default, or the SEMI-BLOCKED 2-table series - then
the R{round}-T{n} table salons through the platform's channels seam,
the presets, the announcements publication)
and reset (a confirmed teardown of the test env: the rounds, the table
salons, the season panel's applications, the tournament itself through
the registry's machine — kept from the enrollment states until the
platform grows a teardown door, #505). The four engine steps are
storage-backed and single-step, the reset confirms before it deletes.
The table salons carry the results panel (D-PONG-032/033): four wired
actions on panel:mod:pong:table (declare, validate, contest plus the
admin edit - a forced final score, the admin's single arbitration
move: the players own the validation, RG-RES-2) sent with each salon's
intro - the score rides a modal that names the table's two sides (an
engine peek feeds the A/B mapping), the validation belongs to the
table's other player, a validated or forced result closes the salon
(the writes lock, the retention sweeper deletes it once the declared
window passes) and every admin move plus each recorded result lands
the declared journal-admin salon (admin_log); the multi-step flows
(round options) ride the wizard engine with the next ingest
(D-PONG-028). The player-facing registration stays on the platform's
seasonal panels (P3): the imported roster is mirrored onto the season
stack so the panels' candidate/participant counts stay the truth.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from pathlib import Path
from typing import Any

import discord
from discord.ext import tasks
import yaml

from botforge.core.services.i18n import MessageCatalog
from botforge.core.services.mod_entrypoint import mod_service
from botforge.core.services.mod_layout import default_repo_root
from botforge.discord.locales import interaction_locale, stored_guild_locale
from botforge.discord.ui import ConfirmationView
from botforge.discord.views_registry import ButtonDecl, ViewDecl, register_view
from botforge.discord.views_routing import ActionButton, wire_action
from botforge.mods.pong.errors import PongError
from botforge.mods.pong.pairing import table_civdraft_seed

logger = logging.getLogger("botforge.mods.pong")

_CATALOG: MessageCatalog | None = None
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _catalog() -> MessageCatalog:
    """Load the mod's locale catalog once (i18n-first: no raw UI strings)."""
    global _CATALOG
    if _CATALOG is None:
        repo_root = default_repo_root()
        conf_dir = (repo_root if repo_root is not None else Path.cwd()) / "modules" / "mods" / "pong" / "conf"
        _CATALOG = MessageCatalog(conf_dir)
    return _CATALOG


def _tr(key: str, locale: str = "en", **kwargs: Any) -> str:
    """Render an i18n key (the catalog falls back to en and never raises)."""
    return _catalog().render(key, locale, **kwargs)


def _locale(interaction: discord.Interaction) -> str:
    """The ephemeral surface's locale (the clicker's client language wins)."""
    return interaction_locale(interaction)


def _register_handler(service: Any) -> Any:
    """Build the register action handler over the mod's callable surface."""

    async def handler(interaction: discord.Interaction) -> None:
        """The consent-gated registration front door (one ephemeral flow)."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id) if interaction.guild_id else ""
        discord_id = str(interaction.user.id)

        async def _finish(click: discord.Interaction, consent: bool) -> None:
            result = await service.register_player(guild_id, discord_id, consent)
            if not result["registered"]:
                content = _tr("pong.register.refused", locale)
            elif result.get("already_registered"):
                content = _tr("pong.register.already", locale)
            else:
                content = "\n".join(
                    (_tr("pong.register.done", locale), _tr("pong.register.no_season", locale))
                )
            await click.response.edit_message(content=content, view=None)

        async def on_confirm(click: discord.Interaction) -> None:
            await _finish(click, consent=True)

        async def on_cancel(click: discord.Interaction) -> None:
            await _finish(click, consent=False)

        view = ConfirmationView(
            mod="pong",
            confirm_label=_tr("pong.register.accept", locale),
            cancel_label=_tr("pong.register.refuse", locale),
            on_confirm=on_confirm,
            on_cancel=on_cancel,
        )
        await interaction.response.send_message(content=_tr("pong.register.consent", locale), view=view, ephemeral=True)

    return handler


# --- the v0 season engine: four admin actions over the contract ----------


def _is_admin(interaction: discord.Interaction) -> bool:
    """The engine's actions are admin-only (guild administrators)."""
    permissions = getattr(getattr(interaction, "user", None), "guild_permissions", None)
    return bool(getattr(permissions, "administrator", False))


def _season_stack(bot: Any, guild_id: str) -> Any:
    """The platform's per-mod season stack (None when unwired)."""
    from botforge.core.services.season_stack import season_stack_for

    return season_stack_for(bot, "pong", guild_id)


async def _active_season_name(bot: Any, guild_id: str) -> str:
    """The active platform season's name (empty when none is live)."""
    stack = _season_stack(bot, guild_id)
    if stack is None:
        return ""
    try:
        active = await stack.active_season()
    except Exception:  # noqa: BLE001 - the bridge degrades quietly
        return ""
    return str(getattr(active, "name", "") or "")


async def _bridge_applications(
    bot: Any, guild_id: str, players: list[dict[str, Any]], *, accept: bool
) -> tuple[int, str]:
    """Mirror the imported roster onto the platform's season panel.

    The panels' candidate/participant counts are the player-facing truth
    (P3): every imported player lands a pending application, and the
    validation accepts them. Both sides are idempotent; one bad entry
    never blocks the batch. Returns the bridged count and the first
    failure's reason (empty when everything landed): the failures never
    crash the run, but they surface in the reply and the logs.
    """
    enrollment = getattr(_season_stack(bot, guild_id), "enrollment", None)
    if enrollment is None:
        logger.warning("PONG BRIDGE: no enrollment wired on guild %s", guild_id)
        return 0, "no enrollment service"
    bridged = 0
    first_reason = ""
    now = int(time.time())
    for player in players:
        profile = dict(player.get("profile") or {})
        profile_id = str(profile.get("profile_id") or "")
        try:
            application = await enrollment.apply(
                guild_id,
                str(player["discord_id"]),
                str(player["display_name"]),
                now=now,
                profiles=[profile_id] if profile_id else None,
            )
            if accept and str(getattr(application, "state", "")) == "pending":
                await enrollment.accept(str(getattr(application, "application_id", "")), now=now)
        except Exception as exc:  # noqa: BLE001 - the panels degrade, the engine keeps going
            reason = str(exc).split("\n")[0][:160]
            if not first_reason:
                first_reason = reason
            logger.warning(
                "PONG BRIDGE: %s not bridged (%s)", player.get("discord_id"), reason, exc_info=True
            )
            continue
        bridged += 1
    logger.info("PONG BRIDGE: %s/%s bridged on guild %s", bridged, len(players), guild_id)
    return bridged, first_reason


def _player_label(player: dict[str, Any]) -> str:
    """One player's publication label: name, Discord tag, aoe2 profile id."""
    name = str(player.get("display_name") or "")
    discord_id = str(player.get("discord_id") or "")
    profile_id = str(player.get("profile_id") or "")
    label = name
    if discord_id:
        label = f"{label} — <@{discord_id}>"
    if profile_id:
        label = f"{label} ({profile_id})"
    return label


def _slug(name: str) -> str:
    """A salon slug: lowercase alphanumerics joined by dashes."""
    return _SLUG_RE.sub("-", name.lower()).strip("-") or "table"


async def _step_setup(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The setup step: the live tournament, the roster import, the bridge."""
    guild_id = str(interaction.guild_id or "")
    name = await _active_season_name(bot, guild_id) or "Test"
    players = await service.engine_roster()
    result = await service.engine_setup(guild_id, name, locale, now=int(time.time()))
    bridged, bridge_reason = await _bridge_applications(bot, guild_id, players, accept=False)
    logger.info(
        "PONG ENGINE setup guild=%s tournament=%s imported=%s kept=%s bridged=%s",
        guild_id,
        result.get("tournament_id"),
        result.get("imported"),
        result.get("kept"),
        bridged,
    )
    lines = [
        _tr("pong.engine.setup_name", locale, name=name),
        _tr("pong.engine.setup_imported", locale, count=result["imported"]),
        _tr("pong.engine.setup_kept", locale, count=result["kept"]),
        _tr("pong.engine.setup_bridged", locale, count=bridged),
    ]
    if bridge_reason:
        lines.append(_tr("pong.engine.bridge_failed", locale, reason=bridge_reason))
    return "\n".join(lines)


async def _step_validate(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The validate step: the deliberate enrollment plus the panel's accept."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    result = await service.engine_validate(guild_id, str(live["_id"]), now=int(time.time()))
    bridged, bridge_reason = await _bridge_applications(
        bot, guild_id, await service.engine_roster(), accept=True
    )
    logger.info(
        "PONG ENGINE validate guild=%s enrolled=%s participants=%s bridged=%s",
        guild_id,
        result.get("enrolled"),
        result.get("participants"),
        bridged,
    )
    lines = [
        _tr("pong.engine.validate_enrolled", locale, count=result["enrolled"]),
        _tr("pong.engine.validate_participants", locale, count=result["participants"]),
        _tr("pong.engine.validate_bridged", locale, count=bridged),
    ]
    if bridge_reason:
        lines.append(_tr("pong.engine.bridge_failed", locale, reason=bridge_reason))
    return "\n".join(lines)


async def _step_start(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The start step: the registry freezes and seeds the roster."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    result = await service.engine_start(guild_id, str(live["_id"]), now=int(time.time()))
    return _tr("pong.engine.start_done", locale, count=len(result["roster"]))


async def _step_round(
    bot: Any, service: Any, interaction: discord.Interaction, locale: str
) -> str | None:
    """The round step: the movement choice (round 2+), the pairs, the salons.

    Round 1 opens straight (the seed-adjacent spread - no movement to
    pick); every later round asks the admin which movement rides: the
    NORMAL montante/descendante over the whole chain (the default,
    pinned 2026-12-11) or the SEMI-BLOCKED 2-table series. The
    opening itself (and its journal) rides the choice's callback,
    never the question.
    """
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    preview = await service.engine_preview(guild_id)
    if int(preview.get("round") or 1) <= 1:
        return await _open_round_body(bot, service, interaction, locale, move_policy=None)
    await _ask_movement(bot, service, interaction, locale)
    return None


async def _open_round_body(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    *,
    move_policy: str | None,
) -> str:
    """Open the round and render the admin's reply (the shared opening body)."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    round_document = await service.engine_open_round(
        guild_id, str(live["_id"]), now=int(time.time()), move_policy=move_policy
    )
    guild = interaction.guild
    if guild is None:  # unreachable: the action wrapper guards the guild
        return _tr(
            "pong.engine.round_done_no_channel",
            locale,
            round=int(round_document["round"]),
            tables=len(round_document["tables"]),
            waitlist=len(round_document["waitlist"]),
        )
    guild_locale = await stored_guild_locale(bot, guild_id)
    mapping, failed = await _provision_table_salons(bot, guild, round_document, guild_locale)
    updated = await service.engine_record_channels(guild_id, str(round_document["_id"]), mapping)
    if updated is not None:
        round_document = updated
    mention = await _announce_round(bot, guild_id, round_document, guild_locale)
    round_index = int(round_document["round"])
    tables = len(round_document.get("tables") or ())
    waitlisted = len(round_document.get("waitlist") or ())
    logger.info(
        "PONG ENGINE round guild=%s round=%s move=%s tables=%s waitlist=%s announced=%s",
        guild_id,
        round_index,
        str(round_document.get("move_policy") or ""),
        tables,
        waitlisted,
        bool(mention),
    )
    lines = [
        _tr("pong.engine.round_opened", locale, round=round_index),
        _tr("pong.engine.round_tables", locale, count=tables),
        _tr("pong.engine.round_waitlist", locale, count=waitlisted),
    ]
    policy = str(round_document.get("move_policy") or "")
    if policy in _MOVE_POLICY_LABELS:
        lines.insert(
            1, _tr("pong.engine.round_move", locale, move=_tr(_MOVE_POLICY_LABELS[policy], locale))
        )
    if failed:
        lines.append(_tr("pong.engine.round_degraded", locale, count=failed))
    lines.append(
        _tr("pong.engine.round_announced", locale, channel=mention)
        if mention
        else _tr("pong.engine.round_no_channel", locale)
    )
    return "\n".join(lines)


async def _ask_movement(
    bot: Any, service: Any, interaction: discord.Interaction, locale: str
) -> None:
    """Ask the admin which movement the round rides (the ephemeral choice).

    The confirm side is the NORMAL montante/descendante over the
    whole chain (the default, rendered first), the cancel side the
    SEMI-BLOCKED 2-table series. The choice's callback defers, opens
    the round with the picked policy and rewrites the question into
    the opening's summary (the journal rides the real opening).
    """

    async def _open(click: discord.Interaction, policy: str) -> None:
        click_locale = _locale(click)
        await click.response.defer()
        try:
            body = await _open_round_body(bot, service, click, click_locale, move_policy=policy)
        except PongError as exc:
            # the typed door renders its own i18n line (RoundIncomplete & co)
            logger.info("PONG ENGINE round refused on guild %s: %s", str(click.guild_id or ""), exc.code)
            await click.followup.edit_message(
                click.message.id, content=_tr(exc.user_key, click_locale), view=None
            )
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE round (%s) failed on guild %s: %s",
                policy,
                str(click.guild_id or ""),
                reason,
                exc_info=True,
            )
            await click.followup.edit_message(
                click.message.id,
                content=_tr("pong.engine.error", click_locale, reason=reason),
                view=None,
            )
            return
        await click.followup.edit_message(click.message.id, content=body, view=None)
        await _post_admin_journal(
            bot,
            str(click.guild_id or ""),
            (
                _tr("pong.journal.action", click_locale, action=_tr("pong.journal.step_round", click_locale)),
                _tr("pong.journal.by", click_locale, player=f"<@{click.user.id}>"),
                _tr("pong.journal.at", click_locale, time=_utc_stamp()),
            ),
        )

    async def on_confirm(click: discord.Interaction) -> None:
        await _open(click, "classic")

    async def on_cancel(click: discord.Interaction) -> None:
        await _open(click, "semi_blocked")

    view = ConfirmationView(
        mod="pong",
        confirm_label=_tr("pong.engine.move_normal", locale),
        cancel_label=_tr("pong.engine.move_semi", locale),
        on_confirm=on_confirm,
        on_cancel=on_cancel,
    )
    await interaction.followup.send(
        content=_tr("pong.engine.move_choose", locale), view=view, ephemeral=True
    )


def _group_display_name(key: str) -> str:
    """A channel group's display name (the mod's declaration is the data)."""
    repo_root = default_repo_root()
    base = repo_root if repo_root is not None else Path.cwd()
    conf = base / "modules" / "mods" / "pong" / "conf" / "mod.yaml"
    data = yaml.safe_load(conf.read_text(encoding="utf-8")) or {}
    for group in data.get("channel_groups") or ():
        if isinstance(group, dict) and str(group.get("key") or "") == key:
            return str(group.get("display_name") or "")
    return ""


async def _group_category_id(guild_id: str, platform: Any, key: str) -> str:
    """Resolve a generated group's category, creating it lazily (the seam).

    The platform provisions a group's category only when a declared
    channel rides it; the generated salons (the tables per round, the
    archives at settling) are never statically declared (D-PONG-014,
    revised 2026-12-11: the R{round}-T{n} names),
    so the caller owns the category's lifecycle: the platform's own
    storage key (cat:<group display name>), a find-or-create through
    the channels seam, the id persisted so the platform's repair and
    heal adopt the category as their own.
    """
    from botforge.discord.ui.panels_provisioning import persist_resolutions, stored_channel_id

    group_name = _group_display_name(key)
    if not group_name:
        logger.warning("PONG: the %s group is not declared", key)
        return ""
    storage_key = f"cat:{group_name}"
    stored = str(await stored_channel_id(guild_id, "mod/pong", storage_key) or "")
    if stored.isdigit() and await platform.channel_exists(guild_id, stored):
        return stored
    category_id = await platform.ensure_category(guild_id, group_name)
    await persist_resolutions(guild_id, "mod/pong", {storage_key: category_id})
    return category_id


async def _text_channel_of(guild: discord.Guild, channel_id: str) -> discord.TextChannel | None:
    """Resolve one text channel: the cache first, then a REST fetch.

    A channel fresh off the creation call may lag the guild cache —
    the fetch is the authoritative fallback.
    """
    channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if isinstance(channel, discord.TextChannel):
        return channel
    if not channel_id.isdigit():
        return None
    try:
        fetched = await guild.fetch_channel(int(channel_id))
    except discord.HTTPException:
        logger.warning(
            "PONG ROUND: salon %s unreadable — intro skipped", channel_id, exc_info=True
        )
        return None
    return fetched if isinstance(fetched, discord.TextChannel) else None


async def _provision_table_salons(
    bot: Any, guild: discord.Guild, round_document: dict[str, Any], locale: str
) -> tuple[dict[str, str], int]:
    """Create the round's table salons under the tables category (the seam).

    The salons ride the platform's find-or-create seam under the tables
    group's category (D-PONG-014 revised: the R{round}-T{n} names,
    unique per round - an archived salon never gets reused); the
    overwrites stay
    per-table (the two players, never everyone). A player absent from
    the guild (the imported test roster) is skipped: their id still
    rides the round document. Each table's outcome lands in the logs —
    the provisioning is best-effort per table, one failure never
    blocks the round.
    """
    from botforge.discord.channels_platform import DiscordChannelsPlatform

    guild_id = str(guild.id)
    platform = DiscordChannelsPlatform(bot)
    failed = 0
    try:
        category_id = await _group_category_id(guild_id, platform, "tables")
    except Exception:  # noqa: BLE001 - the salons land at the guild root
        logger.warning("PONG ROUND: the tables category failed - root fallback", exc_info=True)
        category_id = ""
    mapping: dict[str, str] = {}
    for table in round_document.get("tables") or ():
        name = str(table.get("name") or "")
        try:
            channel_id = await platform.ensure_channel(guild_id, _slug(name), category_id or None)
        except Exception as exc:  # noqa: BLE001 - one table never blocks the round
            reason = str(exc).split("\n")[0][:160]
            logger.warning("PONG ROUND: table %s salon failed: %s", name, reason, exc_info=True)
            failed += 1
            continue
        channel = await _text_channel_of(guild, channel_id)
        sent = False
        if channel is not None:
            try:
                await _apply_table_overwrites(guild, channel, table)
                civdraft = await _table_civdraft(round_document, table)
                await channel.send(
                    _table_intro(round_document, table, locale, civdraft),
                    view=_table_panel_view(locale),
                )
                sent = True
            except Exception as exc:  # noqa: BLE001 - the salon stands, the intro is logged
                reason = str(exc).split("\n")[0][:160]
                logger.warning("PONG ROUND: table %s intro failed: %s", name, reason, exc_info=True)
                failed += 1
        mapping[name] = str(channel_id)
        logger.info(
            "PONG ROUND: table %s salon=%s category=%s intro=%s",
            name,
            channel_id,
            category_id or "root",
            sent,
        )
        await asyncio.sleep(0.6)
    return mapping, failed

async def _apply_table_overwrites(
    guild: discord.Guild, channel: discord.TextChannel, table: dict[str, Any]
) -> None:
    """Per-table overwrites: the two players (the present ones), no one else.

    A guild administrator bypasses the denies (Discord's rule), so the
    staff keeps watch; the mod-role overwrites land with the waitlist
    pairing ingest.
    """
    await channel.set_permissions(
        guild.default_role,
        view_channel=False,
        send_messages=False,
        read_message_history=False,
        reason="pong: the table's salon is private to its players",
    )
    for player in table.get("players") or ():
        discord_id = str(player.get("discord_id") or "")
        member = guild.get_member(int(discord_id)) if discord_id.isdigit() else None
        if member is None:
            continue
        await channel.set_permissions(
            member,
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            reason="pong: the table's players",
        )


async def _table_civdraft(
    round_document: dict[str, Any], table: dict[str, Any]
) -> str | None:
    """Draw the table's civ draft preset through the provider seam.

    The base preset rides the round document (D-PONG-009), the pool
    rides the data: the declared additions on the round document
    extend the base mask, so the drafts cover every civ playable
    without the Chronicles mod (the six Chronicles-only civs and
    the removed Indians stay out). The pool is drawn
    REPRODUCIBLY per table through the aoe2cm adapter - the
    provider seam (R7: no mod opens a socket, the adapter is the
    door): the seed (built by ``table_civdraft_seed``) carries the
    round's id, the table's name and the round's
    ``created_at``, so one round document always replays the same
    pool while a fresh cycle (a reset that kept the tournament, #505)
    never replays a wiped round's pool. Best-effort: any failure
    degrades to the base note, the table stands.
    """
    base = str(round_document.get("civ_draft_base_preset") or "")
    if not base:
        return None
    try:
        from botforge.ext_aoe2cm.adapter import Aoe2cmAdapter

        additions = [
            str(item)
            for item in (round_document.get("civ_draft_pool_additions") or ())
            if str(item)
        ]
        result = await Aoe2cmAdapter().generate_pool_preset(
            base,
            civ_count=int(round_document.get("civs_remaining") or 15),
            name=f"AOE Pong - {str(table.get('name') or 'table')}",
            seed=table_civdraft_seed(round_document, table),
            extra_civs=additions,
        )
    except Exception:  # noqa: BLE001 - the civ draft never blocks the table
        logger.warning(
            "PONG ROUND: table %s civ draft failed - the base note stands",
            table.get("name"),
            exc_info=True,
        )
        return None
    return str(result.get("url") or "") or None


def _civdraft_note(round_document: dict[str, Any], locale: str) -> str:
    """The civ draft line: the base preset, or the generator's ETA note."""
    base = round_document.get("civ_draft_base_preset")
    return str(base) if base else _tr("pong.engine.preset_missing", locale)


def _table_intro(
    round_document: dict[str, Any],
    table: dict[str, Any],
    locale: str,
    civdraft: str | None = None,
) -> str:
    """The table salon's opening message (i18n, the mod's catalog).

    ``civdraft`` carries the table's DRAWN pool preset when the
    provisioning generated one (the provider seam); None falls back
    to the declared base note.
    """
    players = list(table.get("players") or ())
    first = players[0] if players else {}
    second = players[1] if len(players) > 1 else {}
    preset = str(round_document.get("map_pool_preset") or "")
    return "\n".join(
        (
            _tr("pong.engine.intro_table", locale, table=str(table.get("name") or "")),
            _tr("pong.engine.intro_match", locale, first=_player_label(first), second=_player_label(second)),
            _tr("pong.engine.meta_bo", locale, bo=int(round_document.get("bo_format") or 5)),
            _tr("pong.engine.intro_preset", locale, preset=preset or _tr("pong.engine.preset_missing", locale)),
            _tr(
                "pong.engine.intro_civdraft",
                locale,
                civdraft=civdraft if civdraft is not None else _civdraft_note(round_document, locale),
            ),
            _tr("pong.table.panel_hint", locale),
        )
    )


async def _announce_round(bot: Any, guild_id: str, round_document: dict[str, Any], locale: str) -> str:
    """Publish the round announcement in the mod's announcements salon."""
    from botforge.core.ids import footer
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, "mod/pong", "announcements") or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "PONG ROUND: the announcements salon is unusable (stored id %r)", channel_id
        )
        return ""
    lines = [
        _tr("pong.engine.round_announcement_title", locale, round=int(round_document.get("round") or 0)),
        str(round_document.get("tournament_name") or ""),
        " - ".join(
            (
                _tr("pong.engine.meta_bo", locale, bo=int(round_document.get("bo_format") or 5)),
                _tr("pong.engine.meta_window", locale, window=str(round_document.get("round_window") or "")),
                _tr("pong.engine.meta_civs", locale, civs=int(round_document.get("civs_remaining") or 0)),
            )
        ),
        "",
    ]
    for table in round_document.get("tables") or ():
        players = list(table.get("players") or ())
        first = players[0] if players else {}
        second = players[1] if len(players) > 1 else {}
        channel_ref = str(table.get("channel_id") or "")
        channel_mention = (
            f"<#{channel_ref}>" if channel_ref.isdigit() else _tr("pong.engine.round_table_channel_missing", locale)
        )
        lines.append(
            _tr(
                "pong.engine.round_table_line",
                locale,
                table=str(table.get("name") or ""),
                first=_player_label(first),
                second=_player_label(second),
                channel=channel_mention,
            )
        )
    waitlist = [_player_label(player) for player in round_document.get("waitlist") or ()]
    if waitlist:
        lines.append(_tr("pong.engine.round_waitlist_line", locale, players=", ".join(waitlist)))
    lines.append(footer(str(round_document.get("tournament_id") or ""), str(round_document.get("_id") or "")))
    try:
        await channel.send("\n".join(lines))
    except Exception:  # noqa: BLE001 - the announcement degrades, the round stands
        logger.warning("PONG ROUND: the announcement failed on guild %s", guild_id, exc_info=True)
        return ""
    return f"<#{channel_id}>"


def _engine_action(bot: Any, service: Any, step: Any, label: str) -> Any:
    """Build one guarded engine admin action around its step coroutine."""

    async def handler(interaction: discord.Interaction) -> None:
        """Guard the click, defer, run the step, reply (ephemeral)."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(_tr("pong.engine.admin_only", locale), ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            body = await step(bot, service, interaction, locale)
        except PongError as exc:
            # the typed door renders its own i18n line (RoundIncomplete & co)
            logger.info("PONG ENGINE %s refused on guild %s: %s", label, guild_id, exc.code)
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE %s failed on guild %s: %s", label, guild_id, reason, exc_info=True
            )
            await interaction.followup.send(_tr("pong.engine.error", locale, reason=reason), ephemeral=True)
            return
        if body is None:
            # the step sent its own surface (the movement choice view):
            # no duplicate reply, the journal rides the real opening
            return
        await interaction.followup.send(body, ephemeral=True)
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr("pong.journal.action", locale, action=_tr(_JOURNAL_STEPS[label], locale)),
                _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                _tr("pong.journal.at", locale, time=_utc_stamp()),
            ),
        )

    return handler


# --- the journal-admin salon: every admin move lands there ----------------


_JOURNAL_STEPS = {
    "engine_setup": "pong.journal.step_setup",
    "engine_validate": "pong.journal.step_validate",
    "engine_start": "pong.journal.step_start",
    "engine_round": "pong.journal.step_round",
}

#: The movement policies' labels (the round summary and the choice view).
#: classic is the normal montante/descendante over the whole chain (the
#: default, pinned 2026-12-11), semi_blocked the sealed 2-table series.
_MOVE_POLICY_LABELS = {
    "classic": "pong.engine.move_normal",
    "semi_blocked": "pong.engine.move_semi",
}


def _utc_stamp() -> str:
    """One UTC stamp for the journal posts (the logs and GitHub live in UTC)."""
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())


async def _post_admin_journal(bot: Any, guild_id: str, lines: tuple[str, ...]) -> bool:
    """Post timestamped lines to the declared journal-admin salon.

    The mod declares the admin_log channel (the timestamped admin
    actions); nothing here creates or repairs it - a missing salon
    logs and degrades quietly, the platform's channels repair owns
    the provisioning.
    """
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, "mod/pong", "admin_log") or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "PONG JOURNAL: the journal-admin salon is unusable (stored id %r)", channel_id
        )
        return False
    try:
        await channel.send("\n".join(lines))
    except Exception:  # noqa: BLE001 - the journal degrades, the action stands
        logger.warning("PONG JOURNAL: the post failed on guild %s", guild_id, exc_info=True)
        return False
    return True


async def _move_salon_to_archives(
    bot: Any, guild: discord.Guild, channel: discord.TextChannel
) -> None:
    """Ride the settled salon to the archives category (best-effort).

    The guild's live rounds stay clean: the archived salons gather
    under the archives group (D-PONG-033) until the retention
    sweeper deletes them; the move never undoes the archival.
    """
    from botforge.discord.channels_platform import DiscordChannelsPlatform

    category_id = await _group_category_id(
        str(guild.id), DiscordChannelsPlatform(bot), "archives"
    )
    if not category_id.isdigit():
        return
    category: discord.CategoryChannel | None = None
    candidate = guild.get_channel(int(category_id))
    if isinstance(candidate, discord.CategoryChannel):
        category = candidate
    else:
        try:
            fetched = await guild.fetch_channel(int(category_id))
        except discord.HTTPException:
            logger.warning("PONG TABLE: the archives category unreadable", exc_info=True)
            return
        category = fetched if isinstance(fetched, discord.CategoryChannel) else None
    if category is None:
        return
    try:
        await channel.edit(category=category)
    except discord.HTTPException:
        logger.warning("PONG TABLE: the archive move failed for %s", channel.id, exc_info=True)


async def _archive_table_salon(
    service: Any,
    bot: Any,
    guild: discord.Guild,
    channel: discord.TextChannel,
    payload: dict[str, Any],
    locale: str,
    now: int,
) -> None:
    """Close a settled table's salon: lock the writes, pin the archival.

    The players keep the read access (the season stays auditable),
    the writes go (the table is settled, D-PONG-033); the engine pins
    the archival moment on the round document and the retention
    sweeper deletes the salon once the declared window passes.
    """
    for player in payload.get("players") or ():
        discord_id = str(player.get("discord_id") or "")
        member = guild.get_member(int(discord_id)) if discord_id.isdigit() else None
        if member is None:
            continue
        try:
            await channel.set_permissions(
                member,
                view_channel=True,
                send_messages=False,
                read_message_history=True,
                reason="pong: the table is settled - the salon is archived",
            )
        except discord.HTTPException:
            logger.warning(
                "PONG TABLE: the salon lock failed for %s", discord_id, exc_info=True
            )
    summary = await service.engine_archive_salon(str(guild.id), str(channel.id), now)
    days = int(summary.get("retention_days") or 0)
    await _move_salon_to_archives(bot, guild, channel)
    try:
        await channel.send(
            "\n".join(
                (
                    _tr("pong.table.archived", locale),
                    _tr("pong.table.archived_days", locale, days=days),
                )
            )
        )
    except Exception:  # noqa: BLE001 - the note degrades, the archival stands
        logger.warning("PONG TABLE: the archival note failed", exc_info=True)


# --- the table results: declare, validate, contest (D-PONG-032/033) -----


_TABLE_VIEW_ID = "panel:mod:pong:table"


def _side_name(players: list[dict[str, Any]], index: int, *, cap: int = 32) -> str:
    """One table side's short display name (the placeholder stays in cap)."""
    entry = players[index] if index < len(players) else {}
    return str(entry.get("display_name") or "")[:cap]


def _labeled_score(payload: dict[str, Any], result: dict[str, Any]) -> str:
    """The score with its two sides named: "Aramatu 3-1 Falcostrix"."""
    players = list(payload.get("players") or ())
    score = str(result.get("score") or "")
    if not score:
        return ""
    return f"{_side_name(players, 0)} {score} {_side_name(players, 1)}"


class _ScoreModal(discord.ui.Modal):
    """The score declaration input (RG-RES-1: X-Y on the table's salon).

    The modal is the v0 answer to "no slash commands" (D-PONG-037):
    the wired action opens it, the engine validates the format
    against the BO, and the salon publishes the declaration for
    the other player to validate or contest (RG-RES-2). The
    placeholder names the table's two sides (the A/B mapping: the
    score reads X-Y left-to-right, X = the first named player).
    """

    def __init__(self, bot: Any, service: Any, locale: str, players: list[dict[str, Any]]) -> None:
        super().__init__(title=_tr("pong.table.result_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self.score = discord.ui.TextInput(
            label=_tr("pong.table.result_input", locale),
            placeholder=_tr(
                "pong.table.result_placeholder",
                locale,
                first=_side_name(players, 0),
                second=_side_name(players, 1),
            ),
            min_length=3,
            max_length=9,
            required=True,
        )
        self.add_item(self.score)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Record the declaration; the salon publishes it (public)."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        channel_id = str(interaction.channel_id or "")
        reporter_id = str(interaction.user.id)
        score = str(self.score.value or "").strip()
        await interaction.response.defer(ephemeral=True)
        try:
            payload = await self._service.engine_submit_result(
                guild_id, channel_id, reporter_id, score, int(time.time())
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG TABLE declare failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        result = dict(payload.get("result") or {})
        logger.info(
            "PONG TABLE declared guild=%s table=%s score=%s reporter=%s",
            guild_id,
            payload.get("table"),
            result.get("score"),
            reporter_id,
        )
        await interaction.followup.send(
            _tr(
                "pong.table.declared_ephemeral", locale, score=_labeled_score(payload, result)
            ),
            ephemeral=True,
        )
        channel = interaction.channel
        if isinstance(channel, discord.TextChannel):
            guild_locale = await stored_guild_locale(self._bot, guild_id)
            await channel.send(
                "\n".join(
                    (
                        _tr(
                            "pong.table.declared",
                            guild_locale,
                            score=_labeled_score(payload, result),
                        ),
                        _tr(
                            "pong.table.declared_by", guild_locale, player=f"<@{reporter_id}>"
                        ),
                        _tr("pong.table.declared_waiting", guild_locale),
                    )
                )
            )


def _table_result_handler(bot: Any, service: Any) -> Any:
    """Build the declare action: the modal names the two sides (RG-RES-1)."""

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None:
            await interaction.response.send_message(
                _tr("pong.table.not_found", locale), ephemeral=True
            )
            return
        try:
            context = await service.engine_peek_table(
                str(interaction.guild_id), str(interaction.channel_id)
            )
        except PongError as exc:
            await interaction.response.send_message(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning("PONG TABLE peek failed: %s", reason, exc_info=True)
            await interaction.response.send_message(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        await interaction.response.send_modal(
            _ScoreModal(bot, service, locale, list(context.get("players") or ()))
        )

    return handler


def _table_validate_handler(bot: Any, service: Any) -> Any:
    """Build the validate action: the table's other player (RG-RES-2)."""

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None:
            await interaction.response.send_message(
                _tr("pong.table.not_found", locale), ephemeral=True
            )
            return
        guild_id = str(interaction.guild_id or "")
        channel_id = str(interaction.channel_id or "")
        await interaction.response.defer(ephemeral=True)
        try:
            payload = await service.engine_validate_result(
                guild_id, channel_id, str(interaction.user.id), int(time.time())
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG TABLE validate failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        if payload.get("already_validated"):
            await interaction.followup.send(
                _tr("pong.table.already_validated", locale), ephemeral=True
            )
            return
        result = dict(payload.get("result") or {})
        channel = interaction.channel
        if isinstance(channel, discord.TextChannel):
            guild_locale = await stored_guild_locale(bot, guild_id)
            await channel.send(
                "\n".join(
                    (
                        _tr(
                            "pong.table.validated",
                            guild_locale,
                            score=_labeled_score(payload, result),
                        ),
                        _tr(
                            "pong.table.validated_by",
                            guild_locale,
                            player=f"<@{str(result.get('validator') or '')}>"
                        ),
                        _tr("pong.table.validated_note", guild_locale),
                    )
                )
            )
        logger.info("PONG TABLE validated guild=%s table=%s", guild_id, payload.get("table"))
        await interaction.followup.send(
            _tr(
                "pong.table.validate_done", locale, score=_labeled_score(payload, result)
            ),
            ephemeral=True,
        )
        if interaction.guild is not None and isinstance(channel, discord.TextChannel):
            await _archive_table_salon(
                service,
                bot,
                interaction.guild,
                channel,
                payload,
                guild_locale,
                int(time.time()),
            )
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.result_title",
                        guild_locale,
                        table=str(payload.get("table") or ""),
                    ),
                    _tr(
                        "pong.journal.result_score",
                        guild_locale,
                        score=_labeled_score(payload, result),
                    ),
                    _tr(
                        "pong.table.validated_by",
                        guild_locale,
                        player=f"<@{str(result.get('validator') or '')}>",
                    ),
                    _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
                ),
            )

    return handler


def _table_contest_handler(bot: Any, service: Any) -> Any:
    """Build the contest action: an admin settles (RG-RES-2)."""

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None:
            await interaction.response.send_message(
                _tr("pong.table.not_found", locale), ephemeral=True
            )
            return
        guild_id = str(interaction.guild_id or "")
        channel_id = str(interaction.channel_id or "")
        await interaction.response.defer(ephemeral=True)
        try:
            payload = await service.engine_contest_result(
                guild_id, channel_id, str(interaction.user.id), int(time.time())
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG TABLE contest failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        if payload.get("already_contested"):
            await interaction.followup.send(
                _tr("pong.table.already_contested", locale), ephemeral=True
            )
            return
        channel = interaction.channel
        if isinstance(channel, discord.TextChannel):
            guild_locale = await stored_guild_locale(bot, guild_id)
            await channel.send(
                "\n".join(
                    (
                        _tr(
                            "pong.table.contested",
                            guild_locale,
                            player=f"<@{str(interaction.user.id)}>",
                        ),
                        _tr("pong.table.contested_note", guild_locale),
                    )
                )
            )
        logger.info("PONG TABLE contested guild=%s table=%s", guild_id, payload.get("table"))
        await interaction.followup.send(
            _tr("pong.table.contest_done", locale), ephemeral=True
        )

    return handler


class _OverrideModal(discord.ui.Modal):
    """The admin's forced score (RG-RES-2: the players own the validation).

    The admin's single arbitration move: the modal asks for the
    final score - whatever sits on the table (pending, contested,
    validated or nothing, the forfeit door included) lands validated
    with the provenance kept. The salon then closes: the writes
    lock, the archival is pinned and the journal-admin salon
    carries the recap.
    """

    def __init__(self, bot: Any, service: Any, locale: str, players: list[dict[str, Any]]) -> None:
        super().__init__(title=_tr("pong.table.override_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self.score = discord.ui.TextInput(
            label=_tr("pong.table.override_input", locale),
            placeholder=_tr(
                "pong.table.result_placeholder",
                locale,
                first=_side_name(players, 0),
                second=_side_name(players, 1),
            ),
            min_length=3,
            max_length=9,
            required=True,
        )
        self.add_item(self.score)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Force the score; the salon publishes it and closes (public)."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        channel_id = str(interaction.channel_id or "")
        admin_id = str(interaction.user.id)
        score = str(self.score.value or "").strip()
        await interaction.response.defer(ephemeral=True)
        try:
            payload = await self._service.engine_override_result(
                guild_id, channel_id, admin_id, score, int(time.time())
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG TABLE override failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        result = dict(payload.get("result") or {})
        logger.info(
            "PONG TABLE forced guild=%s table=%s score=%s admin=%s",
            guild_id,
            payload.get("table"),
            result.get("score"),
            admin_id,
        )
        await interaction.followup.send(
            _tr("pong.table.override_done", locale, score=_labeled_score(payload, result)),
            ephemeral=True,
        )
        channel = interaction.channel
        if interaction.guild is None or not isinstance(channel, discord.TextChannel):
            return
        guild_locale = await stored_guild_locale(self._bot, guild_id)
        await channel.send(
            "\n".join(
                (
                    _tr("pong.table.forced", guild_locale, score=_labeled_score(payload, result)),
                    _tr("pong.table.forced_by", guild_locale, player=f"<@{admin_id}>"),
                    _tr("pong.table.forced_note", guild_locale),
                )
            )
        )
        await _archive_table_salon(
            self._service,
            self._bot,
            interaction.guild,
            channel,
            payload,
            guild_locale,
            int(time.time()),
        )
        await _post_admin_journal(
            self._bot,
            guild_id,
            (
                _tr(
                    "pong.journal.result_title",
                    guild_locale,
                    table=str(payload.get("table") or ""),
                ),
                _tr(
                    "pong.journal.result_score",
                    guild_locale,
                    score=_labeled_score(payload, result),
                ),
                _tr("pong.table.forced_by", guild_locale, player=f"<@{admin_id}>"),
                _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
            ),
        )


def _table_override_handler(bot: Any, service: Any) -> Any:
    """Build the admin edit action: the forced final score (RG-RES-2)."""

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        try:
            context = await service.engine_peek_table(
                str(interaction.guild_id), str(interaction.channel_id)
            )
        except PongError as exc:
            await interaction.response.send_message(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning("PONG TABLE peek failed: %s", reason, exc_info=True)
            await interaction.response.send_message(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        await interaction.response.send_modal(
            _OverrideModal(bot, service, locale, list(context.get("players") or ()))
        )

    return handler

def _table_panel_view(locale: str) -> discord.ui.View:
    """The salon's action row: declare, validate, contest, the admin edit.

    timeout=None keeps the row alive for the whole round: the
    buttons route through the platform's declared-action router
    (view:act:panel:mod:pong:table:<action>), so they survive
    restarts exactly like the menus' buttons. Four buttons, one
    row: Discord caps a row at five children (#506's rule at panel
    level) - the freed slot waits for the forfeit (D-PONG-011).
    """
    view = discord.ui.View(timeout=None)
    view.add_item(
        ActionButton(
            _TABLE_VIEW_ID, "table_result", _tr("pong.table.btn_result", locale)
        )
    )
    view.add_item(
        ActionButton(
            _TABLE_VIEW_ID, "table_validate", _tr("pong.table.btn_validate", locale)
        )
    )
    view.add_item(
        ActionButton(
            _TABLE_VIEW_ID, "table_contest", _tr("pong.table.btn_contest", locale)
        )
    )
    view.add_item(
        ActionButton(
            _TABLE_VIEW_ID, "table_override", _tr("pong.table.btn_override", locale)
        )
    )
    return view


_RESET_OUTCOME_KEYS = {
    "none": "pong.engine.reset_tournament_none",
    "deleted": "pong.engine.reset_tournament_deleted",
    "purged": "pong.engine.reset_tournament_purged",
    "kept": "pong.engine.reset_tournament_kept",
}


async def _existing_group_category(
    guild: discord.Guild, key: str
) -> discord.CategoryChannel | None:
    """Resolve a generated group's category WITHOUT creating it (the reset)."""
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    group_name = _group_display_name(key)
    if not group_name:
        return None
    stored = str(await stored_channel_id(str(guild.id), "mod/pong", f"cat:{group_name}") or "")
    if stored.isdigit():
        channel = guild.get_channel(int(stored))
        if isinstance(channel, discord.CategoryChannel):
            return channel
    for category in guild.categories:
        if category.name == group_name:
            return category
    return None


async def _delete_test_salons(
    guild: discord.Guild, channel_ids: set[str], slugs: set[str]
) -> tuple[int, int]:
    """Delete the round salons and the generated categories (the teardown).

    Everything the rounds ever provisioned goes: the salons the round
    documents remember (by id and by slug, the guild-root strays of
    the pre-category rounds included) and every channel under the
    tables or archives categories; the categories themselves go last.
    One failure never blocks the batch (best-effort per channel,
    logged).
    """
    categories = [
        await _existing_group_category(guild, "tables"),
        await _existing_group_category(guild, "archives"),
    ]
    salons = 0
    for channel in list(guild.channels):
        if isinstance(channel, discord.TextChannel) and (
            str(channel.id) in channel_ids
            or channel.name in slugs
            or any(
                category is not None and channel.category_id == category.id
                for category in categories
            )
        ):
            try:
                await channel.delete(reason="pong test reset")
                salons += 1
            except discord.HTTPException:
                logger.warning("PONG RESET: the salon %s undeletable", channel.id, exc_info=True)
    deleted = 0
    for category in categories:
        if category is None:
            continue
        try:
            await category.delete(reason="pong test reset")
            deleted += 1
        except discord.HTTPException:
            logger.warning("PONG RESET: a category undeletable", exc_info=True)
    return salons, deleted


async def _wipe_season_applications(bot: Any, guild_id: str) -> int:
    """Wipe the season panel's applications through the platform's seam.

    The stack exposes the raw enrollment service; its reset empties
    the applications (the panel's candidate/participant counts are
    the player-facing truth, P3). Best-effort: a failure logs and
    the reset keeps going.
    """
    enrollment = getattr(_season_stack(bot, guild_id), "enrollment", None)
    reset = getattr(enrollment, "reset", None)
    if reset is None:
        logger.warning("PONG RESET: no enrollment wired on guild %s", guild_id)
        return 0
    try:
        return int(await reset(guild_id))
    except Exception:  # noqa: BLE001 - the panel wipe degrades, the reset continues
        logger.warning("PONG RESET: the applications wipe failed", exc_info=True)
        return 0


def _update_elo_handler(bot: Any, service: Any) -> Any:
    """Build the update-elo action: the seeds follow the live provider.

    The cog is the mod's only network-touching layer (R6/R7): it reads
    the roster through the engine, fetches the live rm-1v1 elo per
    profile through the stats seam (the same account_elo_by_profile
    board), and hands the pairs to the engine - the registry ratchets
    the hidden ratings and reseeds the roster (D-PONG-007/013), so
    the next draw pairs on the refreshed level.
    """

    async def handler(interaction: discord.Interaction) -> None:
        """Fetch the roster's live elo, re-ratchet the ratings (ephemeral)."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            roster = await service.engine_live_roster(guild_id)
            if not roster:
                await interaction.followup.send(
                    _tr("pong.engine.setup_first", locale), ephemeral=True
                )
                return
            from botforge.discord.stats_views import stats_client

            client = stats_client()
            if client is None:
                await interaction.followup.send(
                    _tr("pong.engine.update_elo_unavailable", locale), ephemeral=True
                )
                return
            by_profile = {
                str((entry.get("profile") or {}).get("profile_id") or ""): entry
                for entry in roster
                if str((entry.get("profile") or {}).get("profile_id") or "")
            }
            accounts = await client.get_account_stats(list(by_profile))
            ratings: list[dict[str, Any]] = []
            for account in accounts:
                entry = by_profile.get(str(account.profile_id or ""))
                if entry is None or not account.known:
                    continue
                board = next(
                    (item for item in account.leaderboards or () if str(item.name) == "rm_1v1"),
                    None,
                )
                if board is None or not int(board.current):
                    continue
                ratings.append(
                    {
                        "discord_id": str(entry.get("discord_id") or ""),
                        "current_elo": int(board.current),
                        "max_elo": int(board.max),
                    }
                )
            result = await service.engine_update_elo(guild_id, ratings, int(time.time()))
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE update-elo failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        ordered = sorted(
            result.get("roster") or (),
            key=lambda item: -int(item.get("current_elo") or 0),
        )
        lines = [
            _tr("pong.engine.update_elo_updated", locale, count=int(result.get("updated") or 0)),
            _tr(
                "pong.engine.update_elo_unchanged", locale, count=int(result.get("unchanged") or 0)
            ),
            _tr("pong.engine.update_elo_unknown", locale, count=int(result.get("unknown") or 0)),
            _tr("pong.engine.update_elo_roster", locale),
        ]
        lines.extend(
            f"- **{str(item.get('display_name') or '')}** {int(item.get('current_elo') or 0)}"
            f" (max {int(item.get('max_elo') or 0)})"
            for item in ordered
        )
        await interaction.followup.send("\n".join(lines), ephemeral=True)
        logger.info(
            "PONG ENGINE update-elo guild=%s updated=%s unchanged=%s unknown=%s",
            guild_id,
            result.get("updated"),
            result.get("unchanged"),
            result.get("unknown"),
        )
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.action", locale, action=_tr("pong.journal.step_update_elo", locale)
                ),
                _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                _tr(
                    "pong.engine.update_elo_updated", locale, count=int(result.get("updated") or 0)
                ),
                _tr(
                    "pong.engine.update_elo_unknown", locale, count=int(result.get("unknown") or 0)
                ),
                _tr("pong.journal.at", locale, time=_utc_stamp()),
            ),
        )

    return handler


def _preview_handler(bot: Any, service: Any) -> Any:
    """Build the preview action: the next round's projection (read-only)."""

    async def handler(interaction: discord.Interaction) -> None:
        """Project the next round's draw without persisting (ephemeral)."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            payload = await service.engine_preview(guild_id)
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE preview failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        lines = [
            _tr(
                "pong.engine.preview_title", locale, tournament=str(payload.get("tournament") or "")
            ),
            _tr("pong.engine.preview_round", locale, count=int(payload.get("round") or 0)),
        ]
        policy = str(payload.get("move_policy") or "")
        if policy in _MOVE_POLICY_LABELS:
            lines.append(
                _tr(
                    "pong.engine.preview_move",
                    locale,
                    move=_tr(_MOVE_POLICY_LABELS[policy], locale),
                )
            )

        def _move_note(player: dict[str, Any]) -> str:
            """The player's movement suffix ("" on the round-1 projection).

            The montante/descendante rides the round-2+ projections: each
            player carries their move and origin table (the ups and downs
            the admin reads before opening), the round-1 draw carries none.
            """
            move = str(player.get("move") or "")
            origin = str(player.get("moved_from") or "")
            if move == "up":
                return f", {_tr('pong.engine.preview_move_up', locale, table=origin)}"
            if move == "down":
                return f", {_tr('pong.engine.preview_move_down', locale, table=origin)}"
            if move == "stay":
                return f", {_tr('pong.engine.preview_move_stay', locale, table=origin)}"
            if move == "rejoin":
                return f", {_tr('pong.engine.preview_move_rejoin', locale)}"
            if move == "waitlisted":
                return f", {_tr('pong.engine.preview_move_waitlisted', locale)}"
            return ""

        for table in payload.get("tables") or ():
            players = list(table.get("players") or ())
            name = str(table.get("name") or "")
            if len(players) == 2:
                lines.append(
                    f"- **{name}** {str(players[0].get('display_name') or '')}"
                    f" ({int(players[0].get('current_elo') or 0)}"
                    f"{_move_note(players[0])}) vs"
                    f" {str(players[1].get('display_name') or '')}"
                    f" ({int(players[1].get('current_elo') or 0)}"
                    f"{_move_note(players[1])})"
                )
            else:
                lines.append(f"- **{name}**")
        waiting = [
            str(item.get("display_name") or "") + _move_note(item)
            for item in payload.get("waitlist") or ()
        ]
        if waiting:
            lines.append(_tr("pong.engine.preview_waitlist", locale, names=", ".join(waiting)))
        lines.append(_tr("pong.engine.preview_note", locale))
        await interaction.followup.send("\n".join(lines), ephemeral=True)
        logger.info("PONG ENGINE preview guild=%s round=%s", guild_id, payload.get("round"))
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr("pong.journal.action", locale, action=_tr("pong.journal.step_preview", locale)),
                _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                _tr("pong.journal.at", locale, time=_utc_stamp()),
            ),
        )

    return handler


def _civ_preset_handler(bot: Any, service: Any) -> Any:
    """Build the civ-preset action: a test draw through the provider seam.

    The admin's live probe (D-PONG-009): the adapter draws a pool from
    the DECLARED base preset (mod.yaml's setting, handed by the
    engine - the engine reads the data, the cog carries the network,
    R6/R7) and answers the new preset's link with the seed that
    replays it.
    """

    async def handler(interaction: discord.Interaction) -> None:
        """Generate a test civ draft preset (ephemeral)."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            base = await service.engine_civ_draft_base(guild_id)
            additions = await service.engine_civ_draft_pool_additions(guild_id)
            if not base:
                await interaction.followup.send(
                    _tr("pong.engine.preset_missing", locale), ephemeral=True
                )
                return
            from botforge.ext_aoe2cm.adapter import Aoe2cmAdapter

            result = await Aoe2cmAdapter().generate_pool_preset(
                base, name="AOE Pong - test", extra_civs=additions
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE civ-preset failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        link = str(result.get("url") or "")
        await interaction.followup.send(
            "\n".join(
                (
                    _tr("pong.engine.civ_preset_done", locale, link=link),
                    _tr("pong.engine.civ_preset_count", locale, count=len(result.get("civs") or ())),
                    _tr("pong.engine.civ_preset_seed", locale, seed=str(result.get("seed") or "")),
                    _tr(
                        "pong.engine.civ_preset_civs",
                        locale,
                        civs=", ".join(result.get("civ_names") or ()),
                    ),
                )
            ),
            ephemeral=True,
        )
        logger.info(
            "PONG ENGINE civ-preset guild=%s preset=%s civs=%s",
            guild_id,
            str(result.get("preset_id") or ""),
            len(result.get("civs") or ()),
        )
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.action",
                    locale,
                    action=_tr("pong.journal.step_civ_preset", locale),
                ),
                _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                link,
                _tr("pong.journal.at", locale, time=_utc_stamp()),
            ),
        )

    return handler


def _reset_handler(bot: Any, service: Any) -> Any:
    """Build the reset action handler: confirm first, then tear down."""

    async def handler(interaction: discord.Interaction) -> None:
        """The confirmed teardown of the mod's test data (ephemeral)."""
        locale = _locale(interaction)
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        guild = interaction.guild

        async def on_confirm(click: discord.Interaction) -> None:
            await click.response.defer()
            try:
                summary = await service.engine_reset(str(guild.id), int(time.time()))
                salons, categories = await _delete_test_salons(
                    guild,
                    {str(item) for item in summary.get("channels") or ()},
                    {_slug(str(item)) for item in summary.get("names") or ()},
                )
                applications = await _wipe_season_applications(bot, str(guild.id))
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG ENGINE reset failed on guild %s: %s", guild.id, reason, exc_info=True
                )
                await click.followup.edit_message(
                    click.message.id,
                    content=_tr("pong.engine.error", locale, reason=reason),
                    view=None,
                )
                return
            outcome = str(summary.get("tournament") or "none")
            del categories
            logger.info(
                "PONG ENGINE reset guild=%s outcome=%s rounds=%s salons=%s applications=%s",
                guild.id,
                outcome,
                summary.get("rounds"),
                salons,
                applications,
            )
            if outcome == "none" and not summary.get("rounds") and not salons and not applications:
                await click.followup.edit_message(
                    click.message.id,
                    content=_tr("pong.engine.reset_nothing", locale), view=None
                )
                return
            lines = [
                _tr("pong.engine.reset_done", locale),
                _tr(_RESET_OUTCOME_KEYS[outcome], locale),
                _tr("pong.engine.reset_rounds", locale, count=int(summary.get("rounds") or 0)),
                _tr("pong.engine.reset_salons", locale, count=salons),
                _tr("pong.engine.reset_applications", locale, count=applications),
            ]
            await click.followup.edit_message(
                click.message.id, content="\n".join(lines), view=None
            )
            await _post_admin_journal(
                bot,
                str(guild.id),
                (
                    _tr(
                        "pong.journal.action",
                        locale,
                        action=_tr("pong.journal.step_reset", locale),
                    ),
                    _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                    _tr("pong.journal.at", locale, time=_utc_stamp()),
                ),
            )

        async def on_cancel(click: discord.Interaction) -> None:
            await click.response.edit_message(
                content=_tr("pong.engine.reset_cancelled", locale), view=None
            )

        view = ConfirmationView(
            mod="pong",
            confirm_label=_tr("pong.engine.reset_confirm_label", locale),
            cancel_label=_tr("pong.engine.reset_cancel_label", locale),
            on_confirm=on_confirm,
            on_cancel=on_cancel,
        )
        await interaction.response.send_message(
            content=_tr("pong.engine.reset_confirm", locale), view=view, ephemeral=True
        )

    return handler

# --- the retention sweeper: the archived salons leave on schedule ---------


_SALON_SWEEPER: Any = None


def _start_salon_sweeper(bot: Any, service: Any) -> None:
    """Start the archived-salons sweeper (once, best-effort).

    The writes lock at validation (the archival); the DELETION
    rides this hourly loop: every archived salon past its declared
    retention leaves the guild and the round document pins the
    deletion. Idempotent (a second register never starts a second
    loop) and quiet: a registration without a running event loop
    (the test suite) leaves the sweeper off.
    """
    global _SALON_SWEEPER
    if _SALON_SWEEPER is not None:
        return

    @tasks.loop(hours=1)
    async def _sweep() -> None:
        now = int(time.time())
        for guild in list(bot.guilds):
            guild_id = str(guild.id)
            try:
                due = await service.engine_sweepable_salons(guild_id, now=now)
            except Exception:  # noqa: BLE001 - the sweep degrades quietly
                logger.warning(
                    "PONG SWEEP: the sweepable list failed on guild %s", guild_id, exc_info=True
                )
                continue
            for item in due:
                channel_id = str(item.get("channel_id") or "")
                channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
                if isinstance(channel, discord.TextChannel):
                    try:
                        await channel.delete(
                            reason="pong: the archived table salon's retention passed"
                        )
                    except discord.HTTPException:
                        logger.warning(
                            "PONG SWEEP: the salon %s undeletable", channel_id, exc_info=True
                        )
                        continue
                try:
                    await service.engine_mark_salon_deleted(guild_id, channel_id, now)
                except Exception:  # noqa: BLE001 - the bookkeeping retries next pass
                    logger.warning(
                        "PONG SWEEP: the bookkeeping failed on %s", channel_id, exc_info=True
                    )
                    continue
                logger.info("PONG SWEEP: salon %s swept on guild %s", channel_id, guild_id)

    @_sweep.before_loop
    async def _wait_ready() -> None:
        await bot.wait_until_ready()

    try:
        _sweep.start()
    except RuntimeError:  # no running event loop at build-time registration
        logger.warning("PONG SWEEP: no running event loop - the sweeper stays off")
        return
    _SALON_SWEEPER = _sweep


def register(bot: Any, config: Any) -> None:
    """Wire the cog onto the bot: the declared actions, nothing else.

    No bot.tree.add_command (D-PONG-037): the surface rides the
    auto-generated menus. The service instance is held by the wiring so
    the slice's in-process store survives across clicks (a restart
    loses it — the persistent ModStorage-backed store lands with the
    engine, step 3, tracked in #439).
    """
    service = mod_service("pong").PongServiceImpl()
    wire_action("menu:mod:pong", "register", _register_handler(service))
    # the v0 season engine's admin actions (single-step, storage-backed;
    # the wizard engine lands with the round options flow, D-PONG-028)
    for action_id, step in (
        ("engine_setup", _step_setup),
        ("engine_validate", _step_validate),
        ("engine_start", _step_start),
        ("engine_round", _step_round),
    ):
        wire_action("menu:mod:pong:admin", action_id, _engine_action(bot, service, step, action_id))
    wire_action("menu:mod:pong:admin", "engine_reset", _reset_handler(bot, service))
    # the season's management surface (D-PONG-007/013): the live elo
    # refresh and the read-only draw projection - the admin menu is full
    # (five buttons on one row, platform #506), the manage menu carries them
    wire_action("menu:mod:pong:manage", "engine_update_elo", _update_elo_handler(bot, service))
    wire_action("menu:mod:pong:manage", "engine_preview", _preview_handler(bot, service))
    wire_action("menu:mod:pong:manage", "engine_civ_preset", _civ_preset_handler(bot, service))
    # the table salons' results panel (D-PONG-032/033): declare, validate, contest,
    # the admin edit (the forced score), then the retention sweeper
    wire_action(_TABLE_VIEW_ID, "table_result", _table_result_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_validate", _table_validate_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_contest", _table_contest_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_override", _table_override_handler(bot, service))
    _start_salon_sweeper(bot, service)


def _home_view_decl() -> ViewDecl:
    """The mod's home declaration (the config/mods/pong.views.yaml mirror).

    The registry is last-wins: this mirror carries the register action next
    to the standard admin flip plus the manage menu's target (the elo
    refresh and the draw preview ride their own admin menu, #506's cap),
    where the boot-time generated home carries the flip alone.
    """
    return ViewDecl(
        id="menu:mod:pong",
        kind="menu",
        scope="mods/general",
        buttons=(
            ButtonDecl(label_key="ui.views.menu.mod.pong.register", action="register"),
            ButtonDecl(target="menu:mod:pong:admin", label_key="ui.homes.btn_admin", admin=True),
            ButtonDecl(
                target="menu:mod:pong:manage",
                label_key="ui.views.menu.mod.pong.manage_target",
                admin=True,
            ),
        ),
    )


def _admin_view_decl() -> ViewDecl:
    """The mod's admin declaration: the engine's five actions — five buttons.

    The platform renders a declared menu as ONE action row and Discord
    caps a row at five children: the sync flip moves out (platform issue
    #506 tracks the lift, the flip comes back the day it lands).
    """
    return ViewDecl(
        id="menu:mod:pong:admin",
        kind="menu",
        scope="mods/admin",
        admin_surface=True,
        title_emoji="🔓",
        buttons=(
            ButtonDecl(label_key="ui.views.menu.mod.pong.admin.setup", action="engine_setup"),
            ButtonDecl(label_key="ui.views.menu.mod.pong.admin.validate", action="engine_validate"),
            ButtonDecl(label_key="ui.views.menu.mod.pong.admin.start", action="engine_start"),
            ButtonDecl(label_key="ui.views.menu.mod.pong.admin.round", action="engine_round"),
            ButtonDecl(label_key="ui.views.menu.mod.pong.admin.reset", action="engine_reset"),
        ),
    )


def _table_view_decl() -> ViewDecl:
    """The table salons' panel declaration (the yaml file's mirror).

    The salons are generated per round (D-PONG-014), so the panel
    is never pinned: the round provisioning sends it with each
    salon's intro. Four actions, one row (RG-RES-1/2, D-PONG-032/033):
    declare, validate, contest, the admin edit (the forced score) -
    the handler carries the admin guard, the row rides Discord's
    five-children cap with a free slot (the forfeit, D-PONG-011).
    """
    return ViewDecl(
        id=_TABLE_VIEW_ID,
        kind="panel",
        scope="mods/tables",
        buttons=(
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.table.result", action="table_result"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.table.validate", action="table_validate"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.table.contest", action="table_contest"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.table.override", action="table_override"
            ),
        ),
    )


def _manage_view_decl() -> ViewDecl:
    """The season's management declaration: the elo, the draw, the civs.

    The engine's admin menu is FULL (five buttons on one row - the
    platform's #506 cap), so the management actions ride their own
    admin menu: the live elo refresh (the seeds follow the provider,
    D-PONG-007), the next round's read-only projection (the admin
    checks the level spread before the draw, D-PONG-013) and the civ
    draft test draw (the aoe2cm provider seam, D-PONG-009).
    """
    return ViewDecl(
        id="menu:mod:pong:manage",
        kind="menu",
        scope="mods/admin",
        admin_surface=True,
        title_emoji="📊",
        buttons=(
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.manage.update", action="engine_update_elo"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.manage.preview", action="engine_preview"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.manage.civ_preset", action="engine_civ_preset"
            ),
        ),
    )


def setup_hook(bot: Any) -> None:
    """Re-declare the mod's views after the platform's config pass.

    The platform's config merge (views_declared) misses a modular mod's
    config/mods/<mod>.views.yaml today: the loader resolves the mod
    declarations without the repo root, finds no §7 mod and merges nothing,
    so the boot-time generated menus (the standard buttons only) survive the
    config pass. This hook runs after it (the factory runs the mods' setup
    hooks last) and re-declares the same views as the yaml file: the
    registry is last-wins, the mirror becomes the live declaration and the
    cog's wired actions render. Idempotent: once the platform's merge sees
    §7 mods, the file and this hook declare the same thing twice and either
    may win.
    """
    del bot  # the registry is process-global; no bot surface is needed here
    register_view(_home_view_decl())
    register_view(_admin_view_decl())
    register_view(_table_view_decl())
    register_view(_manage_view_decl())


def close(bot: Any) -> None:
    """Stop the mod's background tasks (the salon sweeper)."""
    global _SALON_SWEEPER
    if _SALON_SWEEPER is not None:
        _SALON_SWEEPER.cancel()
        _SALON_SWEEPER = None
