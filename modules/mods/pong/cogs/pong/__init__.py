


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
the declared journal-admin salon (admin_log); a contest publishes the
red flag in the salon with the declared admin role TAGGED (the
owner's 2026-12-23 evening direction: the ping - not the bare name -
carries the arbitration call); the schedule button
opens the appointment's doors (either player proposes the match's
date - a Discord timestamp off hammertime - the OTHER player signs
the proposal, either player cancels) and every move publishes in the
salon (the proposal tags the opponent, the signature and the cancel
announce themselves - the owner's 2026-12-23 evening direction: the
room follows the appointment's life) and the 📅
planning board follows (one pinned message per round, the CONFIRMED
matches sorted chronologically, a bare proposal stays off the board,
a played match leaves the board).
The ⚙️ paramètres salon carries the settings panel (a pinned state
message plus seven doors: CONFIGURE the tournament - the round 28
wizard, its modal pre-filled with the standing configuration so an
existing tournament reconfigures without redoing the path, the
handbook a wizard field since 2026-12-20 - preview the draw, open
the round (through the deadline modal; round 2+ asks the movement
first), close it, start the registrations then the tournament (the
label follows the live answer), purge the archives ahead of the
retention, refresh the live elo) and the 🤖
bot-commands salon carries the pinned helper (the
running tournament, where to register, the flows, the links -
refreshed at every lifecycle move); the multi-step flows
(round options) ride the wizard engine with the next ingest
(D-PONG-028). The player-facing registration stays on the platform's
seasonal panels (P3): the imported roster is mirrored onto the season
stack so the panels' candidate/participant counts stay the truth.
The owner's 2026-12-21 directions: the register door keeps the two
stores ONE truth (a newcomer lands the engine's seat AND the platform's
pending application, a recognized CANDIDATE gets their own withdrawal -
both sides leave together, the seat re-opens on the next
registration), the TEST roster rides the 🧪 tester door alone (the ⚙️
prod wizard opens on the players' own registrations), and the draw
preview runs during the registrations too (the round-1 projection off
the current candidates).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable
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
from botforge.mods.pong.engine import civs_for_bo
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


async def _withdraw_platform_side(bot: Any, guild_id: str, discord_id: str) -> None:
    """Withdraw the platform's pending application (the two stores' second half).

    The owner's 2026-12-21 direction: the tournament's roster and the
    platform's applications are ONE truth seen twice - every departure
    (the candidate's own click, the enrolled player's mid-run exit,
    the admin's forced one, the Discord-leave sweep) drops the
    platform's pending application and the roles follow. Best-effort:
    a failure logs, the engine's answer still reads.
    """
    try:
        from botforge.discord.season_panels import (
            _find_application,
            _refresh_all_season_posts,
            _sync_season_roles,
        )

        stack = _season_stack(bot, guild_id)
        if stack is not None:
            existing = await _find_application(stack, guild_id, discord_id)
            if existing is not None:
                await stack.enrollment.withdraw(str(getattr(existing, "application_id", "")))
        await _sync_season_roles(bot, "pong", guild_id, discord_id, "withdrawn")
        await _refresh_all_season_posts(bot, guild_id, "pong")
    except Exception:  # noqa: BLE001 - the platform side degrades, the engine answer stands
        logger.warning(
            "PONG REGISTER: the platform withdraw skipped on guild %s", guild_id, exc_info=True
        )


async def _sync_waitlist_role(bot: Any, guild_id: str, discord_id: str, waitlisted: bool) -> None:
    """Sync the declared waitlist role with a mid-run seat's waiting state.

    The owner's 2026-12-28 evening direction: the mid-tournament
    waitlist lives on the mod's own store - the platform's registry
    holds no mid-run entry door and its panels cannot badge one, so
    the waiting player rides the declared ``pong_waitlist`` role
    instead (the workaround until the platform's own late-entry door
    lands). Best-effort: a failure logs, the engine's answer stands.
    """
    resolver = getattr(bot, "mod_roles_service", None)
    if resolver is None:
        return
    try:
        value = resolver.resolve_role_id(guild_id, "pong", "pong_waitlist")
        if hasattr(value, "__await__"):
            value = await value
        role_id = str(value or "")
        if not role_id.isdigit():
            return
        if waitlisted:
            await resolver.assign_platform_role(guild_id, discord_id, role_id, "", "pong_waitlist")
        else:
            await resolver.remove_platform_role(guild_id, discord_id, role_id, "", "pong_waitlist")
    except Exception:  # noqa: BLE001 - the role sync degrades, the seat stands
        logger.warning(
            "PONG REGISTER: the waitlist role sync skipped on guild %s", guild_id, exc_info=True
        )


async def _depart_enrolled_seat(
    bot: Any, service: Any, guild_id: str, discord_id: str, locale: str
) -> str:
    """Depart one enrolled seat mid-run (the register door's own exit, 2026-12-28).

    The owner's 2026-12-28 direction: the enrolled player leaves on
    their own click while the tournament runs - the seat ends at the
    CLOSE of the current round (the next pairing turns it into a
    forfait ghost and the waitlist's head steps in), the round still
    being played counts. The engine's depart_seat door owns the move,
    the platform side follows best-effort and the journal reads the
    seat's own move (the 2026-12-27 precedent) in the tournament's
    language with the UTC stamp.
    """
    try:
        outcome = await service.engine_depart_seat(guild_id, discord_id, int(time.time()))
    except Exception as exc:  # noqa: BLE001 - the door replies, never crashes
        logger.warning(
            "PONG REGISTER: the mid-run departure failed on guild %s: %s",
            guild_id,
            str(exc)[:180],
        )
        return _tr("pong.errors.unexpected", locale)
    if not outcome.get("departed"):
        return _tr("pong.register.withdraw_none", locale)
    await _withdraw_platform_side(bot, guild_id, discord_id)
    # the journal reads the seat's own move (the door that owns the
    # departure posts its trace, the 2026-12-25 precedent)
    journal_locale = await stored_guild_locale(bot, guild_id)
    await _post_admin_journal(
        bot,
        guild_id,
        (
            _tr("pong.journal.departed", journal_locale, player=f"<@{discord_id}>"),
            _tr("pong.journal.at", journal_locale, time=_utc_stamp()),
        ),
    )
    return _tr("pong.register.withdrawn_running", locale)


async def _sweep_departed_members(
    bot: Any, service: Any, guild: Any, locale: str
) -> list[str]:
    """Depart the seats whose player left the Discord (the owner's 2026-12-28 direction).

    The preview and the opening sweep the seated roster first: every
    ENROLLED player and every CANDIDATE whose Discord member is gone
    departs on the spot (the engine's own door - the enrolled seat
    ends at the round's close, the candidate's registration cancels).
    The journal-admin reads each departure with the player's name and
    Discord tag (the organizer's blacklist stays their own call), and
    the returned lines ride the caller's reply so the clicker reads
    who left. Best-effort per seat: a failure logs and the sweep goes
    on (never the door).
    """
    guild_id = str(guild.id)
    lines: list[str] = []
    try:
        seats = list(await service.engine_sweep_roster(guild_id))
    except Exception:  # noqa: BLE001 - the roster read degrades to a silent sweep
        logger.warning("PONG SWEEP: the roster read failed on guild %s", guild_id, exc_info=True)
        return lines
    for seat in seats:
        discord_id = str(seat.get("discord_id") or "")
        if not discord_id.isdigit():
            continue
        if guild.get_member(int(discord_id)) is not None:
            continue
        try:
            outcome = await service.engine_depart_seat(guild_id, discord_id, int(time.time()))
        except Exception:  # noqa: BLE001 - one seat's failure never stops the sweep
            logger.warning(
                "PONG SWEEP: the departure failed for %s on guild %s",
                discord_id,
                guild_id,
                exc_info=True,
            )
            continue
        if not outcome.get("departed"):
            continue
        seat_state = str(seat.get("state") or "")
        if seat_state in ("waitlist", "admitted"):
            # the mid-tournament waitlist seat rides the mod's own
            # store - the Discord-leave sweep drops its declared
            # role too (the platform never held the entry)
            await _sync_waitlist_role(bot, guild_id, discord_id, False)
        name = str(seat.get("display_name") or "") or discord_id
        tag = f"{name} (<@{discord_id}>)"
        journal_locale = await stored_guild_locale(bot, guild_id)
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr("pong.journal.swept", journal_locale, player=tag),
                _tr("pong.journal.at", journal_locale, time=_utc_stamp()),
            ),
        )
        lines.append(_tr("pong.engine.swept_line", locale, player=tag))
    return lines


async def _withdraw_candidate(
    bot: Any, service: Any, guild_id: str, discord_id: str, locale: str
) -> str:
    """Withdraw a candidate's seat on BOTH stores (the door's own exit).

    The owner's 2026-12-21 direction: the tournament's roster and the
    platform's applications are ONE truth seen twice - the withdrawal
    departs the engine's seat (the registry's re-apply rule re-opens
    it in place on the next registration) and withdraws the platform's
    pending application (the pin drops the name, the roles follow).
    The platform side is best-effort: a failure logs, the engine's
    answer still reads.
    """
    try:
        outcome = await service.engine_withdraw_candidate(guild_id, discord_id, int(time.time()))
    except Exception as exc:  # noqa: BLE001 - the door replies, never crashes
        logger.warning(
            "PONG REGISTER: the withdraw failed on guild %s: %s", guild_id, str(exc)[:180]
        )
        return _tr("pong.errors.unexpected", locale)
    if not outcome.get("withdrawn"):
        reason = str(outcome.get("reason") or "")
        if reason == "enrolled":
            return _tr("pong.register.withdraw_enrolled", locale)
        return _tr("pong.register.withdraw_none", locale)
    if str(outcome.get("state") or "") == "waitlist":
        # the owner's 2026-12-28 evening direction: a WAITLIST seat
        # never rode the platform - the waiting entry lives on the
        # mod's own store, so the withdrawal drops the declared
        # waitlist role and answers its own line (no platform
        # application, no platform journal)
        await _sync_waitlist_role(bot, guild_id, discord_id, False)
        return _tr("pong.register.withdrawn_waitlist", locale)
    await _withdraw_platform_side(bot, guild_id, discord_id)
    # the owner's 2026-12-27 direction: the journal reads the seats'
    # own moves too - a registration and a withdrawal leave their
    # trace beside the admin moves (the 2026-12-25 precedent: the
    # post rides the door that owns the move, renders in the
    # tournament's language and degrades quietly - never the seat)
    withdraw_journal_locale = await stored_guild_locale(bot, guild_id)
    await _post_admin_journal(
        bot,
        guild_id,
        (
            _tr(
                "pong.journal.withdrawn",
                withdraw_journal_locale,
                player=f"<@{discord_id}>",
            ),
            _tr("pong.journal.at", withdraw_journal_locale, time=_utc_stamp()),
        ),
    )
    return _tr("pong.register.withdrawn", locale)


async def _bound_aoe2_profile(interaction: discord.Interaction, discord_id: str) -> tuple[dict[str, Any], bool]:
    """Resolve the player's platform-bound aoe2 profile at the door.

    The owner's 2026-12-21 evening direction: no seat without the
    tournament's own game account - the aoe2 relic id bound on the
    platform is the level source (an unbound player reads unknown to
    the elo refresh forever). Returns (profile, checked): the profile
    carries the bound relic id when one stands, checked tells whether
    the registration seam answered at all - an unreachable service
    never blocks the door (the best-effort degradation stands).
    """
    profile: dict[str, Any] = {}
    try:
        registration = getattr(interaction.client, "registration_service", None)
        if registration is not None:
            for binding in await registration.list_bindings(discord_id):
                bound_id = str((binding or {}).get("profile_id") or "")
                if bound_id and str((binding or {}).get("game_key") or "") == "aoe2":
                    profile = {"profile_id": bound_id}
                    break
            return profile, True
    except Exception:  # noqa: BLE001 - the lookup degrades to the bare seat
        logger.warning(
            "PONG REGISTER: the binding lookup failed for %s", discord_id, exc_info=True
        )
    return profile, False


