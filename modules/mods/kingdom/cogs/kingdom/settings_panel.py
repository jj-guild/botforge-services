"""The ⚙️ Paramètres panel — the admin season cockpit (epic #412 T1).

The reference's 12-button settings panel (``kingdom_panels.py`` /
``kingdom_persistent.py``, capture image-12), ported onto the platform
seams — the mod re-implements NOTHING:

- season actions ride the §7 service contract (``launch``,
  ``start_season``, ``set_imposed_mode``, ``assign``, ``add_kingdom``,
  ``leave``, ``ensure_test_kingdom``) and the admin-hat bypass
  (``admin_debug``);
- « Déployer / Resynchroniser / Réinitialiser les salons » ride the
  catalog's provisioning seams (``provision_mod_roles`` +
  ``provision_mod_channels`` + ``ensure_mod_pins`` — the exact Repair
  path, ``delete_mod_scope`` for the reset);
- depart-fourche-v1 (Drasah 22/11): the FORMAT fork moved from the
  launch to the START — « Lancer » just prepares a setup season (+
  the sas question), then the cycle row offers BOTH departures:
  « Démarrer la saison classique » and « Démarrer la bêta ». Both
  distribute the sas's admitted realms; the beta departure arms the
  compressed weekend on the setup season, raises the parcours flag
  and starts the game. The flag follows the season — it never blocks
  a departure again (the 21/11 mutex trap Drasah hit live).
- the click guard is the platform's ``require_admin`` (roles resolve
  live, never assumed at render time).

Announce-ready (#396): the panel is ONE named template
(``panel:mod:kingdom:admin:console``) instantiated by parameters (the
``SETTINGS_ACTIONS`` table); the destructive ops wear the inline
confirm card (one ephemeral window, never a stacked surface).
"""

from __future__ import annotations

import logging
import re
from typing import Any

import discord

from botforge.discord.console import mod_console_view_id

from .common import (
    close_window_if_unmoved,
    fmt_paris,
    live_unique_window,
    locale_of,
    open_unique_ephemeral,
    service_failure_note,
    surface,
    wiring,
)

logger = logging.getLogger("kingdom.settings")

_MOD = "kingdom"
# the mod console surface id is OWNED BY THE SDK (auto-declared for every
# mod by mod_views.declare_mod_views) — this constant is the mod's anchor
CONSOLE_VIEW_KEY = mod_console_view_id(_MOD)
_ADMIN_COLOUR = discord.Colour(0x5865F2)

# The designer's 12 actions, verbatim order (capture image-12):
# (action, string key, button style).
_SETTINGS_ACTIONS: tuple[tuple[str, str, discord.ButtonStyle], ...] = (
    ("launch", "settings_launch_button", discord.ButtonStyle.success),
    # lancer-unique-v1 (Drasah 24/11): the FOURCHE is dead — ONE
    # « Démarrer » routes by the parcours lever at CLICK time, and
    # the herald broadcast replaces the admin's targeting.
    ("start", "settings_start_button", discord.ButtonStyle.success),
    ("announce", "settings_announce_button", discord.ButtonStyle.primary),
    ("status", "settings_status_button", discord.ButtonStyle.secondary),
    ("deploy", "settings_deploy_button", discord.ButtonStyle.primary),
    ("sync", "settings_sync_button", discord.ButtonStyle.secondary),
    ("reset", "settings_reset_button", discord.ButtonStyle.danger),
    ("assign", "settings_assign_button", discord.ButtonStyle.primary),
    ("add-kingdom", "settings_add_kingdom_button", discord.ButtonStyle.primary),
    ("season-mode", "settings_season_mode_button", discord.ButtonStyle.secondary),
    ("remove", "settings_remove_button", discord.ButtonStyle.danger),
    # console-etats-regie-v1 (Drasah 21/11) : le faux départ — le
    # dernier recours de l'organisateur (demande sa confirmation).
    ("false-start", "settings_false_start_button", discord.ButtonStyle.danger),
    # fin-saison-v1 (Drasah 21/11) : « Terminer la saison » — la boucle
    # de test se referme proprement (archivage moteur + royaumes dormants).
    ("end-season", "settings_end_season_button", discord.ButtonStyle.danger),
    # état-surfaces-v1 (Drasah 23/11) : « 🧭 État des surfaces » — le
    # diagnostic VISIBLE DISCORD des fiches (l'atelier porte le bouton,
    # la réponse est éphémère, admin seul) ; les échecs du tuyau ne
    # sont plus jamais muets pour l'organisateur.
    ("etat", "settings_etat_button", discord.ButtonStyle.secondary),
    # panthéon-manuel-v1 (Drasah 26/11) : « 🏛️ Ajouter Panthéon » — la
    # vitrine est MANUELLE : l'atelier la crée (tout en haut, hors
    # catégorie), l'organisateur la glisse ensuite où il veut.
    ("add-pantheon", "settings_add_pantheon_button", discord.ButtonStyle.primary),
)
# casquette-removal-v1 (Drasah 19/11): the hat op RETIRES from the
# console (11 actions) — the bypass lives in the code's own seams and
# the test kingdom rides the Distributeur's dedicated button.

_CONFIRM_ACTIONS = frozenset({"deploy", "sync", "reset"})
# console-etats-regie-v1 / depart-fourche-v1 : les gestes du CYCLE qui
# demandent leur confirmation (l'envoi de la saison, le départ bêta, le
# faux départ) — jamais le même namespace que la table : chaque carte
# porte ses propres ids.
# lancer-unique-v1 (Drasah 24/11) : la fourche est morte — UNE action
# « start » (le confirme-puis-route du levier parcours), plus jamais
# de départs dédiés ni de carte solo (la carte générique a déjà
# demandé une fois : la bêta est le format TEST).
_CYCLE_CONFIRM_ACTIONS = frozenset(
    {"start", "false-start", "end-season", "close-season"}
)

_ALL_ACTIONS = tuple(action for action, _key, _style in _SETTINGS_ACTIONS)


async def _safe_send(interaction: discord.Interaction, content: str) -> None:
    """Answer once, whatever the dispatch path (never a 40060)."""
    try:
        # antipollution-ephemeres-v1 (Drasah 03/12) : le seam unique
        # connaît les DEUX chemins (ack ou followup) — jamais de send
        # brut qui contournerait la fenêtre unique.
        await open_unique_ephemeral(interaction, content)
    except Exception:
        logger.info("kingdom: console note lost", exc_info=True)


async def _safe_followup(interaction: discord.Interaction, content: str) -> None:
    """Send an ephemeral followup, tolerating a vanished channel.

    The destructive ops (reset) may delete the very salon the console
    window lives in: the followup webhook then targets an unknown
    channel (10003) while the action itself SUCCEEDED — a clean warning,
    never a traceback (same seam as the platform console's safe followup).
    """
    try:
        await open_unique_ephemeral(interaction, content)
    except discord.HTTPException as exc:
        if getattr(exc, "code", None) == 10003:
            logger.warning(
                "kingdom: console verdict undeliverable "
                "(the channel was deleted by the action itself) — the action succeeded"
            )
            return
        raise
    except Exception:
        logger.info("kingdom: console verdict lost", exc_info=True)

