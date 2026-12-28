"""La Régie (console-etats-regie-v1, Drasah 21/11) — the admin's switches.

The designer's TWO WORLDS split: the PLAYERS' life (register, found a
realm, join a realm) is permanent and OPEN by default; the admin's
régie is a handful of ON/OFF switches that close an exception — never
a mode the flows are rewritten around (extensible data, #369: the
season 2 adds a switch by adding ONE key here and ONE string).

The switches live in the mod's OWN state scope (``mod:kingdom:``,
key ``regie:<guild>``) — never another service's storage, never a bare
prefix. Everything degrades safely: a missing state service or an
unset key falls back to the DEFAULTS, which mirror the pre-régie
behaviour EXACTLY (Drasah's running season must never wake up closed):

- ``registration_open``   — the account/enrollment door (True)
- ``registration_required`` — the parcours' ACCOUNT TIER (True: the
  compte first, the declared classical parcours). Flipped OFF, the
  players postulent directly without any account, whatever the season
  (registration-switch-v1, Drasah 22/11 — the beta's own shortcut,
  decoupled from the beta and handed to the régie). The beta season
  still bends it the same way (ONE beta): OFF wins, the account step
  never rides.
- ``realm_creation_open`` — « Prendre le Trône » (True)
- ``realm_join_open``     — joining a realm (True)
- ``season_entry_open``   — the 🛂 sas : CLOSED by default, in every
  phase (sas-v2, Drasah 5/12 : « si le sas est ouvert, ça veut dire
  que l'admin a fait exprès de l'ouvrir » — plus de phase-aware
  default), openable by hand at ANY time — the sas is the
  PREPARATION, not the launch: a kingdom deposits its request in the
  open sas even WITHOUT a launched season, the room waits, and the
  DEPARTURE consumes it. The departure shuts the sas itself (Drasah
  21/11 « de base, par défaut, oui, le sas se ferme »), re-openable by hand
  for the latecomers (the régie drawer), and the admin can always
  inject a realm by the existing « Ajouter un royaume » gesture.
  sas-cycle-v1 (Drasah 21/11) : the sas is the ADMIN's will — open
  = préparation ; it is a LAUNCH PREREQUISITE (⇒ « ▶️ Lancer la
  saison » refuses while closed) ; « 🏁 Terminer la saison » closes
  it AUTOMATICALLY (the only automatic gesture of the cycle) and the
  manual close EMPTIES the waiting room ( MPs best-effort) — the
  re-open is NEVER automatic.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("kingdom.regie")

_MOD = "kingdom"
REGIE_KEY = "regie"

# The switches, in the drawer's display order — DATA (#369): adding a
# switch is one key + one label string, never a new flow.
REGIE_SWITCHES: tuple[str, ...] = (
    "registration_open",
    "registration_required",
    "realm_creation_open",
    "realm_join_open",
    "season_entry_open",
    "card_activation_confirmation",
)

# The players' life is OPEN by default; the sas is PHASE-mapped (below).
_REGIE_DEFAULTS: dict[str, bool] = {
    "registration_open": True,
    "registration_required": True,
    "realm_creation_open": True,
    "realm_join_open": True,
    "season_entry_open": False,
    # Pasatho Patch v1: ON applies the confirmation pilot. OFF restores the
    # legacy direct activation on the next click, without a redeploy.
    "card_activation_confirmation": True,
}

# sas-v2 (Drasah 5/12) — the LAUNCH FLOORS, in realms in the sas:
# classic refuses under 2, beta refuses at 0 and only WARNS at 1 (the
# test format), beta never departs empty. DATA shaped for #369: the
# season 2 moves these numbers to the format's conf without a rewrite.
SAS_FLOORS: dict[str, int] = {
    "classic": 2,
    "beta": 1,
    # formats-saison-v1 (Drasah 30/11): un Rapide/Blitz refuse aussi
    # sous 2 royaumes — la géopolitique est le cœur de tous les
    # formats, seul le test (bêta) part à 1.
    "rapid": 2,
    "blitz": 2,
}
# the FLOOR counts what the sas HOLDS when the admin reaches for the
# departure: the ADMITTED realms (engaged) + the WAITING requests.
SAS_FLOOR_MIN_BETA_HARD = 0  # a beta with ZERO departant always refuses

SWITCH_LABEL_KEYS: dict[str, str] = {
    "registration_open": "settings_regie_registration",
    "registration_required": "settings_regie_registration_required",
    "realm_creation_open": "settings_regie_creation",
    "realm_join_open": "settings_regie_join",
    "season_entry_open": "settings_regie_sas",
    "card_activation_confirmation": "settings_regie_card_activation",
}


def _cache(bot: Any) -> Any | None:
    """The mod's state door, degraded to None (a missing service never bends)."""
    from botforge.core.services.mod_storage import ModStateCache

    state_service = getattr(bot, "state_service", None)
    return ModStateCache(state_service, _MOD) if state_service is not None else None