def _register_handler(service: Any) -> Any:
    """Build the register action handler over the mod's callable surface."""

    async def handler(interaction: discord.Interaction) -> None:
        """The roster-aware registration front door (one ephemeral flow).

        The owner's 2026-12-17 direction: a player the live tournament
        already knows (the imported roster) is recognized on the spot -
        one click, their nickname, their seat, no consent form to scare
        the uneasy ones; a newcomer rides the consent gate and lands a
        CANDIDATE seat the organizer's validation enrolls. The evening
        direction: the newcomer's seat REQUIRES the aoe2 profile bound
        on the platform - no account, no seat (the level source).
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
            if state == "departing":
                # the owner's 2026-12-28 evening direction: a deferred
                # mid-run departure returns on its own click - the
                # re-entry cancels the pending departure, the seat
                # keeps its exact place and its played round result
                # counts; the confirmation asks before the move lands
                # (a re-entry is never accidental)
                reentry_name = str(known.get("display_name") or "")

                async def on_reenter(click: discord.Interaction) -> None:
                    # the re-entry writes the store before its answer -
                    # the click defers FIRST (Discord's 3-second rule,
                    # the 6c2e218 precedent), then the followup rewrites
                    # the question into the outcome (view=None)
                    await click.response.defer()
                    content = ""
                    try:
                        outcome = await service.engine_register_candidate(
                            guild_id, discord_id, reentry_name, int(time.time())
                        )
                        if outcome.get("reentered"):
                            # the seat walks back in - the season's
                            # member role follows (the departure had
                            # dropped it, best-effort) and the journal
                            # reads the move in the tournament's
                            # language (the door that owns it posts it)
                            try:
                                from botforge.discord.season_panels import _sync_season_roles

                                await _sync_season_roles(
                                    interaction.client, "pong", guild_id, discord_id, "accepted"
                                )
                            except Exception:  # noqa: BLE001 - the role degrades, the seat stands
                                logger.warning(
                                    "PONG REGISTER: the re-entry role sync failed on guild %s",
                                    guild_id,
                                    exc_info=True,
                                )
                            journal_locale = await stored_guild_locale(
                                interaction.client, guild_id
                            )
                            await _post_admin_journal(
                                interaction.client,
                                guild_id,
                                (
                                    _tr(
                                        "pong.journal.readmitted",
                                        journal_locale,
                                        player=f"<@{discord_id}>",
                                    ),
                                    _tr(
                                        "pong.journal.at",
                                        journal_locale,
                                        time=_utc_stamp(),
                                    ),
                                ),
                            )
                            content = _tr("pong.register.reentered", locale)
                        else:
                            content = _tr("pong.register.departing", locale)
                    except Exception as exc:  # noqa: BLE001 - the door replies, never crashes
                        logger.warning(
                            "PONG REGISTER: the re-entry failed on guild %s: %s",
                            guild_id,
                            str(exc)[:180],
                        )
                        content = _tr("pong.errors.unexpected", locale)
                    await click.followup.edit_message(click.message.id, content=content, view=None)

                async def on_let_go(click: discord.Interaction) -> None:
                    await click.response.edit_message(
                        content=_tr("pong.register.departing", locale), view=None
                    )

                await interaction.response.send_message(
                    _tr("pong.register.reentry_ask", locale, name=reentry_name),
                    view=ConfirmationView(
                        mod="pong",
                        confirm_label=_tr("pong.register.reentry_confirm", locale),
                        cancel_label=_tr("pong.register.reentry_let_go", locale),
                        on_confirm=on_reenter,
                        on_cancel=on_let_go,
                    ),
                    ephemeral=True,
                )
                return
            if state == "candidate":
                # the owner's 2026-12-21 direction: the two stores stay
                # ONE truth for the RECOGNIZED candidate too - a seat
                # that predates the newcomer bridge (or a withdrawn
                # application) re-lands its platform application here,
                # idempotently: the candidates pin picks them up and
                # the organizer's validation accepts them all anyway
                try:
                    await _bridge_applications(
                        interaction.client, guild_id, [known], accept=False
                    )
                    from botforge.discord.season_panels import _refresh_all_season_posts

                    await _refresh_all_season_posts(interaction.client, guild_id, "pong")
                except Exception:  # noqa: BLE001 - the bridge degrades, the door keeps going
                    logger.warning(
                        "PONG REGISTER: the recognized candidate bridge failed on guild %s",
                        guild_id,
                        exc_info=True,
                    )
            if state in ("enrolled", "admitted"):
                # D-PONG-023, amended 2026-12-22 then 2026-12-28: while
                # the window of registrations stands the ENROLLED player
                # leaves on their own click (the same withdrawal flow the
                # candidates ride below); once the tournament runs they
                # still leave on their own click, the seat now ending at
                # the CLOSE of the current round (the owner's
                # mid-tournament direction - the forfait ghost and the
                # waitlist's step-in replace the arbitration line). The
                # 2026-12-28 evening amendment: an ADMITTED late seat
                # rides the same branch - the seat holds until the
                # round's pairing walks it (the same deferred depart)
                enrolling = False
                try:
                    live = await service.engine_live(guild_id)
                    enrolling = bool(live) and str(live.get("state") or "") == "enrolling"
                except Exception:  # noqa: BLE001 - the window check degrades to the arbitration line
                    logger.warning(
                        "PONG REGISTER: the live lookup failed on guild %s",
                        guild_id,
                        exc_info=True,
                    )
                if not enrolling or state == "admitted":
                    # the owner's 2026-12-28 direction: the enrolled
                    # player leaves on their own click while the
                    # tournament runs too - the seat ends at the CLOSE
                    # of the current round (the next pairing ghosts it
                    # and the waitlist's head steps in), the round still
                    # being played counts; the confirmation asks before
                    # the move lands (a departure is never accidental)
                    async def on_depart(click: discord.Interaction) -> None:
                        # the departure writes BOTH stores before its
                        # answer - the click defers FIRST (Discord's
                        # 3-second rule, the 6c2e218 precedent), then
                        # the followup rewrites the question into the
                        # confirmation (view=None - no second click)
                        await click.response.defer()
                        content = await _depart_enrolled_seat(
                            interaction.client, service, guild_id, discord_id, locale
                        )
                        await click.followup.edit_message(
                            click.message.id, content=content, view=None
                        )

                    async def on_stay_running(click: discord.Interaction) -> None:
                        await click.response.edit_message(
                            content=_tr(
                                "pong.register.known_enrolled",
                                locale,
                                name=str(known.get("display_name") or ""),
                            ),
                            view=None,
                        )

                    await interaction.response.send_message(
                        _tr(
                            "pong.register.withdraw_ask_running",
                            locale,
                            name=str(known.get("display_name") or ""),
                        ),
                        view=ConfirmationView(
                            mod="pong",
                            confirm_label=_tr("pong.register.withdraw", locale),
                            cancel_label=_tr("pong.register.stay", locale),
                            on_confirm=on_depart,
                            on_cancel=on_stay_running,
                        ),
                        ephemeral=True,
                    )
                    return
            # the owner's 2026-12-21 direction: a CANDIDATE may leave on
            # their own - the door offers the withdrawal beside the
            # recognition, and the departed seat re-opens on the next
            # registration (the registry's own re-apply rule)
            async def on_withdraw(click: discord.Interaction) -> None:
                # the withdrawal writes BOTH stores before its answer -
                # the click defers FIRST (Discord's 3-second rule, the
                # 6c2e218 precedent), then the followup rewrites the
                # question into the confirmation (view=None - the
                # button cannot ride a second click)
                await click.response.defer()
                content = await _withdraw_candidate(
                    interaction.client, service, guild_id, discord_id, locale
                )
                await click.followup.edit_message(
                    click.message.id, content=content, view=None
                )

            async def on_stay(click: discord.Interaction) -> None:
                known_state = str(known.get("state") or "")
                stay_key = (
                    "pong.register.known_waitlist"
                    if known_state == "waitlist"
                    else "pong.register.known_enrolled"
                    if known_state == "enrolled"
                    else "pong.register.known_candidate"
                )
                await click.response.edit_message(
                    content=_tr(
                        stay_key,
                        locale,
                        name=str(known.get("display_name") or ""),
                    ),
                    view=None,
                )

            view = ConfirmationView(
                mod="pong",
                confirm_label=_tr("pong.register.withdraw", locale),
                cancel_label=_tr("pong.register.stay", locale),
                on_confirm=on_withdraw,
                on_cancel=on_stay,
            )
            await interaction.response.send_message(
                _tr(
                    "pong.register.withdraw_ask",
                    locale,
                    name=str(known.get("display_name") or ""),
                ),
                view=view,
                ephemeral=True,
            )
            return

        # the owner's 2026-12-21 evening direction: no seat without the
        # tournament's own game account - the door refuses BEFORE the
        # consent question (no consent stored for a seat that cannot
        # land), the honest line points at the profile flow; an
        # unreachable registration seam never blocks the door
        profile, bindings_checked = await _bound_aoe2_profile(interaction, discord_id)
        if bindings_checked and not profile:
            await interaction.response.send_message(
                _tr("pong.register.needs_profile", locale), ephemeral=True
            )
            return

        async def _finish(click: discord.Interaction, consent: bool) -> None:
            # the consenting landing writes BOTH stores before its
            # answer - the click defers FIRST (Discord's 3-second rule,
            # the 6c2e218 precedent), the followup rewrites the
            # question into the outcome (view=None - no second click)
            await click.response.defer()
            result = await service.register_player(guild_id, discord_id, consent)
            joined: dict[str, Any] | None = None
            if consent:
                # the consenting newcomer joins the live tournament as a
                # candidate (2026-12-17): the organizer's validation
                # enrolls. The seat carries the aoe2 profile resolved at
                # the door (2026-12-21): the bound relic id seeds the
                # engine seat so the enrollment's own elo refresh
                # fetches their live level - and the door's guard above
                # guarantees a binding stands when the seam answered
                try:
                    joined = await service.engine_register_candidate(
                        guild_id,
                        discord_id,
                        str(interaction.user.display_name),
                        int(time.time()),
                        profile=profile,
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
                joined_state = str(joined.get("state") or "")
                if joined_state == "waitlist":
                    # the owner's 2026-12-28 evening direction: the
                    # RUNNING tournament's newcomer lands the
                    # mid-tournament WAITLIST - the waiting seat lives
                    # on the mod's own store (the platform's registry
                    # holds no mid-run entry door), so the platform
                    # never sees a pending application; the declared
                    # waitlist role badges them until a pair forms and
                    # the next round's pairing seats them
                    content = _tr("pong.register.waitlisted", locale)
                    await _sync_waitlist_role(interaction.client, guild_id, discord_id, True)
                    waitlist_journal_locale = await stored_guild_locale(
                        interaction.client, guild_id
                    )
                    await _post_admin_journal(
                        interaction.client,
                        guild_id,
                        (
                            _tr(
                                "pong.journal.waitlisted",
                                waitlist_journal_locale,
                                player=f"<@{discord_id}>",
                            ),
                            _tr(
                                "pong.journal.at",
                                waitlist_journal_locale,
                                time=_utc_stamp(),
                            ),
                        ),
                    )
                elif joined.get("reentered"):
                    # the departed ADMITTED seat that still reads on the
                    # live round returns in place - the seat re-admits,
                    # the played result counts; the member role follows
                    # (the departure had dropped it, best-effort) and
                    # the journal reads the move (never the platform -
                    # the late seat never rode it)
                    content = _tr("pong.register.reentered", locale)
                    try:
                        from botforge.discord.season_panels import _sync_season_roles

                        await _sync_season_roles(
                            interaction.client, "pong", guild_id, discord_id, "accepted"
                        )
                    except Exception:  # noqa: BLE001 - the role degrades, the seat stands
                        logger.warning(
                            "PONG REGISTER: the re-entry role sync failed on guild %s",
                            guild_id,
                            exc_info=True,
                        )
                    reentry_journal_locale = await stored_guild_locale(
                        interaction.client, guild_id
                    )
                    await _post_admin_journal(
                        interaction.client,
                        guild_id,
                        (
                            _tr(
                                "pong.journal.readmitted",
                                reentry_journal_locale,
                                player=f"<@{discord_id}>",
                            ),
                            _tr(
                                "pong.journal.at",
                                reentry_journal_locale,
                                time=_utc_stamp(),
                            ),
                        ),
                    )
                else:
                    content = _tr("pong.register.candidate", locale)
                    # the owner's 2026-12-21 direction: the two stores stay
                    # ONE truth - the fresh candidate lands a pending
                    # application on the platform too (the candidats pin
                    # shows them, the organizer's validation accepts them)
                    try:
                        await _bridge_applications(
                            interaction.client,
                            guild_id,
                            [
                                {
                                    "discord_id": discord_id,
                                    "display_name": str(interaction.user.display_name),
                                    "profile": {},
                                }
                            ],
                            accept=False,
                        )
                        from botforge.discord.season_panels import _refresh_all_season_posts

                        await _refresh_all_season_posts(interaction.client, guild_id, "pong")
                    except Exception:  # noqa: BLE001 - the bridge degrades, the seat stands
                        logger.warning(
                            "PONG REGISTER: the candidate bridge failed on guild %s",
                            guild_id,
                            exc_info=True,
                        )
                    # the owner's 2026-12-27 direction: the journal reads
                    # the seats' own moves too - the inscription posts its
                    # trace from the consent flow's own door (the move and
                    # its trace never drift apart, the 2026-12-25
                    # precedent), in the tournament's language, degrading
                    # quietly like the bridge above (never the seat)
                    register_journal_locale = await stored_guild_locale(
                        interaction.client, guild_id
                    )
                    await _post_admin_journal(
                        interaction.client,
                        guild_id,
                        (
                            _tr(
                                "pong.journal.registered",
                                register_journal_locale,
                                player=f"<@{discord_id}>",
                            ),
                            _tr(
                                "pong.journal.at",
                                register_journal_locale,
                                time=_utc_stamp(),
                            ),
                        ),
                    )
            await click.followup.edit_message(click.message.id, content=content, view=None)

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


async def _sync_season_with_tournament(
    bot: Any, guild_id: str, service: Any, fallback_name: str = ""
) -> None:
    """Land the tournament's lifecycle on the platform's season (best-effort).

    The owner's 2026-12-21 direction: the saisons view MIRRORS the
    tournament - the moment the wizard opens the registrations the
    tournament IS the visible season (the panel's phase reads
    "Inscriptions ouvertes", the name the tournament's own), the
    freeze turns it "Ouverte", and the teardown closes it (the
    create gate frees for the next one). The season rides the mod's
    own stack: a live tournament reuses (or creates) the season, no
    live tournament ENDS a standing one. The whole sync is
    best-effort - a failure never blocks the tournament's action,
    and the platform's 5-minute season refresher heals the pins.
    """
    stack = _season_stack(bot, guild_id)
    if stack is None:
        return
    try:
        live = await service.engine_live(guild_id)
    except Exception:  # noqa: BLE001 - the sync degrades quietly
        live = None
    try:
        active = await stack.active_season()
    except Exception:  # noqa: BLE001 - the sync degrades quietly
        active = None
    now = int(time.time())
    try:
        if live is None:
            # no live tournament: a standing season closes (the create
            # gate frees - the next wizard run opens the fresh season)
            if active is not None:
                await _land_season_state(bot, guild_id, stack, active, "fermee", now)
            return
        name = str(live.get("name") or fallback_name or "Pong")
        phase = "inscriptions" if str(live.get("state") or "") == "enrolling" else "ouverte"
        if active is None:
            active = await stack.seasons.create_season(stack.scope, name, None, now)
        await _land_season_state(bot, guild_id, stack, active, phase, now, name=name)
    except Exception:  # noqa: BLE001 - the season mirror degrades, the tournament stands
        logger.warning("PONG SEASON: the tournament sync failed on guild %s", guild_id, exc_info=True)


async def _land_season_state(
    bot: Any,
    guild_id: str,
    stack: Any,
    season: Any,
    phase: str,
    now: int,
    name: str = "",
) -> None:
    """Write the season's public face: the config the panels read, the service state.

    The saisons panel reads its phase and its name from the season
    config (the mod's state cache, the ``season-config:<id>`` key)
    and its live answer from the season service - the SAME doors the
    admin bar's phase buttons drive. ``ouverte`` ACTIVATES the season
    and ``fermee`` ENDS it (the create gate frees); the other phases
    keep the service's standing state. The pins pick the change up
    immediately (the panels' own refresh), the 5-minute refresher
    heals any miss.
    """
    season_id = str(getattr(season, "id", "") or "")
    if not season_id:
        return
    state_service = getattr(bot, "state_service", None)
    if state_service is not None:
        from botforge.core.services.mod_storage import ModStateCache

        cache = ModStateCache(state_service, "pong")
        config = dict(await cache.get(f"season-config:{season_id}") or {})
        config["season_id"] = season_id
        config["phase"] = phase
        if name:
            config["name"] = name
        await cache.set(f"season-config:{season_id}", config)
    try:
        if phase == "ouverte":
            await stack.seasons.activate_season(season_id, now)
        elif phase == "fermee":
            await stack.seasons.end_season(season_id, now)
    except Exception:  # noqa: BLE001 - already in the target state, best-effort
        logger.info(
            "PONG SEASON: the %s transition skipped on season %s", phase, season_id, exc_info=True
        )
    try:
        from botforge.discord.season_panels import _refresh_all_season_posts

        await _refresh_all_season_posts(bot, guild_id, "pong")
    except Exception:  # noqa: BLE001 - the refresher owns the fallback
        logger.info("PONG SEASON: the pins refresh skipped on guild %s", guild_id, exc_info=True)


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


async def _unbound_seat_names(bot: Any, roster: list[dict[str, Any]]) -> list[str]:
    """Name the seats whose linked aoe2 account left the player's bindings.

    The deleted-account case (the monkey-test report, 2026-12-22): the
    seat keeps the relic id the door resolved, but the player removed
    the account afterwards - the adoption bridge re-binds it at the
    validation. The names give the organizer the honest line; an
    unreadable registration seam answers empty (never blocks the step).
    """
    registration = getattr(bot, "registration_service", None)
    if registration is None:
        return []
    names: list[str] = []
    for player in roster or ():
        discord_id = str(player.get("discord_id") or "")
        profile_id = str((player.get("profile") or {}).get("profile_id") or "")
        if not discord_id or not profile_id:
            continue
        try:
            bindings = await registration.list_bindings(discord_id)
        except Exception:  # noqa: BLE001 - the honesty degrades, the step stands
            continue
        if not any(str(item.get("profile_id") or "") == profile_id for item in bindings or ()):
            names.append(str(player.get("display_name") or discord_id))
    return names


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
    *,
    name: str | None = None,
    handbook: str | None = None,
    setup_locale: str | None = None,
    draft_map_preset: str | None = None,
    civ_draft_base_preset: str | None = None,
    bo_format: int | None = None,
    timezone: str | None = None,
    import_roster: bool = True,
) -> str:
    """The setup step: the gate, the pins, the live tournament, the announcement.

    The owner's 2026-12-20 direction: the wizard's answers ride the
    body - the NAME (empty keeps the active season's), the handbook
    link (pinned BEFORE the gate reads, so the wizard's own answer
    opens the door), the tournament's LANGUAGE (a wizard pick, the
    declared ``locale`` the fallback - never the clicker's client
    language: every publication renders in the tournament's own
    language, D-PONG-040), and the FORMAT pin (the map/civ draft
    presets, the BO, its civ count, the deadline timezone - the
    standing override's newest doors).

    The owner's 2026-12-20 reconfigure direction: the wizard's fields
    arrive PRE-FILLED with the standing configuration (the effective
    settings, the live tournament's own name and language), so the
    Configure door edits an existing tournament without redoing the
    path. The handbook is the wizard's field alone since the ⚙️ door
    retired (2026-12-20): the pre-filled answer is the whole truth -
    an EMPTY answer on a live tournament CLEARS the pin (the field
    carries the standing value, so an empty submit is the organizer's
    deliberate edit, never an accident).

    The owner's 2026-12-19 direction stands: the registrations never
    open behind an unpublished handbook (the gate refuses BEFORE any
    creation), and the opening itself is ANNOUNCED - the enrollment
    announcement greets the member role, carries the registrations'
    close epoch and the handbook, and points the newcomers at the
    accueil's register door and the root #helper tutorial. The
    announcement rides the FRESH creation only: a re-click on an
    existing tournament refreshes the boards, never re-announces.

    The owner's 2026-12-21 direction: the test roster rides the 🧪
    tester door ALONE - the PROD wizard (``import_roster`` False)
    opens the tournament on the players' own registrations, the
    roster never lands uninvited.

    The owner's 2026-12-21 incident report adds the ORIGIN rails: a
    tournament born in one panel is that panel's alone - the 🧪 wizard
    refuses to touch a PROD-born tournament (the door that wiped one
    whole), the ⚙️ wizard refuses to touch a TESTER-born one (the
    test tournament leaves through the 🧪 cleanup, never through a
    prod reconfigure). The fresh creation carries the door's own
    origin (``from_tester``), the roster import rides a TESTER-born
    creation alone.
    """
    guild_id = str(interaction.guild_id or "")
    admin_id = str(interaction.user.id)
    now = int(time.time())
    live = await service.engine_live(guild_id)
    if live is not None:
        # the owner's 2026-12-21 incident report: each panel owns its
        # OWN tournament - the origin is fixed at birth and no wizard
        # ever crosses it (the 🧪 door once reconfigured, and wiped
        # through its cleanup, a standing PROD tournament)
        born_test = bool(live.get("from_tester"))
        if born_test and not import_roster:
            return _tr("pong.settings.prod_refuses_test", locale)
        if not born_test and import_roster:
            return _tr("pong.settings.test_refuses_prod", locale)
    if live is None:
        # the wizard's handbook pin lands BEFORE the gate reads: the
        # link answered in the modal IS the gate's own input, a re-read
        # picks the fresh pin up (an EMPTY answer clears the pin and
        # the gate refuses - the honest door)
        if handbook is not None:
            await service.engine_set_handbook(guild_id, str(handbook), admin_id, now)
        settings: dict[str, Any] = {}
        try:
            settings = dict(await service.engine_declared_settings(guild_id) or {})
        except Exception:  # noqa: BLE001 - the gate degrades to the declared value
            settings = {}
        if not str(settings.get("handbook_url") or "").strip():
            return _tr(
                "pong.tester.setup_handbook_first",
                locale,
                button=f"**{_tr('pong.settings.btn_setup', locale)}**",
            )
    elif handbook is not None:
        # a re-run re-pins the PRE-FILLED field's whole truth: an
        # empty answer clears the pin (the wizard owns the clear since
        # the ⚙️ handbook door retired, 2026-12-20)
        await service.engine_set_handbook(guild_id, str(handbook), admin_id, now)
    tournament_name = str(name or "").strip() or await _active_season_name(bot, guild_id) or "Test"
    # the owner's 2026-12-21 direction: the test roster rides the 🧪
    # tester door ALONE - the prod wizard (⚙️) opens the tournament on
    # the players' own registrations, nobody lands uninvited; and the
    # owner's evening report adds the second rail: a wizard that
    # RECONFIGURES a standing tournament (live is not None) never
    # re-imports either - the seats it finds stay exactly what they
    # are, and the pending applications below follow the same rule
    # (the bridge rides the import alone, nobody re-bridges a roster
    # the wizard did not import)
    players: list[dict[str, Any]] = []
    if import_roster and live is None:
        players = await service.engine_roster()
    resolved_locale = str(setup_locale or "").strip() or await _declared_setting(
        bot, guild_id, service, "locale", "en"
    )
    if bo_format:
        # the format pin lands BEFORE the creation (the standing
        # override's newest doors): the tournament is fully shaped at
        # birth, the next round rides the organizer's format
        await service.engine_set_format(
            guild_id,
            str(draft_map_preset or ""),
            str(civ_draft_base_preset or ""),
            int(bo_format),
            str(timezone or "Europe/Paris"),
            admin_id,
            now,
        )
    result = await service.engine_setup(
        guild_id,
        tournament_name,
        resolved_locale,
        now=now,
        from_tester=import_roster,
        import_roster=import_roster,
    )
    # the registrations' close epoch is the modal's authoritative
    # answer: a given date pins it, an EMPTY answer clears the pin
    # (the standing override, the handbook's sibling key)
    await service.engine_set_registration_ends(guild_id, int(ends_at or 0), admin_id, now)
    bridged, bridge_reason = await _bridge_applications(bot, guild_id, players, accept=False)
    bound, bind_reason = await _bridge_bindings(bot, guild_id, players)
    logger.info(
        "PONG ENGINE setup guild=%s tournament=%s imported=%s kept=%s bridged=%s bound=%s ends=%s bo=%s tz=%s",
        guild_id,
        result.get("tournament_id"),
        result.get("imported"),
        result.get("kept"),
        bridged,
        bound,
        int(ends_at or 0),
        int(bo_format or 0),
        str(timezone or ""),
    )
    lines = [
        _tr("pong.engine.setup_name", locale, name=tournament_name),
        _tr("pong.engine.setup_imported", locale, count=result["imported"]),
        _tr("pong.engine.setup_kept", locale, count=result["kept"]),
        _tr("pong.engine.setup_bridged", locale, count=bridged),
        _tr("pong.engine.setup_bound", locale, count=bound),
    ]
    if bo_format:
        # the wizard's echo: the format the organizer pinned, its civ
        # count (``civs_for_bo``, the engine's own rule) and the
        # timezone the deadlines anchor on
        lines.append(
            _tr(
                "pong.settings.setup_format_done",
                locale,
                bo=int(bo_format),
                civs=civs_for_bo(int(bo_format)),
                timezone=str(timezone or "Europe/Paris"),
            )
        )
    lines.append(_tr("pong.settings.setup_locale_done", locale, lang=resolved_locale))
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
            tournament_name,
            int(ends_at or 0),
            resolved_locale,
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
    # the saisons view mirrors the tournament (best-effort)
    await _sync_season_with_tournament(bot, guild_id, service, fallback_name=tournament_name)
    return "\n".join(lines)


class _SetupModal(discord.ui.Modal):
    """The setup wizard's text door: the tournament's identity questions.

    The owner's 2026-12-20 direction: the preparation asks more than
    the registrations' close - the name (pre-filled with the active
    season's), the handbook link, the two draft presets (aoe2cm's
    maps, cm.aoe2.se's civs) ride beside the close epoch, every field
    pre-filled with the standing value. The owner's 2026-12-20
    reconfigure direction: the same door EDITS an existing tournament
    (``exists`` - the name pre-fills with the live tournament's own,
    the close epoch with the pinned registration deadline, and the
    type view's Create door reads "Apply" instead). The TYPE-driven
    questions (the language, the timezone, the match format) cannot
    ride a chained modal - Discord refuses a modal answer to a modal
    submit - so the submit answers with the TYPE view's ephemeral
    board instead.
    """

    def __init__(
        self,
        bot: Any,
        service: Any,
        locale: str,
        settings: dict[str, Any] | None,
        season_name: str,
        *,
        exists: bool = False,
        from_tester: bool = False,
    ) -> None:
        super().__init__(title=_tr("pong.settings.setup_wizard_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._settings = dict(settings or {})
        self._exists = bool(exists)
        self._from_tester = bool(from_tester)
        season = str(season_name or "")
        self.name = discord.ui.TextInput(
            label=_tr("pong.settings.setup_name_label", locale),
            placeholder=season or "Test",
            default=season,
            required=False,
            min_length=0,
            max_length=96,
        )
        self.handbook = discord.ui.TextInput(
            label=_tr("pong.settings.setup_handbook_label", locale),
            placeholder=_tr("pong.settings.setup_handbook_placeholder", locale),
            default=str(self._settings.get("handbook_url") or ""),
            required=False,
            min_length=0,
            max_length=256,
        )
        pinned_ends = int(self._settings.get("registration_ends_at") or 0)
        self.ends = discord.ui.TextInput(
            label=_tr("pong.settings.setup_close_label", locale),
            placeholder=_tr("pong.settings.setup_close_placeholder", locale),
            default=f"<t:{pinned_ends}:F>" if pinned_ends else "",
            required=False,
            min_length=0,
            max_length=64,
        )
        self.map_preset = discord.ui.TextInput(
            label=_tr("pong.settings.setup_map_label", locale),
            placeholder=_tr("pong.settings.setup_map_placeholder", locale),
            default=str(self._settings.get("draft_map_preset") or ""),
            required=False,
            min_length=0,
            max_length=256,
        )
        self.civ_preset = discord.ui.TextInput(
            label=_tr("pong.settings.setup_civ_label", locale),
            placeholder=_tr("pong.settings.setup_civ_placeholder", locale),
            default=str(self._settings.get("civ_draft_base_preset") or ""),
            required=False,
            min_length=0,
            max_length=256,
        )
        for item in (self.name, self.handbook, self.ends, self.map_preset, self.civ_preset):
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Check the links, then hand the answers to the type view."""
        locale = self._locale
        links = (
            str(self.handbook.value or "").strip(),
            str(self.map_preset.value or "").strip(),
            str(self.civ_preset.value or "").strip(),
        )
        if any(link and not link.startswith(("http://", "https://")) for link in links):
            await interaction.response.send_message(
                _tr("pong.settings.setup_link_bad", locale), ephemeral=True
            )
            return
        await interaction.response.send_message(
            content=_tr("pong.settings.setup_type_hint", locale),
            view=_SetupTypeView(
                self._bot,
                self._service,
                locale,
                self._settings,
                name=str(self.name.value or "").strip(),
                handbook=links[0],
                close_raw=str(self.ends.value or "").strip(),
                map_preset=links[1],
                civ_preset=links[2],
                exists=self._exists,
                from_tester=self._from_tester,
            ),
            ephemeral=True,
        )


class _SetupTypeView(discord.ui.View):
    """The setup wizard's type board (the selects a modal cannot chain).

    The type select stands alone first - the owner's "one type today"
    direction (the dropdown carries Pong alone) - and the picked type
    swaps in its own board: the PONG board asks the tournament's
    language, the deadline timezone and the match format (a BO1/3/5/7
    select whose options show the civ draft's pool, ``civs_for_bo``:
    two civs a game plus five spare), every select pre-positioned on
    the standing value, then the Create door runs the setup (the
    handbook gate, the format pin, the creation, the announcement).
    The owner's 2026-12-20 reconfigure direction: when the wizard
    opened on an existing tournament (``exists``) the door reads
    "Apply" - the same run refreshes the standing configuration
    without re-announcing.
    """

    _BO_OPTIONS = (1, 3, 5, 7)
    _TZ_OPTIONS = (
        "Europe/Paris",
        "Europe/London",
        "Europe/Brussels",
        "Europe/Berlin",
        "Europe/Madrid",
        "Europe/Rome",
        "Europe/Amsterdam",
        "Europe/Lisbon",
        "Europe/Zurich",
        "UTC",
        "America/New_York",
        "America/Chicago",
        "America/Los_Angeles",
        "America/Sao_Paulo",
        "Asia/Tokyo",
        "Australia/Sydney",
    )

    def __init__(
        self,
        bot: Any,
        service: Any,
        locale: str,
        settings: dict[str, Any] | None,
        *,
        name: str,
        handbook: str,
        close_raw: str,
        map_preset: str,
        civ_preset: str,
        exists: bool = False,
        from_tester: bool = False,
    ) -> None:
        super().__init__(timeout=600)
        self._bot = bot
        self._service = service
        self._locale = locale
        self._name = name
        self._handbook = handbook
        self._close_raw = close_raw
        self._map_preset = map_preset
        self._civ_preset = civ_preset
        self._exists = bool(exists)
        self._from_tester = bool(from_tester)
        settings = dict(settings or {})
        self._lang = str(settings.get("locale") or "en")
        self._tz = str(settings.get("timezone") or "Europe/Paris")
        self._bo = int(settings.get("bo_format") or 5)
        self.type_select = discord.ui.Select(
            placeholder=_tr("pong.settings.setup_type_label", locale),
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=_tr("pong.settings.setup_type_pong", locale),
                    value="pong",
                )
            ],
        )
        self.type_select.callback = self._pick_type
        self.add_item(self.type_select)

    async def _pick_type(self, interaction: discord.Interaction) -> None:
        """Read the picked type, then swap in the type's own board."""
        picked = str((self.type_select.values or [""])[0])
        if picked != "pong":
            await interaction.response.send_message(
                _tr("pong.engine.error", self._locale, reason=f"unknown type {picked!r}"),
                ephemeral=True,
            )
            return
        self.clear_items()
        self.lang_select = discord.ui.Select(
            placeholder=_tr("pong.settings.setup_lang_label", self._locale),
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label="English", value="en", default=self._lang == "en"),
                discord.SelectOption(
                    label="Français", value="fr", default=self._lang == "fr"
                ),
            ],
        )
        self.lang_select.callback = self._pick_lang
        zones = list(self._TZ_OPTIONS)
        if self._tz not in zones:
            zones.insert(0, self._tz)
        self.tz_select = discord.ui.Select(
            placeholder=_tr("pong.settings.setup_tz_label", self._locale),
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label=zone, value=zone, default=zone == self._tz)
                for zone in zones
            ],
        )
        self.tz_select.callback = self._pick_tz
        self.format_select = discord.ui.Select(
            placeholder=_tr("pong.settings.setup_format_label", self._locale),
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(
                    label=f"BO{bo}",
                    value=str(bo),
                    description=_tr(
                        "pong.settings.setup_bo_desc", self._locale, civs=civs_for_bo(bo)
                    ),
                    default=bo == self._bo,
                )
                for bo in self._BO_OPTIONS
            ],
        )
        self.format_select.callback = self._pick_format
        self.create_button = discord.ui.Button(
            style=discord.ButtonStyle.success,
            label=_tr(
                "pong.settings.setup_btn_apply"
                if self._exists
                else "pong.settings.setup_btn_create",
                self._locale,
            ),
        )
        self.create_button.callback = self._create
        for item in (self.lang_select, self.tz_select, self.format_select, self.create_button):
            self.add_item(item)
        await interaction.response.edit_message(
            content=_tr("pong.settings.setup_shape_hint", self._locale),
            view=self,
        )

    async def _pick_lang(self, interaction: discord.Interaction) -> None:
        """Record the language pick (the publications' own tongue)."""
        self._lang = str((self.lang_select.values or [self._lang])[0])
        await interaction.response.defer()

    async def _pick_tz(self, interaction: discord.Interaction) -> None:
        """Record the timezone pick (the deadlines' anchor)."""
        self._tz = str((self.tz_select.values or [self._tz])[0])
        await interaction.response.defer()

    async def _pick_format(self, interaction: discord.Interaction) -> None:
        """Record the format pick (the civ draft's pool follows)."""
        self._bo = int((self.format_select.values or [str(self._bo)])[0])
        await interaction.response.defer()

    async def _create(self, interaction: discord.Interaction) -> None:
        """Run the setup (the gate, the pins, the creation, the announcement)."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        lang = str((self.lang_select.values or [self._lang])[0])
        timezone = str((self.tz_select.values or [self._tz])[0])
        bo = int((self.format_select.values or [str(self._bo)])[0])
        at = _parse_schedule_time(self._close_raw, timezone) if self._close_raw else None
        await interaction.response.defer()
        if self._close_raw and at is None:
            await interaction.followup.edit_message(
                interaction.message.id,
                content=_tr("pong.settings.setup_close_bad", locale),
                view=None,
            )
            return
        try:
            body = await _setup_body(
                self._bot,
                self._service,
                interaction,
                locale,
                at,
                name=self._name,
                handbook=self._handbook,
                setup_locale=lang,
                draft_map_preset=self._map_preset,
                civ_draft_base_preset=self._civ_preset,
                bo_format=bo,
                timezone=timezone,
                import_roster=self._from_tester,
            )
            await interaction.followup.edit_message(
                interaction.message.id, content=body, view=None
            )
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
            await interaction.followup.edit_message(
                interaction.message.id,
                content=_tr(exc.user_key, locale),
                view=None,
            )
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE setup failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.edit_message(
                interaction.message.id,
                content=_tr("pong.engine.error", locale, reason=reason),
                view=None,
            )


async def _open_setup_wizard(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    *,
    from_tester: bool = False,
) -> None:
    """Open the wizard's text modal, pre-filled with the standing config.

    The owner's 2026-12-20 reconfigure direction: the Configure door
    edits as well as creates. The pre-fills read the EFFECTIVE settings
    (the declaration plus the standing override - the pins the wizard
    itself wrote), the name defaults to the LIVE tournament's own (the
    active season's when none exists) and the language select
    pre-positions on the live tournament's locale; ``exists`` tells
    the type view's door to read "Apply". The raw response is the
    caller's to own (a modal rides response.send_modal - never the
    deferring wrapper).
    """
    guild_id = str(interaction.guild_id or "")
    settings: dict[str, Any] = {}
    try:
        settings = dict(await service.engine_declared_settings(guild_id) or {})
    except Exception:  # noqa: BLE001 - the pre-fills degrade to the declared defaults
        settings = {}
    live = None
    try:
        live = await service.engine_live(guild_id)
    except Exception:  # noqa: BLE001 - the pre-fills degrade to the creation path
        live = None
    name_default = str((live or {}).get("name") or "")
    if live is not None:
        # the standing configuration: the tournament's own answers win
        settings["locale"] = str(live.get("locale") or "") or str(settings.get("locale") or "")
    if not name_default:
        name_default = await _active_season_name(bot, guild_id)
    await interaction.response.send_modal(
        _SetupModal(
            bot,
            service,
            locale,
            settings,
            name_default,
            exists=live is not None,
            from_tester=from_tester,
        )
    )


def _setup_door_handler(bot: Any, service: Any, *, from_tester: bool = False) -> Any:
    """Build the configure door: the wizard's text modal BEFORE any creation.

    The owner's 2026-12-20 reconfigure direction: the door never
    leaves the panel - with no tournament it creates (the handbook
    gate guards inside the body, before any creation), with a live
    tournament it re-runs the same wizard PRE-FILLED (the pins
    refresh, the announcement never repeats). The door needs the raw
    response (a modal rides response.send_modal), so it carries its
    own admin guard instead of the deferring wrapper.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        await _open_setup_wizard(bot, service, interaction, locale, from_tester=from_tester)

    return handler