def settings_strings(locale: str) -> dict[str, str]:
    """Return the console's strings for one locale — pure data i18n.

    Every string lives in the mod's ``conf/locales/*.yaml`` under
    ``kingdom.settings`` (the catalog's English fallback fills the gaps);
    nothing user-facing is hardcoded in this module anymore.
    """
    from .common import mod_catalog

    return dict(mod_catalog().section("kingdom.settings", str(locale)[:2]))



def strings_of(interaction: discord.Interaction) -> dict[str, str]:
    """Return the panel's strings in the interaction's locale."""
    return settings_strings(locale_of(interaction))


def console_buttons(strings: dict[str, str], disabled: bool = False) -> tuple[Any, ...]:
    """The three console ops, in ONE given locale (recette 19/11: FR).

    The registry's builders render the EN defaults (the platform's
    home/SDK surfaces); the panel here re-instantiates the SAME
    restart-proof DynamicItems with the GUILD locale's labels — the
    buttons keep their stable custom ids, only the visible text is
    localized.
    """
    from .console import KingdomClockButton, KingdomRelaunchButton, KingdomResetButton

    return (
        KingdomRelaunchButton(str(strings["console_relaunch_label"]), disabled),
        KingdomResetButton(str(strings["console_reset_label"]), disabled),
        KingdomClockButton(str(strings["console_clock_label"]), disabled),
    )


async def _queued_lords() -> list[str]:
    """The season's QUEUED lords (display lines), best-effort.

    conscription-4-salons (Drasah 20/11): the seigneurerie reports the
    PEOPLE — the queue is the salon's heart, never an action surface.
    """
    stack = wiring()
    if stack is None:
        return []
    try:
        lords = await stack.kingdoms.lords()
    except Exception:  # noqa: BLE001 — the desk reports, never raises
        logger.warning("kingdom: the seigneurerie queue read failed", exc_info=True)
        return []
    return [
        f"• **{str(lord.display_name)}** (<@{str(lord.id)}>)"
        for lord in lords
        if not getattr(lord, "left", False)
        and (bool(getattr(lord, "in_queue", False)) or getattr(lord, "kingdom_id", None) is None)
    ]


async def build_seigneurerie_panel(guild_id: str) -> discord.ui.LayoutView:
    """Build the pinned seigneurerie panel — the lords' desk (admin only).

    conscription-4-salons (Drasah 20/11): salon 3 of the parcours —
    the PEOPLE (queue, candidates, assignments). A LIST + the existing
    assign/remove seams, no new mechanic: the actions are the SAME
    SettingsActionButton registrations the admin cockpit owns (one
    template, many surfaces — #395's direction).
    """
    from .apply_flow import _guild_locale

    strings = settings_strings(await _guild_locale(guild_id))
    lines = await _queued_lords()
    queue_block = (
        "\n".join(lines) if lines else str(strings["seigneurerie_queue_empty"])
    )
    row: Any = discord.ui.ActionRow()
    row.add_item(SettingsActionButton("assign", str(strings["settings_assign_button"]), discord.ButtonStyle.primary).item)
    row.add_item(SettingsActionButton("remove", str(strings["settings_remove_button"]), discord.ButtonStyle.danger).item)
    container: discord.ui.Container[discord.ui.LayoutView] = discord.ui.Container(
        discord.ui.TextDisplay(f"# {strings['seigneurerie_title']}"),
        discord.ui.TextDisplay(str(strings["seigneurerie_help"])),
        discord.ui.Separator(),
        discord.ui.TextDisplay(f"## {strings['seigneurerie_queue_header']}"),
        discord.ui.TextDisplay(queue_block),
        discord.ui.Separator(),
        row,
    )
    return surface("panel:mod:kingdom:seigneurerie", container)


