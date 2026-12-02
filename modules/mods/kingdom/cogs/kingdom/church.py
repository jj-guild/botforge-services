"""eglise-v1 (Drasah 02/12) — l'Église : le clocher de la saison.

Un salon (#eglise), UN pin vivant, AUCUNE cloche : le salon reste
silencieux, la frise se retourne toute seule à chaque bascule
(live-pin-v1 — le pin déclare ``live`` et les passes + gestes le
re-rendent ; les compte à rebours vivent en ``<t:..:R>``, l'heure
Discord se met à jour toute seule entre deux rendus).

Le design figé (spec eglise-v1-spec.md) :
- image de l'église (bannière, asset à uploader — le câblage lit
  l'URL, jamais le code ne la code) ;
- « ⛪ Église » ;
- « ⏳ Fin de saison dans <t:..:R> » ;
- FRISE 3 cases — Avant | 🔶 Maintenant | Après — UN MOT PAR CASE ;
- « 🔔 Prochain : X dans <t:..:R> » juste sous la frise ;
- le bloc de l'étape en cours + ses puces d'effets (EN DERNIER) ;
- 💍 le registre des mariages ACTIFS du ROYAUME du joueur (surface
  éphémère, lecture seule) ;
- « Next » — BÊTA uniquement, l'aperçu cosmétique des prochaines
  étapes (le temps compressé défile vite, le pin suit).

La frise lit le CALENDRIER lui-même : les crons de la config (le
cycle, l'âge), les fenêtres du Jour du Seigneur, le verdict, le FFA —
DES DONNÉES, jamais une copie dérivée. Le masque de format est
gratuit : Rapide/Blitz éteignent ``ages_enabled`` / ``lords_day_enabled``
/ ``ffa_enabled`` dans la config VIVANTE et la frise rétrécit toute
seule (jamais de crans vides, jamais une vue par format).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import discord

logger = logging.getLogger("kingdom.church")

_NS = "kingdom:church"
CHURCH_PIN_KEY = "panel:mod:kingdom:church"
CHURCH_REGISTRE_KEY = "panel:mod:kingdom:church:registre"
CHURCH_NEXT_KEY = "panel:mod:kingdom:church:next"

# L'illustration de l'église (style taverne, zéro anachronisme) : un
# ASSET du mod, uploadé par Drasah (les binaires ne passent jamais par
# push_files). Vide = pas de bannière ; l'URL sera épinglée au sha du
# commit d'upload (pattern hub/Marché : « swap the URL, never the code »).
CHURCH_BANNER_URL = ""

_PARIS = ZoneInfo("Europe/Paris")

# Le seuil cosmétique du bouton « Next » : le nombre d'étapes listées.
_NEXT_PREVIEW = 5


def church_strings(locale: str) -> dict[str, str]:
    """The church pin's strings (``kingdom.church`` catalog section)."""
    from .common import mod_catalog

    return dict(mod_catalog().section("kingdom.church", str(locale)[:2]))


async def _guild_locale(guild_id: str) -> str:
    """The guild's effective locale (fr fallback — best-effort)."""
    from .panel import current_bot

    try:
        from botforge.discord.locales import stored_guild_locale

        return str(await stored_guild_locale(current_bot(), guild_id))
    except Exception:
        return "fr"


def _utc(moment: Any) -> datetime:
    when = moment if isinstance(moment, datetime) else datetime.fromtimestamp(moment, tz=_PARIS)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when


def _next_ffa_saturday(now: datetime) -> datetime | None:
    """The next Saturday's cosmetic FFA slot (10h Paris, the first drawable hour)."""
    local = now.astimezone(_PARIS)
    days_ahead = (5 - local.weekday()) % 7  # Saturday = 5
    candidate = (local + timedelta(days=days_ahead)).replace(hour=10, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=7)
    return candidate.astimezone(timezone.utc)


def _age_labels(config: Any) -> list[str]:
    """The config ages' display names — the data, never a copy."""
    return [str(age.display_name) for age in (getattr(config, "ages", None) or ())]