async def _step_validate(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The validate step: the deliberate enrollment plus the panel's accept."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    if not bool(live.get("from_tester")):
        # the owner's 2026-12-21 incident report: the validate door is
        # a TEST door - it never touches a PROD-born tournament
        return _tr("pong.settings.test_refuses_prod", locale)
    result = await service.engine_validate(guild_id, str(live["_id"]), now=int(time.time()))
    # the owner's 2026-12-21 direction: the validation bridges the
    # tournament's OWN roster (the just-enrolled participants, whoever
    # they are - the imported test players or the door's newcomers),
    # never the static test list
    roster = await service.engine_live_roster(guild_id)
    # the monkey-test report (2026-12-22): a player who deletes their
    # linked aoe2 account after the door keeps their seat, and the
    # adoption bridge below re-binds the departed relic id right here -
    # the organizer must SEE the resurrection before it lands
    unbound = await _unbound_seat_names(bot, roster)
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
    if unbound:
        lines.append(
            _tr("pong.engine.validate_unbound", locale, count=len(unbound), names=", ".join(unbound))
        )
    # the boards pick the enrollment up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    return "\n".join(lines)


async def _step_start(bot: Any, service: Any, interaction: discord.Interaction, locale: str) -> str:
    """The start step: the registry freezes, seeds and mirrors the roster."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    result = await service.engine_start(guild_id, str(live["_id"]), now=int(time.time()))
    # the freeze is the enrollment's close (2026-12-23): the roster it
    # just enrolled walks onto the season panel too - the participants
    # pin reads the enrollment service, never the registry, so the
    # validate door's bridge rides the PROD start as well (the tester
    # panel holds the only other door and it refuses a prod-born
    # tournament; the register door's own bridge lands pending only)
    roster = await service.engine_live_roster(guild_id)
    bridged, bridge_reason = await _bridge_applications(bot, guild_id, roster, accept=True)
    bound, bind_reason = await _bridge_bindings(bot, guild_id, roster)
    logger.info(
        "PONG ENGINE start guild=%s roster=%s bridged=%s bound=%s",
        guild_id,
        len(result["roster"]),
        bridged,
        bound,
    )
    # the boards pick the running tournament up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    # the saisons view mirrors the running tournament (best-effort)
    await _sync_season_with_tournament(bot, guild_id, service)
    lines = [
        _tr("pong.engine.start_done", locale, count=len(result["roster"])),
        _tr("pong.engine.validate_bridged", locale, count=bridged),
        _tr("pong.engine.validate_bound", locale, count=bound),
    ]
    if bridge_reason:
        lines.append(_tr("pong.engine.bridge_failed", locale, reason=bridge_reason))
    if bind_reason:
        lines.append(_tr("pong.engine.bind_failed", locale, reason=bind_reason))
    return "\n".join(lines)


async def _step_reopen(
    bot: Any, service: Any, interaction: discord.Interaction, locale: str
) -> str:
    """The reopen step: the registrations ride again while no round stands."""
    guild_id = str(interaction.guild_id or "")
    live = await service.engine_live(guild_id)
    if live is None:
        return _tr("pong.engine.setup_first", locale)
    await service.engine_reopen_enrollment(guild_id, str(live["_id"]), now=int(time.time()))
    # the boards pick the reopened tournament up (best-effort)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    await _sync_season_with_tournament(bot, guild_id, service)
    return _tr("pong.engine.reopen_done", locale)


async def _reopen_from_started(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    live: dict[str, Any],
) -> bool:
    """The started tournament's walk-home branch (the start door's third answer).

    The owner's 2026-12-23 direction: a started tournament whose first
    round never opened walks home - the door reopens the registrations
    and answers True (the caller returns). Once a round stands the
    branch declines (False) and the freeze door talks below: a round
    document is the point of no return. The replies, the journal and
    the board refreshes mirror the freeze door's own.
    """
    guild_id = str(interaction.guild_id or "")
    try:
        latest = await service.engine_latest_round(guild_id)
    except Exception:  # noqa: BLE001 - the door reads, never crashes
        latest = None
    if latest is not None or str(live.get("state") or "") != "running":
        return False
    await interaction.response.defer(ephemeral=True)
    try:
        body = await _step_reopen(bot, service, interaction, locale)
    except PongError as exc:
        # the typed door renders its own i18n line
        logger.info("PONG ENGINE reopen refused on guild %s: %s", guild_id, exc.code)
        await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
        return True
    except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
        reason = str(exc).split("\n")[0][:180]
        logger.warning("PONG ENGINE reopen failed on guild %s: %s", guild_id, reason, exc_info=True)
        await interaction.followup.send(
            _tr("pong.engine.error", locale, reason=reason), ephemeral=True
        )
        return True
    await interaction.followup.send(body, ephemeral=True)
    await _post_admin_journal(
        bot,
        guild_id,
        (
            _tr("pong.journal.action", locale, action=_tr("pong.journal.step_reopen", locale)),
            _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
            _tr("pong.journal.at", locale, time=_utc_stamp()),
        ),
    )
    return True


def _start_door_handler(bot: Any, service: Any) -> Any:
    """Build the start door: the registrations' opening or the freeze.

    The owner's 2026-12-20 direction: the button's LABEL follows the
    live answer - "Start the registrations" while no tournament exists
    (the click opens the Configure wizard: the creation IS the
    registrations' opening, the announcement included), "Start the
    tournament" once one does (the deferring freeze, the roster seeds),
    "Reopen the registrations" while a started one holds no round yet
    (2026-12-23, the stranded-seats incident: the door walks the
    tournament home).
    The door needs the raw response for the modal branch, so it
    carries its own guard and its own deferring wrapper around the
    step; the engine's typed doors guard the race anyway.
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
            logger.warning("PONG ENGINE start door failed on guild %s: %s", guild_id, reason)
            await interaction.response.send_message(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        if live is None:
            # no tournament yet: the registrations open THROUGH the
            # wizard (the handbook gate, the announcement, the pins) -
            # the PROD door never imports the test roster
            await _open_setup_wizard(bot, service, interaction, locale, from_tester=False)
            return
        # the third answer (2026-12-23): a STARTED tournament whose
        # first round never opened walks home - the registrations ride
        # again; once a round stands the branch declines and the
        # freeze door talks below
        if await _reopen_from_started(bot, service, interaction, locale, live):
            return
        await interaction.response.defer(ephemeral=True)
        try:
            body = await _step_start(bot, service, interaction, locale)
        except PongError as exc:
            # the typed door renders its own i18n line
            logger.info("PONG ENGINE start refused on guild %s: %s", guild_id, exc.code)
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE start failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        await interaction.followup.send(body, ephemeral=True)
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr("pong.journal.action", locale, action=_tr("pong.journal.step_start", locale)),
                _tr("pong.journal.by", locale, player=f"<@{interaction.user.id}>"),
                _tr("pong.journal.at", locale, time=_utc_stamp()),
            ),
        )

    return handler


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
    # the owner's 2026-12-28 direction: the opening sweeps the Discord
    # leavers FIRST - the ghosts seat on THIS opening's draw, not the
    # next one, and the reply names whoever left
    sweep_lines: list[str] = []
    if interaction.guild is not None:
        sweep_lines = await _sweep_departed_members(bot, service, interaction.guild, locale)
    opened_at = int(time.time())
    round_document = await service.engine_open_round(
        guild_id, str(live["_id"]), now=opened_at, move_policy=move_policy, deadline=deadline
    )
    # the owner's 2026-12-28 evening direction: the opening that seats
    # the mid-tournament waitlist's pairs reads their ENTRY - the
    # freshly admitted late seats journal their arrival and swap the
    # declared waitlist role for the member one (best-effort, the
    # engine's flip at the pairing is the truth). The owner's
    # 2026-12-31 report: the admitted seats land the platform's
    # players' list too - the mid-run waitlist never rode the platform
    # (the registry freezes at the start), so the participants post
    # stayed frozen for the whole tournament; the seated newcomer
    # bridges onto it from the round they enter
    try:
        freshly_admitted = [
            entry
            for entry in await service.engine_phase_roster(guild_id)
            if str(entry.get("state") or "") == "admitted"
            and int(entry.get("admitted_at") or 0) >= opened_at
            and str(entry.get("discord_id") or "").isdigit()
        ]
    except Exception:  # noqa: BLE001 - the admission read degrades quietly
        freshly_admitted = []
        logger.warning(
            "PONG ENGINE round: the late admission read failed on guild %s",
            guild_id,
            exc_info=True,
        )
    for admitted in freshly_admitted:
        admitted_id = str(admitted.get("discord_id") or "")
        await _sync_waitlist_role(bot, guild_id, admitted_id, False)
        try:
            await _bridge_applications(
                bot,
                guild_id,
                [
                    {
                        "discord_id": admitted_id,
                        "display_name": str(admitted.get("display_name") or ""),
                        "profile": dict(admitted.get("profile") or {}),
                    }
                ],
                accept=True,
            )
        except Exception:  # noqa: BLE001 - the bridge degrades, the seat stands
            logger.warning(
                "PONG ENGINE round: the admitted bridge failed on guild %s",
                guild_id,
                exc_info=True,
            )
        try:
            from botforge.discord.season_panels import _sync_season_roles

            await _sync_season_roles(bot, "pong", guild_id, admitted_id, "accepted")
        except Exception:  # noqa: BLE001 - the role degrades, the seat stands
            logger.warning(
                "PONG ENGINE round: the admitted role sync failed on guild %s",
                guild_id,
                exc_info=True,
            )
        admission_locale = await stored_guild_locale(bot, guild_id)
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.admitted",
                    admission_locale,
                    player=f"<@{admitted_id}>",
                ),
                _tr("pong.journal.at", admission_locale, time=_utc_stamp()),
            ),
        )
    if freshly_admitted:
        # the participants post picks the freshly admitted seats up (the
        # 2026-12-31 report: the platform's players' list never froze
        # mid-run again) - one refresh for the whole admission batch,
        # best-effort like every bridge above
        try:
            from botforge.discord.season_panels import _refresh_all_season_posts

            await _refresh_all_season_posts(bot, guild_id, "pong")
        except Exception:  # noqa: BLE001 - the posts refresh degrades quietly
            logger.warning(
                "PONG ENGINE round: the season posts refresh failed on guild %s",
                guild_id,
                exc_info=True,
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
    mapping, failed = await _provision_table_salons(
        bot, service, guild, round_document, round_locale, skip_provisioned=True
    )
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
    lines.extend(sweep_lines)
    return "\n".join(lines)


async def _wave_round_body(
    bot: Any,
    service: Any,
    guild: discord.Guild,
) -> tuple[dict[str, Any], int] | None:
    """Pursue the standing round's own opening (the 2027-01-01 wave).

    The progressive round's second call: the feeders that settled
    since the last pass materialize at their own chain positions
    (the salon names stay stable), the still-blocked ones keep
    waiting. This body NEVER re-announces (the round's own
    announcement still stands) and never re-provisions a seated
    table (``skip_provisioned``): only the fresh salons appear, pin
    their intro and hand the two players their read. The guard
    reads the engine's own pending list first, so a call on a
    round without pending tables seats NOTHING (it never opens a
    NEW round by mistake). Returns None when nothing new seats; the
    engine's typed doors bubble to the caller's reply.
    """
    guild_id = str(guild.id)
    latest = None
    try:
        latest = await service.engine_latest_round(guild_id)
    except Exception:  # noqa: BLE001 - a failed read seats nothing
        logger.warning("PONG ENGINE wave: the latest read failed on guild %s", guild_id)
        return None
    if latest is None or not list(latest.get("pending") or ()):
        return None
    live = await service.engine_live(guild_id)
    if live is None:
        return None
    waved = await service.engine_open_round(
        guild_id, str(live["_id"]), now=int(time.time())
    )
    fresh = [
        table for table in waved.get("tables") or () if not str(table.get("channel_id") or "")
    ]
    if not fresh:
        return None
    round_locale = (
        str(waved.get("tournament_locale") or "") or await stored_guild_locale(bot, guild_id)
    )
    mapping, _failed = await _provision_table_salons(
        bot, service, guild, waved, round_locale, skip_provisioned=True
    )
    updated = await service.engine_record_channels(guild_id, str(waved["_id"]), mapping)
    if updated is not None:
        waved = updated
    # the boards follow the wave (best-effort): the planning board
    # lists the fresh tables, the panels pick the pending list up
    await _refresh_planning(bot, guild_id, service)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    await _refresh_caster_panel(bot, guild_id, service)
    logger.info(
        "PONG ENGINE wave guild=%s round=%s fresh=%s",
        guild_id,
        int(waved.get("round") or 0),
        len(fresh),
    )
    return waved, len(fresh)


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
            placeholder=_tr("pong.engine.round_modal_placeholder", self._locale),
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


def _round_manage_state(item: dict[str, Any], locale: str) -> str:
    """One standing round's own state line (the selector's honest read)."""
    tables = list(item.get("tables") or ())
    pending = list(item.get("pending") or ())
    if pending:
        return _tr("pong.engine.round_manage_state_blocked", locale, count=len(pending))
    settled = sum(1 for table in tables if bool(table.get("settled")))
    if tables and settled >= len(tables):
        return _tr("pong.engine.round_manage_state_complete", locale)
    return _tr("pong.engine.round_manage_state_results", locale, count=len(tables) - settled)


async def _send_round_manage_actions(
    bot: Any,
    service: Any,
    guild: discord.Guild,
    item: dict[str, Any],
    pick: discord.Interaction,
) -> None:
    """The picked round's own action row: the pursue wave, the guarded close.

    The owner's 2027-01-01 direction: a round that still waits on
    results carries its own two hands - the PURSUE wave (a partial
    round materializes the tables whose feeders settled since the
    last pass, the idempotent call answers "nothing new" honestly)
    and the CLOSE (the confirmation guards the archive: the recap
    posts on its own, the salons move to the archives). A round the
    engine reports complete carries the close alone.
    """
    locale = _locale(pick)
    guild_id = str(guild.id)
    round_index = int(item.get("round") or 0)
    pending = list(item.get("pending") or ())
    view = discord.ui.View(timeout=None)
    if pending:
        wave_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji="🟢",
            label=_tr("pong.engine.round_manage_pursue", locale),
        )

        async def _pursue(click: discord.Interaction) -> None:
            click_locale = _locale(click)
            await click.response.defer(ephemeral=True)
            try:
                waved = await _wave_round_body(bot, service, guild)
            except PongError as exc:
                await click.followup.send(_tr(exc.user_key, click_locale), ephemeral=True)
                return
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG ENGINE wave failed on guild %s: %s", guild_id, reason, exc_info=True
                )
                await click.followup.send(
                    _tr("pong.engine.error", click_locale, reason=reason), ephemeral=True
                )
                return
            if waved is None:
                await click.followup.send(
                    _tr("pong.engine.round_waved_none", click_locale), ephemeral=True
                )
                return
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        click_locale,
                        action=_tr("pong.journal.step_wave", click_locale),
                    ),
                    _tr(
                        "pong.engine.round_waved",
                        click_locale,
                        count=int(waved[1]),
                    ),
                    _tr("pong.journal.at", click_locale, time=_utc_stamp()),
                ),
            )
            await click.followup.send(
                _tr("pong.engine.round_waved", click_locale, count=int(waved[1])),
                ephemeral=True,
            )

        wave_button.callback = _pursue
        view.add_item(wave_button)

    async def _close_ask(click: discord.Interaction) -> None:
        click_locale = _locale(click)

        async def on_confirm(confirm: discord.Interaction) -> None:
            confirm_locale = _locale(confirm)
            await confirm.response.defer()
            try:
                closed = await service.engine_close_round(
                    guild_id, str(confirm.user.id), int(time.time()), round_index=round_index
                )
                round_locale = (
                    str(closed.get("tournament_locale") or "")
                    or await stored_guild_locale(bot, guild_id)
                )
                await _finalize_round(bot, service, guild, closed, round_locale)
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG ENGINE close failed on guild %s: %s", guild_id, reason, exc_info=True
                )
                await confirm.followup.edit_message(
                    confirm.message.id,
                    content=_tr("pong.engine.error", confirm_locale, reason=reason),
                    view=None,
                )
                return
            await confirm.followup.edit_message(
                confirm.message.id,
                content=_tr("pong.engine.close_done", confirm_locale, round=round_index),
                view=None,
            )
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        confirm_locale,
                        action=_tr("pong.journal.step_close", confirm_locale),
                    ),
                    _tr("pong.journal.by", confirm_locale, player=f"<@{confirm.user.id}>"),
                    _tr("pong.journal.at", confirm_locale, time=_utc_stamp()),
                ),
            )

        async def on_cancel(cancel: discord.Interaction) -> None:
            await cancel.response.edit_message(
                content=_tr("pong.engine.action_cancelled", click_locale), view=None
            )

        await click.response.send_message(
            content=_tr("pong.engine.close_confirm", click_locale, round=round_index),
            view=ConfirmationView(
                mod="pong",
                confirm_label=_tr("pong.engine.confirm_label", click_locale),
                cancel_label=_tr("pong.engine.cancel_label", click_locale),
                on_confirm=on_confirm,
                on_cancel=on_cancel,
            ),
            ephemeral=True,
        )

    close_button = discord.ui.Button(
        style=discord.ButtonStyle.danger,
        emoji="🔒",
        label=_tr("pong.engine.round_manage_close", locale),
    )
    close_button.callback = _close_ask
    view.add_item(close_button)
    await pick.response.send_message(
        content=_tr(
            "pong.engine.round_manage_line",
            locale,
            round=round_index,
            state=_round_manage_state(item, locale),
        ),
        view=view,
        ephemeral=True,
    )


def _round_manage_handler(bot: Any, service: Any) -> Any:
    """Build the round management door: one selector, every standing round.

    The owner's 2027-01-01 incident: a round opened while the
    previous one never closed - the recap never posted, the old
    door could only read the LATEST round. The merged door (the
    panel's round and close buttons become ONE) reads the engine's
    own overview and offers EVERY round still standing, each with
    its own state, plus the NEW round (the deadline modal, the
    movement question for round 2+ as before). The picked round
    answers with its own hands (the pursue wave, the guarded
    close); a tournament with no standing round opens the modal
    straight away.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        guild = interaction.guild
        guild_id = str(guild.id)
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
        try:
            overview = await service.engine_rounds_overview(guild_id)
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE round door failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.response.send_message(
                _tr("pong.engine.error", locale, reason=reason), ephemeral=True
            )
            return
        standing = [
            item for item in overview if not int(item.get("closed_at") or 0)
        ]
        if not standing:
            # no round stands: the new round is the only move (the
            # modal asks the deadline, the movement question follows
            # for round 2+ exactly as before)
            timezone = await _declared_setting(
                bot, guild_id, service, "timezone", "Europe/Paris"
            )
            await interaction.response.send_modal(_RoundModal(bot, service, locale, timezone))
            return
        view = discord.ui.View(timeout=None)
        options = [
            discord.SelectOption(
                label=_tr("pong.engine.round_manage_option", locale, round=int(item.get("round") or 0))[
                    :100
                ],
                value=f"round:{int(item.get('round') or 0)}",
                description=_round_manage_state(item, locale)[:100],
            )
            for item in reversed(standing)
        ]
        options.append(
            discord.SelectOption(
                label=_tr("pong.engine.round_manage_new", locale)[:100],
                value="new",
                description=_tr("pong.engine.round_manage_first", locale)[:100],
            )
        )
        select = discord.ui.Select(
            placeholder=_tr("pong.engine.round_manage_pick", locale), options=options
        )

        async def _picked(pick: discord.Interaction) -> None:
            value = str(select.values[0] if select.values else "")
            if value == "new":
                timezone = await _declared_setting(
                    bot, guild_id, service, "timezone", "Europe/Paris"
                )
                await pick.response.send_modal(
                    _RoundModal(bot, service, _locale(pick), timezone)
                )
                return
            round_index = int(value.split(":", 1)[1] or 0)
            item = next(
                (entry for entry in standing if int(entry.get("round") or 0) == round_index),
                None,
            )
            if item is None:
                await pick.response.send_message(
                    _tr("pong.engine.close_already", _locale(pick), round=round_index),
                    ephemeral=True,
                )
                return
            await _send_round_manage_actions(bot, service, guild, item, pick)

        select.callback = _picked
        view.add_item(select)
        await interaction.response.send_message(
            content=_tr("pong.engine.round_manage_title", locale), view=view, ephemeral=True
        )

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
    *,
    skip_provisioned: bool = False,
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
    handbook link) and the admin role's mention, and the intro PINS
    (the owner's 2026-12-24 evening direction): the salon's
    discussion grows long, the pinned contract stays one tap away.
    The 2027-01-01 waves pass ``skip_provisioned``: a progressive
    round grows across several calls, and the tables an earlier wave
    already provisioned keep their salon, their intro and their pin -
    only the fresh seats materialize.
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
        if skip_provisioned and str(table.get("channel_id") or ""):
            # an earlier wave already provisioned this salon: the
            # intro stays pinned, the players keep their read
            continue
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
                intro = await channel.send(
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
                # the intro carries the table's contract (the owner's
                # 2026-12-24 evening direction): the salon's
                # discussion grows long, the PIN keeps the contract
                # one tap away whatever the scroll
                try:
                    await intro.pin(reason="pong: the table's contract stays in reach")
                except Exception:  # noqa: BLE001 - the salon stands, the pin degrades
                    logger.warning(
                        "PONG ROUND: table %s intro pin failed", name, exc_info=True
                    )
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
    if any(player.get("ghost") for player in players):
        # the owner's 2026-12-28 direction: a table carrying a departed
        # seat says so up front - the forfait rides every round until
        # a waitlist replacement steps in
        lines.extend(("", _tr("pong.table.intro_forfeit", locale)))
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
                "pong.table.intro_schedule_confirm",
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
    # the casters keep the read access too (the owner's 2026-12-24
    # evening direction): the EVENT retires its cast, not the match -
    # a cast may outlive the salon's archival (the retro-cast rides a
    # played match), so every caster holding the table follows it
    # into the archive, read-only like the players
    try:
        casts = list(
            await service.engine_list_casts(str(guild.id), int(time.time()))
        )
    except Exception:  # noqa: BLE001 - the access degrades, the archival stands
        logger.warning("PONG TABLE: the casters read failed on the archival", exc_info=True)
        casts = []
    for cast in casts:
        if str(cast.get("status") or "") != "active":
            continue
        if str(cast.get("channel_id") or "") != str(channel.id):
            continue
        await _grant_caster_archive_access(guild, str(channel.id), str(cast.get("caster_id") or ""))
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


# --- the boards: the schedule flow, the planning, the settings, the helper --


_SCHEDULE_STAMP_RE = re.compile(r"<t:(\d+)(?::[tTdDfFR])?>")
_SCHEDULE_DATETIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{1,2}):(\d{2})$")


def _parse_schedule_time(text: str, timezone: str) -> int | None:
    """Parse the schedule input: a Discord timestamp or a plain datetime.

    hammertime hands the players a Discord timestamp (<t:...:F>) - the
    canonical input; a bare epoch and a plain ``YYYY-MM-DD HH:MM``
    (read in the declared timezone) ride along as the fallbacks. The
    answer is the stable epoch the engine stores (the DISPLAY is a
    Discord timestamp again - each viewer reads their own clock).
    """
    value = str(text or "").strip()
    match = _SCHEDULE_STAMP_RE.search(value)
    if match is not None:
        return int(match.group(1))
    if value.isdigit() and 10**8 <= int(value) <= 10**11:
        return int(value)
    match = _SCHEDULE_DATETIME_RE.match(value)
    if match is None:
        return None
    try:
        stamp = datetime.strptime(
            f"{match.group(1)} {int(match.group(2)):02d}:{match.group(3)}",
            "%Y-%m-%d %H:%M",
        )
        return int(stamp.replace(tzinfo=ZoneInfo(timezone)).timestamp())
    except Exception:  # noqa: BLE001 - an unreadable zone or date refuses
        return None


# the owner's 2026-12-27 morning direction: the planning dates stay
# within the round's window - an appointment, a cast or a reschedule
# past the round's end plus a fifteen-day delta is a slip of the
# input (a mistyped year never boards a 2038 ghost on the schedule)
_SCHEDULE_HORIZON = 15 * 86400


async def _planning_horizon(service: Any, guild_id: str) -> int:
    """The latest epoch the planning doors accept (0 rides as no bound).

    The live round's deadline is the anchor: the plans - the
    appointments and the casts alike - stay within the round's
    window plus the fifteen-day delta, so the schedule never holds
    a date years past the tournament's own clock. The read degrades
    to an open horizon when the round carries no deadline (a
    malformed document never blocks the players).
    """
    try:
        round_document = dict(await service.engine_latest_round(guild_id) or {})
    except Exception:  # noqa: BLE001 - the horizon degrades to open
        return 0
    deadline = int(round_document.get("deadline") or 0)
    return deadline + _SCHEDULE_HORIZON if deadline > 0 else 0


async def _declared_setting(bot: Any, guild_id: str, service: Any, key: str, fallback: str) -> str:
    """One declared setting through the engine's read-only door (the fallback)."""
    try:
        settings = dict(await service.engine_declared_settings(guild_id) or {})
    except Exception:  # noqa: BLE001 - the declared data degrades to the fallback
        return fallback
    return str(settings.get(key) or "") or fallback


def _planning_body(round_document: dict[str, Any], locale: str) -> str:
    """The planning board's body: the CONFIRMED matches, soonest first.

    One line per table whose appointment BOTH players signed (the
    owner's 2026-12-23 direction: the proposer pins the epoch, the
    other player confirms it, a bare proposal stays OFF the board
    until the pair stands) whose result is not validated yet (a
    played match leaves the board, the owner's 2026-12-15 direction);
    the sort rides the stored epochs so the board reads
    chronologically whatever the players plan.
    """
    scheduled: list[tuple[int, str, str, str]] = []
    for table in round_document.get("tables") or ():
        schedule = dict(table.get("schedule") or {})
        result = dict(table.get("result") or {})
        if not schedule or not schedule.get("confirmed_by"):
            continue
        if str(result.get("status") or "") == "validated":
            continue
        at = int(schedule.get("at") or 0)
        channel_ref = str(table.get("channel_id") or "")
        mention = f"<#{channel_ref}>" if channel_ref.isdigit() else str(table.get("name") or "")
        players = list(table.get("players") or ())
        first = _player_tag(players[0]) if players else ""
        second = _player_tag(players[1]) if len(players) > 1 else ""
        scheduled.append((at, mention, first, second))
    scheduled.sort(key=lambda item: item[0])
    lines = [
        _tr("pong.planning.title", locale, round=int(round_document.get("round") or 0)),
    ]
    if scheduled:
        for at, mention, first, second in scheduled:
            lines.append(
                _tr(
                    "pong.planning.line",
                    locale,
                    channel=mention,
                    first=first,
                    second=second,
                    time=f"<t:{at}:F>",
                )
            )
    else:
        lines.append(_tr("pong.planning.empty", locale))
    lines.append("")
    lines.append(_tr("pong.planning.hint", locale))
    return "\n".join(lines)


async def _refresh_board(
    bot: Any,
    guild_id: str,
    *,
    channel_key: str,
    message_key: str,
    body: str,
    view: discord.ui.View | None = None,
    unpin_stale: bool = False,
    scope: str = "mod/pong",
) -> None:
    """Send or edit one board message, pinning a fresh one (best-effort).

    The boards are single messages the cog owns (the planning per
    round, the settings panel, the helper): the message id rides the
    platform's persisted resolutions so the refresh edits in place -
    a missing or deleted message posts a fresh one (pinned) and the
    key moves to it. ``unpin_stale`` sweeps the bot's OTHER pins in
    the salon first (the planning board's single-pin rule): the
    round-keyed boards of the earlier rounds leave before the fresh
    message pins, so the salon never stacks a pin series. ``scope``
    addresses the resolutions store: a mod salon (the default) or a
    PLATFORM scope (the root tutorial rides the platform's #helper
    channel, 2026-12-19).
    """
    from botforge.discord.ui.panels_provisioning import persist_resolutions, stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, scope, channel_key) or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning(
            "PONG BOARD: the %s salon is unusable (stored id %r)", channel_key, channel_id
        )
        return
    if unpin_stale:
        bot_user_id = str(getattr(getattr(bot, "user", None), "id", "") or "")
        try:
            pins = [message async for message in channel.pins()]
        except discord.HTTPException:  # noqa: BLE001 - the sweep degrades, the pin stands
            pins = []
        for pinned in pins:
            if bot_user_id and str(pinned.author.id) == bot_user_id:
                try:
                    await pinned.unpin()
                except discord.HTTPException:  # noqa: BLE001 - one stuck pin never blocks
                    logger.warning("PONG BOARD: the stale pin %s stuck", pinned.id)
    message_id = str(await stored_channel_id(guild_id, scope, message_key) or "")
    message = None
    if message_id.isdigit():
        try:
            message = await channel.fetch_message(int(message_id))
        except discord.HTTPException:
            message = None
    if message is None:
        message = await channel.send(body, view=view)
        try:
            await message.pin()
        except discord.HTTPException:  # noqa: BLE001 - the pin degrades, the board stands
            logger.warning("PONG BOARD: the %s pin failed", channel_key, exc_info=True)
        await persist_resolutions(guild_id, scope, {message_key: str(message.id)})
        return
    try:
        await message.edit(content=body, view=view)
    except discord.HTTPException:  # noqa: BLE001 - the edit retries on the next refresh
        logger.warning("PONG BOARD: the %s edit failed", channel_key, exc_info=True)


async def _refresh_planning(bot: Any, guild_id: str, service: Any) -> None:
    """Refresh the 📅 planning board (ONE pinned message, whatever the round).

    The owner's 2026-12-15 direction: the planning salon pins a SINGLE
    board - the per-round message keys stacked a pin series round
    after round. The board rides the FIXED ``msg:planning`` key and
    sweeps the bot's stale pins before a fresh message lands (the
    legacy round-keyed boards leave with it).
    """
    try:
        round_document = await service.engine_latest_round(guild_id)
        if round_document is None:
            return
        locale = str(round_document.get("tournament_locale") or "") or "en"
        await _refresh_board(
            bot,
            guild_id,
            channel_key="planning",
            message_key="msg:planning",
            body=_planning_body(round_document, locale),
            unpin_stale=True,
        )
    except Exception:  # noqa: BLE001 - the board degrades, the action stands
        logger.warning("PONG PLANNING: the refresh failed on guild %s", guild_id, exc_info=True)


