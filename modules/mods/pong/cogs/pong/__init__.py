

"""The pong mod's Discord cog (§7 cogs): the mod's only Discord layer.

Owner direction 2026-11-24 (D-PONG-037): the mod ships NO slash command —
the Discord surface is the core commands (/home + /admin) plus the
platform's auto-generated menus (menu:mod:pong / menu:mod:pong:admin,
botforge-services#377). The mod's declared actions (config/mods/pong.views.yaml)
are wired here at boot through wire_action (the views themselves re-declare
through the cog's setup_hook: the platform's config merge misses a modular
mod's views file today, and the registry is last-wins); every player-facing string
renders from the mod's own i18n catalog (no raw UI strings) - and the
round's publications render in the TOURNAMENT's locale (the round
document carries it, the owner's 2026-12-15 direction), never the
clicker's. The service
is reached the §7 way only: mod_service("pong") (the contract, never the
domain internals).

The v0 season engine adds five ADMIN actions on
menu:mod:pong:admin — setup (the live tournament plus the test roster's
bulk import, D-PONG-052), validate (the candidates' deliberate
enrollment), start (the registry freezes and seeds, D-PONG-038),
round (round 1 opens seed-adjacent - the ladder reads top-down, T1 =
the highest level, the owner's direction 2026-12-15; every later
opening asks the
admin which movement rides - the NORMAL montante/descendante over the
whole chain, the default, or the SEMI-BLOCKED 2-table series - then
the R{round}-T{n} table salons through the platform's channels seam,
the presets, the announcements publication)
and reset (a confirmed teardown of the test env: the rounds, the table
salons, the season panel's applications, the tournament itself through
the registry's machine — kept from the enrollment states until the
platform grows a teardown door, #505). The four engine steps are
storage-backed and single-step, the reset confirms before it deletes.
The table salons carry the results panel (D-PONG-032/033): five wired
actions on panel:mod:pong:table (declare, validate, contest, the
schedule button, plus the
admin edit - a forced final score, the admin's single arbitration
move: the players own the validation, RG-RES-2) sent with each salon's
intro (the owner's 2026-12-15 template: the two players with their
Insights links, the presets, the deadline as a Discord timestamp, the
schedule flow through hammertime, the handbook line) - the score
rides a modal that names the table's two sides (an
engine peek feeds the A/B mapping), the validation belongs to the
table's other player, a validated or forced result closes the salon
(the writes lock, the retention sweeper deletes it once the declared
window passes) and every admin move plus each recorded result lands
the declared journal-admin salon (admin_log); the schedule button
opens the appointment's doors (either player sets the match's date -
a Discord timestamp off hammertime - or cancels it) and the 📅
planning board follows (one pinned message per round, the scheduled
matches sorted chronologically, a played match leaves the board).
The ⚙️ paramètres salon carries the settings panel (a pinned state
message plus seven buttons: open the round - through the deadline modal,
the organizer pins the round's custom close epoch - close it, purge
the archives ahead of the retention, preview the draw, test the civ
preset, set the organizer's handbook override, refresh the live elo,
repair the declared channels and roles) and the 🤖
bot-commands salon carries the pinned helper (the
running tournament, where to register, the flows, the links -
refreshed at every lifecycle move); the multi-step flows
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
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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
        """The roster-aware registration front door (one ephemeral flow).

        The owner's 2026-12-17 direction: a player the live tournament
        already knows (the imported roster) is recognized on the spot -
        one click, their nickname, their seat, no consent form to scare
        the uneasy ones; a newcomer rides the consent gate and lands a
        CANDIDATE seat the organizer's validation enrolls.
        """
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id) if interaction.guild_id else ""
        discord_id = str(interaction.user.id)
        try:
            known = await service.engine_roster_lookup(guild_id, discord_id)
        except Exception as exc:  # noqa: BLE001 - the recognition degrades to the consent flow
            logger.warning(
                "PONG REGISTER: the roster lookup failed on guild %s: %s", guild_id, str(exc)[:180]
            )
            known = None
        if known is not None:
            # the recognized player's aoe2 account binds right here
            # (2026-12-17): the old tournament's relic ids make them a
            # KNOWN platform player - the #joueurs post follows the
            # profile.bound event; a failed bind never blocks the door
            await _bridge_bindings(interaction.client, guild_id, [known])
            state = str(known.get("state") or "")
            key = (
                "pong.register.known_enrolled"
                if state == "enrolled"
                else "pong.register.known_candidate"
            )
            await interaction.response.send_message(
                _tr(key, locale, name=str(known.get("display_name") or "")), ephemeral=True
            )
            return

        async def _finish(click: discord.Interaction, consent: bool) -> None:
            result = await service.register_player(guild_id, discord_id, consent)
            joined: dict[str, Any] | None = None
            if consent:
                # the consenting newcomer joins the live tournament as a
                # candidate (2026-12-17): the organizer's validation enrolls
                try:
                    joined = await service.engine_register_candidate(
                        guild_id, discord_id, str(interaction.user.display_name), int(time.time())
                    )
                except Exception as exc:  # noqa: BLE001 - the join degrades to the slice's answer
                    logger.warning(
                        "PONG REGISTER: the candidate join failed on guild %s: %s",
                        guild_id,
                        str(exc)[:180],
                    )
            if not consent or not result["registered"]:
                content = _tr("pong.register.refused", locale)
            elif joined is None:
                content = "\n".join(
                    (_tr("pong.register.done", locale), _tr("pong.register.no_season", locale))
                )
            elif joined.get("reason") == "locked":
                content = _tr("pong.register.locked", locale)
            elif joined.get("already"):
                state = str(joined.get("state") or "")
                key = (
                    "pong.register.known_enrolled"
                    if state == "enrolled"
                    else "pong.register.known_candidate"
                )
                content = _tr(key, locale, name=str(interaction.user.display_name))
            else:
                content = _tr("pong.register.candidate", locale)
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


def _register_caster_handler(bot: Any) -> Any:
    """Build the caster door: one click toggles the declared caster role.

    The owner's 2026-12-17 direction: a self-service door beside the
    tournament's register - a member joins the casters or leaves them
    at any time, the organizer never manages the roles by hand. The
    toggle rides the DECLARED pong_caster role (the resolver reads the
    persisted mapping, never a display-name match); the caster
    panel's access follows the role (the handlers re-check it
    anyway), so the door is the whole lifecycle.
    """

    async def handler(interaction: discord.Interaction) -> None:
        """The caster role's toggle (one ephemeral answer)."""
        locale = _locale(interaction)
        member = interaction.user
        if interaction.guild_id is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                _tr("pong.caster.guild_only", locale), ephemeral=True
            )
            return
        guild_id = str(interaction.guild_id)
        role_id = await _staff_role_id(bot, guild_id, "pong_caster")
        role = interaction.guild.get_role(int(role_id)) if role_id.isdigit() else None
        if role is None:
            await interaction.response.send_message(
                _tr("pong.caster.missing", locale), ephemeral=True
            )
            return
        try:
            if role in member.roles:
                await member.remove_roles(role)
                await interaction.response.send_message(
                    _tr("pong.caster.left", locale), ephemeral=True
                )
            else:
                await member.add_roles(role)
                await interaction.response.send_message(
                    _tr("pong.caster.joined", locale), ephemeral=True
                )
        except discord.HTTPException as exc:  # noqa: BLE001 - the move degrades to the answer
            logger.warning(
                "PONG CASTER: the role move failed on guild %s: %s", guild_id, str(exc)[:180]
            )
            await interaction.response.send_message(
                _tr("pong.errors.unexpected", locale), ephemeral=True
            )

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