async def build_settings_panel(guild_id: str) -> discord.ui.LayoutView:
    """Build the mod admin console — the v2 COCKPIT (Drasah 21/11).

    console-v2 (the approved mockup): the flat 11-button list becomes
    a contextual cockpit — the season state at a glance, ONE contextual
    « Le cycle » row (what makes sense NOW), and the fixed drawer rows
    (régie / atelier / beta) that open the ephemeral drawers. Every
    existing action survives: the actions table is unchanged, the
    buttons just moved into the cockpit or its drawers.

    console-etats-regie-v1 (Drasah 21/11): the header becomes the FIRST
    repère — the PARCOURS badge (bêta/normal, previously invisible)
    rides first, and the sas rides its own line; the started cycle row
    goes sober (the running ops stay in the 🧪 Beta & outils drawer),
    the launch wizard asks « ouvres-tu le sas ? » and the season's
    departure shuts the sas by itself.
    """
    from .apply_flow import _guild_locale

    locale = await _guild_locale(guild_id)
    strings = settings_strings(locale)
    from .panel import current_bot

    bot = current_bot()
    status_lines, phase = await _season_state(strings, bot=bot, guild_id=guild_id)

    # LE CYCLE — ONE contextual row, the phase decides (console-v2)
    cycle_row: Any = discord.ui.ActionRow()
    if phase == "off":
        # no season: prepare one — the launch modal creates a SETUP
        # season and starts NOTHING (Drasah 21/11: no more auto-start,
        # the season opens an admissions sas instead). The FORMAT is
        # no longer asked here (depart-fourche-v1): the departure
        # buttons own it — « Lancer » just prepares.
        #
        # sas-v2 (Drasah 23/11) : « où est-ce que je vois le sas ? » —
        # le sas vit SANS saison, donc la salle d'attente se VOIT et
        # se gère AUSSI en phase off : l'admin retrouve Admissions (et
        # son badge de demandes) à côté du geste « Lancer la saison ».
        # Un Roi ayant déposé sa demande n'attend jamais dans le vide.
        pending = await _pending_admissions()
        cycle_row.add_item(
            KingdomSettingsNavButton(
                "admissions", str(strings["settings_nav_admissions_button"]), len(pending)
            ).item
        )
        cycle_row.add_item(
            SettingsActionButton(
                "launch", str(strings["settings_launch_button"]), discord.ButtonStyle.success
            ).item
        )
        # lancer-unique-v1 (Drasah 24/11) : le héraut prévient chaque
        # royaume hors saison que le SAS est ouvert — l'admin ne cible
        # plus personne, la demande d'inscription appartient au Roi.
        cycle_row.add_item(
            SettingsActionButton(
                "announce", str(strings["settings_announce_button"]),
                discord.ButtonStyle.primary,
            ).item
        )
    elif phase == "setup":
        # lancer-unique-v1 (Drasah 24/11): the setup cycle row shows
        # ONE « Démarrer la saison » — the SUFFIX rides the parcours
        # lever (Classique/Bêta), and the CLICK routes by the lever's
        # EFFECTIVE value (a lever flipped between render and click is
        # obeyed at click). Le héraut complète la rangée.
        pending = await _pending_admissions()
        cycle_row.add_item(
            KingdomSettingsNavButton(
                "admissions", str(strings["settings_nav_admissions_button"]), len(pending)
            ).item
        )
        cycle_row.add_item(
            SettingsActionButton(
                "start",
                await _start_button_label(bot, str(guild_id), strings),
                discord.ButtonStyle.success,
            ).item
        )
        cycle_row.add_item(
            SettingsActionButton(
                "announce", str(strings["settings_announce_button"]),
                discord.ButtonStyle.primary,
            ).item
        )
    else:
        # running season: a SOBER cycle (console-etats-regie-v1). Drawers
        # deconsolidation (Drasah 22/11) : le faux départ (le rembobinage
        # de secours, classique OU bêta) et « Terminer la saison » vivent
        # ICI, dans Le cycle — le tiroir 🧪 Bêta est retiré (l'état du
        # parcours se lit sur le badge du cockpit).
        cycle_row.add_item(
            KingdomSettingsNavButton(
                "admissions", str(strings["settings_nav_admissions_button"])
            ).item
        )
        cycle_row.add_item(
            SettingsActionButton(
                "false-start", str(strings["settings_false_start_button"]),
                discord.ButtonStyle.secondary,
            ).item
        )
        cycle_row.add_item(
            SettingsActionButton(
                "end-season", str(strings["settings_end_season_button"]),
                discord.ButtonStyle.danger,
            ).item
        )

    # LA RÉGIE / L'ATELIER — the fixed drawers, a click away
    regie_row: Any = discord.ui.ActionRow()
    regie_row.add_item(
        KingdomSettingsNavButton("regie", str(strings["settings_nav_regie_button"])).item
    )
    # tiroir-royaumes-v1 (Drasah 23/11) : la RéGIE et les ROYAUMES sont
    # DEUX tiroirs — les interrupteurs d'un côté, les listes de
    # royaumes (paginées) et les gestes joueurs de l'autre. La limite
    # Discord de 40 composants ne se partage plus un seul tiroir.
    regie_row.add_item(
        KingdomSettingsNavButton("royaumes", str(strings["settings_nav_royaumes_button"])).item
    )
    # decisions-admin-v1 (Drasah 25/11) : la FILE des litiges se voit
    # AU cockpit — le badge dit combien attendent un arbitrage avant
    # même d'ouvrir le tiroir (les DEUX routes, auto et contradictoire).
    disputes_pending = 0
    try:
        _stack = wiring()
        if _stack is not None:
            disputes_pending = len(await _stack.attacks.pending_disputes())
    except Exception:  # a read, never a crash
        logger.warning("kingdom: the disputes count read failed", exc_info=True)
    regie_row.add_item(
        KingdomSettingsNavButton(
            "decisions", str(strings.get("settings_nav_decisions_button") or "⚖️"),
            disputes_pending,
        ).item
    )
    atelier_row: Any = discord.ui.ActionRow()
    atelier_row.add_item(
        KingdomSettingsNavButton("atelier", str(strings["settings_nav_atelier_button"])).item
    )
    # delta-lab-v1 (Drasah 28/11) : le 🌱 Delta — À DROITE du bouton
    # Serveur, et SEULEMENT en bêta (« delta ne doit pas être disponible
    # en version classique ») : le rendu gomme le bouton hors bêta, le
    # clic d'un vieux message re-vérifie et refuse (jamais muet).
    try:
        from .delta import delta_visible

        if await delta_visible():
            atelier_row.add_item(
                KingdomSettingsNavButton(
                    "delta", str(strings.get("settings_nav_delta_button") or "🌱 Delta")
                ).item
            )
    except Exception:  # noqa: BLE001 — a read, never a crash
        logger.warning("kingdom: the delta nav visibility read failed", exc_info=True)

    # cockpit-lisible-v1 (Drasah 21/11) : une zone = UN titre + UNE
    # ligne qui dit à quoi ça sert (données, clé manquante = pas de
    # ligne — la leçon console-crash-v1 reste : .get, jamais [])
    def _zone_hint(key: str) -> discord.ui.Item[discord.ui.LayoutView]:
        return discord.ui.TextDisplay(str(strings.get(key) or ""))

    items: list[discord.ui.Item[discord.ui.LayoutView]] = [
        discord.ui.TextDisplay(f"# {strings['settings_title']}"),
        # parametres-restore-v1 (Drasah 20/11): the panel wears its
        # original section header under the title.
        discord.ui.TextDisplay(f"## {strings['settings_section']}"),
        discord.ui.Separator(),
        discord.ui.TextDisplay("\n".join(status_lines)),
        discord.ui.Separator(),
        discord.ui.TextDisplay(f"## {strings['settings_zone_cycle_label']}"),
        _zone_hint("settings_zone_cycle_hint"),
        # console-crash-v1 (Drasah 21/11): a missing hint key ONCE
        # emptied the whole console salon — the render crashed, the
        # refresh marked the live pin "unreadable — recreating", and
        # the superseded cleanup DELETED it before the recreate died
        # on the same crash. The cycle hint is DATA (#369): a missing
        # key degrades to a known-good line, never to an empty salon.
        discord.ui.TextDisplay(str(
            strings.get(f"settings_cycle_{phase}_hint")
            or strings.get("settings_cycle_running_hint")
            or strings.get("settings_cycle_off_hint")
            or ""
        )),
        cycle_row,
        # depart-fourche-v1: no mutex hint anymore — the departures are
        # exclusive with a RUNNING season by their own guards, never
        # with the beta state.
        discord.ui.Separator(),
        discord.ui.TextDisplay(f"## {strings['settings_zone_regie_label']}"),
        _zone_hint("settings_zone_regie_hint"),
        regie_row,
        discord.ui.Separator(),
        discord.ui.TextDisplay(f"## {strings['settings_zone_atelier_label']}"),
        _zone_hint("settings_zone_atelier_hint"),
        atelier_row,
    ]
    container = discord.ui.Container(*items, accent_colour=_ADMIN_COLOUR)
    return surface(CONSOLE_VIEW_KEY, container)


async def _panel_guard(interaction: discord.Interaction) -> bool:
    """Guard the panel behind the platform admin check (live, never assumed)."""
    from botforge.discord.guards import require_admin

    admins = tuple(
        getattr(getattr(interaction.client, "status_service", None), "bot_admins", ())
        or ()
    )
    return await require_admin(
        interaction,
        admins,
        getattr(interaction.client, "roles_service", None),
        denied_message=str(strings_of(interaction)["settings_denied"]),
    )


def _confirm_card(strings: dict[str, str], action: str) -> discord.ui.LayoutView:
    """Build the inline confirm card of a destructive op (one ephemeral window).

    The yes/no buttons carry their OWN custom-id namespace
    (``kingdom:confirm:<action>:<choice>``) — never the settings actions'
    ``kingdom:settings:`` template: discord.py 2.7 dispatches a click to
    every registered dynamic template that fullmatches the id AND to the
    message's stored view, so a colliding id fires the handler twice (the
    second response dies with 40060 "already acknowledged").
    """
    yes: discord.ui.Button[Any] = discord.ui.Button(
        label=str(strings[f"settings_{action}_confirm_button"])[:80],
        custom_id=f"kingdom:confirm:{action}:yes",
        style=discord.ButtonStyle.danger,
    )
    no: discord.ui.Button[Any] = discord.ui.Button(
        label=str(strings[f"settings_{action}_cancel_button"])[:80],
        custom_id=f"kingdom:confirm:{action}:no",
        style=discord.ButtonStyle.secondary,
    )

    async def on_yes(target: discord.Interaction) -> None:
        if not target.response.is_done():
            await target.response.defer(ephemeral=True)
        before = live_unique_window(target)
        note = await _run_provisioning(target, action)
        await _safe_followup(target, note)
        # autoclose: the card retires, the note stays alone
        await close_window_if_unmoved(target, before)

    async def on_no(target: discord.Interaction) -> None:
        before = live_unique_window(target)
        await _safe_send(target, strings["settings_cancelled"])
        await close_window_if_unmoved(target, before)

    yes.callback = on_yes
    no.callback = on_no
    container: discord.ui.Container[discord.ui.LayoutView] = discord.ui.Container(
        discord.ui.TextDisplay(
            f"**{strings[f'settings_{action}_confirm_title']}**\n"
            f"{strings[f'settings_{action}_confirm_hint']}"
        ),
        accent_colour=discord.Colour(0xED4245),
    )
    row: discord.ui.ActionRow[discord.ui.LayoutView] = discord.ui.ActionRow()
    row.add_item(yes)
    row.add_item(no)
    container.add_item(row)
    return surface("panel:mod:kingdom:admin:console:confirm", container)