async def _clear_planning_board(bot: Any, guild_id: str) -> None:
    """Delete the planning board and sweep the bot's pins in the salon.

    The reset's cleanup door (the owner's 2026-12-15 direction: the
    planning messages join the test data): the board message leaves,
    every bot pin in the salon unpins (the legacy round-keyed boards
    included) and the persisted key clears so the next opening starts
    fresh. Best-effort, never blocks the reset.
    """
    from botforge.discord.ui.panels_provisioning import persist_resolutions, stored_channel_id

    try:
        channel_id = str(await stored_channel_id(guild_id, "mod/pong", "planning") or "")
        channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
        if isinstance(channel, discord.TextChannel):
            message_id = str(await stored_channel_id(guild_id, "mod/pong", "msg:planning") or "")
            if message_id.isdigit():
                try:
                    message = await channel.fetch_message(int(message_id))
                    await message.delete()
                except discord.HTTPException:  # noqa: BLE001,S110 - a gone message is the goal
                    pass
            bot_user_id = str(getattr(getattr(bot, "user", None), "id", "") or "")
            try:
                pins = [message async for message in channel.pins()]
            except discord.HTTPException:  # noqa: BLE001 - the sweep degrades quietly
                pins = []
            for pinned in pins:
                if bot_user_id and str(pinned.author.id) == bot_user_id:
                    try:
                        await pinned.unpin()
                    except discord.HTTPException:  # noqa: BLE001,S110 - one pin never blocks
                        pass
        await persist_resolutions(guild_id, "mod/pong", {"msg:planning": ""})
    except Exception:  # noqa: BLE001 - the cleanup degrades, the reset stands
        logger.warning(
            "PONG PLANNING: the board cleanup failed on guild %s", guild_id, exc_info=True
        )


def _bold_winner(players: list[dict[str, Any]], score: str) -> str:
    """The labeled score with the winner bolded ("**A** 3-1 B").

    An unreadable or level score keeps both sides plain (the recap
    never guesses a winner); the names ride the round document's
    display names (the alias sync keeps them current).
    """
    first = _side_name(players, 0)
    second = _side_name(players, 1)
    parts = str(score).split("-")
    if len(parts) == 2 and parts[0].strip().isdigit() and parts[1].strip().isdigit():
        left, right = int(parts[0]), int(parts[1])
        if left > right:
            return f"**{first}** {score} {second}"
        if right > left:
            return f"{first} {score} **{second}**"
    return f"{first} {score} {second}"


def _recap_table_label(name: str) -> str:
    """Strip the round prefix off one table's name (the recap's label).

    The engine stamps the round document's tables R{round}-T{n}; the
    recap's title already carries the round, so the line carries the
    position alone (the owner's 2026-12-16 direction: one line per
    match, the table underlined, no round prefix).
    """
    label = str(name or "")
    return label.split("-", 1)[-1] if "-" in label else label


async def _post_round_recap(
    bot: Any, guild_id: str, closed: dict[str, Any], locale: str
) -> bool:
    """Post the round's results recap to the 🏁 recaps salon.

    The owner's 2026-12-15 direction: the round's closure publishes a
    recap by itself in its OWN read-only salon (visible to everyone,
    even outside the pong roles). Discord renders no markdown table -
    the recap rides an EMBED, ONE LINE PER MATCH in the description
    (2026-12-16: the table's position underlined, the round rides the
    title, the winner bolded); the unsettled tables carry a pending
    line (the admin's edit lands after the close, the next refresh of
    this board is the season's own recap). Best-effort: a missing
    salon or a failed post logs and never blocks the close.
    """
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    channel_id = str(await stored_channel_id(guild_id, "mod/pong", "recap") or "")
    channel = bot.get_channel(int(channel_id)) if channel_id.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        logger.warning("PONG RECAP: the recaps salon is unusable (stored id %r)", channel_id)
        return False
    lines: list[str] = []
    for table in closed.get("tables") or ():
        name = str(table.get("name") or "")
        if not name:
            continue
        result = dict(table.get("result") or {})
        players = list(table.get("players") or ())
        score = str(result.get("score") or "")
        label = _recap_table_label(name)
        if score:
            lines.append(
                _tr(
                    "pong.recap.row",
                    locale,
                    table=label,
                    result=_bold_winner(players, score),
                )
            )
        else:
            lines.append(
                _tr(
                    "pong.recap.row_pending",
                    locale,
                    table=label,
                    players=f"{_side_name(players, 0)} - {_side_name(players, 1)}",
                )
            )
    if not lines:
        return False
    embed = discord.Embed(
        title=_tr("pong.recap.title", locale, round=int(closed.get("round") or 0)),
        description="\n".join(lines),
        color=0xF1C40F,
    )
    try:
        await channel.send(embed=embed)
    except Exception:  # noqa: BLE001 - the recap degrades, the close stands
        logger.warning("PONG RECAP: the post failed on guild %s", guild_id, exc_info=True)
        return False
    return True


async def _finalize_round(
    bot: Any,
    service: Any,
    guild: discord.Guild,
    closed: dict[str, Any],
    locale: str,
) -> int:
    """Archive the closed round's salons, publish the recap, refresh the boards.

    The manual door (the round selector's close) and the round's
    own self-closing tail (the owner's 2027-01-01 direction: a
    round whose every table carries a validated result closes BY
    ITSELF, the orphan-recap incident never returns) land on the
    same feet: every salon still standing archives (the writes
    lock, the archives category, the EVENT retires its cast, not
    the match - the 2026-12-24 evening direction), the recap posts
    on its own (best-effort), every board follows. Returns the
    archived count.
    """
    guild_id = str(guild.id)
    now = int(time.time())
    archived = 0
    for table in closed.get("tables") or ():
        channel_id = str(table.get("channel_id") or "")
        if not channel_id:
            continue
        if table.get("salon_archived_at"):
            continue
        channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
        if not isinstance(channel, discord.TextChannel):
            continue
        await _archive_table_salon(
            service,
            bot,
            guild,
            channel,
            {"players": list(table.get("players") or ())},
            locale,
            now,
        )
        archived += 1
    logger.info(
        "PONG ENGINE close guild=%s round=%s archived=%s",
        guild_id,
        int(closed.get("round") or 0),
        archived,
    )
    await _post_round_recap(bot, guild_id, closed, locale)
    await _refresh_planning(bot, guild_id, service)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    await _refresh_helper(bot, guild_id, service)
    await _refresh_tutorial(bot, guild_id)
    await _refresh_caster_panel(bot, guild_id, service)
    return archived


async def _after_table_settled(
    bot: Any,
    service: Any,
    guild: discord.Guild,
    payload: dict[str, Any],
    guild_locale: str,
) -> None:
    """The settled table's own tail: the self-closing round, the auto-wave.

    The owner's 2027-01-01 direction, best-effort on every landing
    (the validate button, the agreed declaration, the admin's
    forced score): (1) a round whose every table now carries a
    validated result CLOSES BY ITSELF - the recap posts, the salons
    archive, the orphan round of the 2027-01-01 incident never
    returns; (2) the standing progressive round then grows on its
    own - the feeders that settled seat the next tables (the
    wave). Every step logs its failure and never blocks the
    validation's own reply.
    """
    guild_id = str(guild.id)
    try:
        round_index = int(payload.get("round") or 0)
        round_document = await service.engine_round_state(
            guild_id, str(payload.get("round_id") or "")
        )
        if round_document is not None and not round_document.get("closed_at"):
            tables = list(round_document.get("tables") or ())
            waiting = list(round_document.get("pending") or ())
            settled = all(
                str((table.get("result") or {}).get("status") or "") == "validated"
                for table in tables
            )
            # a progressive round still holding pending pairs never
            # closes itself: the wave owns those seats, the close owns
            # the round once NOTHING keeps waiting
            if tables and settled and not waiting:
                closed = await service.engine_close_round(
                    guild_id, "auto", int(time.time()), round_index=round_index
                )
                round_locale = (
                    str(closed.get("tournament_locale") or "") or guild_locale
                )
                await _finalize_round(bot, service, guild, closed, round_locale)
                await _post_admin_journal(
                    bot,
                    guild_id,
                    (
                        _tr(
                            "pong.journal.action",
                            guild_locale,
                            action=_tr("pong.journal.step_autoclose", guild_locale),
                        ),
                        _tr("pong.journal.by", guild_locale, player="🤖"),
                        _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
                    ),
                )
                logger.info(
                    "PONG ENGINE autoclose guild=%s round=%s", guild_id, round_index
                )
    except Exception:  # noqa: BLE001 - the auto-close degrades quietly
        logger.warning(
            "PONG ENGINE autoclose failed on guild %s", guild_id, exc_info=True
        )
    try:
        waved = await _wave_round_body(bot, service, guild)
        if waved is not None:
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        guild_locale,
                        action=_tr("pong.journal.step_wave", guild_locale),
                    ),
                    _tr("pong.engine.round_waved", guild_locale, count=int(waved[1])),
                    _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
                ),
            )
    except Exception:  # noqa: BLE001 - the wave degrades quietly
        logger.warning("PONG ENGINE wave failed on guild %s", guild_id, exc_info=True)


_SETTINGS_VIEW_ID = "panel:mod:pong:settings"


def _settings_panel_view(
    locale: str,
    *,
    include_start: bool = True,
    start_registrations: bool = False,
    reopen_registrations: bool = False,
) -> discord.ui.View:
    """The settings panel's buttons: the configuration, the prod lifecycle, the purge, the probes.

    The owner's 2026-12-17 clean split: this panel is the PROD
    control surface. The owner's 2026-12-20 reconfigure direction
    reshapes it: the CONFIGURE door (the round 28 wizard) rides
    FIRST and NEVER leaves the panel - with no tournament it creates,
    with a live tournament it re-opens the same wizard pre-filled
    with the standing configuration (the pins refresh, the
    announcement never repeats). The PREVIEW door rides second, the
    organizer's look before the round's opening click (the owner's
    2026-12-20 order). The START door's LABEL follows the live
    answer (``start_registrations``): "Start the registrations"
    while no tournament exists (the click opens the wizard - the
    creation IS the opening), "Start the tournament" once one does,
    "Reopen the registrations" while a started one still holds no
    round (``reopen_registrations``, the owner's 2026-12-23
    stranded-seats incident).
    The owner's 2027-01-01 merge: the ROUND door and the CLOSE door
    become ONE "round management" door - the selector inside names
    the round to close or pursue (the 2027-01-01 incident: a round
    opened while the previous one never closed, the recap never
    posted, the old door could only read the latest round), and the
    freed slot keeps the panel at SEVEN doors. The START door leaves
    the panel while the tournament runs; the refresh brings it back
    once the round closes or every table settles, and the engine's
    typed doors guard the race anyway (two admins, two clicks). The
    HANDBOOK door is RETIRED (2026-12-20): the handbook is the
    wizard's own field (pre-filled, an empty answer clears the pin).
    The live ELO refresh (the retired manage menu's action,
    2026-12-15: the draw and the elo live HERE, the home carries no
    second admin door) wraps onto the view's second row (Discord
    caps five a row), and the players management door (2026-12-28)
    rides beside it: the admin's forced mid-tournament departures
    and the cancelled registrations. The test MACHINERY (the
    validate, the civ preset, the reset) lives on the 🧪 tester
    panel, never here. The scope's repair door does NOT live here
    (2026-12-16): it rides the home menu, the one surface that
    survives the mod's own folder.
    """
    view = discord.ui.View(timeout=None)
    for action, key in (
        ("engine_setup", "pong.settings.btn_setup"),
        ("engine_preview", "pong.settings.btn_preview"),
        ("engine_round_manage", "pong.settings.btn_round_manage"),
        ("engine_start", "pong.settings.btn_start"),
        ("engine_sweep", "pong.settings.btn_sweep"),
        ("engine_update_elo", "pong.settings.btn_update"),
        ("engine_manage", "pong.settings.btn_manage"),
    ):
        if action == "engine_start" and not include_start:
            continue
        if action == "engine_start" and start_registrations:
            key = "pong.settings.btn_start_registrations"
        if action == "engine_start" and reopen_registrations:
            key = "pong.settings.btn_reopen_registrations"
        view.add_item(ActionButton(_SETTINGS_VIEW_ID, action, _tr(key, locale)))
    return view


_TESTER_VIEW_ID = "panel:mod:pong:tester"


def _tester_panel_view(locale: str) -> discord.ui.View:
    """The tester panel's buttons: the TEST tournament's prep cycle alone.

    The owner's 2026-12-17 clean split: the test machinery (the test
    roster's bulk import, the bulk enrollment, the civ draft test
    preset, the cleanup) rides this admin-only board - the prod
    panels never carry it. The salon is admin-only and the handlers
    re-check the guild administrators anyway (R6: the engine never
    sees Discord permissions).
    """
    view = discord.ui.View(timeout=None)
    for action, key in (
        ("engine_setup", "pong.tester.btn_setup"),
        ("engine_validate", "pong.tester.btn_validate"),
        ("engine_civ_preset", "pong.tester.btn_civ_preset"),
        ("engine_reset", "pong.tester.btn_reset"),
    ):
        view.add_item(ActionButton(_TESTER_VIEW_ID, action, _tr(key, locale)))
    return view


async def _settings_body(bot: Any, guild_id: str, service: Any, locale: str) -> str:
    """The settings panel's body: the live state, the config, the channels."""
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    settings: dict[str, Any] = {}
    try:
        settings = dict(await service.engine_declared_settings(guild_id) or {})
    except Exception:  # noqa: BLE001 - the declared data degrades to the defaults
        logger.warning("PONG SETTINGS: the declared settings unreadable", exc_info=True)
    live = await service.engine_live(guild_id)
    # the owner's 2026-12-21 direction: the panel titles with the live
    # tournament's OWN name - a rename through the wizard reads here
    # right away (the reconfigure renames the document)
    name = str((live or {}).get("name") or "")
    lines = [_tr("pong.settings.title", locale, tournament=name)]
    if live is None:
        lines.append(_tr("pong.settings.no_tournament", locale))
    else:
        lines.append(_tr("pong.settings.state", locale, state=str(live.get("state") or "")))
        round_document = await service.engine_latest_round(guild_id)
        if round_document is not None:
            deadline = int(round_document.get("deadline") or 0)
            lines.append(
                _tr(
                    "pong.settings.round",
                    locale,
                    round=int(round_document.get("round") or 0),
                    deadline=f"<t:{deadline}:F>" if deadline else "-",
                )
            )
            if round_document.get("closed_at"):
                lines.append(_tr("pong.settings.closed", locale))
            tables = list(round_document.get("tables") or ())
            settled = sum(
                1
                for table in tables
                if str((table.get("result") or {}).get("status") or "") == "validated"
            )
            lines.append(_tr("pong.settings.progress", locale, count=f"{settled}/{len(tables)}"))
    lines.append(
        _tr(
            "pong.settings.retention",
            locale,
            days=int(settings.get("salon_retention_days") or 7),
        )
    )
    lines.append(
        _tr(
            "pong.settings.timezone",
            locale,
            timezone=str(settings.get("timezone") or "Europe/Paris"),
        )
    )
    lines.append(_tr("pong.engine.meta_bo", locale, bo=int(settings.get("bo_format") or 5)))
    lines.append(
        _tr(
            "pong.engine.meta_window",
            locale,
            window=str(settings.get("round_window") or "wed_tue"),
        )
    )
    mentions: list[str] = []
    for channel_key in ("announcements", "planning"):
        stored = str(await stored_channel_id(guild_id, "mod/pong", channel_key) or "")
        mentions.append(f"<#{stored}>" if stored.isdigit() else channel_key)
    lines.append(
        _tr("pong.settings.channels", locale, announcements=mentions[0], planning=mentions[1])
    )
    lines.append(_tr("pong.settings.hint", locale))
    return "\n".join(lines)


async def _refresh_settings_panel(bot: Any, guild_id: str, service: Any) -> None:
    """Refresh the ⚙️ settings panel (the pinned control surface).

    The panel renders in the TOURNAMENT's language (the round
    document's locale, the declared ``locale`` the fallback - never
    the guild's). The start door's label follows the live answer
    (2026-12-20): the registrations' opening while no tournament
    exists, the freeze once one does - and its third answer
    (2026-12-23): the registrations' REOPENING while a started
    tournament holds no round yet. The round management door
    (2027-01-01) never hides: the selector inside reads the
    engine's own overview, so a standing round answers with its
    own state instead of the panel guessing.
    """
    try:
        round_document = None
        try:
            round_document = await service.engine_latest_round(guild_id)
        except Exception:  # noqa: BLE001 - the panel renders without the round
            round_document = None
        locale = (
            str((round_document or {}).get("tournament_locale") or "")
            or await _declared_setting(bot, guild_id, service, "locale", "en")
        )
        include_start = True
        try:
            live = await service.engine_live(guild_id)
        except Exception:  # noqa: BLE001 - the panel renders without the tournament
            live = None
        # the start door's label follows the live answer (2026-12-20)
        # and its third answer (2026-12-23): "Start the registrations"
        # while no tournament exists (the click opens the Configure
        # wizard - the creation IS the opening), "Start the tournament"
        # once one enrolls, "Reopen the registrations" while a started
        # one still holds no round (the owner's stranded-seats
        # incident); once a round stands the door leaves the panel
        start_registrations = live is None
        reopen_registrations = False
        if live is not None and str(live.get("state") or "") == "running":
            if round_document is None:
                reopen_registrations = True
            else:
                include_start = False
        await _refresh_board(
            bot,
            guild_id,
            channel_key="settings",
            message_key="msg:settings",
            body=await _settings_body(bot, guild_id, service, locale),
            view=_settings_panel_view(
                locale,
                include_start=include_start,
                start_registrations=start_registrations,
                reopen_registrations=reopen_registrations,
            ),
        )
    except Exception:  # noqa: BLE001 - the panel degrades, the action stands
        logger.warning("PONG SETTINGS: the panel refresh failed on guild %s", guild_id, exc_info=True)


async def _refresh_tester_panel(bot: Any, guild_id: str, service: Any) -> None:
    """Refresh the 🧪 tester panel (the test cycle's pinned board).

    The owner's 2026-12-17 clean split: the TEST tournament's prep
    cycle owns this admin-only board; it renders the live state (the
    prod panels keep the prod lifecycle). The board renders in the
    TOURNAMENT's language like the settings panel, and the same
    best-effort rules apply: a failed refresh never blocks the
    action that triggered it.
    """
    try:
        round_document = None
        try:
            round_document = await service.engine_latest_round(guild_id)
        except Exception:  # noqa: BLE001 - the panel renders without the round
            round_document = None
        locale = (
            str((round_document or {}).get("tournament_locale") or "")
            or await _declared_setting(bot, guild_id, service, "locale", "en")
        )
        live = None
        try:
            live = await service.engine_live(guild_id)
        except Exception:  # noqa: BLE001 - the panel renders without the tournament
            live = None
        reg_ends = 0
        try:
            reg_ends = int(
                (await service.engine_declared_settings(guild_id) or {}).get(
                    "registration_ends_at"
                )
                or 0
            )
        except Exception:  # noqa: BLE001 - the close line degrades away
            reg_ends = 0
        lines = [_tr("pong.tester.title", locale)]
        if live is None:
            lines.append(_tr("pong.tester.no_tournament", locale))
        else:
            lines.append(_tr("pong.tester.state", locale, state=str(live.get("state") or "")))
            if str(live.get("state") or "") == "enrolling" and reg_ends:
                lines.append(
                    _tr("pong.tester.reg_ends", locale, deadline=f"<t:{reg_ends}:F>")
                )
        await _refresh_board(
            bot,
            guild_id,
            channel_key="tester",
            message_key="msg:tester",
            body="\n".join(lines),
            view=_tester_panel_view(locale),
        )
    except Exception:  # noqa: BLE001 - the panel degrades, the action stands
        logger.warning("PONG TESTER: the panel refresh failed on guild %s", guild_id, exc_info=True)


async def _refresh_helper(bot: Any, guild_id: str, service: Any) -> None:
    """Refresh the 🤖 bot-commands helper (the pinned front door).

    The helper carries what is RUNNING (the owner's 2026-12-15
    direction): the tournament and round state, the profile step (the
    2026-12-21 evening direction: the registration requires the aoe2
    account linked first), where to register, the results and schedule
    flows, the key channels and the links (the handbook, the admin
    guide - docs/ADMIN.md).
    """
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    try:
        settings: dict[str, Any] = {}
        try:
            settings = dict(await service.engine_declared_settings(guild_id) or {})
        except Exception:  # noqa: BLE001 - the links degrade to the placeholders
            settings = {}
        live = await service.engine_live(guild_id)
        round_document = await service.engine_latest_round(guild_id)
        locale = (
            str((round_document or {}).get("tournament_locale") or "")
            or await stored_guild_locale(bot, guild_id)
        )
        lines = [_tr("pong.helper.title", locale)]
        if live is not None:
            lines.append(
                _tr(
                    "pong.helper.state",
                    locale,
                    tournament=str(live.get("name") or ""),
                    state=str(live.get("state") or ""),
                )
            )
        else:
            lines.append(_tr("pong.helper.idle", locale))
        if round_document is not None:
            deadline = int(round_document.get("deadline") or 0)
            lines.append(
                _tr(
                    "pong.helper.round",
                    locale,
                    round=int(round_document.get("round") or 0),
                    deadline=f"<t:{deadline}:F>" if deadline else "-",
                )
            )
        reg_ends = int(settings.get("registration_ends_at") or 0)
        if live is not None and str(live.get("state") or "") == "enrolling" and reg_ends:
            lines.append(
                _tr("pong.helper.reg_deadline", locale, deadline=f"<t:{reg_ends}:F>")
            )
        lines.append(_tr("pong.helper.flow_head", locale))
        lines.extend(
            (
                _tr("pong.helper.flow_profile", locale),
                _tr("pong.helper.flow_register", locale),
                _tr("pong.helper.flow_candidates_head", locale),
                _tr("pong.helper.flow_candidate", locale),
                _tr("pong.helper.flow_participant", locale),
                _tr("pong.helper.flow_selection", locale),
                _tr("pong.helper.flow_tables", locale),
                _tr("pong.helper.flow_result", locale),
                _tr(
                    "pong.helper.flow_schedule",
                    locale,
                    button=f"**{_tr('pong.table.btn_schedule', locale)}**",
                ),
            )
        )
        lines.append(_tr("pong.helper.channels_head", locale))
        for channel_key, label_key in (
            ("announcements", "pong.helper.lbl_announcements"),
            ("planning", "pong.helper.lbl_planning"),
            ("records", "pong.helper.lbl_records"),
            ("casting", "pong.helper.lbl_casting"),
        ):
            stored = str(await stored_channel_id(guild_id, "mod/pong", channel_key) or "")
            lines.append(
                _tr(
                    "pong.helper.channel_line",
                    locale,
                    label=_tr(label_key, locale),
                    channel=f"<#{stored}>" if stored.isdigit() else channel_key,
                )
            )
        lines.append(_tr("pong.helper.links_head", locale))
        lines.append(
            _tr(
                "pong.helper.link_handbook",
                locale,
                handbook=_bare_link(str(settings.get("handbook_url") or "") or "-"),
            )
        )
        lines.append(
            _tr(
                "pong.helper.link_admin",
                locale,
                admin_doc=_bare_link(str(settings.get("admin_doc_url") or "") or "-"),
            )
        )
        await _refresh_board(
            bot,
            guild_id,
            channel_key="bot_commands",
            message_key="msg:helper",
            body="\n".join(lines),
        )
    except Exception:  # noqa: BLE001 - the helper degrades, the action stands
        logger.warning("PONG HELPER: the refresh failed on guild %s", guild_id, exc_info=True)


async def _refresh_tutorial(bot: Any, guild_id: str) -> None:
    """Refresh the ❓ helper tutorial (the ROOT salon's pinned guide).

    The owner's 2026-12-19 direction: one READ-ONLY #helper channel at
    the general level, the surface every newcomer is pointed at - the
    guided path in three steps (register the profile, follow the live
    tournaments and sign up, the started tournament's table salons).
    The channel is the PLATFORM's (config/views.yaml's root scope),
    the content the mod's: the links resolve through the stored
    channel ids (root/general and the pong mod's own salons) and
    degrade to the bare keys while a salon is missing; the board
    rides the persist resolutions under the ROOT scope.
    """
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    async def _link(scope: str, key: str) -> str:
        stored = str(await stored_channel_id(guild_id, scope, key) or "")
        return f"<#{stored}>" if stored.isdigit() else f"**{key}**"

    try:
        locale = await stored_guild_locale(bot, guild_id)
        lines = [
            _tr("pong.tutorial.title", locale),
            _tr(
                "pong.tutorial.step_profile",
                locale,
                general=await _link("root", "general"),
            ),
            _tr("pong.tutorial.means_head", locale),
            _tr("pong.tutorial.mean_name", locale),
            _tr("pong.tutorial.mean_id", locale),
            _tr(
                "pong.tutorial.step_join",
                locale,
                seasons=await _link("mod/pong", "seasons"),
                accueil=await _link("mod/pong", "general"),
            ),
            _tr(
                "pong.tutorial.step_play",
                locale,
                announcements=await _link("mod/pong", "announcements"),
            ),
        ]
        await _refresh_board(
            bot,
            guild_id,
            channel_key="helper",
            message_key="msg:tutorial",
            body="\n".join(lines),
            scope="root",
        )
    except Exception:  # noqa: BLE001 - the tutorial degrades, the action stands
        logger.warning("PONG TUTORIAL: the refresh failed on guild %s", guild_id, exc_info=True)


async def _tutorial_scope_sync(guild_id: str, bot: Any) -> int:
    """The ROOT scope's mirror sync: the tutorial rides the Synchroniser.

    The #helper channel is the PLATFORM's root scope (created only by
    the bot admin menu's Synchroniser - the boot never creates a
    channel), while the tutorial pinned in it is the MOD's content -
    and the mod's own repair door never provisions that channel. The
    gap (2026-12-19 live): an admin runs the root Synchroniser, the
    channel appears EMPTY, and the tutorial waits for a pong action
    nobody thinks to click. The scope_surfaces contract closes it:
    ``register_scope_sync`` declarations run right after the scope's
    channels stand (run_scope_repair's step 3b), so the SAME click
    that creates #helper lands the pinned guide in it.

    The count stays 0: the tutorial is a pin, not a catalog post, and
    the repair report only counts posts (a silent step keeps the
    repair's own story clean).
    """
    await _refresh_tutorial(bot, guild_id)
    return 0


# --- the caster panel: the casters' scheduled events (2026-12-15) ---------


_CASTER_VIEW_ID = "panel:mod:pong:caster"


async def _is_caster(bot: Any, interaction: discord.Interaction) -> bool:
    """The caster panel's guard: an admin or the declared caster role."""
    if _is_admin(interaction):
        return True
    resolver = getattr(bot, "mod_roles_service", None)
    resolve = getattr(resolver, "resolve_role_id", None)
    if resolve is None:
        return False
    try:
        value = resolve(str(interaction.guild_id or ""), "pong", "pong_caster")
        if hasattr(value, "__await__"):
            value = await value
        role_id = str(value or "")
    except Exception:  # noqa: BLE001 - an unresolved role refuses the door
        return False
    if not role_id.isdigit():
        return False
    roles = getattr(getattr(interaction, "user", None), "roles", None) or ()
    return any(str(getattr(role, "id", "")) == role_id for role in roles)


def _caster_panel_view(locale: str) -> discord.ui.View:
    """The caster panel's two doors: schedule a cast, manage one's own."""
    view = discord.ui.View(timeout=None)
    for action, key in (
        ("cast_create", "pong.cast.btn_create"),
        ("cast_manage", "pong.cast.btn_manage"),
    ):
        view.add_item(ActionButton(_CASTER_VIEW_ID, action, _tr(key, locale)))
    return view