async def read_regie(bot: Any, guild_id: str) -> dict[str, bool]:
    """Every switch's live value (defaults when unset — never a closed fallback).

    sas-v2 (Drasah 5/12) : « le sas est fermé PAR DÉFAULT, toujours » —
    plus de default piloté par la phase : l'ouverture est UN GESTE
    ADMIN délibéré, et le sas vit dans TOUS les états du serveur (une
    saison en préparation ne l'ouvre plus toute seule, une saison morte
    ne le garde pas ouvert).
    """
    defaults = dict(_REGIE_DEFAULTS)
    cache = _cache(bot)
    if cache is None:
        return defaults
    try:
        stored = await cache.get(f"{REGIE_KEY}:{guild_id}") or {}
    except Exception:  # noqa: BLE001 — unreadable data is the same as unset
        logger.warning("kingdom: the régie read failed", exc_info=True)
        return defaults
    values = dict(defaults)
    for key in REGIE_SWITCHES:
        if key in stored:
            values[key] = bool(stored[key])
    return values


async def set_switch(bot: Any, guild_id: str, key: str, value: bool) -> bool:
    """Flip one switch (best-effort: the drawer always gets a fresh read)."""
    if key not in REGIE_SWITCHES:
        raise ValueError(key)
    cache = _cache(bot)
    if cache is None:
        return False
    stored_key = f"{REGIE_KEY}:{guild_id}"
    try:
        stored = (await cache.get(stored_key)) or {}
    except Exception:  # noqa: BLE001
        stored = {}
    stored[str(key)] = bool(value)
    await cache.set(stored_key, stored)
    logger.info("kingdom: régie %s -> %s (guild %s)", key, bool(value), guild_id)
    return True


async def toggle_switch(bot: Any, guild_id: str, key: str) -> bool:
    """Flip one switch to its opposite; returns the switch's NEW value."""
    values = await read_regie(bot, guild_id)
    new = not bool(values.get(key, False))
    await set_switch(bot, guild_id, key, new)
    return new


async def regie_open(bot: Any, guild_id: str, key: str) -> bool:
    """One switch's live value, defaults included (the doors' one-liner)."""
    return bool((await read_regie(bot, guild_id)).get(key, False))


async def registration_required(bot: Any, guild_id: str) -> bool:
    """Whether the parcours demands the ACCOUNT step — the one answer.

    registration-switch-v1 (Drasah 22/11) : the régie's switch is the
    designer's live word (OFF = on postule directement, whatever the
    season); the beta season bends it the SAME way (ONE beta, 21/11 —
    a beta never asks for a compte). The default mirrors the declared
    classical parcours exactly: required.
    """
    if not await regie_open(bot, guild_id, "registration_required"):
        return False
    from .camp_beta import kingdom_is_beta

    return not await kingdom_is_beta(bot, guild_id)


__all__ = [
    "REGIE_SWITCHES",
    "SAS_FLOORS",
    "registration_required",
    "SWITCH_LABEL_KEYS",
    "read_regie",
    "regie_open",
    "set_switch",
    "toggle_switch",
]


# ---------------------------------------------------------------------------
# formats-saison-v1 (Drasah 30/11) : le LEVIER DE FORMAT — Classique /
# Rapide / Blitz (la Bêta reste le levier parcours, elle ne vit pas ici).
# Une valeur, pas un switch : le format est lu au LANCEMENT (le doc saison
# l'emporte ensuite — un levier basculé en cours de saison ne plie rien).
# ---------------------------------------------------------------------------
SEASON_FORMAT_KEY = "season_format"
FORMAT_LABEL_KEYS: dict[str, str] = {
    "classic": "settings_regie_format_classic",
    "rapid": "settings_regie_format_rapid",
    "blitz": "settings_regie_format_blitz",
    # formats-fusion-v1 (Drasah 30/11) : la bêta vit dans le MÊME
    # levier que les formats — une décision, quatre positions.
    "beta": "settings_regie_format_beta",
}


async def read_season_format(bot: Any, guild_id: str) -> str:
    """The lever's live format — classic when unset (the safe default)."""
    from botforge.mods.kingdom.config import SEASON_FORMATS

    cache = _cache(bot)
    if cache is None:
        return "classic"
    try:
        stored = await cache.get(f"{REGIE_KEY}:{guild_id}") or {}
    except Exception:  # noqa: BLE001 — unreadable data is the same as unset
        logger.warning("kingdom: the régie format read failed", exc_info=True)
        return "classic"
    value = str(stored.get(SEASON_FORMAT_KEY, "classic") or "classic")
    return value if value in SEASON_FORMATS else "classic"


async def set_season_format(bot: Any, guild_id: str, season_format: str) -> bool:
    """Point the lever at a format (best-effort: the drawer re-reads)."""
    from botforge.mods.kingdom.config import SEASON_FORMATS

    if season_format not in SEASON_FORMATS:
        raise ValueError(season_format)
    cache = _cache(bot)
    if cache is None:
        return False
    stored_key = f"{REGIE_KEY}:{guild_id}"
    try:
        stored = (await cache.get(stored_key)) or {}
    except Exception:  # noqa: BLE001
        stored = {}
    stored[SEASON_FORMAT_KEY] = str(season_format)
    await cache.set(stored_key, stored)
    logger.info("kingdom: régie season_format -> %s (guild %s)", season_format, guild_id)
    return True