async def _run_provisioning(interaction: discord.Interaction, action: str) -> str:
    """Deploy / resync / reset the mod's salons through the catalog seams."""
    strings = strings_of(interaction)
    bot = interaction.client
    guild_id = str(interaction.guild_id or "")
    try:
        from botforge.discord.mods_forum import (
            delete_mod_scope,
            provision_mod_channels,
            provision_mod_roles,
        )
        from botforge.discord.scope_pins import ensure_mod_pins

        from .time_machine import run_mod_pin_refresh_pass

        deleted = 0
        swept_realms = 0
        if action == "reset":
            deleted = await delete_mod_scope(bot, guild_id, _MOD)
            # reset-convergence (Drasah 22/11) — le reset SDK ne touche
            # QUE les salons déclarés du mod : les catégories de royaumes
            # (hors scope, portées par l'habitat) vivaient leurs doublons
            # sans que rien ne les balaye jamais. La passe sweep ci-dessous
            # (realms.py) converge chaque famille : adoption + dédoublonnage
            # des salons déclarés + ordre + dormancy — best-effort, jamais
            # bloquant pour la reconstruction des salons du mod.
            from .realms import sweep_realm_structures

            try:
                swept_realms = await sweep_realm_structures(bot)
            except Exception:  # noqa: BLE001 — le reset ne rate jamais pour un sweep
                logger.warning("kingdom: the reset's realm sweep failed", exc_info=True)
                swept_realms = 0
        if swept_realms:
            logger.info("kingdom: the reset swept %d realm families", swept_realms)
        roles = await provision_mod_roles(bot, guild_id, _MOD)
        channels = (
            await provision_mod_channels(bot, guild_id, _MOD)
            if action in {"deploy", "reset"}
            else 0
        )
        pins = await ensure_mod_pins(bot, guild_id, _MOD)
        # reset-repins-v1 (Drasah 20/11): the reset re-lands the MOD's
        # pins too, not only the SDK menus — before this, the salons
        # came back EMPTY and the pins waited on the 5-min refresher
        # (« la catégorie admin est vide, rien n'a été remis »).
        # The pass is idempotent (fingerprint guard), so deploy and
        # sync simply heal early.
        pins += await run_mod_pin_refresh_pass(bot)
        # pins-diag-wired (Drasah 20/11): the diagnostic names, in plain
        # French, the failing step of every pinned surface — the admin
        # reads a diagnosis, never a silent empty salon again.
        from .pins_diag import admin_pin_lines

        diag = await admin_pin_lines(bot, guild_id)
    except Exception as exc:  # the panel reports, never raises
        logger.warning("kingdom: settings %s failed", action, exc_info=True)
        return str(strings["settings_error"]).format(str(exc)[:150])
    # the diagnostic rides every provisioning answer (pins-diag-wired)
    diag_block = "\n".join(diag) if diag else ""
    if action == "deploy":
        note = str(strings["settings_deploy_done"]).format(
            channels=channels, roles=roles, pins=pins
        )
    elif action == "sync":
        note = str(strings["settings_sync_done"]).format(pins=pins)
    else:
        note = str(strings["settings_reset_done"]).format(channels=deleted)
    if diag_block:
        note = f"{note}\n{diag_block}"
    return note


class SettingsActionButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:settings:(?P<action>[a-z0-9-]+)",
):
    """One restart-proof admin action of the 🛠️ console."""

    def __init__(
        self, action: str, label: str, style: discord.ButtonStyle | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id=f"kingdom:settings:{action}"[:100],
                style=style or discord.ButtonStyle.secondary,
                disabled=disabled,
            )
        )
        self.action = action

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> SettingsActionButton:
        """Rebuild the button from the wire (label from the live locale)."""
        strings = strings_of(interaction)
        action = match["action"]
        styles: dict[str, discord.ButtonStyle] = {
            action: style for action, _key, style in _SETTINGS_ACTIONS
        }
        style = styles.get(action, discord.ButtonStyle.secondary)
        label = strings.get(f"settings_{action}_button", "⚙️")
        if action == "start":
            label = await _start_button_label(
                interaction.client, str(interaction.guild_id or ""), strings
            )
        return cls(action, str(label), style)

    async def callback(self, interaction: discord.Interaction) -> None:
        """Run the chosen admin action (guarded, ephemeral, best-effort)."""
        strings = strings_of(interaction)
        if self.action not in _ALL_ACTIONS:
            await _safe_send(interaction, strings["settings_denied"])
            return
        if not await _panel_guard(interaction):
            return
        # affaire 48 (Drasah 27/11) : le bouton suit l'état du monde —
        # une saison QUI COURT ouvre la carte « le verdict tombe » ;
        # une saison DÉJÀ TERMINÉE (phase ended, monde figé) ouvre la
        # carte de CLÔTURE (le même geste que le bouton de l'annonce) ;
        # sans saison vivante, l'id périmé est refusé.
        if self.action == "end-season":
            phase = await _season_phase()
            if phase == "ended":
                await open_unique_ephemeral(
                    interaction, view=_cycle_confirm_card(strings, "close-season")
                )
                return
            if phase != "started":
                await _safe_send(interaction, str(strings["settings_end_season_not_running"]))
                return
        if self.action in _CONFIRM_ACTIONS:
            await open_unique_ephemeral(
                interaction, view=_confirm_card(strings, self.action)
            )
            return
        if self.action in _CYCLE_CONFIRM_ACTIONS:
            await open_unique_ephemeral(
                interaction, view=_cycle_confirm_card(strings, self.action)
            )
            return
        # settings-window-autoclose (Drasah 21/11): a direct action that
        # produced its note from inside a window RETIRES the window —
        # the note stays alone on screen (« sinon, ça me pollue trop »).
        before = live_unique_window(interaction)
        await _SETTINGS_HANDLERS[self.action](interaction, strings)
        await close_window_if_unmoved(interaction, before)


# ---------------------------------------------------------------------------
# The season actions (§7 contract only — never the mod's internals)
# ---------------------------------------------------------------------------


def _needs_stack(strings: dict[str, str]) -> tuple[Any | None, str | None]:
    """Resolve the service stack, or the refusal note when it's absent."""
    stack = wiring()
    if stack is None or getattr(stack, "kingdoms", None) is None:
        return None, strings["settings_no_service"]
    return stack, None