def _caster_panel_body(casts: list[dict[str, Any]], locale: str) -> str:
    """The panel's body: the live casts, one line each (the board's read)."""
    lines = [_tr("pong.cast.panel_title", locale)]
    if not casts:
        lines.append(_tr("pong.cast.empty", locale))
    for cast in casts:
        lines.append(
            _tr(
                "pong.cast.line",
                locale,
                table=str(cast.get("table_name") or ""),
                time=f"<t:{int(cast.get('at') or 0)}:F>",
                caster=f"<@{str(cast.get('caster_id') or '')}>",
            )
        )
    lines.append(_tr("pong.cast.panel_hint", locale))
    return "\n".join(lines)


async def _refresh_caster_panel(bot: Any, guild_id: str, service: Any) -> None:
    """Refresh the 🎙️ caster-panel board (the pinned caster surface).

    The board lives in the declared caster_panel salon (the admin
    group, caster+admin access): it renders in the tournament's
    language and lists the guild's live casts. Best-effort: a missing
    salon logs, the lifecycle actions stand.
    """
    try:
        casts: list[dict[str, Any]] = []
        try:
            # a positive now sweeps the ended events first (the
            # owner's 2026-12-24 evening direction): the panel never
            # lists a cast whose stream is over
            casts = list(await service.engine_list_casts(guild_id, int(time.time())))
        except Exception:  # noqa: BLE001 - the reads degrade to the empty board
            casts = []
        locale = "en"
        try:
            round_document = await service.engine_latest_round(guild_id)
            locale = str((round_document or {}).get("tournament_locale") or "") or (
                await _declared_setting(bot, guild_id, service, "locale", "en")
            )
        except Exception:  # noqa: BLE001,S110 - the locale degrades to en
            locale = "en"
        active = [
            dict(cast) for cast in casts if str(cast.get("status") or "") == "active"
        ]
        await _refresh_board(
            bot,
            guild_id,
            channel_key="caster_panel",
            message_key="msg:caster",
            body=_caster_panel_body(active, locale),
            view=_caster_panel_view(locale),
        )
    except Exception:  # noqa: BLE001 - the panel degrades, the action stands
        logger.warning("PONG CAST: the panel refresh failed on guild %s", guild_id, exc_info=True)


async def _find_scheduled_event(guild: discord.Guild, event_id: str) -> Any:
    """Fetch the guild's scheduled event (None when it left)."""
    if not str(event_id).isdigit():
        return None
    try:
        return await guild.fetch_scheduled_event(int(event_id))
    except discord.HTTPException:  # noqa: BLE001 - a gone event answers None
        return None


def _exc_reason(exc: BaseException, limit: int = 240) -> str:
    """Fold the whole exception into the boundary reply's one-line reason.

    The 2026-12-16 live 50035 read as a bare "Invalid Form Body" in the
    ephemeral reply - the field's detail ("In privacy_level: This field
    is required") rides on the lines AFTER the first, and only the log
    told which field Discord refused. Whitespace-folded, capped.
    """
    return " ".join(str(exc).split())[:limit]


def _caster_display_name(guild: discord.Guild | None, caster_id: str) -> str:
    """The caster's display name (the event title's tail, 2026-12-24).

    Several casters may cover the same match: the event's name
    carries its caster so the guild's event list tells the streams
    apart. A departed member degrades to the bare id.
    """
    member = guild.get_member(int(caster_id)) if guild is not None and caster_id.isdigit() else None
    return str(member.display_name) if member is not None else caster_id


async def _grant_caster_archive_access(
    guild: discord.Guild | None, channel_id: str, caster_id: str
) -> None:
    """Grant the caster read access to the archived salon (best-effort).

    The owner's 2026-12-24 evening direction: a caster may cover a
    PREVIOUS round's match - the retro-cast rides an archived table,
    so the caster reads the salon they cover, read-only like the
    players (the writes stay locked, the archive stays an archive).
    """
    if guild is None or not channel_id.isdigit() or not caster_id.isdigit():
        return
    member = guild.get_member(int(caster_id))
    channel = guild.get_channel(int(channel_id))
    if member is None or not isinstance(channel, discord.TextChannel):
        return
    try:
        await channel.set_permissions(
            member,
            view_channel=True,
            send_messages=False,
            read_message_history=True,
            reason="pong: the caster follows the archived table they cover",
        )
    except Exception:  # noqa: BLE001 - the access degrades, the cast stands
        logger.warning(
            "PONG CAST: the archive access failed for %s", caster_id, exc_info=True
        )


async def _notify_schedule_change_casters(
    guild: discord.Guild | None,
    cancelled_casts: list[dict[str, Any]],
    *,
    moved_at: int,
    locale: str,
) -> None:
    """The moved appointment hands its casts back (the owner's 2026-12-24
    evening direction).

    The plan moved (or left) under the casts' feet: the engine
    already cancelled the records, this side deletes each Discord
    event (the stream rode the old slot) and warns each caster - a
    DM, best-effort (a closed DM degrades to the log, the cast
    record stands cancelled either way). ``moved_at`` carries the new
    epoch when the plan moved, zero when it left.
    """
    for cast in cancelled_casts:
        caster_id = str(cast.get("caster_id") or "")
        event_id = str(cast.get("event_id") or "")
        table_name = str(cast.get("table_name") or "")
        if event_id and guild is not None:
            event = await _find_scheduled_event(guild, event_id)
            if event is not None:
                try:
                    await event.delete()
                except Exception:  # noqa: BLE001 - a gone event is the goal
                    logger.warning(
                        "PONG CAST: the moved-plan event delete degraded", exc_info=True
                    )
        member = guild.get_member(int(caster_id)) if guild is not None and caster_id.isdigit() else None
        if member is None:
            continue
        try:
            if moved_at > 0:
                await member.send(
                    _tr("pong.cast.schedule_moved", locale, table=table_name, time=f"<t:{moved_at}:F>")
                )
            else:
                await member.send(_tr("pong.cast.schedule_dropped", locale, table=table_name))
        except Exception:  # noqa: BLE001 - the DM degrades to the log
            logger.warning(
                "PONG CAST: the moved-plan warning failed for %s", caster_id, exc_info=True
            )