def church_timeline(config: Any, season: Any, now: datetime, locale: str = "fr") -> dict[str, Any]:
    """Compute the frise from the calendar itself — pure, testable.

    Returns the pin's data: the current stage (key + label + effect
    bullets), the Avant/Après cases, the next event, the verdict
    instant and the beta flag. Never raises — a season without a
    calendar renders a waiting pin.
    """
    from botforge.mods.kingdom.events import (
        _schedule_timezone,
        active_lords_day_window,
        cron_slots_between,
        lords_day_window,
        next_cron_slot,
        verdict_slot,
    )

    strings = church_strings(locale)
    out: dict[str, Any] = {
        "stage": "waiting",
        "stage_label": str(strings["stage_waiting"]),
        "context": [],
        "avant": "",
        "apres": "",
        "next_label": None,
        "next_at": None,
        "end_at": None,
        "beta": bool(getattr(season, "beta_name", None)),
        "upcoming": [],
        "window": None,
    }
    if season is None or config is None:
        return out

    now = _utc(now)
    finished = bool(getattr(season, "finished", False))
    phase = str(getattr(season, "phase", "started"))
    ages_on = bool(getattr(config, "ages_enabled", True))
    lords_on = bool(getattr(config, "lords_day_enabled", True))
    ffa_on = bool(getattr(getattr(config, "events", None), "ffa_enabled", False))
    age_labels = _age_labels(config)
    age_index = (
        [str(a.key) for a in (getattr(config, "ages", None) or ())].index(str(season.current_age_key))
        if ages_on and str(season.current_age_key) in [str(a.key) for a in (getattr(config, "ages", None) or ())]
        else None
    )
    def cycle_label(n: int) -> str:
        return str(strings["stage_cycle"]).format(n)

    # ---------------------------------------------------------------
    # The instants — the calendar's own slots, merged and sorted.
    # ---------------------------------------------------------------
    upcoming: list[tuple[datetime, str]] = []
    passed: list[tuple[datetime, str]] = []
    end_at: datetime | None = None
    window = active_lords_day_window(config, season, now)

    if out["beta"]:
        # The beta plan replaces the crons — the slots ARE the frise.
        from botforge.mods.kingdom.events import beta_lords_day_window

        window = beta_lords_day_window(season, now)
        if phase != "setup":
            passed.append((_utc(season.started_at), str(strings["stage_launch"])))
        current_cycle = int(getattr(season, "current_cycle", 1) or 1)
        if ages_on and age_index is not None and age_index + 1 < len(age_labels):
            age_at = getattr(season, "beta_age_at", None)
            if age_at is not None and _utc(age_at) > now:
                upcoming.append((_utc(age_at), age_labels[age_index + 1]))
            elif age_at is not None:
                passed.append((_utc(age_at), age_labels[age_index]))
        for index, raw in enumerate(list(getattr(season, "beta_cycle_slots", None) or [])):
            slot = _utc(raw)
            if slot > now:
                upcoming.append((slot, cycle_label(current_cycle + 1) if not lords_on else str(strings["stage_lords_day"])))
            else:
                passed.append((slot, cycle_label(max(1, current_cycle - 1)) if not lords_on else str(strings["stage_lords_day"])))
        beta_end = getattr(season, "beta_end_at", None)
        if beta_end is not None:
            end_at = _utc(beta_end)
            if end_at > now:
                upcoming.append((end_at, str(strings["stage_verdict"])))
            else:
                passed.append((end_at, str(strings["stage_verdict"])))
    else:
        tz = _schedule_timezone(config)
        started = _utc(season.started_at)
        cycle_cron = config.events.cycle_cron
        age_cron = config.events.age_cron
        consumed = len(cron_slots_between(cycle_cron, started, now, tz))
        weeks = int(getattr(config, "weeks", 3) or 3)

        if phase != "setup":
            # the launch instant — the frise's first case, right after the start
            passed.append((started, str(strings["stage_launch"])))
        if ages_on and age_index is not None and age_index + 1 < len(age_labels):
            slot = next_cron_slot(config, age_cron, now)
            if slot is not None:
                upcoming.append((slot, age_labels[age_index + 1]))
                # the NEXT age after that (the « Après » of the « Après »)
                if age_index + 2 < len(age_labels):
                    upcoming.append((slot + timedelta(weeks=1), age_labels[age_index + 2]))
        if age_index is not None and age_index > 0:
            age_slots = cron_slots_between(age_cron, started, now, tz)
            if age_slots:
                passed.append((age_slots[-1], age_labels[age_index]))
        if not finished and consumed < weeks - 1:
            slot = next_cron_slot(config, cycle_cron, now)
            if slot is not None:
                upcoming.append(
                    (slot, str(strings["stage_lords_day"]) if lords_on else cycle_label(int(season.current_cycle) + 1))
                )
        if consumed > 0:
            last_cycle = cron_slots_between(cycle_cron, started, now, tz)[-1]
            if lords_on:
                # a CLOSED window stays the « Avant » case (the Jour du
                # Seigneur remains the last thing that happened)
                window_around = lords_day_window(config, last_cycle)
                label = (
                    str(strings["stage_lords_day"])
                    if window_around is not None and now >= window_around[1]
                    else cycle_label(max(1, int(season.current_cycle) - 1))
                )
            else:
                label = cycle_label(max(1, int(season.current_cycle) - 1))
            passed.append((last_cycle, label))
        if ffa_on and not finished:
            saturday = _next_ffa_saturday(now)
            if saturday > now:
                upcoming.append((saturday, str(strings["stage_ffa"])))
        verdict = verdict_slot(config, season, now)
        if verdict is not None:
            end_at = verdict
            upcoming.append((verdict, str(strings["stage_verdict"])))
        elif finished or consumed >= weeks:
            passed.append((now, str(strings["stage_verdict"])))

    if finished:
        # The verdict PASSED — a finished season has no « à venir » and
        # no countdown left (eglise-v1: never a stale end line).
        upcoming = []
        end_at = None

    upcoming.sort(key=lambda item: item[0])
    passed.sort(key=lambda item: item[0])

    out["end_at"] = end_at
    out["window"] = window
    out["upcoming"] = upcoming[:_NEXT_PREVIEW]
    out["next_label"] = upcoming[0][1] if upcoming else None
    out["next_at"] = upcoming[0][0] if upcoming else None

    # ---------------------------------------------------------------
    # The stage — what the season IS right now.
    # ---------------------------------------------------------------
    epoch = None
    if ages_on and age_index is not None and age_labels:
        epochs = list(getattr(config, "ages", None) or ())
        if 0 <= age_index < len(epochs):
            epoch = epochs[age_index]

    if finished:
        out["stage"] = "ended"
        out["stage_label"] = str(strings["stage_ended"])
        out["context"] = [str(strings["ctx_ended_one"]), str(strings["ctx_ended_two"])]
    elif window is not None:
        out["stage"] = "lords_day"
        out["stage_label"] = str(strings["stage_lords_day"])
        out["context"] = [
            str(strings["ctx_lords_one"]),
            str(strings["ctx_lords_two"]).format(
                _slot_clock(window[0], locale), _slot_clock(window[1], locale)
            ),
            str(strings["ctx_lords_three"]),
        ]
    elif phase == "setup":
        out["stage"] = "setup"
        out["stage_label"] = str(strings["stage_setup"])
        out["context"] = [
            str(strings["ctx_setup_draft"]),
            str(strings["ctx_setup_distribution"]),
            str(strings["ctx_setup_parcours"]),
        ]
    elif epoch is not None:
        out["stage"] = "age"
        out["stage_label"] = str(epoch.display_name)
        out["context"] = [
            str(strings["ctx_age_gaia"]).format(int(epoch.gaia_ai_level)),
            str(strings["ctx_age_tech"]).format(int(epoch.tech_points)),
            str(strings["ctx_age_marriages"]).format(int(epoch.extra_marriages)),
        ]
        if age_index is not None and age_index + 1 >= len(age_labels):
            out["context"].append(str(strings["ctx_age_last"]))
    else:
        out["stage"] = "cycle"
        out["stage_label"] = cycle_label(int(getattr(season, "current_cycle", 1) or 1))
        out["context"] = _format_recap_bullets(getattr(season, "format", "classic"), strings)

    # ---------------------------------------------------------------
    # The cases — Avant (the last passed instant) / Après (the next).
    # ---------------------------------------------------------------
    out["avant"] = passed[-1][1] if passed else str(strings["stage_preparation"])
    if out["stage"] == "lords_day":
        # the window's OWN opening slot is the heartbeat, not the case
        out["avant"] = next((label for at, label in reversed(passed) if label != str(strings["stage_lords_day"])), out["avant"])
    out["apres"] = upcoming[0][1] if upcoming else ""
    return out