async def _start_season(interaction: discord.Interaction, strings: dict[str, str]) -> None:
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    # sas-v2 (Drasah 5/12) : la classique REFUSE SOUS 2 ROYAUMES dans
    # le sas (admis + en attente) — « une classique, c'est de la
    # géopolitique : personne à 1, aucun intérêt », pas de bouton
    # « quand même » côté classique. LE REMÈDE est dans la note :
    # ouvrir le sas pour que les royaumes s'y inscrivent, ou injecter.
    from .regie import SAS_FLOORS

    # formats-saison-v1 (Drasah 30/11): le plancher du sas lit le
    # FORMAT de la saison lancée (le doc saison est la vérité — le
    # levier ne compte plus une fois la saison partie). Un doc legacy
    # sans format est « classic », le comportement d'avant ce patch.
    season_format = "classic"
    try:
        live = await stack.kingdoms.current_season()
        if live is not None:
            season_format = str(getattr(live, "format", "classic") or "classic")
    except Exception:  # noqa: BLE001 — an unreadable season routes classic
        logger.warning("kingdom: the departure's format read failed", exc_info=True)
    floor = int(SAS_FLOORS.get(season_format, SAS_FLOORS["classic"]))
    pending, admitted = await _sas_roster_counts(stack)
    if pending + admitted < floor:
        await open_unique_ephemeral(
            interaction,
            content=str(strings["settings_start_floor_classic"]).format(
                count=pending + admitted, floor=floor
            ),
        )
        return
    # sas-v2 : le départ CONSOMME la salle d'attente — toute personne
    # dans le sas part en saison, avec sa draft starter
    consumed = await _consume_sas(interaction, stack, strings)
    if consumed:
        logger.info("kingdom: the classic departure took %d sas realm(s)", consumed)
    # depart-fourche-v1 (Drasah 22/11): the CLASSIC departure owns its
    # own format — a beta armed on the season (an older fork launch)
    # is disarmed NOW (the season rides at its normal pace), and the
    # parcours flag lowers with it (best-effort, the departure stands).
    try:
        season = await stack.kingdoms.current_season()
        if season is not None and bool(getattr(season, "beta_name", None)):
            events = getattr(stack, "events", None)
            if events is not None and hasattr(events, "deactivate_beta"):
                await events.deactivate_beta()
                logger.info("kingdom: the classic departure disarmed a leftover beta type")
    except Exception:  # noqa: BLE001 — a disarm failure never blocks the start
        logger.warning("kingdom: the classic departure disarm failed", exc_info=True)
    try:
        if await _lower_beta_flag(interaction):
            logger.info("kingdom: the classic departure lowered a lingering beta flag")
    except Exception:  # noqa: BLE001 — the flag is best-effort, the start stands
        logger.warning("kingdom: the classic departure flag lowering failed", exc_info=True)
    try:
        await stack.kingdoms.start_season()
        note = str(strings["settings_start_season_done"])
    except Exception as exc:  # the panel reports, never raises
        logger.warning("kingdom: start_season failed", exc_info=True)
        note = service_failure_note(strings, "settings_start_season_failed", exc)
    else:
        from .admin_logs import log_admin_action_on_interaction

        await log_admin_action_on_interaction(interaction, "season", note)
        # console-etats-regie-v1 (Drasah 21/11) : « de base, oui, le sas
        # se ferme » — le départ de la saison ferme le sas LUI-MÊME (le
        # casting part avec les royaumes validés). Les retardataires
        # passent par la régie (ré-ouverture ponctuelle) ou le geste
        # « Ajouter un royaume » (injection directe).
        from .regie import set_switch

        if not await set_switch(
            interaction.client, str(interaction.guild_id or ""), "season_entry_open", False
        ):
            logger.warning("kingdom: the departure's sas close could not be stored")
        # live-pin-v1: the cockpit's sas line flips with the departure
        await refresh_live_pins_after(interaction)
        # realm-content-v1 (Drasah 21/11) : au DÉPART, les fiches
        # réelles remplacent les états d'attente — chaque royaume
        # engagé reçoit la passe (best-effort, jamais bloquante).
        # territory-reveal-v1 (Drasah 23/11) : la passe emmène le
        # TIRAGE initial des territoires (avant le rendu) et la fiche
        # Gaïa — le départ référence complet, un seul seam.
        try:
            from .realm_content import feed_season_surfaces

            touched = await feed_season_surfaces(interaction.client)
            logger.info("kingdom: season departure fed %d realm salons", touched)
        except Exception:  # noqa: BLE001
            logger.warning("kingdom: season departure content pass failed", exc_info=True)
        # geopolitique-frontieres-v1 (Drasah 03/12) : le cartouche de
        # lancement — la frontière de saison ouvre le Géopolitique
        # (classique ici, bêta au départ bêta). Best-effort, jamais
        # bloquant ; le doc saison porte le format.
        try:
            from .phases import announce_season_start

            season = await stack.kingdoms.current_season()
            if season is not None:
                await announce_season_start(interaction.client, season)
        except Exception:  # noqa: BLE001 — le cartouche ne casse pas le départ
            logger.warning(
                "kingdom: the classic departure's cartouche failed", exc_info=True
            )
    await open_unique_ephemeral(interaction, note)