class _CastModal(discord.ui.Modal):
    """The cast's inputs: when, where, how long (the event's door).

    The when field carries the match's own appointment as its DEFAULT
    (the owner's 2026-12-24 direction): the cast rides a scheduled
    match, its plan is the natural start - the caster may still move
    the date (the event is theirs), the default only removes the
    copy-paste.
    """

    def __init__(
        self,
        bot: Any,
        service: Any,
        locale: str,
        timezone: str,
        round_id: str,
        table: dict[str, Any],
        default_at: int = 0,
    ) -> None:
        super().__init__(title=_tr("pong.cast.modal_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._timezone = timezone
        self._round_id = round_id
        self._table = dict(table)
        self.when = discord.ui.TextInput(
            label=_tr("pong.cast.when_label", locale),
            placeholder="<t:1766000000:F> | 2026-12-17 20:30",
            default=f"<t:{default_at}:F>" if default_at > 0 else None,
            min_length=4,
            max_length=64,
            required=True,
        )
        self.location = discord.ui.TextInput(
            label=_tr("pong.cast.location_label", locale),
            max_length=100,
            required=True,
        )
        self.hours = discord.ui.TextInput(
            label=_tr("pong.cast.duration_label", locale),
            placeholder="2",
            min_length=1,
            max_length=2,
            required=False,
        )
        self.add_item(self.when)
        self.add_item(self.location)
        self.add_item(self.hours)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Create the Discord event, record the cast (ephemeral reply)."""
        locale = self._locale
        guild = interaction.guild
        guild_id = str(interaction.guild_id or "")
        at = _parse_schedule_time(self.when.value, self._timezone)
        await interaction.response.defer(ephemeral=True)
        if at is None:
            await interaction.followup.send(_tr("pong.cast.bad_time", locale), ephemeral=True)
            return
        hours = 2
        raw = str(self.hours.value or "").strip()
        if raw and (not raw.isdigit() or not 1 <= int(raw) <= 12):
            await interaction.followup.send(
                _tr("pong.cast.bad_duration", locale), ephemeral=True
            )
            return
        if raw:
            hours = int(raw)
        # the cast rides a FUTURE event (2026-12-16, the owner's
        # direction): a start in the past is a slip of the input, the
        # door refuses it instead of scheduling a ghost
        if at < int(time.time()):
            await interaction.followup.send(_tr("pong.cast.past_time", locale), ephemeral=True)
            return
        # the cast rides the round's window too (the owner's
        # 2026-12-27 morning direction): the same fifteen-day delta
        # past the round's end refuses the event before Discord
        # ever hears about it - no 2038 ghost on the schedule
        horizon = await _planning_horizon(self._service, guild_id)
        if horizon and at > horizon:
            await interaction.followup.send(
                _tr("pong.cast.beyond_time", locale, time=f"<t:{horizon}:F>"),
                ephemeral=True,
            )
            return
        if guild is None:
            await interaction.followup.send(_tr("pong.cast.event_failed", locale, reason="no guild"), ephemeral=True)
            return
        table_name = str(self._table.get("name") or "")
        players = list(self._table.get("players") or ())
        location = str(self.location.value or "").strip()[:100]
        try:
            event = await guild.create_scheduled_event(
                name=_tr(
                    "pong.cast.event_name",
                    locale,
                    table=table_name,
                    caster=_caster_display_name(guild, str(interaction.user.id)),
                )[:100],
                description=_tr(
                    "pong.cast.event_desc",
                    locale,
                    players=f"{_side_name(players, 0)} vs {_side_name(players, 1)}",
                ),
                entity_type=discord.EntityType.external,
                # discord.py 2.7 leaves privacy_level out of the payload
                # unless it is passed - and the API requires it (the
                # 2026-12-16 live 50035: "In privacy_level: This field
                # is required")
                privacy_level=discord.PrivacyLevel.guild_only,
                start_time=datetime.fromtimestamp(at, tz=ZoneInfo("UTC")),
                end_time=datetime.fromtimestamp(at + hours * 3600, tz=ZoneInfo("UTC")),
                location=location,
            )
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = _exc_reason(exc)
            logger.warning("PONG CAST: the event failed on guild %s: %s", guild_id, reason, exc_info=True)
            await interaction.followup.send(
                _tr("pong.cast.event_failed", locale, reason=reason), ephemeral=True
            )
            return
        cast = {
            "caster_id": str(interaction.user.id),
            # the engine keys the record on the event id (record_cast
            # guards both fields; the 2026-12-16 live failure read
            # "cast without caster_id or event_id" and rolled the
            # freshly created Discord event back)
            "event_id": str(event.id),
            "round_id": self._round_id,
            "table_name": table_name,
            "channel_id": str(self._table.get("channel_id") or ""),
            "at": int(at),
            "end": int(at + hours * 3600),
            "location": location,
        }
        try:
            await self._service.engine_record_cast(guild_id, cast, int(time.time()))
        except PongError as exc:
            try:
                await event.delete()
            except discord.HTTPException:  # noqa: BLE001,S110 - the rollback degrades
                pass
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = _exc_reason(exc)
            try:
                await event.delete()
            except discord.HTTPException:  # noqa: BLE001,S110 - the rollback degrades
                pass
            logger.warning("PONG CAST: the record failed on guild %s: %s", guild_id, reason, exc_info=True)
            await interaction.followup.send(
                _tr("pong.cast.event_failed", locale, reason=reason), ephemeral=True
            )
            return
        link = f"https://discord.com/events/{guild_id}/{event.id}"
        logger.info(
            "PONG CAST created guild=%s table=%s event=%s at=%s by=%s",
            guild_id,
            table_name,
            event.id,
            at,
            str(interaction.user.id),
        )
        await interaction.followup.send(
            _tr("pong.cast.created", locale, link=link), ephemeral=True
        )
        # a retro-cast rides an archived salon (the owner's
        # 2026-12-24 evening direction): the caster reads the table
        # they cover, read-only like the players
        if self._table.get("salon_archived_at"):
            await _grant_caster_archive_access(
                guild, str(self._table.get("channel_id") or ""), str(interaction.user.id)
            )
        await _refresh_caster_panel(self._bot, guild_id, self._service)
        # the journal reads every cast move (the owner's 2026-12-25
        # direction): the creation posts, the reschedule, the retable
        # and the cancel follow on the same salon
        cast_journal_locale = await stored_guild_locale(self._bot, guild_id)
        await _post_admin_journal(
            self._bot,
            guild_id,
            (
                _tr(
                    "pong.journal.cast_created",
                    cast_journal_locale,
                    table=table_name,
                ),
                _tr("pong.journal.slot", cast_journal_locale, time=f"<t:{at}:F>"),
                _tr("pong.journal.by", cast_journal_locale, player=f"<@{interaction.user.id}>"),
                _tr("pong.journal.at", cast_journal_locale, time=_utc_stamp()),
            ),
        )


def _cast_round_options(
    entries: list[dict[str, Any]], locale: str
) -> list[discord.SelectOption]:
    """The round options (the owner's 2026-12-24 evening follow-up).

    The latest round reads first, the count tells the caster what
    waits behind each door; Discord caps a select at twenty-five
    options, the engine's order reads the latest rounds first, the
    overflow stays off the door.
    """
    options: list[discord.SelectOption] = []
    for entry in entries:
        options.append(
            discord.SelectOption(
                label=_tr(
                    "pong.cast.round_option", locale, round=int(entry.get("round") or 0)
                )[:100],
                value=str(entry.get("round_id") or "")[:100],
                description=_tr(
                    "pong.cast.round_option_desc",
                    locale,
                    tables=int(entry.get("castable") or 0),
                )[:100],
            )
        )
    return options[:25]


def _cast_table_options(
    tables: list[dict[str, Any]], locale: str
) -> list[discord.SelectOption]:
    """The table options: the players ride the description."""
    options: list[discord.SelectOption] = []
    for table in tables:
        name = str(table.get("name") or "")
        if not name:
            continue
        players = list(table.get("players") or ())
        options.append(
            discord.SelectOption(
                label=name[:100],
                value=name[:100],
                description=_tr(
                    "pong.cast.option_players",
                    locale,
                    players=f"{_side_name(players, 0)} vs {_side_name(players, 1)}",
                )[:100],
            )
        )
    return options


def _cast_range_options(
    tables: list[dict[str, Any]], locale: str
) -> list[discord.SelectOption]:
    """The range options page Discord's twenty-five-option cap.

    The owner's 2026-12-24 evening follow-up: a wide round reads as
    'tables 1-25', then '26-50' - every table stays reachable behind
    the intermediate picks.
    """
    options: list[discord.SelectOption] = []
    for page in range(0, len(tables), 25):
        page_tables = tables[page : page + 25]
        options.append(
            discord.SelectOption(
                label=_tr(
                    "pong.cast.range_option",
                    locale,
                    first=page + 1,
                    last=page + len(page_tables),
                )[:100],
                value=str(page // 25),
            )
        )
    return options


async def _send_table_select(
    step: discord.Interaction,
    tables: list[dict[str, Any]],
    *,
    choose_key: str,
    on_table: Callable[[discord.Interaction, dict[str, Any]], Awaitable[None]],
) -> None:
    """The table door: the picked table hands itself to the caller."""
    locale = _locale(step)
    view = discord.ui.View(timeout=None)
    select = discord.ui.Select(
        placeholder=_tr(choose_key, locale),
        options=_cast_table_options(tables, locale),
    )

    async def _picked_table(pick: discord.Interaction) -> None:
        """The picked table rides the door's callback."""
        name = str(select.values[0] if select.values else "")
        table = next(
            (item for item in tables if str(item.get("name") or "") == name), None
        )
        if table is None:
            await pick.response.send_message(
                _tr("pong.cast.not_found", _locale(pick)), ephemeral=True
            )
            return
        await on_table(pick, table)

    select.callback = _picked_table
    view.add_item(select)
    await step.response.send_message(
        content=_tr(choose_key, locale), view=view, ephemeral=True
    )


async def _send_table_range_pick(
    step: discord.Interaction,
    tables: list[dict[str, Any]],
    *,
    choose_key: str,
    on_table: Callable[[discord.Interaction, dict[str, Any]], Awaitable[None]],
) -> None:
    """The tables door pages Discord's twenty-five-option cap.

    A round of twenty-five castable tables or fewer reads as one
    select; a wider one opens the range pick - 'tables 1-25', then
    '26-50' - and the picked range reads its own page (the owner's
    2026-12-24 evening follow-up).
    """
    locale = _locale(step)
    if len(_cast_table_options(tables, locale)) <= 25:
        await _send_table_select(step, tables, choose_key=choose_key, on_table=on_table)
        return
    view = discord.ui.View(timeout=None)
    select = discord.ui.Select(
        placeholder=_tr("pong.cast.range_choose", locale),
        options=_cast_range_options(tables, locale),
    )

    async def _picked_range(pick: discord.Interaction) -> None:
        """The picked range opens its own page of tables."""
        page = int(str(pick.values[0] if pick.values else "0") or 0)
        await _send_table_select(
            pick,
            tables[page * 25 : page * 25 + 25],
            choose_key=choose_key,
            on_table=on_table,
        )

    select.callback = _picked_range
    view.add_item(select)
    await step.response.send_message(
        content=_tr("pong.cast.range_choose", locale), view=view, ephemeral=True
    )


async def _send_cast_table_pick(
    click: discord.Interaction,
    service: Any,
    *,
    content_key: str,
    choose_table_key: str,
    on_table: Callable[[discord.Interaction, dict[str, Any]], Awaitable[None]],
) -> None:
    """The cast table door rides the intermediate picks.

    The owner's 2026-12-24 evening follow-up: the ROUND first - every
    round of the live tournament that carries a castable table reads,
    the latest first - then the round's tables, the twenty-five-option
    overflow paged by ranges. The engine owns the door's truth (the
    appointment's signatures stay the only gate), every table of
    every round stays reachable.
    """
    locale = _locale(click)
    guild_id = str(click.guild_id or "")
    try:
        rounds = [dict(entry) for entry in await service.engine_castable_rounds(guild_id)]
    except Exception:  # noqa: BLE001 - the read degrades to the honest empty door
        rounds = []
    if not rounds:
        await click.response.send_message(
            _tr("pong.cast.needs_appointment", locale), ephemeral=True
        )
        return
    view = discord.ui.View(timeout=None)
    select = discord.ui.Select(
        placeholder=_tr("pong.cast.round_choose", locale),
        options=_cast_round_options(rounds, locale),
    )

    async def _picked_round(step: discord.Interaction) -> None:
        """The picked round narrows the tables' door to its own tables."""
        step_locale = _locale(step)
        step_guild_id = str(step.guild_id or "")
        round_id = str(select.values[0] if select.values else "")
        try:
            tables = [
                dict(table)
                for table in await service.engine_castable_tables(step_guild_id, round_id)
            ]
        except Exception:  # noqa: BLE001 - the read degrades to none
            tables = []
        if not tables:
            await step.response.send_message(
                _tr("pong.cast.needs_appointment", step_locale), ephemeral=True
            )
            return
        await _send_table_range_pick(
            step, tables, choose_key=choose_table_key, on_table=on_table
        )

    select.callback = _picked_round
    view.add_item(select)
    await click.response.send_message(
        content=_tr(content_key, locale), view=view, ephemeral=True
    )


def _cast_create_handler(bot: Any, service: Any) -> Any:
    """Build the cast scheduling action: pick the round, pick the
    table, open the modal.

    The engine owns the door's truth (the owner's 2026-12-24 evening
    directions): every round of the live tournament rides the list -
    the current one first, the PREVIOUS ones behind it (a retro-cast
    covers a played match too), a cast rides any table whose
    appointment carries BOTH signatures - and the picked appointment
    pre-fills the modal's date (the match's own plan is the natural
    default). The owner's 2026-12-24 evening follow-up rides the
    picks: Discord caps a select at twenty-five options, the round
    pick and the range pick page a WIDE tournament so every table
    stays reachable.
    """

    async def handler(interaction: discord.Interaction) -> None:
        """List the castable rounds, the pick opens the tables' door."""
        locale = _locale(interaction)
        guild = interaction.guild
        guild_id = str(interaction.guild_id or "")
        if guild is None or not await _is_caster(bot, interaction):
            await interaction.response.send_message(
                _tr("pong.cast.forbidden", locale), ephemeral=True
            )
            return
        try:
            round_document = await service.engine_latest_round(guild_id)
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = _exc_reason(exc)
            logger.warning("PONG CAST: the round read failed: %s", reason, exc_info=True)
            await interaction.response.send_message(
                _tr("pong.cast.event_failed", locale, reason=reason), ephemeral=True
            )
            return
        if round_document is None:
            await interaction.response.send_message(
                _tr("pong.cast.no_round", locale), ephemeral=True
            )
            return
        timezone = await _declared_setting(bot, guild_id, service, "timezone", "Europe/Paris")

        async def _open_modal(click: discord.Interaction, table: dict[str, Any]) -> None:
            """The picked table opens the cast's modal (its appointment rides)."""
            # the appointment's epoch pre-fills the modal's date (the
            # owner's 2026-12-24 direction): the cast rides the
            # scheduled match, its own plan is the natural default -
            # the table carries its round (the retro-cast may ride a
            # previous one)
            schedule = dict(table.get("schedule") or {})
            await click.response.send_modal(
                _CastModal(
                    bot,
                    service,
                    _locale(click),
                    timezone,
                    str(table.get("round_id") or ""),
                    table,
                    default_at=int(schedule.get("at") or 0),
                )
            )

        await _send_cast_table_pick(
            interaction,
            service,
            content_key="pong.cast.create_hint",
            choose_table_key="pong.cast.choose",
            on_table=_open_modal,
        )

    return handler


class _CastRescheduleModal(discord.ui.Modal):
    """The reschedule inputs: a new start, a new length (the event's edit)."""

    def __init__(
        self, bot: Any, service: Any, locale: str, timezone: str, cast: dict[str, Any]
    ) -> None:
        super().__init__(title=_tr("pong.cast.reschedule_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._timezone = timezone
        self._cast = dict(cast)
        self.when = discord.ui.TextInput(
            label=_tr("pong.cast.when_label", locale),
            placeholder="<t:1766000000:F> | 2026-12-17 20:30",
            min_length=4,
            max_length=64,
            required=True,
        )
        self.hours = discord.ui.TextInput(
            label=_tr("pong.cast.duration_label", locale),
            placeholder="2",
            min_length=1,
            max_length=2,
            required=False,
        )
        self.add_item(self.when)
        self.add_item(self.hours)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Edit the event's schedule, patch the record (ephemeral)."""
        locale = self._locale
        guild = interaction.guild
        guild_id = str(interaction.guild_id or "")
        # the defense in depth (the owner's 2026-12-25 evening
        # direction): only the record's own caster edits its date -
        # the door picked the cast from the clicker's records, the
        # modal re-checks so the seam never widens
        if str(interaction.user.id) != str(self._cast.get("caster_id") or ""):
            await interaction.response.send_message(
                _tr("pong.cast.forbidden", locale), ephemeral=True
            )
            return
        at = _parse_schedule_time(self.when.value, self._timezone)
        await interaction.response.defer(ephemeral=True)
        if at is None:
            await interaction.followup.send(_tr("pong.cast.bad_time", locale), ephemeral=True)
            return
        hours = 2
        raw = str(self.hours.value or "").strip()
        if raw and (not raw.isdigit() or not 1 <= int(raw) <= 12):
            await interaction.followup.send(
                _tr("pong.cast.bad_duration", locale), ephemeral=True
            )
            return
        if raw:
            hours = int(raw)
        # the reschedule rides a FUTURE event too (2026-12-16): the
        # same past-time door as the schedule modal
        if at < int(time.time()):
            await interaction.followup.send(_tr("pong.cast.past_time", locale), ephemeral=True)
            return
        # the reschedule rides the round's window too (the owner's
        # 2026-12-27 morning direction): the horizon refuses the date
        # BEFORE the Discord event moves - a 2038 edit never lands
        horizon = await _planning_horizon(self._service, guild_id)
        if horizon and at > horizon:
            await interaction.followup.send(
                _tr("pong.cast.beyond_time", locale, time=f"<t:{horizon}:F>"),
                ephemeral=True,
            )
            return
        event = (
            await _find_scheduled_event(guild, str(self._cast.get("event_id") or ""))
            if guild is not None
            else None
        )
        if event is None:
            await interaction.followup.send(
                _tr("pong.cast.not_found", locale), ephemeral=True
            )
            return
        try:
            await event.edit(
                start_time=datetime.fromtimestamp(at, tz=ZoneInfo("UTC")),
                end_time=datetime.fromtimestamp(at + hours * 3600, tz=ZoneInfo("UTC")),
            )
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = _exc_reason(exc)
            logger.warning("PONG CAST: the reschedule failed: %s", reason, exc_info=True)
            await interaction.followup.send(
                _tr("pong.cast.event_failed", locale, reason=reason), ephemeral=True
            )
            return
        try:
            await self._service.engine_update_cast(
                guild_id,
                str(self._cast.get("event_id") or ""),
                str(self._cast.get("caster_id") or ""),
                {"at": int(at), "end": int(at + hours * 3600)},
                int(time.time()),
            )
        except Exception as exc:  # noqa: BLE001 - the record degrades, the event stands
            logger.warning("PONG CAST: the reschedule record failed: %s", str(exc)[:180])
        await interaction.followup.send(
            _tr("pong.cast.reschedule_done", locale, time=f"<t:{at}:F>"), ephemeral=True
        )
        await _refresh_caster_panel(self._bot, guild_id, self._service)
        # the journal reads every cast move (the owner's 2026-12-25
        # direction): the reschedule posts its new slot beside the
        # creation
        reschedule_journal_locale = await stored_guild_locale(self._bot, guild_id)
        await _post_admin_journal(
            self._bot,
            guild_id,
            (
                _tr(
                    "pong.journal.cast_rescheduled",
                    reschedule_journal_locale,
                    table=str(self._cast.get("table_name") or ""),
                ),
                _tr("pong.journal.slot", reschedule_journal_locale, time=f"<t:{at}:F>"),
                _tr(
                    "pong.journal.by",
                    reschedule_journal_locale,
                    player=f"<@{interaction.user.id}>",
                ),
                _tr("pong.journal.at", reschedule_journal_locale, time=_utc_stamp()),
            ),
        )


def _cast_manage_handler(bot: Any, service: Any) -> Any:
    """Build the manage action: the caster's casts, three doors."""

    async def handler(interaction: discord.Interaction) -> None:
        """List my live casts; the pick opens the three management doors."""
        locale = _locale(interaction)
        guild = interaction.guild
        guild_id = str(interaction.guild_id or "")
        if guild is None or not await _is_caster(bot, interaction):
            await interaction.response.send_message(
                _tr("pong.cast.forbidden", locale), ephemeral=True
            )
            return
        try:
            # a positive now sweeps the ended events first: the door
            # never offers a cast whose stream is over
            casts = list(await service.engine_list_casts(guild_id, int(time.time())))
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = _exc_reason(exc)
            logger.warning("PONG CAST: the list failed: %s", reason, exc_info=True)
            await interaction.response.send_message(
                _tr("pong.cast.event_failed", locale, reason=reason), ephemeral=True
            )
            return
        # the owner's 2026-12-25 evening direction: the manage door
        # hands the clicker their OWN records only - a guild
        # administrator rides the same rule through this door (their
        # native Discord rights stay theirs; the mod never hands them
        # another caster's record)
        mine = [
            dict(cast)
            for cast in casts
            if str(cast.get("status") or "") == "active"
            and str(cast.get("caster_id") or "") == str(interaction.user.id)
        ]
        if not mine:
            await interaction.response.send_message(
                _tr("pong.cast.none", locale), ephemeral=True
            )
            return
        timezone = await _declared_setting(bot, guild_id, service, "timezone", "Europe/Paris")
        view = discord.ui.View(timeout=None)
        select = discord.ui.Select(
            placeholder=_tr("pong.cast.manage_choose", locale),
            options=[
                discord.SelectOption(
                    label=f"{str(cast.get('table_name') or '')[:80]} - <t:{int(cast.get('at') or 0)}:f>",
                    # the record's address is the event AND the caster
                    # (the owner's 2026-12-24 direction): several
                    # casters may cover one match, the pick addresses
                    # the caster's own record
                    value=f"{str(cast.get('event_id') or '')}:{str(cast.get('caster_id') or '')}"[:100],
                    description=_tr(
                        "pong.cast.option_caster",
                        locale,
                        caster=f"<@{str(cast.get('caster_id') or '')}>",
                    )[:100],
                )
                for cast in mine
            ],
        )

        async def _picked(click: discord.Interaction) -> None:
            """The picked cast rides the three management doors."""
            click_locale = _locale(click)
            value = str(select.values[0] if select.values else "")
            # the composite address (event AND caster) rides the
            # select's value: several casters may cover one match,
            # the doors address the caster's own record (the owner's
            # 2026-12-24 direction)
            event_id, _, caster_id = value.partition(":")
            cast = next(
                (
                    item
                    for item in mine
                    if str(item.get("event_id") or "") == event_id
                    and str(item.get("caster_id") or "") == caster_id
                ),
                None,
            )
            if cast is None:
                await click.response.send_message(
                    _tr("pong.cast.not_found", click_locale), ephemeral=True
                )
                return
            doors = discord.ui.View(timeout=None)

            async def _reschedule(step: discord.Interaction) -> None:
                """The reschedule door opens the event's edit modal."""
                await step.response.send_modal(
                    _CastRescheduleModal(bot, service, _locale(step), timezone, cast)
                )

            async def _change_match(step: discord.Interaction) -> None:
                """The change-match door rides the create door's picks."""

                async def _retable(
                    pick: discord.Interaction, table: dict[str, Any]
                ) -> None:
                    """The new table edits the event and patches the record."""
                    pick_locale = _locale(pick)
                    pick_guild_id = str(pick.guild_id or "")
                    name = str(table.get("name") or "")
                    players = list(table.get("players") or ())
                    event = (
                        await _find_scheduled_event(pick.guild, event_id)
                        if pick.guild is not None
                        else None
                    )
                    if event is None:
                        await pick.response.send_message(
                            _tr("pong.cast.not_found", pick_locale), ephemeral=True
                        )
                        return
                    try:
                        await event.edit(
                            name=_tr(
                                "pong.cast.event_name",
                                pick_locale,
                                table=name,
                                caster=_caster_display_name(pick.guild, caster_id),
                            )[:100],
                            description=_tr(
                                "pong.cast.event_desc",
                                pick_locale,
                                players=f"{_side_name(players, 0)} vs {_side_name(players, 1)}",
                            ),
                        )
                    except Exception as exc:  # noqa: BLE001 - the boundary replies
                        reason = _exc_reason(exc)
                        logger.warning("PONG CAST: the retable failed: %s", reason, exc_info=True)
                        await pick.response.send_message(
                            _tr("pong.cast.event_failed", pick_locale, reason=reason),
                            ephemeral=True,
                        )
                        return
                    try:
                        await service.engine_update_cast(
                            pick_guild_id,
                            event_id,
                            caster_id,
                            {
                                "table_name": name,
                                "channel_id": str(table.get("channel_id") or ""),
                                "round_id": str(table.get("round_id") or ""),
                            },
                            int(time.time()),
                        )
                    except Exception as exc:  # noqa: BLE001 - the record degrades
                        logger.warning("PONG CAST: the retable record failed: %s", str(exc)[:180])
                    await pick.response.send_message(
                        _tr("pong.cast.changed", pick_locale, table=name), ephemeral=True
                    )
                    # the move may ride an archived salon (the
                    # retro-cast): the caster reads the new table too
                    if table.get("salon_archived_at"):
                        await _grant_caster_archive_access(
                            pick.guild,
                            str(table.get("channel_id") or ""),
                            caster_id,
                        )
                    await _refresh_caster_panel(bot, pick_guild_id, service)
                    # the journal reads every cast move (the owner's
                    # 2026-12-25 direction): the retable posts its
                    # new table beside the creation
                    retable_journal_locale = await stored_guild_locale(bot, pick_guild_id)
                    await _post_admin_journal(
                        bot,
                        pick_guild_id,
                        (
                            _tr(
                                "pong.journal.cast_retabled",
                                retable_journal_locale,
                                table=name,
                            ),
                            _tr(
                                "pong.journal.by",
                                retable_journal_locale,
                                player=f"<@{pick.user.id}>",
                            ),
                            _tr("pong.journal.at", retable_journal_locale, time=_utc_stamp()),
                        ),
                    )

                # the change-match door holds the create door's rule
                # (the owner's 2026-12-24 evening directions): a move
                # rides the engine's castable truth - every round, the
                # played matches included, the signatures stay the
                # only gate - and the same intermediate picks page a
                # WIDE tournament (the 2026-12-24 evening follow-up)
                await _send_cast_table_pick(
                    step,
                    service,
                    content_key="pong.cast.change_choose",
                    choose_table_key="pong.cast.change_choose",
                    on_table=_retable,
                )

            async def _cancel(step: discord.Interaction) -> None:
                """The cancel door asks the confirmation before the delete."""

                async def on_confirm(click: discord.Interaction) -> None:
                    """Delete the event, mark the cast cancelled."""
                    confirm_locale = _locale(click)
                    confirm_guild_id = str(click.guild_id or "")
                    await click.response.defer(ephemeral=True)
                    if click.guild is not None:
                        event = await _find_scheduled_event(click.guild, event_id)
                        if event is not None:
                            try:
                                await event.delete()
                            except Exception:  # noqa: BLE001 - a gone event is the goal
                                logger.warning("PONG CAST: the event delete degraded", exc_info=True)
                    try:
                        await service.engine_cancel_cast(
                            confirm_guild_id, event_id, caster_id, int(time.time())
                        )
                    except Exception as exc:  # noqa: BLE001 - the boundary replies
                        reason = _exc_reason(exc)
                        logger.warning("PONG CAST: the cancel failed: %s", reason, exc_info=True)
                        await click.followup.send(
                            _tr("pong.cast.event_failed", confirm_locale, reason=reason),
                            ephemeral=True,
                        )
                        return
                    logger.info(
                        "PONG CAST cancelled guild=%s event=%s by=%s",
                        confirm_guild_id,
                        event_id,
                        str(click.user.id),
                    )
                    await click.followup.send(
                        _tr("pong.cast.cancelled", confirm_locale), ephemeral=True
                    )
                    await _refresh_caster_panel(bot, confirm_guild_id, service)
                    # the journal reads every cast move (the owner's
                    # 2026-12-25 direction): the cancel posts beside
                    # the creation it retracts
                    cancel_cast_locale = await stored_guild_locale(bot, confirm_guild_id)
                    await _post_admin_journal(
                        bot,
                        confirm_guild_id,
                        (
                            _tr(
                                "pong.journal.cast_cancelled",
                                cancel_cast_locale,
                                table=str(cast.get("table_name") or ""),
                            ),
                            _tr(
                                "pong.journal.by",
                                cancel_cast_locale,
                                player=f"<@{click.user.id}>",
                            ),
                            _tr("pong.journal.at", cancel_cast_locale, time=_utc_stamp()),
                        ),
                    )

                async def on_cancel(click: discord.Interaction) -> None:
                    """The confirmation's exit: nothing changed."""
                    await click.response.edit_message(
                        content=_tr("pong.engine.action_cancelled", _locale(click)), view=None
                    )

                await step.response.send_message(
                    content=_tr("pong.cast.cancel_confirm", _locale(step)),
                    view=ConfirmationView(
                        mod="pong",
                        confirm_label=_tr("pong.engine.confirm_label", _locale(step)),
                        cancel_label=_tr("pong.engine.cancel_label", _locale(step)),
                        on_confirm=on_confirm,
                        on_cancel=on_cancel,
                    ),
                    ephemeral=True,
                )

            for label_key, style, door in (
                ("pong.cast.btn_reschedule", discord.ButtonStyle.primary, _reschedule),
                ("pong.cast.btn_change_match", discord.ButtonStyle.secondary, _change_match),
                ("pong.cast.btn_cancel", discord.ButtonStyle.danger, _cancel),
            ):
                button = discord.ui.Button(
                    style=style, label=_tr(label_key, click_locale)
                )
                button.callback = door
                doors.add_item(button)
            await click.response.send_message(
                content=_tr("pong.cast.manage_hint", click_locale), view=doors, ephemeral=True
            )

        select.callback = _picked
        view.add_item(select)
        await interaction.response.send_message(
            content=_tr("pong.cast.manage_choose", locale), view=view, ephemeral=True
        )

    return handler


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
        guild_locale = await stored_guild_locale(self._bot, guild_id)
        if payload.get("agreed"):
            # the engine counted this declaration as the validation
            # (the owner's 2026-12-28 evening direction): the second
            # player declared the standing score back - over a
            # contest too, the agreement resolves it - and the
            # landing rides the validated result's own publication,
            # never a second declaration waiting for its validation
            logger.info(
                "PONG TABLE agreed guild=%s table=%s score=%s validator=%s",
                guild_id,
                payload.get("table"),
                result.get("score"),
                reporter_id,
            )
            await _publish_validated_table(
                self._bot,
                self._service,
                guild_id=guild_id,
                channel=interaction.channel,
                payload=payload,
                validator_id=reporter_id,
                guild_locale=guild_locale,
            )
            await interaction.followup.send(
                _tr(
                    "pong.table.declared_agrees", locale, score=_labeled_score(payload, result)
                ),
                ephemeral=True,
            )
            return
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
        # the journal-admin salon reads EVERY table move (the owner's
        # 2026-12-25 direction): the declaration posts beside its
        # validation - the admins follow the result's whole life
        await _post_admin_journal(
            self._bot,
            guild_id,
            (
                _tr(
                    "pong.journal.result_declared",
                    guild_locale,
                    table=str(payload.get("table") or ""),
                ),
                _tr(
                    "pong.journal.result_score",
                    guild_locale,
                    score=_labeled_score(payload, result),
                ),
                _tr("pong.journal.by", guild_locale, player=f"<@{reporter_id}>"),
                _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
            ),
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


async def _publish_validated_table(
    bot: Any,
    service: Any,
    *,
    guild_id: str,
    channel: Any,
    payload: dict[str, Any],
    validator_id: str,
    guild_locale: str,
) -> None:
    """Publish one validated result: the salon's lines, the archive, the boards.

    The validate button and the AGREED declaration land on the same
    feet (the owner's 2026-12-28 evening direction: the other
    player's declaration of the standing score IS a validation, the
    engine answers with the ``agreed`` flag): the salon reads the
    validated trio, the salon archives, every board refreshes and
    the journal follows the result's whole life - one landing for
    both doors.
    """
    result = dict(payload.get("result") or {})
    if not isinstance(channel, discord.TextChannel):
        return
    await channel.send(
        "\n".join(
            (
                _tr(
                    "pong.table.validated",
                    guild_locale,
                    score=_labeled_score(payload, result),
                ),
                _tr("pong.table.validated_by", guild_locale, player=f"<@{validator_id}>"),
                _tr("pong.table.validated_note", guild_locale),
            )
        )
    )
    await _archive_table_salon(
        service, bot, channel.guild, channel, payload, guild_locale, int(time.time())
    )
    # the EVENT retires its cast, not the match (the owner's
    # 2026-12-24 evening direction): a played match stays
    # castable, the records ride their own events' clocks -
    # the caster panel reads the sweep on its refresh
    await _refresh_caster_panel(bot, guild_id, service)
    # the played match leaves the planning board, the panel's
    # progress follows (best-effort)
    await _refresh_planning(bot, guild_id, service)
    await _refresh_settings_panel(bot, guild_id, service)
    await _refresh_tester_panel(bot, guild_id, service)
    # the records salon carries no result line (2026-12-16,
    # the owner's direction): the recap owns the results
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
            _tr("pong.table.validated_by", guild_locale, player=f"<@{validator_id}>"),
            _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
        ),
    )
    # the settled table's own tail (the owner's 2027-01-01 direction,
    # best-effort): the round that just completed closes itself and
    # the progressive round's feeders that settled seat the next tables
    await _after_table_settled(bot, service, channel.guild, payload, guild_locale)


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
        guild_locale = await stored_guild_locale(bot, guild_id)
        await _publish_validated_table(
            bot,
            service,
            guild_id=guild_id,
            channel=interaction.channel,
            payload=payload,
            validator_id=str(result.get("validator") or ""),
            guild_locale=guild_locale,
        )
        logger.info("PONG TABLE validated guild=%s table=%s", guild_id, payload.get("table"))
        await interaction.followup.send(
            _tr(
                "pong.table.validate_done", locale, score=_labeled_score(payload, result)
            ),
            ephemeral=True,
        )

    return handler


def _table_contest_handler(bot: Any, service: Any) -> Any:
    """Build the contest action: an admin settles (RG-RES-2).

    The salon's publication TAGS the declared admin role (the
    owner's 2026-12-23 evening direction: the ping - not the bare
    name - carries the arbitration call), the clicker's receipt
    stays ephemeral.
    """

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
        guild_locale = await stored_guild_locale(bot, guild_id)
        if isinstance(channel, discord.TextChannel):
            # the note tags the declared admin role: the ping carries
            # the arbitration call; an unresolved role degrades to
            # the display name and the prose still reads
            admins = (
                await _staff_role_mention(bot, guild_id, "admin") or _role_display_name("admin")
            )
            await channel.send(
                "\n".join(
                    (
                        _tr(
                            "pong.table.contested",
                            guild_locale,
                            player=f"<@{str(interaction.user.id)}>",
                        ),
                        _tr("pong.table.contested_note", guild_locale, admins=admins),
                    )
                )
            )
        logger.info("PONG TABLE contested guild=%s table=%s", guild_id, payload.get("table"))
        await interaction.followup.send(
            _tr("pong.table.contest_done", locale), ephemeral=True
        )
        # the journal follows the result's whole life (the owner's
        # 2026-12-25 direction): the contest posts beside the
        # declaration and the validation
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.result_contested",
                    guild_locale,
                    table=str(payload.get("table") or ""),
                ),
                _tr("pong.journal.by", guild_locale, player=f"<@{interaction.user.id}>"),
                _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
            ),
        )

    return handler


def _other_player_mention(payload: dict[str, Any], player_id: str) -> str:
    """The table's OTHER player's mention (empty when the payload lacks them).

    The proposal's publication tags the opponent (the owner's
    2026-12-23 evening direction: the second player SEES the plan and
    how to sign it) - the engine's answer carries the table's players,
    this reads the one that is not the proposer.
    """
    for player in payload.get("players") or ():
        discord_id = str(player.get("discord_id") or "")
        if discord_id and discord_id != str(player_id):
            return f"<@{discord_id}>"
    return ""


class _ScheduleModal(discord.ui.Modal):
    """The schedule input: a Discord timestamp off hammertime (either player).

    The two players agree off-band (hammertime builds the Discord
    timestamp), either player pins it here, the engine stores the
    stable epoch on the round document as a PROPOSAL (the owner's
    2026-12-23 direction: the plan boards only once the OTHER player
    signs it - the reply says so, and the SALON publishes the
    proposal with the other player TAGGED: the owner's 2026-12-23
    evening direction - the room reads the plan and how to sign it),
    the 📅 planning board follows the pair. A bare epoch or a plain
    ``YYYY-MM-DD HH:MM`` (the declared timezone) rides along as the
    fallbacks.
    """

    def __init__(self, bot: Any, service: Any, locale: str, timezone: str) -> None:
        super().__init__(title=_tr("pong.table.schedule_modal_title", locale))
        self._bot = bot
        self._service = service
        self._locale = locale
        self._timezone = timezone
        self.when = discord.ui.TextInput(
            label=_tr("pong.table.schedule_modal_input", locale),
            placeholder="<t:1766000000:F> | 2026-12-17 20:30",
            min_length=4,
            max_length=64,
            required=True,
        )
        self.add_item(self.when)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        """Pin the plan; the salon publishes it; the moved casts hand back."""
        locale = self._locale
        guild_id = str(interaction.guild_id or "")
        channel_id = str(interaction.channel_id or "")
        player_id = str(interaction.user.id)
        at = _parse_schedule_time(self.when.value, self._timezone)
        await interaction.response.defer(ephemeral=True)
        if at is None:
            await interaction.followup.send(_tr("pong.table.schedule_bad", locale), ephemeral=True)
            return
        # a match is played in the FUTURE (2026-12-16, the owner's
        # direction): a plan in the past is a slip of the input, the
        # door refuses it instead of boarding a ghost match
        if at < int(time.time()):
            await interaction.followup.send(_tr("pong.table.schedule_past", locale), ephemeral=True)
            return
        # the plan rides the round's window (the owner's 2026-12-27
        # morning direction): a date past the round's end plus the
        # fifteen-day delta is a slip of the input - the door refuses
        # the 2038 ghosts instead of boarding them
        horizon = await _planning_horizon(self._service, guild_id)
        if horizon and at > horizon:
            await interaction.followup.send(
                _tr("pong.table.schedule_beyond", locale, time=f"<t:{horizon}:F>"),
                ephemeral=True,
            )
            return
        try:
            payload = await self._service.engine_set_schedule(
                guild_id, channel_id, player_id, at, int(time.time())
            )
        except PongError as exc:
            await interaction.followup.send(_tr(exc.user_key, locale), ephemeral=True)
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG TABLE schedule failed on guild %s: %s", guild_id, reason, exc_info=True
            )
            await interaction.followup.send(
                _tr("pong.table.error", locale, reason=reason), ephemeral=True
            )
            return
        logger.info(
            "PONG TABLE scheduled guild=%s table=%s at=%s by=%s",
            guild_id,
            payload.get("table"),
            at,
            player_id,
        )
        await interaction.followup.send(
            _tr(
                "pong.table.schedule_set",
                locale,
                time=f"<t:{at}:F>",
                button=f"**{_tr('pong.table.btn_schedule', locale)}**",
            ),
            ephemeral=True,
        )
        # the salon publishes the proposal (the owner's 2026-12-23
        # evening direction): the room - and the TAGGED opponent -
        # reads the plan and how to sign it; the publication rides the
        # tournament's own language like every salon message (D-PONG-040)
        channel = interaction.channel
        guild_locale = await stored_guild_locale(self._bot, guild_id)
        if isinstance(channel, discord.TextChannel):
            opponent = _other_player_mention(payload, player_id)
            if opponent:
                await channel.send(
                    _tr(
                        "pong.table.schedule_announced",
                        guild_locale,
                        player=f"<@{player_id}>",
                        opponent=opponent,
                        time=f"<t:{at}:F>",
                        button=f"**{_tr('pong.table.btn_schedule', guild_locale)}**",
                        confirm=f"**{_tr('pong.table.btn_schedule_confirm', guild_locale)}**",
                    )
                )
            else:
                await channel.send(
                    _tr(
                        "pong.table.schedule_set",
                        guild_locale,
                        time=f"<t:{at}:F>",
                        button=f"**{_tr('pong.table.btn_schedule', guild_locale)}**",
                    )
                )
        await _refresh_planning(self._bot, guild_id, self._service)
        # the MOVED plan hands its casts back (the owner's 2026-12-24
        # evening direction): each cancelled record's Discord event
        # leaves and each caster reads the DM - the slots free for a
        # fresh cast once the new plan carries both signatures
        await _notify_schedule_change_casters(
            interaction.guild,
            list(payload.get("cancelled_casts") or ()),
            moved_at=int(at),
            locale=guild_locale,
        )
        await _refresh_caster_panel(self._bot, guild_id, self._service)
        # the journal reads every appointment move (the owner's
        # 2026-12-25 direction): the proposal posts, the signature
        # and the drop follow on the same salon
        await _post_admin_journal(
            self._bot,
            guild_id,
            (
                _tr(
                    "pong.journal.schedule_proposed",
                    guild_locale,
                    table=str(payload.get("table") or ""),
                ),
                _tr("pong.journal.slot", guild_locale, time=f"<t:{at}:F>"),
                _tr("pong.journal.by", guild_locale, player=f"<@{player_id}>"),
                _tr("pong.journal.at", guild_locale, time=_utc_stamp()),
            ),
        )