async def _bridge_bindings(
    bot: Any, guild_id: str, players: list[dict[str, Any]]
) -> tuple[int, str]:
    """Bind the roster's aoe2 accounts onto the platform (the adoption bridge).

    The owner's 2026-12-17 direction: a tournament imported from the
    old bot carries its players' aoe2 relic ids - binding them here
    makes every player a KNOWN player on the platform: the #joueurs
    post, the pseudo links, the match cards, the whole live feed. The
    bridge rides the registration service's own seam (validate then
    bind, once per profile): a profile already bound to its user is
    skipped, a profile another user holds is refused (the service's
    guard), one failed validation never blocks the batch. The emitted
    profile.bound event feeds the players forum's reconcile.
    """
    registration = getattr(bot, "registration_service", None)
    if registration is None:
        logger.warning("PONG BINDING: no registration service wired on guild %s", guild_id)
        return 0, "no registration service"
    bound = 0
    first_reason = ""
    for player in players:
        discord_id = str(player.get("discord_id") or "")
        profile_id = str((player.get("profile") or {}).get("profile_id") or "")
        if not discord_id or not profile_id:
            continue
        try:
            existing = await registration.list_bindings(discord_id)
        except Exception:  # noqa: BLE001 - the skip degrades to the bind attempt
            existing = []
        if any(str(item.get("profile_id") or "") == profile_id for item in existing):
            continue
        try:
            await registration.bind_profile(discord_id, "aoe2", profile_id)
        except Exception as exc:  # noqa: BLE001 - one bad binding never blocks the batch
            reason = str(exc).split("\n")[0][:160]
            if not first_reason:
                first_reason = reason
            logger.warning(
                "PONG BINDING: %s not bound (%s)", discord_id, reason, exc_info=True
            )
            continue
        bound += 1
    logger.info("PONG BINDING: %s/%s bound on guild %s", bound, len(players), guild_id)
    return bound, first_reason