def church_registre_lines(lords: Any, kingdom_id: str, strings: dict[str, str]) -> list[str]:
    """The kingdom's ACTIVE marriages — pure read, zero recomputation.

    eglise-v1 (Drasah 02/12): the register lists the unions of the
    VIEWER's kingdom (not the whole server) — each married, non-left
    lord of the same kingdom, one line each.
    """
    lines: list[str] = []
    for item in lords or ():
        if getattr(item, "left", False):
            continue
        if str(getattr(item, "kingdom_id", None) or "") != str(kingdom_id):
            continue
        if not getattr(item, "married_civilization", None):
            continue
        royal = str(strings["registre_royal"]) if getattr(item, "royal_marriage", False) else ""
        lines.append(
            str(strings["registre_line"]).format(item.display_name, item.married_civilization, royal)
        )
    return lines


def _format_recap_bullets(season_format: str, strings: dict[str, str]) -> list[str]:
    """The format's own recap — the overlay DATA rendered, never rewritten."""
    if season_format in ("rapid", "blitz"):
        from botforge.mods.kingdom.config import SEASON_FORMAT_RECAPS

        recap = str(SEASON_FORMAT_RECAPS.get(season_format, "") or "")
        return [line.strip() for line in recap.split(" · ") if line.strip()][:_NEXT_PREVIEW]
    return [str(strings["ctx_cycle_switch"]), str(strings["ctx_cycle_budgets"])]