def _table_schedule_handler(bot: Any, service: Any) -> Any:
    """Build the schedule action: the appointment's doors (either player).

    The ephemeral view carries the doors (a custom view, not a
    ConfirmationView: the SET side opens a modal and a modal needs
    the raw response): setting the date and cancelling the plan -
    plus the OTHER player's SIGNATURE when a proposal waits (the
    owner's 2026-12-23 direction: a plan boards only once BOTH
    players sign it, and the Discord timestamp renders in each
    reader's own clock). Every door stays gated on the table's two
    players; the signature and the cancel PUBLISH in the salon (the
    owner's 2026-12-23 evening direction: the room follows the
    appointment's life, the receipts stay ephemeral) and the planning
    board follows either way.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None:
            await interaction.response.send_message(
                _tr("pong.table.not_found", locale), ephemeral=True
            )
            return
        guild_id = str(interaction.guild_id or "")
        try:
            context = await service.engine_peek_table(guild_id, str(interaction.channel_id))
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
        ids = {str(player.get("discord_id") or "") for player in context.get("players") or ()}
        if str(interaction.user.id) not in ids:
            await interaction.response.send_message(
                _tr("pong.table.not_player", locale), ephemeral=True
            )
            return
        timezone = await _declared_setting(bot, guild_id, service, "timezone", "Europe/Paris")
        schedule = dict(context.get("schedule") or {})
        at = int(schedule.get("at") or 0)
        proposer = str(schedule.get("by") or "")
        confirmed_by = str(schedule.get("confirmed_by") or "")

        async def _set(click: discord.Interaction) -> None:
            await click.response.send_modal(_ScheduleModal(bot, service, _locale(click), timezone))

        async def _cancel(click: discord.Interaction) -> None:
            click_locale = _locale(click)
            cancel_guild = str(click.guild_id or "")
            cancel_channel = str(click.channel_id or "")
            await click.response.defer(ephemeral=True)
            try:
                payload = await service.engine_cancel_schedule(
                    cancel_guild, cancel_channel, str(click.user.id), int(time.time())
                )
            except PongError as exc:
                await click.followup.send(_tr(exc.user_key, click_locale), ephemeral=True)
                return
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG TABLE cancel-schedule failed on guild %s: %s",
                    cancel_guild,
                    reason,
                    exc_info=True,
                )
                await click.followup.send(
                    _tr("pong.table.error", click_locale, reason=reason), ephemeral=True
                )
                return
            logger.info(
                "PONG TABLE schedule cancelled guild=%s channel=%s by=%s",
                cancel_guild,
                cancel_channel,
                str(click.user.id),
            )
            await click.followup.send(
                _tr("pong.table.schedule_cancelled", click_locale), ephemeral=True
            )
            # the salon publishes the cancel (the owner's 2026-12-23
            # evening direction): the room reads the appointment's
            # death - the former slot rides the announcement so the
            # players' calendars read the same page
            channel = click.channel
            cancel_locale = await stored_guild_locale(bot, cancel_guild)
            if isinstance(channel, discord.TextChannel):
                await channel.send(
                    _tr(
                        "pong.table.schedule_cancel_announced",
                        cancel_locale,
                        player=f"<@{str(click.user.id)}>",
                        time=f"<t:{int(payload.get('cancelled_at') or 0)}:F>",
                    )
                )
            await _refresh_planning(bot, cancel_guild, service)
            # the DROPPED plan hands its casts back (the owner's
            # 2026-12-24 evening direction): each cancelled record's
            # Discord event leaves and each caster reads the DM
            await _notify_schedule_change_casters(
                click.guild,
                list(payload.get("cancelled_casts") or ()),
                moved_at=0,
                locale=cancel_locale,
            )
            await _refresh_caster_panel(bot, cancel_guild, service)
            # the journal reads every appointment move (the owner's
            # 2026-12-25 direction): the drop posts beside the
            # proposal and the signature
            await _post_admin_journal(
                bot,
                cancel_guild,
                (
                    _tr(
                        "pong.journal.schedule_cancelled",
                        cancel_locale,
                        table=str(payload.get("table") or ""),
                    ),
                    _tr("pong.journal.by", cancel_locale, player=f"<@{click.user.id}>"),
                    _tr("pong.journal.at", cancel_locale, time=_utc_stamp()),
                ),
            )

        async def _confirm(click: discord.Interaction) -> None:
            """The other player's signature (the plan boards once both signed)."""
            click_locale = _locale(click)
            confirm_guild = str(click.guild_id or "")
            confirm_channel = str(click.channel_id or "")
            await click.response.defer(ephemeral=True)
            try:
                payload = await service.engine_confirm_schedule(
                    confirm_guild, confirm_channel, str(click.user.id), int(time.time())
                )
            except PongError as exc:
                await click.followup.send(_tr(exc.user_key, click_locale), ephemeral=True)
                return
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG TABLE confirm-schedule failed on guild %s: %s",
                    confirm_guild,
                    reason,
                    exc_info=True,
                )
                await click.followup.send(
                    _tr("pong.table.error", click_locale, reason=reason), ephemeral=True
                )
                return
            logger.info(
                "PONG TABLE schedule confirmed guild=%s channel=%s by=%s",
                confirm_guild,
                confirm_channel,
                str(click.user.id),
            )
            await click.followup.send(
                _tr(
                    "pong.table.schedule_confirmed",
                    click_locale,
                    time=f"<t:{int(payload.get('scheduled_at') or 0)}:F>",
                ),
                ephemeral=True,
            )
            # the salon publishes the signature (the owner's
            # 2026-12-23 evening direction): the room reads the
            # confirmed appointment, the planning board follows
            channel = click.channel
            confirm_journal_locale = await stored_guild_locale(bot, confirm_guild)
            if isinstance(channel, discord.TextChannel):
                await channel.send(
                    _tr(
                        "pong.table.schedule_confirmed_announced",
                        confirm_journal_locale,
                        player=f"<@{str(click.user.id)}>",
                        time=f"<t:{int(payload.get('scheduled_at') or 0)}:F>",
                    )
                )
            await _refresh_planning(bot, confirm_guild, service)
            # the journal reads every appointment move (the owner's
            # 2026-12-25 direction): the signature posts beside the
            # proposal it settles
            await _post_admin_journal(
                bot,
                confirm_guild,
                (
                    _tr(
                        "pong.journal.schedule_confirmed",
                        confirm_journal_locale,
                        table=str(payload.get("table") or ""),
                    ),
                    _tr(
                        "pong.journal.slot",
                        confirm_journal_locale,
                        time=f"<t:{int(payload.get('scheduled_at') or 0)}:F>",
                    ),
                    _tr("pong.journal.by", confirm_journal_locale, player=f"<@{click.user.id}>"),
                    _tr("pong.journal.at", confirm_journal_locale, time=_utc_stamp()),
                ),
            )

        view = discord.ui.View(timeout=None)
        if schedule and not confirmed_by and proposer and proposer != str(interaction.user.id):
            # the OTHER player reads the proposal - the Discord
            # timestamp renders in their own clock, the signature
            # boards the plan (a bare proposal stays off)
            confirm_button = discord.ui.Button(
                style=discord.ButtonStyle.success,
                label=_tr("pong.table.btn_schedule_confirm", locale),
            )
            confirm_button.callback = _confirm
            view.add_item(confirm_button)
            content = _tr(
                "pong.table.schedule_proposed",
                locale,
                player=f"<@{proposer}>",
                time=f"<t:{at}:F>",
            )
        elif schedule and not confirmed_by:
            content = _tr("pong.table.schedule_pending", locale, time=f"<t:{at}:F>")
        elif schedule:
            content = _tr("pong.table.schedule_confirmed_state", locale, time=f"<t:{at}:F>")
        else:
            content = _tr("pong.table.schedule_choose", locale)
        set_button = discord.ui.Button(
            style=discord.ButtonStyle.primary,
            label=_tr("pong.table.btn_schedule_set", locale),
        )
        set_button.callback = _set
        cancel_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            label=_tr("pong.table.btn_schedule_cancel", locale),
        )
        cancel_button.callback = _cancel
        view.add_item(set_button)
        view.add_item(cancel_button)
        await interaction.response.send_message(
            content=content, view=view, ephemeral=True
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
        # the EVENT retires its cast, not the match (the owner's
        # 2026-12-24 evening direction): the forced score settles the
        # table, the records ride their own events' clocks - the
        # caster panel reads the sweep on its refresh
        await _refresh_caster_panel(self._bot, guild_id, self._service)
        # the played match leaves the planning board, the panel's
        # progress follows (best-effort)
        await _refresh_planning(self._bot, guild_id, self._service)
        await _refresh_settings_panel(self._bot, guild_id, self._service)
        await _refresh_tester_panel(self._bot, guild_id, self._service)
        # the records salon carries no result line (2026-12-16,
        # the owner's direction): the recap owns the results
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
        # the settled table's own tail (the owner's 2027-01-01 direction,
        # best-effort): the round that just completed closes itself and
        # the progressive round's feeders that settled seat the next tables
        await _after_table_settled(
            self._bot, self._service, interaction.guild, payload, guild_locale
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
    """The salon's action row: declare, validate, contest, schedule, the edit.

    timeout=None keeps the row alive for the whole round: the
    buttons route through the platform's declared-action router
    (view:act:panel:mod:pong:table:<action>), so they survive
    restarts exactly like the menus' buttons. Five buttons, one
    row: Discord caps a row at five children (#506's rule at panel
    level) - the schedule button (the owner's 2026-12-15 planning
    flow) takes the freed slot, the forfeit rides the admin's edit
    (a forced score) as before (D-PONG-011).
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
            _TABLE_VIEW_ID, "table_schedule", _tr("pong.table.btn_schedule", locale)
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
    "cleared": "pong.engine.reset_tournament_cleared",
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
    the next draw pairs on the refreshed level. A seat without its
    relic id resolves the player's LINKED aoe2 account through the
    platform's registrations (the owner's 2026-12-21 evening report:
    the level follows the Discord account's own binding), and the
    pair lands the relic id on the seat for the next refresh.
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
            # the owner's 2026-12-21 direction: the refresh runs during
            # the registrations too - the fetch list follows the phase
            # (the candidates while enrolling, the enrolled once it
            # runs), never the enrolled-only read that answered
            # "setup first" through the whole enrollment
            roster = await service.engine_phase_roster(guild_id)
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
            by_profile: dict[str, dict[str, Any]] = {}
            for entry in roster:
                # the owner's 2026-12-21 evening report ("Aramatu 0
                # (max 0)" while the linked account reads APM |
                # Aramatu): a seat may predate the register door's own
                # binding resolution - the refresh resolves the LINKED
                # aoe2 account through the platform's registrations
                # (the same seam the door uses), never trusting the
                # bare seat alone; a resolved pair lands the relic id
                # on the seat, so the NEXT refresh reads it there
                profile_id = str((entry.get("profile") or {}).get("profile_id") or "")
                if not profile_id:
                    bound, _ = await _bound_aoe2_profile(interaction, str(entry.get("discord_id") or ""))
                    profile_id = str(bound.get("profile_id") or "")
                if profile_id:
                    by_profile[profile_id] = entry
            # the store-only seam: account_stats never probes on the read
            # path, so the refresh syncs first (the profiles the history
            # has never touched read unknown otherwise - the owner's
            # 2026-12-15 direction: the button refreshes the roster
            # honestly). Best-effort: a failed sync keeps going, the
            # store may hold a fresher copy.
            sync = getattr(client, "sync_stats", None)
            if sync is not None:
                try:
                    await sync(list(by_profile), wait=True)
                except Exception:  # noqa: BLE001 - the sync degrades, the refresh keeps going
                    logger.warning(
                        "PONG ENGINE update-elo sync failed on guild %s", guild_id, exc_info=True
                    )
            accounts = await client.get_account_stats(list(by_profile))
            fetch_alias = getattr(client, "get_player_stats", None)

            async def _live_alias(profile_id: str) -> str:
                """The profile's current in-game alias ("" when unreadable).

                The alias rides the provider's stats blocks (the
                GetPersonalStat members); a blank or single-character
                alias (Sharky's live "*") degrades to "" and the roster
                keeps its stored display name.
                """
                if fetch_alias is None:
                    return ""
                try:
                    player = await fetch_alias(profile_id)
                except Exception:  # noqa: BLE001 - the alias degrades, the elo stands
                    return ""
                for block in getattr(player, "blocks", None) or ():
                    for entry in getattr(block, "entries", None) or ():
                        if str(getattr(entry, "key", "")) == "alias":
                            alias = str(getattr(entry, "value", "") or "").strip()
                            return alias if len(alias) >= 2 else ""
                return ""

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
                alias = await _live_alias(str(account.profile_id))
                ratings.append(
                    {
                        "discord_id": str(entry.get("discord_id") or ""),
                        "profile_id": str(account.profile_id or ""),
                        "current_elo": int(board.current),
                        "max_elo": int(board.max),
                        **({"display_name": alias} if alias else {}),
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


def _preview_body(payload: dict[str, Any], locale: str) -> str:
    """Render the preview's projection (the shared body, any movement pick)."""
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
        if move == "step_in":
            # the owner's 2026-12-28 direction: a waitlist replacement
            # says so - either the seed window took the ghost's seat
            # itself or the average insertion landed them in the chain
            return f", {_tr('pong.engine.preview_move_in', locale)}"
        if move == "shift":
            # the chain that slid one place toward the freed seat
            return f", {_tr('pong.engine.preview_move_shift', locale)}"
        if move == "waitlisted":
            return f", {_tr('pong.engine.preview_move_waitlisted', locale)}"
        return ""

    def _elo_note(player: dict[str, Any]) -> str:
        """The seat's level, an unseeded seat SAYS so (never a bare 0).

        A candidate registered after the last refresh holds no level -
        the projection pairs on the stored seed, and a bare ``(0)``
        read like a real level (the owner's 2026-12-22 report: two
        linked accounts displayed at 0 while their store carried the
        live elo). The honest line names the missing refresh instead.
        """
        if not int(player.get("current_elo") or 0):
            return _tr("pong.engine.preview_unseeded", locale)
        return str(int(player.get("current_elo") or 0))

    def _seat_name(player: dict[str, Any]) -> str:
        """The seat's name: an unplayed table's outcome rides a placeholder.

        The owner's 2026-12-27 evening direction: a table whose match
        never settled no longer blocks the projection - its winner
        and loser read as "Vainqueur R4-T3"/"Perdant R4-T3" at the
        seats the movement would give them, in the reader's own
        language; a real player keeps their display name.
        """
        kind = str(player.get("placeholder") or "")
        if kind:
            key = (
                "pong.engine.preview_placeholder_winner"
                if kind == "winner"
                else "pong.engine.preview_placeholder_loser"
            )
            return _tr(key, locale, table=str(player.get("moved_from") or ""))
        if player.get("ghost"):
            # the owner's 2026-12-28 direction: a departed seat reads as
            # a FORFEIT carrying the leaver's name, until a replacement
            # steps in or the ghost rides the ladder to the end
            return _tr(
                "pong.engine.preview_forfeit",
                locale,
                name=str(player.get("display_name") or ""),
            )
        return str(player.get("display_name") or "")

    def _seat_note(player: dict[str, Any]) -> str:
        """The seat's parenthetical: the move alone for a projected seat."""
        note = _move_note(player)
        if str(player.get("placeholder") or "") or player.get("ghost"):
            return note[2:] if note.startswith(", ") else note
        return f"{_elo_note(player)}{note}"

    for table in payload.get("tables") or ():
        players = list(table.get("players") or ())
        name = str(table.get("name") or "")
        if len(players) == 2:
            lines.append(
                f"- **{name}** {_seat_name(players[0])}"
                f" ({_seat_note(players[0])}) vs"
                f" {_seat_name(players[1])}"
                f" ({_seat_note(players[1])})"
            )
        else:
            lines.append(f"- **{name}**")
    waiting = [
        _seat_name(item) + _move_note(item)
        for item in payload.get("waitlist") or ()
    ]
    if waiting:
        lines.append(_tr("pong.engine.preview_waitlist", locale, names=", ".join(waiting)))
    late_names = [
        _seat_name(item) for item in payload.get("late") or ()
    ]
    if late_names:
        # the owner's 2026-12-28 evening direction: the preview shows
        # the mid-tournament waitlist too - the players waiting on the
        # mod's own store, entering at the next round's pairing as
        # soon as a pair forms there (the admission follows)
        lines.append(_tr("pong.engine.preview_late", locale, names=", ".join(late_names)))
    unseeded = sum(
        1
        for table in payload.get("tables") or ()
        for player in table.get("players") or ()
        if not int(player.get("current_elo") or 0)
        and not str(player.get("placeholder") or "")
        and not player.get("ghost")
    ) + sum(
        1
        for player in payload.get("waitlist") or ()
        if not int(player.get("current_elo") or 0) and not str(player.get("placeholder") or "")
    )
    if unseeded:
        lines.append(_tr("pong.engine.preview_unseeded_hint", locale, count=unseeded))
    lines.append(_tr("pong.engine.preview_note", locale))
    return "\n".join(lines)


async def _ask_preview_movement(
    bot: Any,
    service: Any,
    interaction: discord.Interaction,
    locale: str,
    sweep_lines: list[str] | None = None,
) -> None:
    """Ask which movement the PREVIEW projects (the ephemeral choice).

    The same pick the opening asks for (the owner's 2026-12-15
    direction): the confirm side projects the NORMAL
    montante/descendante over the whole chain, the cancel side the
    SEMI-BLOCKED series - read-only either way, nothing lands in
    storage until the real opening.
    """
    guild_id = str(interaction.guild_id or "")
    notes = list(sweep_lines or [])

    async def _render(click: discord.Interaction, policy: str) -> None:
        click_locale = _locale(click)
        await click.response.defer()
        try:
            payload = await service.engine_preview(guild_id, move_policy=policy)
        except PongError as exc:
            await click.followup.edit_message(
                click.message.id, content=_tr(exc.user_key, click_locale), view=None
            )
            return
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG ENGINE preview (%s) failed on guild %s: %s",
                policy,
                guild_id,
                reason,
                exc_info=True,
            )
            await click.followup.edit_message(
                click.message.id,
                content=_tr("pong.engine.error", click_locale, reason=reason),
                view=None,
            )
            return
        await click.followup.edit_message(
            click.message.id,
            content="\n".join([_preview_body(payload, click_locale), *notes]),
            view=None,
        )
        logger.info("PONG ENGINE preview guild=%s policy=%s", guild_id, policy)
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.action",
                    click_locale,
                    action=_tr("pong.journal.step_preview", click_locale),
                ),
                _tr("pong.journal.by", click_locale, player=f"<@{click.user.id}>"),
                _tr("pong.journal.at", click_locale, time=_utc_stamp()),
            ),
        )

    async def on_confirm(click: discord.Interaction) -> None:
        await _render(click, "classic")

    async def on_cancel(click: discord.Interaction) -> None:
        await _render(click, "semi_blocked")

    view = ConfirmationView(
        mod="pong",
        confirm_label=_tr("pong.engine.move_normal", locale),
        cancel_label=_tr("pong.engine.move_semi", locale),
        on_confirm=on_confirm,
        on_cancel=on_cancel,
    )
    await interaction.followup.send(
        content="\n".join([_tr("pong.engine.move_choose", locale), *notes]),
        view=view,
        ephemeral=True,
    )


async def _force_depart_seat(
    bot: Any,
    service: Any,
    guild_id: str,
    discord_id: str,
    state: str,
    locale: str,
    admin_id: str,
) -> str:
    """Force one seat's departure (the player management door, 2026-12-28).

    The owner's arbitration rides the SAME engine door the player's
    own exit rides: an ENROLLED seat ends at the close of the current
    round (the forfait ghost and the waitlist's step-in follow), a
    CANDIDATE seat simply cancels its registration. The platform side
    follows best-effort and the journal names the admin's act (the
    action, the actor, the seat's own move and the UTC stamp - the
    2026-12-25 precedent).
    """
    try:
        outcome = await service.engine_depart_seat(guild_id, discord_id, int(time.time()))
    except Exception as exc:  # noqa: BLE001 - the door replies, never crashes
        logger.warning(
            "PONG MANAGE: the forced departure failed on guild %s: %s",
            guild_id,
            str(exc)[:180],
        )
        return _tr("pong.engine.manage_failed", locale)
    if not outcome.get("departed"):
        return _tr("pong.engine.manage_failed", locale)
    seat_state = str(outcome.get("state") or state)
    # the owner's 2026-12-28 morning report: the /logs stream carried
    # the departure without its actor - the INFO line names the admin,
    # the seat and the branch the door took (the journal names the act
    # too, the /logs read completes it)
    logger.info(
        "PONG MANAGE: admin %s departed seat %s (%s) on guild %s",
        admin_id,
        discord_id,
        seat_state,
        guild_id,
    )
    if seat_state in ("waitlist", "admitted"):
        # the mid-tournament late seats live on the mod's own store -
        # the forced departure drops their declared waitlist role and
        # never touches the platform (it never held the entry); an
        # ADMITTED late seat answers the enrolled line (the seat
        # rides the same deferred departure)
        await _sync_waitlist_role(bot, guild_id, discord_id, False)
        if seat_state == "waitlist":
            journal_locale = await stored_guild_locale(bot, guild_id)
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        journal_locale,
                        action=_tr("pong.journal.step_manage", journal_locale),
                    ),
                    _tr("pong.journal.by", journal_locale, player=f"<@{admin_id}>"),
                    _tr(
                        "pong.journal.withdrawn",
                        journal_locale,
                        player=f"<@{discord_id}>",
                    ),
                    _tr("pong.journal.at", journal_locale, time=_utc_stamp()),
                ),
            )
            return _tr("pong.engine.manage_done_waitlist", locale)
    await _withdraw_platform_side(bot, guild_id, discord_id)
    journal_locale = await stored_guild_locale(bot, guild_id)
    seat_key = "pong.journal.departed" if state == "enrolled" else "pong.journal.withdrawn"
    await _post_admin_journal(
        bot,
        guild_id,
        (
            _tr(
                "pong.journal.action",
                journal_locale,
                action=_tr("pong.journal.step_manage", journal_locale),
            ),
            _tr("pong.journal.by", journal_locale, player=f"<@{admin_id}>"),
            _tr(seat_key, journal_locale, player=f"<@{discord_id}>"),
            _tr("pong.journal.at", journal_locale, time=_utc_stamp()),
        ),
    )
    done_key = (
        "pong.engine.manage_done_enrolled" if state == "enrolled" else "pong.engine.manage_done_candidate"
    )
    return _tr(done_key, locale)


async def _force_reenter_seat(
    bot: Any,
    service: Any,
    guild_id: str,
    discord_id: str,
    display_name: str,
    state: str,
    locale: str,
    admin_id: str,
) -> str:
    """Force one departed seat's re-entry (the player management door, 2026-12-28).

    The owner's arbitration: a wrong withdrawal must come back without
    the player's own click. The door rides the register door's own
    engine seam - a DEFERRED departure cancels its pending record (the
    exact seat, the played round's result counts), a seat that left
    while the window still enrolls re-opens IN PLACE, a seat that left
    a round behind rides the waitlist anchored at the seed it left
    with (the register door's own split). The roles follow the outcome
    (the member role on a live seat, the waitlist badge on a waiting
    one) and the journal names the admin's act - the /logs stream
    carries the attribution too (the 2026-12-28 morning report: the
    departure read no actor, the re-entry never would either).
    """
    try:
        outcome = await service.engine_register_candidate(
            guild_id, discord_id, display_name, int(time.time())
        )
    except Exception as exc:  # noqa: BLE001 - the door replies, never crashes
        logger.warning(
            "PONG MANAGE: the forced re-entry failed on guild %s: %s",
            guild_id,
            str(exc)[:180],
        )
        return _tr("pong.engine.manage_failed", locale)
    if not outcome.get("registered") or outcome.get("already"):
        return _tr("pong.engine.manage_failed", locale)
    outcome_state = str(outcome.get("state") or state)
    logger.info(
        "PONG MANAGE: admin %s reentered seat %s (%s) on guild %s",
        admin_id,
        discord_id,
        outcome_state,
        guild_id,
    )
    journal_locale = await stored_guild_locale(bot, guild_id)
    journal_key = (
        "pong.journal.reentry_waitlist" if outcome_state == "waitlist" else "pong.journal.readmitted"
    )
    await _post_admin_journal(
        bot,
        guild_id,
        (
            _tr(
                "pong.journal.action",
                journal_locale,
                action=_tr("pong.journal.step_manage", journal_locale),
            ),
            _tr("pong.journal.by", journal_locale, player=f"<@{admin_id}>"),
            _tr(journal_key, journal_locale, player=f"<@{discord_id}>"),
            _tr("pong.journal.at", journal_locale, time=_utc_stamp()),
        ),
    )
    if outcome_state == "waitlist":
        # a seat that left a round behind rides the waitlist home - the
        # declared badge replaces the member role until a pair forms
        await _sync_waitlist_role(bot, guild_id, discord_id, True)
        return _tr("pong.engine.manage_done_returned", locale)
    if outcome_state == "candidate":
        # the re-opened candidate lands its platform application back -
        # the two stores stay ONE truth (the register door's own seam)
        try:
            await _bridge_applications(
                bot,
                guild_id,
                [
                    {
                        "discord_id": discord_id,
                        "display_name": display_name,
                        "profile": {},
                    }
                ],
                accept=False,
            )
        except Exception:  # noqa: BLE001 - the bridge degrades, the seat stands
            logger.warning(
                "PONG MANAGE: the re-entry candidate bridge failed on guild %s",
                guild_id,
                exc_info=True,
            )
    else:
        try:
            from botforge.discord.season_panels import _sync_season_roles

            await _sync_season_roles(bot, "pong", guild_id, discord_id, "accepted")
        except Exception:  # noqa: BLE001 - the role degrades, the seat stands
            logger.warning(
                "PONG MANAGE: the re-entry role sync failed on guild %s",
                guild_id,
                exc_info=True,
            )
        await _sync_waitlist_role(bot, guild_id, discord_id, False)
    return _tr("pong.engine.manage_done_reentered", locale)