def _slug(name: str) -> str:
    """A salon slug: lowercase alphanumerics joined by dashes."""
    return _SLUG_RE.sub("-", name.lower()).strip("-") or "table"


async def _staff_role_mention(bot: Any, guild_id: str, role_key: str) -> str:
    """One declared mod role's mention (empty when unresolved, best-effort).

    The mod's roles ride the platform's mod-roles service (the logical
    keys resolve through the persisted mapping, never a display-name
    match); a missing service or role degrades to the empty mention
    and the caller's prose carries the fallback.
    """
    resolver = getattr(bot, "mod_roles_service", None)
    resolve = getattr(resolver, "resolve_role_id", None)
    if resolve is None:
        return ""
    try:
        value = resolve(guild_id, "pong", role_key)
        if hasattr(value, "__await__"):
            value = await value
        role_id = str(value or "")
    except Exception:  # noqa: BLE001 - the mention degrades to the plain text
        return ""
    return f"<@&{role_id}>" if role_id.isdigit() else ""


async def _staff_role_id(bot: Any, guild_id: str, role_key: str) -> str:
    """One declared mod role's Discord id (empty when unresolved)."""
    resolver = getattr(bot, "mod_roles_service", None)
    resolve = getattr(resolver, "resolve_role_id", None)
    if resolve is None:
        return ""
    try:
        value = resolve(guild_id, "pong", role_key)
        if hasattr(value, "__await__"):
            value = await value
        return str(value or "")
    except Exception:  # noqa: BLE001 - an unresolved role degrades to empty
        return ""


def _insights_link(player: dict[str, Any]) -> str:
    """One player's aoe2insights profile link (empty when the id is unknown)."""
    profile_id = str(player.get("profile_id") or "")
    return f"https://www.aoe2insights.com/user/{profile_id}/" if profile_id else ""


def _bare_link(value: str) -> str:
    """One URL in Discord's angle-bracket form (no embed preview).

    The owner's 2026-12-15 direction: every link the publications
    carry renders as a bare clickable link, never a preview card -
    the angle brackets suppress the embed.
    """
    text = str(value or "")
    return f"<{text}>" if text.startswith("http") else text


def _player_tag(player: dict[str, Any]) -> str:
    """One player's publication tag: the Discord mention, the name as fallback."""
    discord_id = str(player.get("discord_id") or "")
    if discord_id:
        return f"<@{discord_id}>"
    return str(player.get("display_name") or "")