def _slot_clock(moment: Any, locale: str) -> str:
    """« dimanche 23h30 » — Paris time, the label Drasah reads."""
    when = _utc(moment).astimezone(_PARIS)
    days = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    if str(locale).startswith("fr"):
        return f"{days[when.weekday()]} {when.hour:02d}h{when.minute:02d}"
    return f"{days[when.weekday()]} {when.hour:02d}:{when.minute:02d}"


def _countdown(moment: Any, locale: str) -> str:
    """« dans <t:..:R> » — Discord's self-updating relative clock."""
    if moment is None:
        return ""
    epoch = int(_utc(moment).timestamp())
    return str(church_strings(locale)["in_countdown"]).format(f"<t:{epoch}:R>")


# ---------------------------------------------------------------------------
# The pin
# ---------------------------------------------------------------------------


async def build_church_panel(guild_id: str) -> discord.ui.LayoutView:
    """Build the Église pin — the frise, the countdowns, the buttons."""
    from .common import surface, wiring
    from botforge.mods.kingdom.game_clock import game_now

    locale = await _guild_locale(guild_id)
    strings = church_strings(locale)
    stack = wiring()
    season = None
    config = None
    if stack is not None:
        try:
            season = await stack.kingdoms.current_season()
        except Exception:
            logger.warning("kingdom: church season read failed", exc_info=True)
        config = getattr(stack, "config", None)
    from botforge.mods.kingdom.config import default_season_config

    config = config if config is not None else default_season_config()
    timeline = church_timeline(config, season, game_now(), locale)

    items: list[Any] = []
    if CHURCH_BANNER_URL:
        items.append(discord.ui.MediaGallery(discord.MediaGalleryItem(media=CHURCH_BANNER_URL)))
    items.append(discord.ui.TextDisplay(f"# {strings['title']}"))
    if timeline["end_at"] is not None:
        items.append(discord.ui.TextDisplay(str(strings["end_line"]).format(_countdown(timeline["end_at"], locale))))
    elif timeline["stage"] == "ended":
        items.append(discord.ui.TextDisplay(str(strings["end_line_over"])))
    else:
        items.append(discord.ui.TextDisplay(str(strings["end_line_pending"])))
    items.append(discord.ui.Separator())

    # the frise — vertical, as Drasah reads it: past above, present
    # loud in the middle, next below (plain lines: Discord swallows
    # the small-text markdown inside components)
    items.append(discord.ui.TextDisplay(f"⬅️ {timeline['avant']}"))
    items.append(discord.ui.TextDisplay(f"# 🔶 {timeline['stage_label']}"))
    if timeline["apres"]:
        items.append(discord.ui.TextDisplay(f"➡️ {timeline['apres']}"))

    # the next event, right under the frise
    if timeline["next_at"] is not None:
        items.append(discord.ui.Separator())
        items.append(
            discord.ui.TextDisplay(
                str(strings["next_line"]).format(timeline["next_label"], _countdown(timeline["next_at"], locale))
            )
        )

    # the current stage's effect bullets, ALWAYS last
    items.append(discord.ui.Separator())
    bullets = "\n".join(f"• {line}" for line in timeline["context"]) or "• —"
    items.append(discord.ui.TextDisplay(f"**{strings['context_head']} {timeline['stage_label']}**\n{bullets}"))

    buttons: list[Any] = [ChurchRegistreButton(strings["registre_button"])]
    if timeline["beta"]:
        buttons.append(ChurchNextButton(strings["next_button"]))
    items.append(discord.ui.ActionRow(*buttons))

    container = discord.ui.Container(*items, accent_colour=discord.Colour(0xC9A227))
    return surface(CHURCH_PIN_KEY, container)