def _manage_players_handler(bot: Any, service: Any) -> Any:
    """Build the player management door: the forced departures (2026-12-28).

    The owner's direction: a "Player management" item on the ⚙️
    settings panel - the admin picks a seat and confirms; the
    confirmation force-withdraws an enrolled player (the seat ends at
    the close of the current round) or cancels a candidate's
    registration. The evening amendment: the select lists the
    DEPARTED seats too - a seat the admin withdrew by mistake
    re-enters on the SAME door without the player's own click (a
    deferred departure cancels its pending record, an older one rides
    the waitlist home). The engine's own door owns every move, the
    journal reads the act, the admin guard stays (R6: the engine
    never sees Discord permissions).
    """

    async def handler(interaction: discord.Interaction) -> None:
        """List the live seats and hand the pick its confirmation."""
        locale = _locale(interaction)
        guild_id = str(interaction.guild_id or "")
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        try:
            seats = list(await service.engine_manage_roster(guild_id))
        except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
            reason = str(exc).split("\n")[0][:180]
            logger.warning(
                "PONG MANAGE: the roster read failed on guild %s: %s", guild_id, reason
            )
            await interaction.response.send_message(
                _tr("pong.engine.manage_failed", locale), ephemeral=True
            )
            return
        if not seats:
            await interaction.response.send_message(
                _tr("pong.engine.manage_empty", locale), ephemeral=True
            )
            return
        view = discord.ui.View(timeout=None)
        select = discord.ui.Select(
            placeholder=_tr("pong.engine.manage_choose", locale),
            options=[
                discord.SelectOption(
                    label=(
                        f"{str(seat.get('display_name') or '')[:40]}"
                        f" - {str(seat.get('state') or '')}"
                    ),
                    value=str(seat.get("discord_id") or "")[:100],
                )
                for seat in seats[:25]  # Discord caps one select at 25 options
            ],
        )

        async def _picked(click: discord.Interaction) -> None:
            """The picked seat rides its confirmation."""
            click_locale = _locale(click)
            discord_id = str(select.values[0] if select.values else "")
            seat = next(
                (
                    item
                    for item in seats
                    if str(item.get("discord_id") or "") == discord_id
                ),
                None,
            )
            if seat is None:
                await click.response.send_message(
                    _tr("pong.engine.manage_failed", click_locale), ephemeral=True
                )
                return
            name = str(seat.get("display_name") or "") or discord_id
            state = str(seat.get("state") or "")

            if state in ("departing", "departed"):
                # the owner's 2026-12-28 evening amendment: the seat the
                # admin withdrew by mistake rides the SAME select - its
                # confirmation re-enters instead of withdrawing (the
                # engine's register seam owns the move: a deferred
                # departure cancels its pending record, an older one
                # rides the waitlist anchored at the seed it left with)
                async def on_reentry_confirm(step: discord.Interaction) -> None:
                    """The confirmed seat re-enters on the engine's own door."""
                    step_locale = _locale(step)
                    await step.response.defer()
                    content = await _force_reenter_seat(
                        interaction.client,
                        service,
                        guild_id,
                        discord_id,
                        name,
                        state,
                        step_locale,
                        str(step.user.id),
                    )
                    await step.followup.edit_message(
                        step.message.id, content=content, view=None
                    )

                async def on_reentry_cancel(step: discord.Interaction) -> None:
                    await step.response.edit_message(
                        content=_tr("pong.engine.action_cancelled", _locale(step)), view=None
                    )

                await click.response.send_message(
                    _tr("pong.engine.manage_reentry_ask", click_locale, name=name),
                    view=ConfirmationView(
                        mod="pong",
                        confirm_label=_tr("pong.engine.manage_reentry_confirm", click_locale),
                        cancel_label=_tr("pong.engine.manage_cancel", click_locale),
                        on_confirm=on_reentry_confirm,
                        on_cancel=on_reentry_cancel,
                    ),
                    ephemeral=True,
                )
                return

            async def on_confirm(step: discord.Interaction) -> None:
                """The confirmed seat departs on the engine's own door."""
                step_locale = _locale(step)
                await step.response.defer()
                content = await _force_depart_seat(
                    interaction.client,
                    service,
                    guild_id,
                    discord_id,
                    state,
                    step_locale,
                    str(step.user.id),
                )
                await step.followup.edit_message(
                    step.message.id, content=content, view=None
                )

            async def on_cancel(step: discord.Interaction) -> None:
                await step.response.edit_message(
                    content=_tr("pong.engine.action_cancelled", _locale(step)), view=None
                )

            await click.response.send_message(
                _tr("pong.engine.manage_ask", click_locale, name=name),
                view=ConfirmationView(
                    mod="pong",
                    confirm_label=_tr("pong.engine.manage_confirm", click_locale),
                    cancel_label=_tr("pong.engine.manage_cancel", click_locale),
                    on_confirm=on_confirm,
                    on_cancel=on_cancel,
                ),
                ephemeral=True,
            )

        select.callback = _picked
        view.add_item(select)
        await interaction.response.send_message(
            _tr("pong.engine.manage_pick", locale), view=view, ephemeral=True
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
        # the owner's 2026-12-28 direction: the Discord-leave sweep rides
        # the projection's door too - the departed seats read on the draw
        # the admin is about to see, the ghosts and the step-ins included
        sweep_lines: list[str] = []
        if interaction.guild is not None:
            sweep_lines = await _sweep_departed_members(
                bot, service, interaction.guild, locale
            )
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
        if int(payload.get("round") or 0) > 1:
            # round 2+ projects a movement: the admin picks which, the
            # same choice the opening asks for (read-only either way)
            await _ask_preview_movement(bot, service, interaction, locale, sweep_lines)
            return
        await interaction.followup.send(
            "\n".join([_preview_body(payload, locale), *sweep_lines]), ephemeral=True
        )
        logger.info("PONG ENGINE preview guild=%s round=%s", guild_id, payload.get("round"))
        await _post_admin_journal(
            bot,
            guild_id,
            (
                _tr(
                    "pong.journal.action",
                    locale,
                    action=_tr("pong.journal.step_preview", locale),
                ),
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

        live = await service.engine_live(str(guild.id))
        if live is not None and not bool(live.get("from_tester")):
            # the owner's 2026-12-21 incident report: the cleanup is a
            # TEST door - a tournament born outside the 🧪 panel is not
            # the tester's to touch, the confirmation never even opens
            # (nothing to delete, nothing to confirm - the prod data
            # all stands)
            await interaction.response.send_message(
                _tr("pong.engine.reset_not_test", locale), ephemeral=True
            )
            return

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
                # the saisons view follows the reset (best-effort): a kept
                # tournament stays open, a purged one closes its season
                await _sync_season_with_tournament(bot, str(guild.id), service)
            except PongError as exc:
                # the typed refusals render their own key (the engine's
                # NotTestTournament gate included - the defense in depth:
                # even a race between the door's check and the confirm
                # wipes nothing, the prod data all stands)
                await click.followup.edit_message(
                    click.message.id, content=_tr(exc.user_key, locale), view=None
                )
                return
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
            # the boards reset to the empty state (best-effort; the
            # planning board's message and its pins go with the sweep -
            # the planning messages join the test data, 2026-12-15)
            await _clear_planning_board(bot, str(guild.id))
            await _refresh_settings_panel(bot, str(guild.id), service)
            await _refresh_tester_panel(bot, str(guild.id), service)
            await _refresh_helper(bot, str(guild.id), service)
            await _refresh_tutorial(bot, str(guild.id))
            await _refresh_caster_panel(bot, str(guild.id), service)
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
# the service instance register() wires: the cog's setup_hook reads it
# to start the retention sweeper INSIDE the running event loop
# (2026-12-31) - register() runs at bot BUILD time, before bot.run()
# creates the loop, and a tasks.loop started there never turns (the
# archived salons never swept themselves before this)
_SERVICE: Any = None


async def _sweep_archived_salons(
    bot: Any, service: Any, guild: discord.Guild, *, now: int, force: bool = False
) -> int:
    """Sweep one guild's archived salons (the shared purge body).

    The hourly loop rides ``force=False`` (the declared retention);
    the settings panel's purge button rides ``force=True`` (the admin
    sweeps ahead of the retention - the cutoff becomes now). The
    pinned deletions and the live salons stay out either way; the
    answer counts the swept salons. The archives CATEGORY leaves
    with its last salon (the owner's 2026-12-15 direction: the
    purge clears the archives, the category included).
    """
    del bot  # the sweep touches the guild's channels directly
    guild_id = str(guild.id)
    swept = 0
    due = await service.engine_sweepable_salons(guild_id, now, force=force)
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
        swept += 1
        logger.info("PONG SWEEP: salon %s swept on guild %s", channel_id, guild_id)
    try:
        await _drop_empty_archives_category(guild)
    except Exception:  # noqa: BLE001 - the category cleanup degrades quietly
        logger.warning("PONG SWEEP: the archives category cleanup failed", exc_info=True)
    return swept


async def _drop_empty_archives_category(guild: discord.Guild) -> bool:
    """Drop the archives category once its last salon left (best-effort).

    The purge button and the hourly loop both ride here (the owner's
    2026-12-15 direction): the archives category exists only while
    archived salons live under it, an empty one leaves with the
    sweep's last deletion and its stored resolution clears so the
    next archival recreates it lazily. A category still holding
    salons (the pending sweep's tail, a fresh archival) never
    leaves.
    """
    from botforge.discord.ui.panels_provisioning import persist_resolutions, stored_channel_id

    guild_id = str(guild.id)
    group_name = _group_display_name("archives")
    if not group_name:
        return False
    storage_key = f"cat:{group_name}"
    category_id = str(await stored_channel_id(guild_id, "mod/pong", storage_key) or "")
    if not category_id.isdigit():
        return False
    category = guild.get_channel(int(category_id))
    if not isinstance(category, discord.CategoryChannel):
        return False
    if category.channels:
        return False
    try:
        await category.delete(reason="pong: the archives category left with its last salon")
    except discord.HTTPException:
        logger.warning("PONG SWEEP: the archives category undeletable", exc_info=True)
        return False
    await persist_resolutions(guild_id, "mod/pong", {storage_key: ""})
    logger.info("PONG SWEEP: the archives category %s left on guild %s", category_id, guild_id)
    return True


def _start_salon_sweeper(bot: Any, service: Any) -> None:
    """Start the archived-salons sweeper (once, best-effort).

    The writes lock at validation (the archival); the DELETION
    rides this hourly loop: every archived salon past its declared
    retention leaves the guild and the round document pins the
    deletion. The cog's setup_hook starts it (2026-12-31): the platform
    runs that hook INSIDE the running event loop, where
    ``tasks.loop.start()`` lands - the old build-time start (the register
    hook) ran before ``bot.run()`` created the loop, the task sat on a
    dead loop and the retention never swept (the owner's 2026-12-31
    report: the archives never cleaned up). Idempotent (a second
    register never starts a second loop) and quiet: a start without a
    running event loop (the test suite) leaves the sweeper off.
    """
    global _SALON_SWEEPER
    if _SALON_SWEEPER is not None:
        return

    # gated off in the test journeys (``BOTFORGE_PONG_SWEEPER=off``,
    # the season refresher's own seam): a background loop never
    # settles and the journeys' runner waits for the bot's
    # outstanding work to drain - the sweeper rides the same
    # contract, so the journeys keep it off and the loop stays a
    # production-only concern
    import os

    if os.environ.get("BOTFORGE_PONG_SWEEPER", "").lower() in {"off", "0", "false"}:
        return

    @tasks.loop(hours=1)
    async def _sweep() -> None:
        now = int(time.time())
        for guild in list(bot.guilds):
            try:
                await _sweep_archived_salons(bot, service, guild, now=now)
            except Exception:  # noqa: BLE001 - the sweep degrades quietly
                logger.warning(
                    "PONG SWEEP: the sweep failed on guild %s", str(guild.id), exc_info=True
                )

    @_sweep.before_loop
    async def _wait_ready() -> None:
        await bot.wait_until_ready()

    try:
        _sweep.start()
    except RuntimeError:  # no running event loop at build-time registration
        logger.warning("PONG SWEEP: no running event loop - the sweeper stays off")
        return
    _SALON_SWEEPER = _sweep


def _sweep_handler(bot: Any, service: Any) -> Any:
    """Build the archives' management door: two hands on one category.

    The settings panel's SWEEP door became a MENU (the owner's
    2026-12-31 split): one button, two actions. The EXPIRED cleanup
    rides ``force=False`` - the retention's own pass, the very call
    the hourly sweeper makes, safe to click whenever (it only ever
    deletes what the declared window already condemned). The PURGE
    keeps its confirmation view - ``force=True`` sends the WHOLE
    category ahead of the retention, and the destructive click
    deserves the second look the owner asked for.
    """

    async def handler(interaction: discord.Interaction) -> None:
        locale = _locale(interaction)
        if interaction.guild is None or not _is_admin(interaction):
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        guild = interaction.guild
        guild_id = str(guild.id)
        days = int(
            await _declared_setting(bot, guild_id, service, "salon_retention_days", "7")
            or 7
        )

        async def _sweep_due(click: discord.Interaction) -> None:
            click_locale = _locale(click)
            await click.response.defer()
            try:
                swept = await _sweep_archived_salons(
                    bot, service, guild, now=int(time.time()), force=False
                )
            except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                reason = str(exc).split("\n")[0][:180]
                logger.warning(
                    "PONG ENGINE sweep-due failed on guild %s: %s", guild_id, reason, exc_info=True
                )
                await click.followup.edit_message(
                    click.message.id,
                    content=_tr("pong.engine.error", click_locale, reason=reason),
                    view=None,
                )
                return
            content = (
                _tr("pong.engine.sweep_due_done", click_locale, count=swept)
                if swept
                else _tr("pong.engine.sweep_due_none", click_locale)
            )
            await click.followup.edit_message(click.message.id, content=content, view=None)
            logger.info("PONG ENGINE sweep-due guild=%s swept=%s", guild_id, swept)
            await _refresh_settings_panel(bot, guild_id, service)
            await _refresh_tester_panel(bot, guild_id, service)
            await _post_admin_journal(
                bot,
                guild_id,
                (
                    _tr(
                        "pong.journal.action",
                        click_locale,
                        action=_tr("pong.journal.step_sweep_due", click_locale),
                    ),
                    _tr("pong.journal.by", click_locale, player=f"<@{click.user.id}>"),
                    _tr("pong.engine.sweep_due_done", click_locale, count=swept),
                    _tr("pong.journal.at", click_locale, time=_utc_stamp()),
                ),
            )

        async def _purge_ask(click: discord.Interaction) -> None:
            click_locale = _locale(click)

            async def on_confirm(confirm: discord.Interaction) -> None:
                confirm_locale = _locale(confirm)
                await confirm.response.defer()
                try:
                    swept = await _sweep_archived_salons(
                        bot, service, guild, now=int(time.time()), force=True
                    )
                except Exception as exc:  # noqa: BLE001 - the boundary replies, never crashes
                    reason = str(exc).split("\n")[0][:180]
                    logger.warning(
                        "PONG ENGINE sweep failed on guild %s: %s", guild_id, reason, exc_info=True
                    )
                    await confirm.followup.edit_message(
                        confirm.message.id,
                        content=_tr("pong.engine.error", confirm_locale, reason=reason),
                        view=None,
                    )
                    return
                content = (
                    _tr("pong.engine.sweep_done", confirm_locale, count=swept)
                    if swept
                    else _tr("pong.engine.sweep_none", confirm_locale)
                )
                await confirm.followup.edit_message(confirm.message.id, content=content, view=None)
                logger.info("PONG ENGINE sweep guild=%s swept=%s", guild_id, swept)
                await _refresh_settings_panel(bot, guild_id, service)
                await _refresh_tester_panel(bot, guild_id, service)
                await _post_admin_journal(
                    bot,
                    guild_id,
                    (
                        _tr(
                            "pong.journal.action",
                            confirm_locale,
                            action=_tr("pong.journal.step_sweep", confirm_locale),
                        ),
                        _tr("pong.journal.by", confirm_locale, player=f"<@{confirm.user.id}>"),
                        _tr("pong.engine.sweep_done", confirm_locale, count=swept),
                        _tr("pong.journal.at", confirm_locale, time=_utc_stamp()),
                    ),
                )

            async def on_cancel(cancel: discord.Interaction) -> None:
                await cancel.response.edit_message(
                    content=_tr("pong.engine.action_cancelled", click_locale), view=None
                )

            await click.response.send_message(
                content=_tr("pong.engine.sweep_confirm", click_locale, days=days),
                view=ConfirmationView(
                    mod="pong",
                    confirm_label=_tr("pong.engine.confirm_label", click_locale),
                    cancel_label=_tr("pong.engine.cancel_label", click_locale),
                    on_confirm=on_confirm,
                    on_cancel=on_cancel,
                ),
                ephemeral=True,
            )

        sweep_due_button = discord.ui.Button(
            style=discord.ButtonStyle.secondary,
            emoji="🧹",
            label=_tr("pong.settings.btn_sweep_due", locale),
        )
        sweep_due_button.callback = _sweep_due
        purge_button = discord.ui.Button(
            style=discord.ButtonStyle.danger,
            emoji="🗑️",
            label=_tr("pong.settings.btn_sweep_purge", locale),
        )
        purge_button.callback = _purge_ask
        view = discord.ui.View(timeout=None)
        view.add_item(sweep_due_button)
        view.add_item(purge_button)
        await interaction.response.send_message(
            content=_tr("pong.engine.sweep_menu", locale, days=days),
            view=view,
            ephemeral=True,
        )

    return handler


# one repair at a time per guild (2026-12-16): the catalog's Install
# button ran twice four seconds apart and each pass built the whole
# scope from scratch - the double folder. The door refuses to overlap
# itself (the install path's own lock is #510).
_REPAIR_IN_FLIGHT: set[int] = set()


def _repair_handler(bot: Any, service: Any) -> Any:
    """Build the admin menu's repair door: re-provision the pong scope.

    The door rides the mod's ADMIN menu - the one surface that survives
    the mod's own folder (the 2026-12-16 brick: an uninstall that drops
    the channels takes the settings pin and every repair door that lived
    inside them; the admin menu opens from the mods menu, outside the
    folder). One click re-provisions the declared roles and channels
    (the install pass), re-lands the mod's pins and refreshes the
    boards: a fresh folder with the access matrix applied, whatever the
    server did to the old one. Single-flight per guild: a click that
    lands while a repair is already provisioning gets a busy reply -
    two overlapping passes with no resolutions each build the scope
    from scratch (the 2026-12-16 double-install folder).

    The owner's 2026-12-31 merge: the platform's own repair door (the
    admin menu's generated sync button, ModRepairButton under the
    hood) retired - the two doors ran the SAME provisioning pass
    under the same label, and this one is the superset (the pins, the
    five boards, the single-flight lock). The merged handler keeps
    the retired door's REACH: the platform's admin guard accepts the
    BOT_ADMINS operators, the Discord administrators, the
    manage-guild hands and the bot-admins role, a superset of the
    engine's own administrator read, so nobody who could heal the
    server before loses the door.
    """

    async def handler(interaction: discord.Interaction) -> None:
        """Provision the declared roles, channels and pins (single-flight)."""
        locale = _locale(interaction)
        if interaction.guild is None:
            await interaction.response.send_message(
                _tr("pong.engine.admin_only", locale), ephemeral=True
            )
            return
        # the merged door's guard (2026-12-31): the platform seam answers
        # the retired door's whole audience (BOT_ADMINS, the Discord
        # administrators, the manage-guild hands, the bot-admins role)
        # and answers its own denial - the caller never continues
        from botforge.discord.guards import require_admin

        admins = tuple(getattr(getattr(bot, "status_service", None), "bot_admins", ()) or ())
        allowed = await require_admin(
            interaction,
            admins,
            getattr(bot, "roles_service", None),
            denied_message=_tr("pong.engine.admin_only", locale),
        )
        if not allowed:
            return
        guild_id = str(interaction.guild_id or "")
        # the pass can exceed Discord's 3s window: the visible thinking
        # state first (never silent work)
        await interaction.response.defer(ephemeral=True, thinking=True)
        # single-flight (2026-12-16): two overlapping passes with no
        # resolutions each build the scope from scratch - the double
        # folder the catalog's double Install click produced (#510)
        if interaction.guild_id in _REPAIR_IN_FLIGHT:
            await interaction.followup.send(
                _tr("pong.repair.busy", locale), ephemeral=True
            )
            return
        _REPAIR_IN_FLIGHT.add(interaction.guild_id)
        try:
            from botforge.discord.mods_forum import provision_mod_channels, provision_mod_roles
            from botforge.discord.scope_pins import ensure_mod_pins

            roles = await provision_mod_roles(bot, guild_id, "pong")
            channels = await provision_mod_channels(bot, guild_id, "pong")
            await ensure_mod_pins(bot, guild_id, "pong")
            # the boards follow the fresh resolutions: the settings panel,
            # the helper and the caster board re-land in the (re)created
            # salons - the caster board rides the repair too (the owner's
            # 2026-12-16 direction): an empty board, its "no live cast"
            # line and doors, beats a bare channel until the first round
            await _refresh_settings_panel(bot, guild_id, service)
            await _refresh_tester_panel(bot, guild_id, service)
            await _refresh_helper(bot, guild_id, service)
            await _refresh_tutorial(bot, guild_id)
            await _refresh_caster_panel(bot, guild_id, service)
        finally:
            _REPAIR_IN_FLIGHT.discard(interaction.guild_id)
        await interaction.followup.send(
            _tr("pong.repair.done", locale, roles=roles, channels=channels),
            ephemeral=True,
        )

    return handler


def register(bot: Any, config: Any) -> None:
    """Wire the cog onto the bot: the declared actions, nothing else.

    No bot.tree.add_command (D-PONG-037): the surface rides the
    auto-generated menus. The service instance is held by the wiring so
    the slice's in-process store survives across clicks (a restart
    loses it — the persistent ModStorage-backed store lands with the
    engine, step 3, tracked in #439).
    """
    global _SERVICE
    service = mod_service("pong").PongServiceImpl()
    # the service rides the module: the cog's setup_hook reads it to
    # start the retention sweeper INSIDE the running event loop (this
    # registration runs at bot build time, before the loop lives)
    _SERVICE = service
    wire_action("menu:mod:pong", "register", _register_handler(service))
    # the caster door (2026-12-17): the self-service role toggle beside
    # the register - one click joins the casters, one click leaves
    wire_action("menu:mod:pong", "register_caster", _register_caster_handler(bot))
    # the repair door (2026-12-16; the owner's 2026-12-28 arbitration,
    # merged 2026-12-31): the one provisioning surface that survives
    # the mod's own folder rides the ADMIN menu ALONE - the platform's
    # own repair door (the generated sync button the admin menu's
    # default carries) retired with the merge: the mod's handler is the
    # superset (the pins, the boards, the single-flight lock) and now
    # carries the platform's broader admin guard, so nothing the
    # retired door did is lost
    wire_action("menu:mod:pong:admin", "repair_scope", _repair_handler(bot, service))
    # the test cycle (the owner's 2026-12-17 clean split): the TEST
    # tournament's prep rides the admin-only 🧪 tester panel - the
    # prod surfaces (the settings panel, the admin flip's target)
    # never carry it; the admin menu keeps the platform's sync door
    # the setup door rides its own handler (the registrations' close
    # modal comes first, the owner's 2026-12-19 direction); the
    # validation stays the plain guarded action
    wire_action(
        _TESTER_VIEW_ID, "engine_setup", _setup_door_handler(bot, service, from_tester=True)
    )
    wire_action(_TESTER_VIEW_ID, "engine_validate", _engine_action(bot, service, _step_validate, "engine_validate"))
    wire_action(_TESTER_VIEW_ID, "engine_civ_preset", _civ_preset_handler(bot, service))
    wire_action(_TESTER_VIEW_ID, "engine_reset", _reset_handler(bot, service))
    # the table salons' results panel (D-PONG-032/033): declare, validate, contest,
    # the schedule button (the planning flow), the admin edit (the forced score),
    # then the retention sweeper
    wire_action(_TABLE_VIEW_ID, "table_result", _table_result_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_validate", _table_validate_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_contest", _table_contest_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_schedule", _table_schedule_handler(bot, service))
    wire_action(_TABLE_VIEW_ID, "table_override", _table_override_handler(bot, service))
    # the settings panel (⚙️ paramètres): the tournament's control surface -
    # the same builders the menus ride, wired under the panel's view id
    # the merged round management door (the owner's 2027-01-01
    # direction): the panel's round and close buttons become ONE -
    # the selector inside names the round to close (every standing
    # round, not the latest alone) or pursue (the progressive wave),
    # and the new round keeps its deadline modal (the movement
    # question for round 2+ as before)
    wire_action(_SETTINGS_VIEW_ID, "engine_round_manage", _round_manage_handler(bot, service))
    # the PROD configure door (2026-12-19, reconfigured 2026-12-20): the
    # same setup wizard the tester rides (the pre-filled modal, the
    # handbook gate, the opening announcement) under the settings
    # panel's view id - it CREATES with no live tournament and
    # RECONFIGURES one that stands (the pins refresh, the announcement
    # never repeats); the handbook rides the wizard's own field since
    # the panel's handbook door retired (2026-12-20)
    # the PROD configure door carries NO roster import (2026-12-21): the
    # test roster rides the tester door alone
    wire_action(_SETTINGS_VIEW_ID, "engine_setup", _setup_door_handler(bot, service))
    # the tournament's start is a PROD door (the owner's 2026-12-17
    # clean split): the settings panel owns the prod lifecycle - the
    # label follows the live answer (2026-12-20): the registrations'
    # opening (the wizard) while no tournament exists, the freeze
    # once one does
    wire_action(_SETTINGS_VIEW_ID, "engine_start", _start_door_handler(bot, service))
    wire_action(_SETTINGS_VIEW_ID, "engine_sweep", _sweep_handler(bot, service))
    wire_action(_SETTINGS_VIEW_ID, "engine_preview", _preview_handler(bot, service))
    # the live elo refresh (the retired manage menu's action, the
    # panel's seventh door): the seeds follow the provider, D-PONG-007
    wire_action(_SETTINGS_VIEW_ID, "engine_update_elo", _update_elo_handler(bot, service))
    # the player management door (the owner's 2026-12-28 direction): the
    # admin's forced departures and the registration cancels ride the
    # settings panel's dynamic second row (the declared panel keeps its
    # five buttons, platform #506's cap)
    wire_action(_SETTINGS_VIEW_ID, "engine_manage", _manage_players_handler(bot, service))
    # the caster panel (🎙️ the caster_panel salon): the casters schedule
    # their Discord events and manage their own (two live casts max)
    wire_action(_CASTER_VIEW_ID, "cast_create", _cast_create_handler(bot, service))
    wire_action(_CASTER_VIEW_ID, "cast_manage", _cast_manage_handler(bot, service))
    # the retention sweeper NO LONGER starts here (2026-12-31): this
    # registration runs at bot build time, before the event loop exists -
    # the loop starts from the cog's setup_hook instead, inside the
    # running loop (the dead-loop bug behind the never-swept archives)
    # the ROOT scope's mirror sync (2026-12-19): the Synchroniser that
    # provisions #helper lands the tutorial in the SAME click - the
    # scope_surfaces extension contract (a mod declares, the platform
    # runs it after the scope's channels stand)
    from botforge.discord.scope_surfaces import register_scope_sync

    register_scope_sync("root", _tutorial_scope_sync)


def _home_view_decl() -> ViewDecl:
    """The mod's home declaration (the config/mods/pong.views.yaml mirror).

    The registry is last-wins: this mirror carries the register action
    and the caster door (2026-12-17: the self-service role toggle
    beside the register - one click joins the casters, one click
    leaves) beside the standard admin flip, where the boot-time
    generated home carries the flip alone. The owner's 2026-12-28
    arbitration: the REPAIR door moves to the ADMIN menu - the two
    repair doors read the same provisioning, so the one surface the
    organizer works from carries it (the home keeps no admin door;
    the manage menu stays retired, the 2026-12-15 direction).
    """
    return ViewDecl(
        id="menu:mod:pong",
        kind="menu",
        scope="mods/general",
        buttons=(
            ButtonDecl(label_key="ui.views.menu.mod.pong.register", action="register"),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.caster_register",
                action="register_caster",
            ),
            ButtonDecl(target="menu:mod:pong:admin", label_key="ui.homes.btn_admin", admin=True),
        ),
    )


def _admin_view_decl() -> ViewDecl:
    """The mod's admin declaration: the platform's default surface.

    The owner's 2026-12-17 clean split: the test cycle moved to the
    🧪 tester panel and the prod lifecycle lives on the settings
    panel, so the admin flip's target carried the platform's own
    sync door - and the 2026-12-28 arbitration landed the mod's
    REPAIR door here: the home menu's own repair door retired (one
    repair surface, the admin surface the organizer already works
    from; the door still survives the mod's own folder - this menu
    opens from the mods menu, outside it). The owner's 2026-12-31
    merge: the platform's own repair door retires TOO - the two
    doors ran the same provisioning pass under the same label, and
    the mod's handler is the superset (the pins, the five boards,
    the single-flight lock, and now the platform's broader admin
    guard); the admin menu keeps ONE repair button, nothing else.
    """
    return ViewDecl(
        id="menu:mod:pong:admin",
        kind="menu",
        scope="mods/admin",
        admin_surface=True,
        title_emoji="🔓",
        buttons=(
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.repair",
                action="repair_scope",
                emoji="🔧",
                admin=True,
            ),
        ),
    )


def _table_view_decl() -> ViewDecl:
    """The table salons' panel declaration (the yaml file's mirror).

    The salons are generated per round (D-PONG-014), so the panel
    is never pinned: the round provisioning sends it with each
    salon's intro. Five actions, one row (RG-RES-1/2,
    D-PONG-032/033): declare, validate, contest, the schedule
    button (the owner's planning flow), the admin edit (the forced
    score) - the handler carries the admin guard, the row rides
    Discord's five-children cap.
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
                label_key="ui.views.menu.mod.pong.table.schedule", action="table_schedule"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.table.override", action="table_override"
            ),
        ),
    )


def _settings_view_decl() -> ViewDecl:
    """The settings panel's declaration (the yaml file's mirror).

    The ⚙️ paramètres salon's pinned control surface: the PROD
    lifecycle (the owner's 2026-12-17 clean split - the draw preview
    FIRST, the organizer's look before the opening click, the round
    MANAGEMENT door - the owner's 2027-01-01 merge: the round and the
    close become ONE selector that names every standing round, the
    start, the archives' management door - the 2026-12-31 menu hands
    the expired cleanup and the guarded purge). Four buttons, one row
    (the declared views' cap, platform #506); the CONFIGURE door and
    the live elo refresh ride the DYNAMIC view only (its first and
    sixth buttons, Discord's second row for the elo) - the
    declaration cannot carry them. The handbook rides the wizard's
    own field since the panel's handbook door retired (2026-12-20).
    The test machinery lives on the 🧪 tester panel, never here.
    """
    return ViewDecl(
        id=_SETTINGS_VIEW_ID,
        kind="panel",
        scope="mods/admin",
        buttons=(
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.settings.preview", action="engine_preview"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.settings.round_manage",
                action="engine_round_manage",
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.settings.start", action="engine_start"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.settings.sweep", action="engine_sweep"
            ),
        ),
    )


def _tester_view_decl() -> ViewDecl:
    """The tester panel's declaration (the yaml file's mirror).

    The 🧪 tester salon's pinned surface: the TEST tournament's whole
    prep cycle (the owner's 2026-12-17 clean split) - prepare (the
    test roster's bulk import), validate (the bulk enrollment), the
    civ draft test preset and the cleanup. Four buttons, one row; the
    salon is admin-only and the handlers re-check the guild
    administrators anyway (R6: the engine never sees Discord).
    """
    return ViewDecl(
        id=_TESTER_VIEW_ID,
        kind="panel",
        scope="mods/admin",
        buttons=(
            ButtonDecl(label_key="ui.views.menu.mod.pong.tester.setup", action="engine_setup"),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.tester.validate", action="engine_validate"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.tester.civ_preset",
                action="engine_civ_preset",
            ),
            ButtonDecl(label_key="ui.views.menu.mod.pong.tester.reset", action="engine_reset"),
        ),
    )


def _caster_view_decl() -> ViewDecl:
    """The caster panel's declaration (the yaml file's mirror).

    The 🎙️ caster-panel salon's pinned surface: the casters (and the
    admins - the salon's access already carries the guard) schedule
    their Discord events off the round's tables and manage their own
    (two live casts each, reschedule, change the match, cancel).
    """
    return ViewDecl(
        id=_CASTER_VIEW_ID,
        kind="panel",
        scope="mods/admin",
        buttons=(
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.caster.create", action="cast_create"
            ),
            ButtonDecl(
                label_key="ui.views.menu.mod.pong.caster.manage", action="cast_manage"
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
    may win. The hook also starts the retention sweeper (2026-12-31):
    the platform runs this hook inside the RUNNING event loop - the one
    place a background task actually starts (the register hook runs at
    build time, before the loop lives).
    """
    register_view(_home_view_decl())
    register_view(_admin_view_decl())
    register_view(_table_view_decl())
    register_view(_settings_view_decl())
    register_view(_tester_view_decl())
    register_view(_caster_view_decl())
    # the retention sweeper starts HERE (2026-12-31): the platform runs
    # this hook from its own setup_hook, INSIDE the running event loop,
    # so tasks.loop.start() finally lands - the old build-time start (the
    # register hook) ran before bot.run() created the loop, the task sat
    # on a dead loop and the archived salons never swept themselves (the
    # owner's 2026-12-31 report)
    if _SERVICE is not None:
        _start_salon_sweeper(bot, _SERVICE)


def close(bot: Any) -> None:
    """Stop the mod's background tasks (the salon sweeper)."""
    global _SALON_SWEEPER
    if _SALON_SWEEPER is not None:
        _SALON_SWEEPER.cancel()
        _SALON_SWEEPER = None