async def _false_start(interaction: discord.Interaction, strings: dict[str, str]) -> None:
    """🚫 Faux départ — rebasculer dans l'état d'ORIGINE (Drasah 21/11).

    « ça rebascule dans l'état d'origine : saison ouverte (préparation),
    sas ouvert, et les royaumes DOIVENT REDEMANDER leur inscription » —
    par sécurité le royaume reconfirme lui-même (le chemin normal
    dormant → sas → validation), jamais un état hybride : le moteur
    revient en setup (le seam ``set_phase`` — les royaumes moteurs
    restent), chaque royaume ENGAGÉ est libéré (dormant, engagement et
    demande remis à zéro), le sas s'ouvre.
    """
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    released = 0
    try:
        season = await stack.kingdoms.current_season()
        if season is None:
            await open_unique_ephemeral(interaction, str(strings["settings_false_start_no_season"]))
            return
        # faux-depart-coherence-v1 (Drasah 03/12) : le verdict tombé
        # (phase ended) est IRREVERSIBLE — un faux départ ici
        # ressusciterait la saison en contournant l'archive et le
        # Panthéon (aucune cérémonie, aucun reset). Le refus est la
        # seule porte cohérente : clôturer, ou laisser vivre.
        if str(getattr(season, "phase", "")) == "ended":
            await open_unique_ephemeral(interaction, 
                str(strings["settings_false_start_after_verdict"]))
            return
        await stack.kingdoms.set_phase("setup")
        realms_service = getattr(stack, "realms", None)
        if realms_service is not None:
            for realm in await realms_service.realms():
                if getattr(realm, "engagement", None):
                    await realms_service.release_engagement(str(realm.id))
                    released += 1
        note = str(strings["settings_false_start_done"]).format(released=released)
    except Exception as exc:  # the panel reports, never raises
        logger.warning("kingdom: false start failed", exc_info=True)
        note = service_failure_note(strings, "settings_false_start_failed", exc)
    else:
        from .admin_logs import log_admin_action_on_interaction

        await log_admin_action_on_interaction(interaction, "season", note)
        # le sas se RÉ-OUVRE au faux départ (l'état d'origine)
        from .regie import set_switch

        if not await set_switch(
            interaction.client, str(interaction.guild_id or ""), "season_entry_open", True
        ):
            logger.warning("kingdom: the false start's sas reopen could not be stored")
        # faux-depart-coherence-v1 (Drasah 03/12) : le tirage du départ
        # avorté NE SURVIT PAS — le monde revient à l'état d'origine.
        # Sans ça, le second départ sautait le tirage initial
        # (« territories exist ») avec un peuplement qui ne collait
        # plus aux royaumes qui redemandent leur inscription. Best-effort,
        # jamais bloquant.
        try:
            territories_service = getattr(stack, "territories", None)
            if territories_service is not None and hasattr(
                territories_service, "wipe_territories"
            ):
                wiped = await territories_service.wipe_territories()
                if wiped:
                    logger.info(
                        "kingdom: the false start wiped %d drawn territorie(s)", wiped
                    )
        except Exception:  # noqa: BLE001 — le retour ne rate jamais pour un tirage
            logger.warning(
                "kingdom: the false-start territory wipe failed", exc_info=True
            )
        # faux-depart-orphan-kingdoms-v1 (Drasah 03/12) : les FICHES
        # KINGDOM du départ avorté sont des ORPHELINS — au re-départ,
        # le royaume qui redemande collisionnait sur son nom (« a
        # kingdom with this name already exists ») et restait à quai
        # pendant que les autres partaient. Le monde revient à
        # l'ORIGINE : chaque kingdom joueur se DISSOUT (le seam
        # complet : seigneurs, territoires, technos, attaques), Gaïa
        # et Nilrem sont éternels. L'habitat Discord n'est JAMAIS
        # touché — les salons du royaume survivent au faux départ.
        # Best-effort, jamais bloquant.
        try:
            kingdoms_service = stack.kingdoms
            if hasattr(kingdoms_service, "dissolve_departure_kingdoms"):
                report = await kingdoms_service.dissolve_departure_kingdoms()
                logger.info(
                    "kingdom: the false start dissolved the aborted departure (%s)",
                    report,
                )
        except Exception:  # noqa: BLE001 — le retour ne rate jamais pour une dissolution
            logger.warning(
                "kingdom: the false-start kingdom dissolution failed", exc_info=True
            )
        # faux-depart-coherence-v2 (Drasah 03/12) : l'ÉTAT VÉCU du run
        # avorté ne survit pas non plus — compteur de cycles, âge,
        # horloge, cartes éjectées, fenêtre Lord's Day forcée, mains
        # draftées, points de mariage, budgets dépensés : tout revient
        # à l'ORIGIN via le seam moteur (jamais de compteur ad hoc, la
        # garde anti-verdict lit enfin un compteur propre). Best-effort,
        # jamais bloquant.
        try:
            kingdoms_service = stack.kingdoms
            if hasattr(kingdoms_service, "reset_season_run"):
                report = await kingdoms_service.reset_season_run()
                logger.info("kingdom: the false start reset the lived state (%s)", report)
        except Exception:  # noqa: BLE001 — le retour ne rate jamais pour un reset
            logger.warning(
                "kingdom: the false-start lived-state reset failed", exc_info=True
            )
        # et le Géopolitique redevient véridique : la carte grise
        # « Départ annulé » répond au cartouche de lancement (même
        # gabarit, jamais de salon menteur).
        try:
            from .phases import announce_false_start

            await announce_false_start(interaction.client)
        except Exception:  # noqa: BLE001 — la carte ne casse jamais le retour
            logger.warning(
                "kingdom: the false-start announcement failed", exc_info=True
            )
        # live-pin-v1: the cockpit reflects the false start at once
        await refresh_live_pins_after(interaction)
    await open_unique_ephemeral(interaction, note)


async def _drain_sas(stack: Any, bot: Any, locale: str, dm_key: str) -> int:
    """sas-cycle-v1 (Drasah 21/11) : fermer le SAS VIDE la salle d'attente.

    « On vide le sas — les royaumes qui ont demandé sont prévenus en
    MP automatiquement ; pas de motif, la fermeture EST l'information. »
    Chaque demande d'entrée est retirée et le Roi reçoit la note neutre
    (best-effort TOTAL via le seam DM : un Roi aux MP fermés ne câble
    jamais la fermeture). Le même moteur sert la fermeture MANUELLE du
    tiroir 🎚️ et « 🏁 Terminer la saison » (le texte change, pas la
    mécanique) — le SAS est la volonté de l'admin, jamais un état qui
    traîne (annonce-ready : une note paramétrable, zéro send ad hoc).
    """
    service = getattr(stack, "realms", None)
    if service is None:
        return 0
    from .common import dm_user_safe, mod_catalog

    try:
        strings = dict(mod_catalog().section("kingdom.settings", locale))
    except Exception:  # noqa: BLE001 — unreadable catalog = the fr default
        strings = {}
    dm_text = str(strings.get(dm_key, str(dm_key)))
    try:
        realms = await service.realms()
    except Exception:  # noqa: BLE001 — an unreadable room stays, loudly
        logger.warning("kingdom: the sas drain read failed", exc_info=True)
        return 0
    drained = 0
    for realm in realms:
        if not getattr(realm, "join_request", None):
            continue
        try:
            await service.clear_join_request(str(realm.id))
        except Exception:  # noqa: BLE001 — one realm never stops the sweep
            logger.warning("kingdom: sas drain failed (%s)", realm.id, exc_info=True)
            continue
        drained += 1
        await dm_user_safe(bot, str(realm.king_id), dm_text)
    if drained:
        logger.info("kingdom: the sas drained %d waiting realm(s)", drained)
    return drained


async def _finish_season(interaction: discord.Interaction, strings: dict[str, str]) -> None:
    """⏸️ Faire tomber le verdict NOW (affaire 48, l'étape 1 de la fin).

    Le bouton rouge d'une saison QUI COURT ne wipe PLUS rien : il fait
    tomber le verdict (annulations, comptes, podium, ShowMatch selon
    l'égalité), le monde se FIGE (phase ``ended``), et chaque
    Géopolitique porte l'annonce avec le bouton admin de CLÔTURE —
    la fin n'est jamais brutale : rien n'est effacé tant que l'admin
    n'a pas cliqué (fin-de-saison-unifiee-v1, Drasah 27/11).
    """
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    if not await _season_live(stack):
        await open_unique_ephemeral(interaction, 
            str(strings["settings_end_season_not_running"]))
        return
    # faux-depart-coherence-v1 (Drasah 03/12) : un verdict prématuré
    # sur une saison qui n'a JAMAIS tourné (aucun cycle vécu,
    # current_cycle = le compteur de cycles COMPLÉTÉS du doc saison)
    # laisserait un podium fantôme au Panthéon — une saison morte-née.
    # Refus net : la main libre reste au faux départ, le seul « undo »
    # d'un départ (données, pas codé en dur).
    try:
        season = await stack.kingdoms.current_season()
        lived = int(getattr(season, "current_cycle", 0) or 0) if season is not None else 0
    except Exception:  # noqa: BLE001 — une lecture illisible laisse la main
        logger.warning("kingdom: the lived-cycles read failed", exc_info=True)
        lived = 1
    if lived < 1:
        await open_unique_ephemeral(interaction, 
            str(strings["settings_finish_refused_zero_cycle"]))
        return
    try:
        report = dict(await stack.events.end_season())
    except Exception:  # noqa: BLE001 — la cérémonie ne crash jamais la console
        logger.warning("kingdom: the premature season end failed", exc_info=True)
        await open_unique_ephemeral(interaction, 
            str(strings["settings_failed"]))
        return
    # l'annonce + le bouton de clôture partent dans CHAQUE Géopolitique
    try:
        from .phases import announce_season_end

        await announce_season_end(interaction.client, report, cause="admin")
    except Exception:  # noqa: BLE001 — l'annonce ne défait pas le verdict
        logger.warning("kingdom: the end announcement failed", exc_info=True)
    cancelled = int(report.get("cancelled_attacks", 0) or 0)
    if report.get("showmatch") and not report.get("winner_name"):
        note = str(strings["settings_finish_showmatch"]).format(cancelled)
    else:
        note = str(strings["settings_finish_done"]).format(
            cancelled, str(report.get("winner_name") or "?")
        )
    await refresh_live_pins_after(interaction)
    await open_unique_ephemeral(interaction, note)