# ---------------------------------------------------------------------------
# The buttons — restart-proof, the pin's own namespace
# ---------------------------------------------------------------------------


class ChurchRegistreButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:registre",
):
    """« 💍 Consulter le registre des mariages » — the kingdom's active unions."""

    def __init__(self, label: str) -> None:
        super().__init__(discord.ui.Button(
            label=label,
            style=discord.ButtonStyle.secondary,
            custom_id=rf"{_NS}:registre",
        ))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Any, match: dict[str, Any]) -> "ChurchRegistreButton":
        strings = church_strings(str(await _guild_locale(str(interaction.guild_id or "")) or "fr"))
        return cls(strings["registre_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from .common import lord_of, open_unique_ephemeral, surface, wiring

        locale = await _guild_locale(str(interaction.guild_id or ""))
        strings = church_strings(locale)
        stack = wiring()
        lines: list[str] = []
        if stack is not None:
            lord = await lord_of(stack.kingdoms, str(interaction.user.id), interaction)
            kingdom_id = str(getattr(lord, "kingdom_id", None) or "")
            if kingdom_id:
                try:
                    lords = await stack.kingdoms.lords()
                except Exception:
                    logger.warning("kingdom: church registre read failed", exc_info=True)
                    lords = []
                lines = church_registre_lines(lords, kingdom_id, strings)
        body = "\n".join(f"• {line}" for line in lines) if lines else str(strings["registre_empty"])
        container = discord.ui.Container(
            discord.ui.TextDisplay(f"# {strings['registre_title']}"),
            discord.ui.TextDisplay(body),
            accent_colour=discord.Colour(0xC9A227),
        )
        await open_unique_ephemeral(interaction, view=surface(CHURCH_REGISTRE_KEY, container))


class ChurchNextButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=rf"{_NS}:next",
):
    """« Next » — BÊTA ONLY: the cosmetic preview of the upcoming steps."""

    def __init__(self, label: str) -> None:
        super().__init__(discord.ui.Button(
            label=label,
            style=discord.ButtonStyle.primary,
            custom_id=rf"{_NS}:next",
        ))

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: Any, match: dict[str, Any]) -> "ChurchNextButton":
        strings = church_strings(str(await _guild_locale(str(interaction.guild_id or "")) or "fr"))
        return cls(strings["next_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        from .common import open_unique_ephemeral, surface, wiring
        from botforge.mods.kingdom.game_clock import game_now

        locale = await _guild_locale(str(interaction.guild_id or ""))
        strings = church_strings(locale)
        stack = wiring()
        timeline: dict[str, Any] = {"upcoming": [], "beta": False}
        if stack is not None:
            try:
                season = await stack.kingdoms.current_season()
            except Exception:
                season = None
            config = getattr(stack, "config", None)
            from botforge.mods.kingdom.config import default_season_config

            config = config if config is not None else default_season_config()
            timeline = church_timeline(config, season, game_now(), locale)
        rows = [
            str(strings["next_row"]).format(label, _countdown(at, locale))
            for at, label in timeline["upcoming"]
        ]
        body = "\n".join(f"• {row}" for row in rows) if rows else str(strings["next_empty"])
        container = discord.ui.Container(
            discord.ui.TextDisplay(f"# {strings['next_title']}"),
            discord.ui.TextDisplay(body),
            accent_colour=discord.Colour(0xC9A227),
        )
        await open_unique_ephemeral(interaction, view=surface(CHURCH_NEXT_KEY, container))


def church_dynamic_items() -> tuple[type[Any], ...]:
    """The restart-proof pin buttons (setup_hook registration)."""
    return (ChurchRegistreButton, ChurchNextButton)


__all__ = [
    "CHURCH_BANNER_URL",
    "CHURCH_NEXT_KEY",
    "CHURCH_PIN_KEY",
    "CHURCH_REGISTRE_KEY",
    "ChurchNextButton",
    "ChurchRegistreButton",
    "build_church_panel",
    "church_dynamic_items",
    "church_registre_lines",
    "church_strings",
    "church_timeline",
]