async def _setup_body(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    ends_at: int | None,
) -> str:
    """The setup step: the gate, the live tournament, the opening announcement.

    The tournament's language is DECLARED data (mod.yaml's ``locale``,
    D-PONG-040) - never the clicker's client language: every
    publication (intros, announcements, boards, panels, helper)
    renders in the tournament's own language, so the tournament
    itself must carry it from the start.

    The owner's 2026-12-19 direction: the registrations never open
    behind an unpublished handbook (the gate refuses BEFORE any
    creation), and the opening itself is ANNOUNCED - the enrollment
    announcement greets the member role, carries the registrations'
    close epoch (the modal's answer) and the handbook, and points the
    newcomers at the accueil's register door and the root #helper
    tutorial. The announcement rides the FRESH creation only: a
    re-click on an existing tournament refreshes the boards, never
    re-announces.
    """
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        settings: dict[str, Any] = {}
        try:
            settings = dict(await service.engine_declared_settings(guild_id) or {})
        except Exception:  # noqa: BLE001 - the gate degrades to the declared value
            settings = {}
        if not str(settings.get("handbook_url") or "").strip():
            return _tr(
                "pong.tester.setup_handbook_first",
                locale,
                button=f"**{_tr('pong.settings.btn_handbook', locale)}**",
            )
    name = await _active_season_name(bot, guild_id) or "Test"
    players = await service.engine_roster()
    setup_locale = await _declared_setting(bot, guild_id, service, "locale", "en")
    result = await service.engine_setup(guild_id, name, setup_locale, now=int(time.time()))
    # the registrations' close epoch is the modal's authoritative
    # answer: a given date pins it, an EMPTY answer clears the pin
    # (the standing override, the handbook's sibling key)
    await service.engine_set_registration_ends(
        guild_id, int(ends_at or 0), str(interaction.user.id), int(time.time())
    )
    bridged, bridge_reason = await _bridge_applications(bot, guild_id, players, accept=False)
    bound, bind_reason = await _bridge_bindings(bot, guild_id, players)
    logger.info(
        "PONG ENGINE setup guild=%s tournament=%s imported=%s kept=%s bridged=%s bound=%s ends=%s",
        guild_id,
        result.get("tournament_id"),
        result.get("imported"),
        result.get("kept"),
        bridged,
        bound,
        int(ends_at or 0),
    )
    lines = [
        _tr("pong.engine.setup_name", locale, name=name),
        _tr("pong.engine.setup_imported", locale, count=result["imported"]),
        _tr("pong.engine.setup_kept", locale, count=result["kept"]),
        _tr("pong.engine.setup_bridged", locale, count=bridged),
        _tr("pong.engine.setup_bound", locale, count=bound),
    ]
    if bridge_reason:
        lines.append(_tr("pong.engine.bridge_failed", locale, reason=bridge_reason))
    if bind_reason:
        lines.append(_tr("pong.engine.bind_failed", locale, reason=bind_reason))
    if live is None:
        mention = await _announce_registrations(
            bot,
            service,
            guild_id,
            str(result.get("tournament_id") or ""),
            name,
            int(ends_at or 0),
            setup_locale,
        )
        lines.append(
            _tr("pong.engine.setup_announced", locale, channel=mention)
            if mention
            else _tr("pong.engine.round_no_channel", locale)
        )
    # the boards pick the fresh tournament up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    return "\n".join(lines)


class _SetupModal(discord.ui.Modal):
    """The setup modal: the registrations' close, asked AT the creation.

    The owner's 2026-12-19 direction: the organizer answers "when do
    the registrations close" while the tournament is prepared, so the
    opening announcement and the boards can communicate the time the
    players have. A Discord timestamp off hammertime - the canonical
    input - or a plain ``YYYY-MM-DD HH:MM`` (the declared timezone),
    the same parser the round modal rides. An EMPTY input CLEARS the
    pin: the announcement and the boards hide the close line.
    """

    def __init__(self, bot: Any, service: Any, locale: str, timezone: str) -> None:
        super().__init__(title=_tr("pong.tester.setup_modal_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._timezone = timezone
        self.ends = discord.ui.TextInput(
            label=_tr("pong.tester.setup_modal_label", locale),
            placeholder="<t:1766000000:F> | 2026-12-26 20:30 | (empty = no announced close)",
            required=False,
            min_length=0,
            max_length=64,
        )
        self.add_item(self.ends)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Read the close, then run the setup (gate, create, announce)."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        raw = str(self.ends.value or "").strip()
        at = _parse_schedule_time(raw, self._timezone) if raw else None
        await interaction.response.defer(ephemeral=True)
        if raw and at is None:
            await interaction.followup.send(
                _tr("pong.tester.setup_deadline_bad", locale), ephemeral=True
            )
            return
        try:
            body = await _setup_body(self._bot, self._service, interaction, locale, at)
            await interaction.followup.send(body, ephemeral=True)
            await _post_admin_journal(
                self._bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        locale,
                        action=_tr("pong.journal.step_setup", locale),
                    ),
                    _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                    _tr("pong.journal.at", locale, time=_utc_stamp()),
                ),
            )
        except PongError as exc:
            # the typed door renders its own i18n line
            logger.info("PONG ENGINE setup refused on guild %s: %s", guild_id, exc.code)
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE setup failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )


def _setup_door_handler(bot: Any, service: Any) -> Any:
    """Build the setup door: the registrations' close modal BEFORE any creation.

    The door needs the raw response (a modal rides response.send_modal),
    so it cannot run through the deferring action wrapper: the admin
    guard and the modal are its own. The handbook gate (the refusal
    line) still guards inside the body, before any creation.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        timezone = await _declared_setting(bot, guild_id, service, "timezone", "Europe/Paris")
        await interaction.response.send_modal(_SetupModal(bot, service, locale, timezone))

    return handler


async def _step_validate(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The validate step: the deliberate enrollment plus the panel's accept."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    result = await service.engine_validate(guild_id, str(live["_id"]), now=int(time.time()))
    roster = await service.engine_roster()
    bridged, bridge_reason = await _bridge_applications(bot, guild_id, roster, accept=True)
    bound, bind_reason = await _bridge_bindings(bot, guild_id, roster)
    logger.info(
        "PONG ENGINE validate guild=%s enrolled=%s participants=%s bridged=%s bound=%s",
        guild_id,
        result.get("enrolled"),
        result.get("participants"),
        bridged,
        bound,
    )
    lines = [
        _tr("pong.engine.validate_enrolled", locale, count=result["enrolled"]),
        _tr("pong.engine.validate_participants", locale, count=result["participants"]),
        _tr("pong.engine.validate_bridged", locale, count=bridged),
        _tr("pong.engine.validate_bound", locale, count=bound),
    ]
    if bridge_reason:
        lines.append(_tr("pong.engine.bridge_failed", locale, reason=bridge_reason))
    if bind_reason:
        lines.append(_tr("pong.engine.bind_failed", locale, reason=bind_reason))
    # the boards pick the enrollment up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    return "\n".join(lines)


async def _step_start(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The start step: the registry freezes and seeds the roster."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    result = await service.engine_start(guild_id, str(live["_id"]), now=int(time.time()))
    # the boards pick the running tournament up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    return _tr("pong.engine.start_done", locale, count=len(result["roster"]))


async def _open_round_body(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    *,
    move_policy: str | None,
    deadline: int | None = None,
) -> str:
    """Open the round and render the admin's reply (the shared opening body).

    The ``deadline`` is the organizer's custom close epoch (the opening
    modal's parsed input); None keeps the declared window's computed
    close. The announcement, the intros and the panels read the round
    document's stored epoch either way.
    """
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    round_document = await service.engine_open_round(
        guild_id, str(live["_id"]), now=int(time.time()), move_policy=move_policy, deadline=deadline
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
    round_locale = str(round_document.get("tournament_locale") or "") or guild_locale
    mapping, failed = await _provision_table_salons(bot, service, guild, round_document, round_locale)
    updated = await service.engine_record_channels(guild_id, str(round_document["_id"]), mapping)
    if updated is not None:
        round_document = updated
    mention = await _announce_round(bot, guild_id, round_document, round_locale)
    # the boards follow the opening (best-effort): the planning board
    # starts the round's message, the settings panel and the helper
    # pick the new state up
    await _refresh_planning(bot, guild_id, service)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    await _refresh_caster_panel(bot, guild_id, service)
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
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    *,
    deadline: int | None = None,
) -> None:
    """Ask the admin which movement the round rides (the ephemeral choice).

    The confirm side is the NORMAL montante/descendante over the
    whole chain (the default, rendered first), the cancel side the
    SEMI-BLOCKED 2-table series. The choice's callback defers, opens
    the round with the picked policy and rewrites the question into
    the opening's summary (the journal rides the real opening). The
    opening modal's custom ``deadline`` rides along the same way.
    """

    async def _open(click: discord.Interaction, policy: str) -> None:
        click_locale = _locale(click)
        await click.response.defer()
        try:
            body = await _open_round_body(
                bot, service, click, click_locale, move_policy=policy, deadline=deadline
            )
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


class _RoundModal(discord.ui.Modal):
    """The round's opening modal: the custom deadline (the owner's door).

    The organizer answers "when does this round end" AT the opening
    (the owner's 2026-12-15 direction): a Discord timestamp off
    hammertime - the canonical input - or a plain ``YYYY-MM-DD HH:MM``
    (the declared timezone), the same parser the table scheduling
    rides. An EMPTY input keeps the declared window's computed close.
    The submission opens round 1 straight; a later round asks the
    movement first (the picked policy and the deadline open together).
    """

    def __init__(self, bot: Any, service: Any, locale: str, timezone: str) -> None:
        super().__init__(title=_tr("pong.engine.round_modal_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._timezone = timezone
        self.deadline = discord.ui.TextInput(
            label=_tr("pong.engine.round_modal_label", locale),
            placeholder="<t:1766000000:F> | 2026-12-22 20:30 | (empty = standard window)",
            required=False,
            min_length=0,
            max_length=64,
        )
        self.add_item(self.deadline)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Read the deadline, then open (directly or through the movement)."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        raw = str(self.deadline.value or "").strip()
        at = _parse_schedule_time(raw, self._timezone) if raw else None
        await interaction.response.defer(ephemeral=True)
        if raw and at is None:
            await interaction.followup.send(
                _tr("pong.engine.round_deadline_bad", locale), ephemeral=True
            )
            return
        try:
            preview = await self._service.engine_preview(guild_id)
            if int(preview.get("round") or 1) <= 1:
                body = await _open_round_body(
                    self._bot, self._service, interaction, locale, move_policy=None, deadline=at
                )
                await interaction.followup.send(body, ephemeral=True)
                await _post_admin_journal(
                    self._bot,
                    guild_id,
                    (
                        _tr("pong.journal.action", locale, action=_tr("pong.journal.step_round", locale)),
                        _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                        _tr("pong.journal.at", locale, time=_utc_stamp()),
                    ),
                )
                return
            await _ask_movement(self._bot, self._service, interaction, locale, deadline=at)
        except PongError as exc:
            # the typed door renders its own i18n line (RoundIncomplete & co)
            logger.info("PONG ENGINE round refused on guild %s: %s", guild_id, exc.code)
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning("PONG ENGINE round failed on guild %s: %s", guild_id, reason, exc_info=True)
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )


def _round_door_handler(bot: Any, service: Any) -> Any:
    """Build the round door: the deadline modal BEFORE any opening.

    The door needs the raw response (a modal rides response.send_modal),
    so it cannot run through the deferring action wrapper: the guard,
    the live check and the modal are its own. The engine's
    RoundIncomplete door still guards the double click.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        try:
            live = await service.engine_live(guild_id)
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning("PONG ENGINE round door failed on guild %s: %s", guild_id, reason)
            await interaction.response.send_message(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        if live is None:
            await interaction.response.send_message(
                _tr("pong.engine.setup_first", locale), ephemeral=True
            )
            return
        timezone = await _declared_setting(bot, guild_id, service, "timezone", "Europe/Paris")
        await interaction.response.send_modal(_RoundModal(bot, service, locale, timezone))

    return handler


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


def _role_display_name(key: str) -> str:
    """A declared mod role's display name (the mention's plain fallback)."""
    repo_root = default_repo_root()
    base = repo_root if repo_root is not None else Path.cwd()
    conf = base / "modules" / "mods" / "pong" / "conf" / "mod.yaml"
    data = yaml.safe_load(conf.read_text(encoding="utf-8")) or {}
    for role in data.get("roles") or ():
        if isinstance(role, dict) and str(role.get("key") or "") == key:
            return str(role.get("display_name") or "")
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
    bot: Any,
    service: Any,
    guild: discord.Guild,
    round_document: dict[str, Any],
    locale: str,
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
    blocks the round. The intro renders in the tournament's locale
    (the round document carries it) with the declared settings (the
    handbook link) and the admin role's mention.
    """
    from botforge.discord.channels_platform import DiscordChannelsPlatform

    guild_id = str(guild.id)
    platform = DiscordChannelsPlatform(bot)
    settings: dict[str, Any] = {}
    try:
        settings = dict(await service.engine_declared_settings(guild_id) or {})
    except Exception:  # noqa: BLE001 - the intro degrades without the settings
        logger.warning("PONG ROUND: the declared settings unreadable", exc_info=True)
    admin_mention = await _staff_role_mention(bot, guild_id, "admin") or _role_display_name(
        "admin"
    )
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
                await _apply_table_overwrites(bot, guild, channel, table)
                civdraft = await _table_civdraft(round_document, table)
                await channel.send(
                    _table_intro(
                        round_document,
                        table,
                        locale,
                        civdraft,
                        settings=settings,
                        admin_mention=admin_mention,
                    ),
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
    bot: Any, guild: discord.Guild, channel: discord.TextChannel, table: dict[str, Any]
) -> None:
    """Per-table overwrites: the two players, the casters, the admins.

    A guild administrator bypasses the denies (Discord's rule), so the
    staff keeps watch; the mod-role overwrites land with the waitlist
    pairing ingest. The CASTER and ADMIN roles ride along (owner
    direction 2026-12-15): a caster prepares a table's cast without
    the players' help and an admin arbitrates in place.
    """
    await channel.set_permissions(
        guild.default_role,
        view_channel=False,
        send_messages=False,
        read_message_history=False,
        reason="pong: the table's salon is private to its players",
    )
    for role_key in ("pong_caster", "admin"):
        role_id = await _staff_role_id(bot, str(guild.id), role_key)
        role = guild.get_role(int(role_id)) if role_id.isdigit() else None
        if role is None:
            continue
        await channel.set_permissions(
            role,
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            reason=f"pong: the table's {role_key}",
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
    *,
    settings: dict[str, Any] | None = None,
    admin_mention: str = "",
) -> str:
    """The table salon's opening message (the owner's template, i18n).

    The intro carries the table's whole contract (2026-12-15): the
    round's identity, the two players with their tags and Insights
    links, the map and civ presets, the deadline as a Discord
    timestamp (each viewer reads their own clock), the schedule flow
    (hammertime builds the timestamp, either player sets it, either
    cancels), the handbook line (declared URL + the admin tag) and
    the results flow. The layout reads in short airy sections (the
    owner's 2026-12-15 direction: keep the sense, lighten the form)
    and every URL rides the angle-bracket form - a bare link, never
    a preview card. ``civdraft`` carries the table's DRAWN pool
    preset when the provisioning generated one (the provider seam);
    None falls back to the declared base note. Everything renders
    from the tournament's locale (the round document carries it).
    """
    players = list(table.get("players") or ())
    first = players[0] if players else {}
    second = players[1] if len(players) > 1 else {}
    declared = dict(settings or {})
    deadline = int(round_document.get("deadline") or 0)
    lines = [
        _tr(
            "pong.table.intro_title",
            locale,
            round=int(round_document.get("round") or 0),
            tournament=str(round_document.get("tournament_name") or ""),
        ),
        "",
        _tr("pong.table.intro_players", locale),
    ]
    for side, with_link, no_link in (
        (first, "pong.table.intro_player_a", "pong.table.intro_player_a_no_link"),
        (second, "pong.table.intro_player_b", "pong.table.intro_player_b_no_link"),
    ):
        link = _insights_link(side)
        tag = _player_tag(side)
        if link:
            lines.append(_tr(with_link, locale, tag=tag, link=link))
        else:
            lines.append(_tr(no_link, locale, tag=tag))
    lines.extend(
        (
            "",
            _tr("pong.table.intro_presets", locale),
            _tr(
                "pong.table.intro_map",
                locale,
                preset=_bare_link(
                    str(round_document.get("map_pool_preset") or "")
                    or _tr("pong.engine.preset_missing", locale)
                ),
            ),
            _tr(
                "pong.table.intro_civ",
                locale,
                preset=_bare_link(
                    civdraft if civdraft is not None else _civdraft_note(round_document, locale)
                ),
            ),
        )
    )
    lines.extend(
        (
            "",
            _tr(
                "pong.table.intro_deadline",
                locale,
                deadline=f"<t:{deadline}:F>" if deadline else "-",
            ),
            "",
            _tr(
                "pong.table.intro_schedule_help",
                locale,
                button=f"**{_tr('pong.table.btn_schedule', locale)}**",
            ),
            _tr(
                "pong.table.intro_cancel_help",
                locale,
                button=f"**{_tr('pong.table.btn_schedule_cancel', locale)}**",
            ),
        )
    )
    handbook = str(declared.get("handbook_url") or "")
    if handbook:
        lines.append(
            _tr("pong.table.intro_handbook", locale, url=_bare_link(handbook), admin=admin_mention)
        )
    lines.extend(
        (
            "",
            _tr("pong.table.intro_results", locale),
            _tr("pong.table.intro_results_hint", locale),
            _tr("pong.table.intro_results_flow", locale),
            _tr("pong.table.intro_results_contest", locale),
            "",
            _tr("pong.table.intro_thanks", locale),
        )
    )
    return "\n".join(lines)


async def _announce_round(bot: Any, guild_id: str, round_document: dict[str, Any], locale: str) -> str:
    """Publish the round announcement (the owner's template, i18n).

    The announcement greets the member role, reminds the deadline (a
    Discord timestamp - each viewer reads their own clock) and lists
    the tables with their salons and their two players; the round
    rides the tournament's locale, the platform's footer closes the
    message (the audit trail).
    """
    from botforge.core.ids import footer
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, "mod/pong", "announcements") or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "PONG ROUND: the announcements salon is unusable (stored id %r)", channel_id
        )
        return ""
    deadline = int(round_document.get("deadline") or 0)
    role = await _staff_role_mention(bot, guild_id, "member") or _role_display_name("member")
    round_index = int(round_document.get("round") or 0)
    lines = [
        _tr("pong.engine.announce_title", locale, round=round_index),
        _tr("pong.engine.announce_greeting", locale, role=role),
        _tr(
            "pong.engine.announce_deadline",
            locale,
            deadline=f"<t:{deadline}:F>" if deadline else "-",
        ),
        "",
        _tr("pong.engine.announce_list", locale, round=round_index),
    ]
    for table in round_document.get("tables") or ():
        players = list(table.get("players") or ())
        first = players[0] if players else {}
        second = players[1] if len(players) > 1 else {}
        channel_ref = str(table.get("channel_id") or "")
        mention = f"<#{channel_ref}>" if channel_ref.isdigit() else str(table.get("name") or "")
        lines.append(
            _tr(
                "pong.engine.announce_line",
                locale,
                channel=mention,
                first=_player_tag(first),
                second=_player_tag(second),
            )
        )
    lines.append("")
    lines.append(_tr("pong.engine.announce_closing", locale))
    lines.append(footer(str(round_document.get("tournament_id") or ""), str(round_document.get("_id") or "")))
    try:
        await channel.send("\n".join(lines))
    except Exception:  # noqa: BLE001 - the announcement degrades, the round stands
        logger.warning("PONG ROUND: the announcement failed on guild %s", guild_id, exc_info=True)
        return ""
    return f"<#{channel_id}>"


async def _announce_registrations(
    bot: Any,
    service: Any,
    guild_id: str,
    tournament_id: str,
    name: str,
    ends_at: int,
    locale: str,
) -> str:
    """Publish the enrollment announcement (the owner's template, i18n).

    The owner's 2026-12-19 direction: the registrations' OPENING is
    announced, not only the rounds - the announcement greets the
    member role, carries the registrations' close epoch (a Discord
    timestamp - each viewer reads their own clock; the line hides
    when the organizer pinned none) and the handbook, and points the
    newcomers at the accueil's register door and the root #helper
    tutorial. It rides the tournament's locale like every
    publication, the platform's footer closes the message.
    """
    from botforge.core.ids import footer
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, "mod/pong", "announcements") or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "PONG SETUP: the announcements salon is unusable (stored id %r)", channel_id
        )
        return ""
    accueil_id = str(await stored_channel_id(guild_id, "mod/pong", "general") or "")
    accueil = f"<#{accueil_id}>" if accueil_id.isdigit() else "**general**"
    helper_id = str(await stored_channel_id(guild_id, "root", "helper") or "")
    helper = f"<#{helper_id}>" if helper_id.isdigit() else "**helper**"
    settings: dict[str, Any] = {}
    try:
        settings = dict(await service.engine_declared_settings(guild_id) or {})
    except Exception:  # noqa: BLE001 - the handbook line degrades to the placeholder
        settings = {}
    handbook = str(settings.get("handbook_url") or "")
    role = await _staff_role_mention(bot, guild_id, "member") or _role_display_name("member")
    lines = [
        _tr("pong.engine.announce_reg_title", locale, tournament=name),
        _tr("pong.engine.announce_reg_greeting", locale, role=role),
    ]
    if ends_at:
        lines.append(
            _tr("pong.engine.announce_reg_deadline", locale, deadline=f"<t:{ends_at}:F>")
        )
    lines.extend(
        (
            _tr("pong.engine.announce_reg_how", locale, accueil=accueil),
            _tr("pong.engine.announce_reg_helper", locale, helper=helper),
            _tr(
                "pong.engine.announce_reg_handbook",
                locale,
                handbook=_bare_link(handbook) if handbook else "-",
            ),
            "",
            _tr("pong.engine.announce_reg_closing", locale),
            footer(tournament_id),
        )
    )
    try:
        await channel.send("\n".join(lines))
    except Exception:  # noqa: BLE001 - the announcement degrades, the setup stands
        logger.warning("PONG SETUP: the announcement failed on guild %s", guild_id, exc_info=True)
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