def _access_reset_report_text(strings: dict[str, str], report: Any) -> str:
    """Render the shared reset report through the declared note template."""
    text = str(strings["settings_access_reset_metrics"]).format(
        members=int(getattr(report, "member_count", 0) or 0),
        roles=int(getattr(report, "removed_role_count", 0) or 0),
        overwrites=int(getattr(report, "overwrite_clears", 0) or 0),
        channels=int(getattr(report, "channel_deletions", 0) or 0),
        errors=len(getattr(report, "errors", []) or []),
    )
    details = [*(getattr(report, "errors", []) or []), *(getattr(report, "warnings", []) or [])]
    if details:
        text += "\n" + str(strings["settings_access_reset_details"]).format(
            details="\n".join(f"- {item}" for item in details[:6])
        )
    return text[:1800]


async def _end_season(interaction: discord.Interaction, strings: dict[str, str]) -> None:
    """🏁 Terminer la saison — fermer la boucle de test proprement.

    fin-saison-v1 (Drasah 21/11) : « je ne peux plus rien refaire,
    Blanc est en saison et je n'ai aucun bouton pour terminer ». Le
    moteur sait déjà faire (l'archive + le rembobinage du §3.3) ; ce
    geste les enchaîne : les royaumes repartent DORMANT (habitat
    rendormi, hub basculé), la donnée moteur est archivée puis
    essuyée, la console repasse à l'état vierge. Le Palmarès complet
    reste couvert par la file (fin de saison « pour de vrai »).
    """
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    try:
        season = await stack.kingdoms.current_season()
        # levier-bêta-v1 (Check 140, Drasah 22/11) : « le MÊME bouton
        # finit une bêta et une classique » — une saison bêta qui
        # s'est terminée TOUTE SEULE (le slot end → verdict, phase
        # « ended ») reste TERMINABLE par la main (reset, boucle
        # arrêtée) ; avant, l'admin n'avait plus AUCUN geste après le
        # verdict automatique.
        if season is None or str(getattr(season, "phase", "")) not in (
            "started",
            "ended",
        ):
            await open_unique_ephemeral(interaction, 
                str(strings["settings_end_season_not_running"]))
            return
        from .apply_flow import _guild_locale

        locale = await _guild_locale(str(interaction.guild_id or ""))
        guild = getattr(interaction, "guild", None)
        realms_service = getattr(stack, "realms", None)
        released = 0
        fed = 0
        if guild is not None and realms_service is not None:
            from .realms import deploy_realm_hub, ensure_realm_structure

            for realm in await realms_service.realms():
                if not getattr(realm, "engagement", None):
                    continue
                # l'habitat se rendort AVANT le rembobinage moteur (la
                # coquille est pérenne, seule sa saison part) — best-effort
                try:
                    ids = await ensure_realm_structure(guild, realm, dormant=True)
                    hub_message = await deploy_realm_hub(guild, realm, locale=locale)
                    if hub_message:
                        ids["hub_message"] = hub_message
                    # antipollution-salons-v1 (Drasah 03/12) : les
                    # salons du royaume repartent sur une page blanche
                    # (discussions + hub, le pin du hub préservé) — la
                    # trace vit dans les archives, jamais dans les
                    # messages. Best-effort, jamais bloquant.
                    try:
                        from .realms import purge_realm_season_messages

                        await purge_realm_season_messages(
                            guild, ids, keep_id=str(ids.get("hub_message", "") or "")
                        )
                    except Exception:  # noqa: BLE001 — la purge ne casse jamais le sommeil
                        logger.warning(
                            "kingdom: realm salon purge failed (%s)", realm.id, exc_info=True
                        )
                    if ids:
                        await realms_service.save_habitat(str(realm.id), ids)
                except Exception:  # noqa: BLE001 — le sommeil d'un royaume n'arrête jamais la fin
                    logger.warning(
                        "kingdom: realm habitat sleep failed (%s)", realm.id, exc_info=True
                    )
                # fin-saison-attente-v1 (Drasah 24/11) : les fiches
                # Territoire/Alliances RETOURNENT À L'ATTENTE — le
                # miroir exact du départ (feed_season_surfaces au
                # départ ; la passe d'attente à la fin). AVANT la
                # libération et le reset : APRÈS, plus aucun royaume
                # engagé, aucune passe existante ne repasserait JAMAIS
                # sur ces salons — la saison morte y restait pour
                # toujours. L'upsert marqué édite l'existant en place,
                # jamais de double message. Best-effort par royaume.
                try:
                    from .common import kingdom_by_id
                    from .realm_content import deploy_realm_content

                    kingdom = await kingdom_by_id(
                        getattr(stack, "kingdoms", None),
                        (getattr(realm, "engagement", None) or {}).get("kingdom_id", ""),
                    )
                    if kingdom is not None:
                        await deploy_realm_content(
                            guild, realm, kingdom, locale, pending=True
                        )
                        fed += 1
                except Exception:  # la fin ne rate jamais pour une fiche
                    logger.warning(
                        "kingdom: realm sheets pending reset failed (%s)",
                        realm.id,
                        exc_info=True,
                    )
                await realms_service.release_engagement(str(realm.id))
                released += 1
        # le rembobinage moteur EN DERNIER : archive puis essuie la
        # saison (royaumes, seigneurs, attaques — le §3.3 du contrat)
        await stack.kingdoms.reset()
        if fed:
            logger.info(
                "kingdom: the end of season reset %d realm sheet(s) to standby", fed
            )
        # geopolitique-frontieres-v1 (Drasah 03/12) : la clôture vide le
        # Géopolitique — la trace de la saison vit dans les ARCHIVES en
        # base (écrites au rembobinage), jamais dans les messages
        # Discord ; la saison suivante ouvre sur une page blanche (son
        # cartouche de lancement l'ancre). Best-effort, borné, jamais
        # bloquant — la purge APRÈS le reset (le verdict et le bouton
        # restent lisibles jusqu'au bout).
        try:
            from .phases import purge_geopolitics_safe

            purged = await purge_geopolitics_safe(guild)
            if purged:
                logger.info(
                    "kingdom: the close emptied %d geopolitique message(s)", purged
                )
        except Exception:  # noqa: BLE001 — la purge ne casse jamais la fin
            logger.warning(
                "kingdom: the end-of-season geopolitique purge failed", exc_info=True
            )
        note = str(strings["settings_end_season_done"]).format(released=released)
        # depart-fourche-v1 : une saison qui finit baisse le drapeau
        # parcours — la bêta est finie, le parcours redevient normal
        # (la boucle bêta, si elle vient, le relèvera elle-même).
        try:
            if await _lower_beta_flag(interaction):
                logger.info("kingdom: the end of season lowered the beta flag")
        except Exception:  # noqa: BLE001 — la fin ne rate jamais pour un drapeau
            logger.warning("kingdom: the end-of-season flag lowering failed", exc_info=True)
        # parcours-etat-v1 (Drasah 24/11) : LA réinitialisation du
        # parcours — une saison finie en bêta EFFECTIVE (drapeau ci-
        # dessus, ou compte-requis encore OUVERT par le levier) repart
        # NORMAL : registration_required RÉARMÉ. Le pin lit la même
        # définition que le levier depuis ce patch.
        try:
            from .regie import read_regie, set_switch

            _gid = str(interaction.guild_id or "")
            _account_off = not bool(
                (await read_regie(interaction.client, _gid)).get(
                    "registration_required", True
                )
            )
            if _account_off:
                # le levier disait bêta (compte ouvert) : la fin le
                # réarme — l'orphelin du levier ne survit plus
                await set_switch(
                    interaction.client, _gid, "registration_required", True
                )
                logger.info(
                    "kingdom: the end of season re-armed the account requirement"
                )
        except Exception:  # noqa: BLE001 — la fin ne rate jamais pour la régie
            logger.warning(
                "kingdom: the end-of-season parcours reset failed", exc_info=True
            )
        # affaire 48 : la clôture ARCHIVE puis actualise le PANTHÉON —
        # le podium de la saison qui vient de finir devient le gros bloc
        # de la vitrine, la ligne dormante au-dessus (le témoin visuel
        # que la boucle est refermée). Best-effort, jamais bloquant.
        try:
            from .pantheon import ensure_pantheon_pin

            for guild in list(getattr(interaction.client, "guilds", []) or []):
                await ensure_pantheon_pin(interaction.client, str(getattr(guild, "id", "")))
        except Exception:  # noqa: BLE001 — la vitrine ne casse pas la fin
            logger.warning("kingdom: the pantheon refresh at close failed", exc_info=True)
        # sas-cycle-v1 (Drasah 21/11) : la fin de saison FERME le sas —
        # le seul geste AUTOMATIQUE du cycle (la réouverture restera
        # manuelle) — et vidange la salle d'attente avec le MP de
        # prévention aux Rois (best-effort, jamais bloquant).
        try:
            from .regie import set_switch

            await set_switch(
                interaction.client,
                str(interaction.guild_id or ""),
                "season_entry_open",
                False,
            )
            await _drain_sas(
                stack, interaction.client, locale, "settings_sas_drain_season_dm"
            )
        except Exception:  # noqa: BLE001 — la fin ne rate jamais pour un MP
            logger.warning("kingdom: the end-of-season sas close failed", exc_info=True)
    except Exception as exc:  # the panel reports, never raises
        logger.warning("kingdom: end season failed", exc_info=True)
        note = service_failure_note(strings, "settings_failed", exc)
    else:
        # live-pin-v1: le cockpit repasse à l'état vierge à l'instant
        await refresh_live_pins_after(interaction)
    await open_unique_ephemeral(interaction, note)


def _cycle_confirm_card(strings: dict[str, str], action: str) -> discord.ui.LayoutView:
    """The cycle's confirm card (les départs de la saison, le faux départ).

    Same one-window rule as the provisioning card; the ids live in
    ``kingdom:cycle-confirm:`` — their OWN namespace, never the
    settings table's (the double-click lesson of the first card).
    """
    yes_label = (
        strings["settings_start_confirm_button"]
        if action == "start"
        else strings["settings_false_start_confirm_button"]
        if action == "false-start"
        else strings["settings_close_confirm_button"]
        if action == "close-season"
        else strings["settings_end_season_confirm_button"]
    )
    yes: discord.ui.Button[Any] = discord.ui.Button(
        label=str(yes_label)[:80],
        custom_id=f"kingdom:cycle-confirm:{action}:yes",
        style=discord.ButtonStyle.danger,
    )
    no: discord.ui.Button[Any] = discord.ui.Button(
        label=str(strings["settings_cycle_cancel_button"])[:80],
        custom_id=f"kingdom:cycle-confirm:{action}:no",
        style=discord.ButtonStyle.secondary,
    )

    async def on_yes(target: discord.Interaction) -> None:
        if not target.response.is_done():
            await target.response.defer(ephemeral=True)
        before = live_unique_window(target)
        await _CYCLE_CONFIRM_HANDLERS[action](target, strings_of(target))
        # autoclose: the confirm card retires with its verdict
        await close_window_if_unmoved(target, before)

    async def on_no(target: discord.Interaction) -> None:
        before = live_unique_window(target)
        await _safe_send(target, strings["settings_cancelled"])
        await close_window_if_unmoved(target, before)

    yes.callback = on_yes
    no.callback = on_no
    key = (
        "settings_start_confirm" if action == "start"
        else "settings_false_start_confirm" if action == "false-start"
        else "settings_close_confirm" if action == "close-season"
        else "settings_end_season_confirm"
    )
    container: discord.ui.Container[discord.ui.LayoutView] = discord.ui.Container(
        discord.ui.TextDisplay(
            f"**{strings[f'{key}_title']}**\n{strings[f'{key}_hint']}"
        ),
        accent_colour=discord.Colour(0xED4245),
    )
    row: discord.ui.ActionRow[discord.ui.LayoutView] = discord.ui.ActionRow()
    row.add_item(yes)
    row.add_item(no)
    container.add_item(row)
    surface_key = (
        "panel:mod:kingdom:cycle:confirm-start"
        if action == "start"
        else "panel:mod:kingdom:cycle:confirm-false-start"
        if action == "false-start"
        else "panel:mod:kingdom:cycle:confirm-end-season"
    )
    return surface(surface_key, container)


async def _season_mode(interaction: discord.Interaction, strings: dict[str, str]) -> None:
    """Toggle the imposed/free mode of the running season (no data loss)."""
    await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    try:
        season = await stack.kingdoms.current_season()
        imposed = bool(getattr(season, "imposed_kingdoms", False)) if season else False
        await stack.kingdoms.set_imposed_mode(not imposed)
        note = str(
            strings["settings_mode_imposed" if not imposed else "settings_mode_free"]
        )
    except Exception as exc:  # the panel reports, never raises
        logger.warning("kingdom: season-mode toggle failed", exc_info=True)
        note = service_failure_note(strings, "settings_failed", exc)
    await open_unique_ephemeral(interaction, note)


async def _start_beta(
    interaction: discord.Interaction, strings: dict[str, str], *, solo_ok: bool = False
) -> None:
    """🚀 Démarrer la bêta — the BETA departure (depart-fourche-v1).

    Drasah 22/11 : « quand j'appuie sur Démarrer la bêta, ça devrait
    envoyer les personnes dans le SAS dans la saison ». The gesture is
    a DISTRIBUTION, not a parcours toggle: it arms the compressed
    weekend on the setup season, raises the parcours flag, starts the
    game (the sas's admitted realms depart) and closes the sas — the
    same engine as the classic departure, with the beta format on.
    A season that already runs refuses (Drasah : « il faut finir
    d'abord »).
    """
    if not interaction.response.is_done():
        await interaction.response.defer(ephemeral=True)
    stack, busy = _needs_stack(strings)
    if busy:
        await open_unique_ephemeral(interaction, busy)
        return
    try:
        season = await stack.kingdoms.current_season()
    except Exception:  # noqa: BLE001 — the panel reports, never raises
        logger.warning("kingdom: the beta departure season read failed", exc_info=True)
        season = None
