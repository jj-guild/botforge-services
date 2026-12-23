"""Kingdom Exploration — the 🧭 voyage salon (exploration-refonte-v1,
ported from the reference, Drasah 22/12).

THE GOLDEN VOCABULARY (Drasah 23/12 — the code's labels are CROSSED,
never trust them): Exploration = the Explorateur market card -> THIS
voyage (the boat salon, the captain, the crew, -4h per mate); the
Expédition = the Saturday FFA (ffa_exploration.py — nothing to do
here).

The Explorateur token opens a JOURNEY now: the card's « Utiliser »
opens the kingdom's 🧭 salon — a BOAT, orphan of any category
(Drasah's touch: nothing floats around it), visible to the kingdom's
lords while at dock and to the crew alone at sea. A lord enrolls as
CAPITAINE (one AVAILABLE defence point, checked, never consumed),
each lord clicks himself aboard as crew — every mate cuts the travel
(-4h prod / -50s beta, floor), and « Lâcher les amarres » consumes the
token (never in beta). At sea the crew sees ONLY the boat — the SAME
immersion engine as the Taverne (the surgical member-deny layer, the
realm-allow safety net; exploration-retour-v2 « tout masqué, comme la
Taverne »), the departure announcement stays deliberately VAGUE. The
return draws the gain, the crew lands it with « Descendre du navire »
and the salon dies with the journey.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import discord

logger = logging.getLogger("kingdom.exploration")

EXPEDITION_SALON_NAME = "🧭 exploration"

_STRINGS: dict[str, dict[str, str]] = {
    "fr": {
        "depart_title": "Un navire lève l'ancre",
        "return_title": "Le retour du navire",
        "open_button": "🧭 Exploration",
        "panel_title": "# 🧭 Exploration de {kingdom}",
        "rail_quai": "● Le quai ○ En mer ○ Le retour",
        "rail_voyage": "○ Le quai ● En mer ○ Le retour",
        "rail_retour": "○ Le quai ○ En mer ● Le retour",
        "chef_line": "🧭 **Capitaine :** {name}",
        "crew_line": "⚓ **Équipage :** {names}",
        "eta_line": "⏳ **Trajet au départ :** **{minutes} min** (−50 s par matelot, plancher 5 min)",
        "gain_line": "🎁 Au retour : une map neuve pour le royaume — ou la compensation du large.",
        "separator": "—",
        "chef_rule": "🧭 Le capitaine doit disposer d'un point de défense 🛡️ disponible (non consommé).",
        "crew_rule": "⚓ Chaque matelot embarque de son propre clic — et raccourcit la traversée.",
        "window_line": "⏱️ Sans « Lâcher les amarres », le navire part seul à la fin de l'embarquement.",
        "sailing_line": "⏳ **Retour prévu :** <t:{ends}:R> (<t:{ends}:t>)",
        "sailing_rp": "_Le vent gonfle les voiles. L'horizon ne montre rien d'autre — le royaume attendra votre retour._",
        "returned_rp": "_La côte est en vue — l'équipage peut débarquer._",
        "returned_gain_map": "🎁 **La découverte :** la map **{map}** rejoint les territoires du royaume !",
        "returned_gain_civ": "🎁 **La découverte :** la civilisation **{civ}** rejoint la main du royaume !",
        "returned_gain_tech": "🎁 **La découverte :** le large ne donnait rien — la compensation de **2 ⚙️** est versée au royaume.",
        "crew_button": "⚓ Participer au voyage",
        "launch_button": "⛵ Lâcher les amarres",
        "quit_button": "🚪 Quitter le navire",
        "unload_button": "🪜 Descendre du navire",
        "chef_button": "🧭 Devenir capitaine",
        "depart_announce": "🧭 Le royaume {kingdom} lève l'ancre et part explorer de nouveaux horizons. Bon vent.",
        "return_announce_map": "🧭 Le royaume {kingdom} revient d'un long périple et découvre **{map}** — la map rejoint ses territoires.",
        "return_announce_civ": "🧭 Le royaume {kingdom} revient d'un long périple — l'horizon lui offre **{civ}**.",
        "return_announce_tech": "🧭 Le royaume {kingdom} revient d'un long périple — aucune terre nouvelle, mais la compensation du large.",
        "open_note": "🧭 Le salon d'exploration est ouvert : {channel}",
        "open_failed": "⚠️ Le navire n'a pas pu s'amarrer — réessaie dans un instant.",
        "no_token": "🧭 Le royaume ne possède aucun jeton 🧭 Explorateur — il s'achète au Marché.",
        "already_sailing": "🌊 Le royaume est en mer — l'équipage ne voit plus que le navire.",
        "returned_note": "🧭 Le royaume est de retour — l'équipage doit encore débarquer du navire.",
        "not_a_lord": "❌ Tu n'appartiens à aucun royaume de la saison.",
        "no_service": "⚠️ Le service n'est pas disponible.",
        "chef_on": "🧭 Tu prends la barre — le voyage attend ton signal.",
        "chef_off": "🧭 Tu rends la barre — le navire reste à quai.",
        "crew_on": "⚓ Bienvenue à bord — la traversée raccourcit.",
        "crew_off": "⚓ Tu descends du quai — la traversée s'allonge.",
        "launched": "⛵ Les amarres sont lâchées — le jeton 🧭 Explorateur est consommé. Bon vent !",
        "quit_boarding": "🚪 L'embarquement est annulé — rien n'a été consommé, le salon se referme.",
        "quit_sailing": "🚪 Le navire fait demi-tour — les verrous lèvent, le jeton 🧭 Explorateur est remboursé au royaume.",
        "claimed": "🪜 L'équipage a débarqué — la découverte est au royaume, le salon se referme.",
        "refused": "❌ Le navire refuse : {error}",
    },
    "en": {
        "depart_title": "A ship weighs anchor",
        "return_title": "The ship's return",
        "open_button": "🧭 Exploration",
        "panel_title": "# 🧭 Exploration of {kingdom}",
        "rail_quai": "● The dock ○ At sea ○ The return",
        "rail_voyage": "○ The dock ● At sea ○ The return",
        "rail_retour": "○ The dock ○ At sea ● The return",
        "chef_line": "🧭 **Captain:** {name}",
        "crew_line": "⚓ **Crew:** {names}",
        "eta_line": "⏳ **Travel at departure:** **{minutes} min** (−50 s per mate, floor 5 min)",
        "gain_line": "🎁 At the return: a brand-new map for the kingdom — or the sea's compensation.",
        "separator": "—",
        "chef_rule": "🧭 The captain needs one AVAILABLE defence point 🛡️ (never consumed).",
        "crew_rule": "⚓ Each mate boards on his own click — and cuts the crossing.",
        "window_line": "⏱️ Without « Cast off », the ship sails alone at the boarding's end.",
        "sailing_line": "⏳ **Due back:** <t:{ends}:R> (<t:{ends}:t>)",
        "sailing_rp": "_The wind fills the sails. The horizon shows nothing else — the kingdom will await your return._",
        "returned_rp": "_The coast is in sight — the crew may disembark._",
        "returned_gain_map": "🎁 **The discovery:** the map **{map}** joins the kingdom's territories!",
        "returned_gain_civ": "🎁 **The discovery:** the civilization **{civ}** joins the kingdom's hand!",
        "returned_gain_tech": "🎁 **The discovery:** the open sea gave nothing — the compensation of **2 ⚙️** is paid to the kingdom.",
        "crew_button": "⚓ Join the voyage",
        "launch_button": "⛵ Cast off",
        "quit_button": "🚪 Leave the ship",
        "unload_button": "🪜 Disembark",
        "chef_button": "🧭 Become the captain",
        "depart_announce": "🧭 The kingdom {kingdom} weighs anchor and sails out to explore new horizons. Fair winds.",
        "return_announce_map": "🧭 The kingdom {kingdom} returns from a long journey and discovers **{map}** — the map joins its territories.",
        "return_announce_civ": "🧭 The kingdom {kingdom} returns from a long journey — the horizon offers it **{civ}**.",
        "return_announce_tech": "🧭 The kingdom {kingdom} returns from a long journey — no new land, but the sea's compensation.",
        "open_note": "🧭 The exploration salon is open: {channel}",
        "open_failed": "⚠️ The ship could not dock — try again in a moment.",
        "no_token": "🧭 The kingdom holds no 🧭 Explorateur token — it is bought at the Market.",
        "already_sailing": "🌊 The kingdom is at sea — the crew sees nothing but the ship.",
        "returned_note": "🧭 The kingdom is back — the crew must still disembark.",
        "not_a_lord": "❌ You belong to no kingdom of the season.",
        "no_service": "⚠️ The service is unavailable.",
        "chef_on": "🧭 You take the helm — the voyage awaits your signal.",
        "chef_off": "🧭 You give the helm back — the ship stays at dock.",
        "crew_on": "⚓ Welcome aboard — the crossing shortens.",
        "crew_off": "⚓ You step off the dock — the crossing lengthens.",
        "launched": "⛵ The lines are cast — the 🧭 Explorateur token is consumed. Fair winds!",
        "quit_boarding": "🚪 The boarding is cancelled — nothing was consumed, the salon closes.",
        "quit_sailing": "🚪 The ship turns back — the locks lift, the 🧭 Explorateur token is refunded to the kingdom.",
        "claimed": "🪜 The crew has landed — the discovery is the kingdom's, the salon closes.",
        "refused": "❌ The ship refuses: {error}",
    },
}


def _locale(interaction: discord.Interaction) -> str:
    """The interaction's effective locale (fr fallback — the mod's voice)."""
    raw = str(getattr(interaction, "locale", "fr") or "fr")
    return "fr" if raw.lower().startswith("fr") else "en"


def _strings(locale: str) -> dict[str, str]:
    return _STRINGS["fr" if str(locale).lower().startswith("fr") else "en"]


def _expedition_seconds(doc: dict[str, Any], stack: Any | None = None) -> int:
    """The travel time at departure — from the season's CONFIG profile
    (bêta by default, classique via season.yaml), the engine's
    constants as the fallback wheels."""
    from botforge.mods.kingdom.economy import (
        EXPEDITION_BASE_SECONDS,
        EXPEDITION_MIN_SECONDS,
        EXPEDITION_PER_LORD_SECONDS,
    )

    events = None
    try:
        events = getattr(getattr(stack, "config", None), "events", None)
    except Exception:  # noqa: BLE001 — the panel never crashes on config
        events = None
    base = getattr(events, "expedition_base_seconds", EXPEDITION_BASE_SECONDS)
    per_lord = getattr(events, "expedition_per_lord_seconds", EXPEDITION_PER_LORD_SECONDS)
    minimum = getattr(events, "expedition_min_seconds", EXPEDITION_MIN_SECONDS)
    crew = len([item for item in doc.get("crew", []) if item])
    return max(minimum, base - per_lord * crew)


def _rail(strings: dict[str, str], state: str) -> str:
    """The three-phase rail — the filled dot marks the current phase."""
    if state == "sailing":
        return str(strings["rail_voyage"])
    if state == "returned":
        return str(strings["rail_retour"])
    return str(strings["rail_quai"])


def _panel_text(
    strings: dict[str, str],
    kingdom: Any,
    doc: dict[str, Any],
    lord_names: dict[str, str],
    stack: Any | None = None,
) -> str:
    """The boat salon's pinned panel body (dock, sea or return)."""
    title = str(strings["panel_title"]).format(kingdom=getattr(kingdom, "name", ""))
    state = str(doc.get("state", ""))
    chef_id = str(doc.get("chef_lord_id", "") or "")
    crew = [str(item) for item in doc.get("crew", []) if item]
    lines: list[str] = [
        title,
        "",
        _rail(strings, state),
        "",
        str(strings["chef_line"]).format(name=lord_names.get(chef_id, "—")),
    ]
    if crew:
        crew_names = ", ".join(f"<@{item}>" for item in crew)
        lines.append(str(strings["crew_line"]).format(names=crew_names))
    if state in ("sailing", "returned"):
        ends = int(doc.get("ends_at", 0) or 0)
        if state == "sailing":
            lines.append(str(strings["sailing_line"]).format(ends=ends))
            lines.append(str(strings["sailing_rp"]))
        else:
            kind = str(doc.get("gain_kind", "") or "")
            value = str(doc.get("gain_value", "") or "")
            lines += [
                "",
                strings["returned_rp"],
                "",
                str(strings["returned_gain_map"]).format(map=value)
                if kind == "map"
                else str(strings["returned_gain_civ"]).format(civ=value)
                if kind == "civ"
                else str(strings["returned_gain_tech"]),
            ]
        return "\n".join(lines)
    lines += [
        str(strings["eta_line"]).format(
            minutes=max(1, round(_expedition_seconds(doc, stack) / 60))
        ),
        str(strings["gain_line"]),
        "",
        strings["separator"],
        "",
        strings["chef_rule"],
        strings["crew_rule"],
        strings["window_line"],
    ]
    return "\n".join(lines)


def _panel_view(strings: dict[str, str], doc: dict[str, Any]) -> discord.ui.View:
    """The panel's persistent buttons — boarding = 🧭+⛵+⚓+🚪, at sea =
    ZERO buttons (nobody quits mid-sea), returned = 🪜 alone."""
    view = discord.ui.View(timeout=None)
    state = str(doc.get("state", ""))
    if state == "returned":
        view.add_item(ExplorationUnloadButton(strings))
        return view
    if state == "sailing":
        return view
    view.add_item(ExplorationChefButton(strings))
    if doc.get("chef_lord_id"):
        view.add_item(ExplorationLaunchButton(strings))
    view.add_item(ExplorationCrewButton(strings))
    view.add_item(ExplorationQuitButton(strings))
    return view


async def _lord_names(stack: Any, kingdom_id: str) -> dict[str, str]:
    """Map the kingdom's lord ids to display names."""
    names: dict[str, str] = {}
    try:
        for lord in await stack.kingdoms.lords():
            if str(lord.kingdom_id or "") == str(kingdom_id) and not lord.left:
                names[str(lord.id)] = str(getattr(lord, "display_name", lord.id))
    except Exception:  # noqa: BLE001 — cosmetic, never a blocker
        logger.warning("kingdom exploration: lord names read failed", exc_info=True)
    return names


async def refresh_expedition_panel_safe(guild: Any, stack: Any, kingdom_id: str) -> None:
    """Re-render the pinned panel in place (zero bubble, anti-pollution)."""
    economy = getattr(stack, "economy", None)
    if economy is None:
        return
    try:
        doc = await economy.expedition(kingdom_id)
        if not doc or not doc.get("salon_id"):
            return
        channel = getattr(guild, "get_channel", lambda _id: None)(int(doc["salon_id"]))
        if channel is None:
            return
        kingdom = next(
            (k for k in await stack.kingdoms.kingdoms() if str(k.id) == str(kingdom_id)),
            None,
        )
        if kingdom is None:
            return
        locale = "fr"
        try:
            from .phases import _guild_locale

            locale = await _guild_locale(guild, str(getattr(guild, "id", "")))
        except Exception:  # noqa: BLE001 — fr fallback, never a blocker
            locale = "fr"
        strings = _strings(locale)
        names = await _lord_names(stack, kingdom_id)
        content = _panel_text(strings, kingdom, doc, names, stack)
        view = _panel_view(strings, doc)
        message = None
        panel_id = doc.get("panel_message_id")
        if panel_id:
            try:
                message = await channel.fetch_message(int(panel_id))
            except Exception:  # noqa: BLE001 — a vanished panel re-posts, never abandons
                message = None
        if message is not None:
            await message.edit(content=content, view=view)
        else:
            fresh = await channel.send(content, view=view)
            await economy.record_expedition_salon(
                kingdom_id, int(channel.id), int(fresh.id)
            )
            logger.info(
                "kingdom exploration: panel re-posted for %s (previous was missing)",
                kingdom_id,
            )
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: panel refresh failed", exc_info=True)


def _guild_member(guild: Any, member_id: str) -> Any:
    """Resolve one member id to a guild member (None on any mismatch)."""
    try:
        return getattr(guild, "get_member", lambda _id: None)(int(member_id))
    except (TypeError, ValueError):
        return None


def _merged_overwrites(channel: Any) -> dict[Any, Any]:
    """Read a channel's live overwrites (target-keyed) — falls back to an
    empty set. Never raises."""
    try:
        live = getattr(channel, "overwrites", None)
        if isinstance(live, dict) and live:
            return dict(live)
    except Exception:  # noqa: BLE001
        pass
    return {}


def _voyage_mask_targets(guild: Any, salon: Any | None) -> list[Any]:
    """Every hide-able target of the AT-SEA mask: the categories plus the
    un-synced channels (a synced channel inherits its category's deny).
    The boat salon is never a target — its own allow keeps it alive."""
    targets: list[Any] = list(getattr(guild, "categories", []) or [])
    channels: list[Any] = [
        *(getattr(guild, "text_channels", []) or []),
        *(getattr(guild, "voice_channels", []) or []),
        *(getattr(guild, "forums", []) or []),
    ]
    salon_id = getattr(salon, "id", None)
    for channel in channels:
        if getattr(channel, "id", None) == salon_id:
            continue
        parent = getattr(channel, "category", None)
        if parent is not None and getattr(channel, "permissions_synced", True):
            continue  # the category deny covers the synced channels
        targets.append(channel)
    return targets


async def mask_crew_for_voyage_safe(guild: Any, stack: Any, kingdom: Any) -> None:
    """The AT-SEA illusion — the Taverne's own engine, one boat further.

    exploration-retour-v2 (Drasah: « tout masqué, comme la Taverne »):
    once the lines are cast, the crew sees ONLY the boat. Every aboard
    member gets the SURGICAL member-deny layer (the engine's
    role_allow_conflict skips what Discord already hides; the snapshots
    ride the same store, so a restart mid-sea still restores at the
    landing — the blank incident's lesson applies at sea too). The
    boat salon keeps its crew allow (it beats its parent deny)."""
    from botforge.mods.kingdom.tavern_immersion import deny_member_view

    economy = getattr(stack, "economy", None)
    if economy is None:
        return
    try:
        doc = await economy.expedition(str(kingdom.id))
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: mask read failed", exc_info=True)
        return
    ids = [str(doc.get("chef_lord_id", "") or "")] + [
        str(item) for item in doc.get("crew", []) if item
    ]
    ids = [item for item in ids if item]
    members = [m for m in (_guild_member(guild, i) for i in ids) if m is not None]
    if not members:
        return
    salon = getattr(guild, "get_channel", lambda _id: None)(
        int(doc.get("salon_id", 0) or 0)
    )
    writes = 0
    for target in _voyage_mask_targets(guild, salon):
        for member in members:
            try:
                await deny_member_view(target, member)
                writes += 1
            except Exception:  # noqa: BLE001 — best effort per target
                logger.warning(
                    "kingdom exploration: mask write failed on %r",
                    str(getattr(target, "name", "?")),
                    exc_info=True,
                )
    logger.info(
        "kingdom exploration: the crew of %s is at sea (%d mask writes)",
        getattr(kingdom, "name", "?"),
        writes,
    )
    if salon is None:
        return
    try:
        overwrites = _merged_overwrites(salon)
        for member in members:
            overwrites[member] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=True
            )
        await salon.edit(overwrites=overwrites)
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: crew allow on salon failed", exc_info=True)


async def unmask_crew_safe(guild: Any, stack: Any, kingdom: Any, member_ids: list[str]) -> None:
    """Lift the AT-SEA mask — the Taverne way: ONLY our member view deny
    is removed (an unrelated overwrite is never touched), and a
    snapshotless clear rebuilds the realm allow from the realm's own
    member list (the safety net — a restart mid-sea never costs a
    kingdom). Best effort, never raises; the salon dies with the sweep."""
    from botforge.mods.kingdom.tavern_immersion import clear_member_view_deny

    if not member_ids:
        return
    members = [
        m for m in (_guild_member(guild, str(i)) for i in member_ids) if m is not None
    ]
    if not members:
        return
    fell_back = False
    for target in _voyage_mask_targets(guild, None):
        for member in members:
            try:
                if await clear_member_view_deny(target, member):
                    fell_back = True
            except Exception:  # noqa: BLE001
                logger.warning("kingdom exploration: unmask write failed", exc_info=True)
    if fell_back:
        from .realms import restore_realm_member_allow_safe

        for member in members:
            try:
                await restore_realm_member_allow_safe(guild, member)
            except Exception:  # noqa: BLE001
                logger.warning("kingdom exploration: the net rebuild failed", exc_info=True)
    logger.info(
        "kingdom exploration: the crew of %s has landed (mask lifted)",
        getattr(kingdom, "name", "?"),
    )


async def sweep_expedition_salon_safe(guild: Any, salon_id: int) -> None:
    """Delete the boat salon at the journey's end (it never outlives the trip)."""
    if not salon_id:
        return
    channel = getattr(guild, "get_channel", lambda _id: None)(int(salon_id))
    if channel is None:
        return
    try:
        await channel.delete()
        logger.info("kingdom exploration: salon swept (journey over)")
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: salon deletion failed", exc_info=True)


async def announce_depart_safe(guild: Any, kingdom_name: str, locale: str = "fr") -> None:
    """The deliberately VAGUE Géopolitique departure (no lord, no duration)."""
    try:
        from .battle import _geopolitics_channel
        from .phases import _event_card_view

        channel = _geopolitics_channel(guild)
        if channel is None:
            return
        strings = _strings(locale)
        text = str(strings["depart_announce"]).format(kingdom=kingdom_name)
        await channel.send(
            view=_event_card_view("exploration", strings["depart_title"], text)
        )
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: departure announcement failed", exc_info=True)


def return_text(locale: str, kingdom_name: str, kind: str, value: str) -> tuple[str, str, str]:
    """The Géopolitique return card (kind, title, body) — map, civ or compensation."""
    strings = _strings(locale)
    title = str(strings["return_title"])
    if kind == "map":
        return "exploration", title, str(strings["return_announce_map"]).format(
            kingdom=kingdom_name, map=value
        )
    if kind == "civ":
        return "exploration", title, str(strings["return_announce_civ"]).format(
            kingdom=kingdom_name, civ=value
        )
    return "exploration", title, str(strings["return_announce_tech"]).format(
        kingdom=kingdom_name
    )


async def announce_return_safe(
    guild: Any, locale: str, kingdom_name: str, kind: str, value: str
) -> None:
    """The return reaches Géopolitique when the crew LANDS — the « Descendre
    du navire » click alone enacts it. Best effort, never raises."""
    try:
        from .battle import _geopolitics_channel
        from .phases import _event_card_view

        channel = _geopolitics_channel(guild)
        if channel is None:
            return
        _kind, title, body = return_text(locale, kingdom_name, kind, value)
        await channel.send(view=_event_card_view("exploration", title, body))
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: return announcement failed", exc_info=True)


async def open_expedition_salon_safe(guild: Any, stack: Any, kingdom: Any) -> Any | None:
    """Open (or re-open) the kingdom's boat salon — an ORPHAN channel.

    Drasah's touch (23/12): the boat floats alone in the sidebar — no
    category, nothing around it, a deck in the open sea. Visible to the
    kingdom's lords while at dock (each one comes to click ⚓), to the
    crew alone at sea. A leftover empty salon is purged by slug first.
    Returns the channel (None on failure — best effort, never raises)."""
    economy = getattr(stack, "economy", None)
    if economy is None:
        return None
    kingdom_id = str(kingdom.id)
    try:
        doc = await economy.begin_expedition(kingdom_id)
    except Exception as exc:  # noqa: BLE001 — the refusal names its cause
        logger.info(
            "kingdom exploration: boarding refused for %s (%s)", kingdom_id, exc
        )
        return None
    if doc.get("salon_id"):
        channel = getattr(guild, "get_channel", lambda _id: None)(int(doc["salon_id"]))
        if channel is not None:
            await refresh_expedition_panel_safe(guild, stack, kingdom_id)
            return channel
    # a leftover boat from a wiped boarding is purged first — the name
    # is fixed, at most one floats at a time
    from .common import slug

    wanted = slug(EXPEDITION_SALON_NAME)
    for channel in list(getattr(guild, "text_channels", []) or []):
        if slug(getattr(channel, "name", "")) == wanted:
            try:
                await channel.delete()
            except Exception:  # noqa: BLE001
                logger.warning(
                    "kingdom exploration: leftover boat purge failed", exc_info=True
                )
    member_ids: list[int] = []
    for lord in await stack.kingdoms.lords():
        if str(lord.kingdom_id or "") != kingdom_id or lord.left:
            continue
        try:
            member_ids.append(int(lord.id))
        except (TypeError, ValueError):
            logger.warning(
                "kingdom exploration: non-numeric lord id %r skipped", lord.id
            )
    overwrites: dict[Any, discord.PermissionOverwrite] = {}
    everyone = getattr(guild, "default_role", None)
    if everyone is not None:
        overwrites[everyone] = discord.PermissionOverwrite(view_channel=False)
    bot_member = getattr(guild, "me", getattr(guild, "self", None))
    if bot_member is not None:
        overwrites[bot_member] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            manage_channels=True,
            manage_messages=True,
            embed_links=True,
            attach_files=True,
        )
    for member_id in member_ids:
        member = _guild_member(guild, str(member_id))
        if member is not None:
            overwrites[member] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True, send_messages=True
            )
    create = getattr(guild, "create_text_channel", None)
    if create is None:
        return None
    try:
        channel = await create(EXPEDITION_SALON_NAME, overwrites=overwrites)
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: boat creation failed", exc_info=True)
        return None
    strings = _strings("fr")
    names = await _lord_names(stack, kingdom_id)
    try:
        message = await channel.send(
            _panel_text(strings, kingdom, doc, names, stack), view=_panel_view(strings, doc)
        )
        await economy.record_expedition_salon(
            kingdom_id, int(channel.id), int(message.id)
        )
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: panel message failed", exc_info=True)
        await economy.record_expedition_salon(kingdom_id, int(channel.id))
    logger.info("kingdom exploration: the boat of %s is at dock", kingdom_id)
    return channel


async def open_expedition_from_market(
    interaction: discord.Interaction, stack: Any, kingdom: Any
) -> None:
    """The 🚀 Utiliser rewiring: the Explorateur card OPENS the boat.

    The old lord-select flow is retired — the token no longer funds a
    solo 48h lock: it funds a whole JOURNEY. The refusal names its
    cause (at sea, back-but-not-unloaded — with the 🪜 bubble — or the
    exhausted token stock)."""
    expe_strings = _strings(_locale(interaction))
    economy = getattr(stack, "economy", None)
    if economy is None:
        await interaction.followup.send(expe_strings["no_service"], ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True)
    channel = await open_expedition_salon_safe(interaction.guild, stack, kingdom)
    if channel is None:
        note = expe_strings["open_failed"]
        view = None
        try:
            doc = await economy.expedition(str(kingdom.id))
            state = str(doc.get("state", ""))
            if state == "sailing":
                note = expe_strings["already_sailing"]
            elif state == "returned":
                note = expe_strings["returned_note"]
                view = discord.ui.View(timeout=None)
                view.add_item(ExplorationUnloadButton(expe_strings))
            elif not doc:
                note = expe_strings["no_token"]
        except Exception:  # noqa: BLE001
            note = expe_strings["open_failed"]
        try:
            await interaction.followup.send(note, view=view, ephemeral=True)
        except Exception:  # noqa: BLE001
            logger.warning(
                "kingdom exploration: refusal followup failed", exc_info=True
            )
        return
    note = str(expe_strings["open_note"]).format(channel=f"<#{int(channel.id)}>")
    try:
        await interaction.followup.send(note, ephemeral=True)
    except Exception:  # noqa: BLE001
        logger.warning("kingdom exploration: boat link followup failed", exc_info=True)


# ---------------------------------------------------------------------------
# The persistent buttons (restart-proof DynamicItems)
# ---------------------------------------------------------------------------


async def _toggle_callback(interaction: discord.Interaction, which: str) -> None:
    """The chef/crew toggles — one shared body, the engine guards the rest."""
    from .common import wiring

    strings = _strings(_locale(interaction))
    stack = wiring()
    lord = await _require_expedition_lord(interaction, stack, strings)
    if lord is None:
        return
    kingdom_id = str(lord.kingdom_id)
    try:
        if which == "chef":
            doc = await stack.economy.toggle_expedition_chef(kingdom_id, str(lord.id))
            aboard = bool(doc.get("chef_lord_id"))
            note = strings["chef_on" if aboard else "chef_off"]
        else:
            doc = await stack.economy.toggle_expedition_crew(kingdom_id, str(lord.id))
            aboard = str(lord.id) in [str(i) for i in doc.get("crew", [])]
            note = strings["crew_on" if aboard else "crew_off"]
    except Exception as exc:  # noqa: BLE001
        await _note(interaction, _refusal(strings, exc))
        return
    await _note(interaction, note)
    guild = interaction.guild
    if guild is not None:
        await refresh_expedition_panel_safe(guild, stack, kingdom_id)


class ExplorationChefButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:expe:chef$",
):
    """The 🧭 captain toggle — one AVAILABLE defence point, never consumed."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(strings["chef_button"])[:80],
                custom_id="kingdom:expe:chef",
                style=discord.ButtonStyle.primary,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "ExplorationChefButton":
        return cls(_strings(_locale(interaction)))

    async def callback(self, interaction: discord.Interaction) -> None:
        await _toggle_callback(interaction, "chef")


class ExplorationCrewButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:expe:crew$",
):
    """The ⚓ crew toggle — each lord clicks himself aboard, −time per mate."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(strings["crew_button"])[:80],
                custom_id="kingdom:expe:crew",
                style=discord.ButtonStyle.secondary,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "ExplorationCrewButton":
        return cls(_strings(_locale(interaction)))

    async def callback(self, interaction: discord.Interaction) -> None:
        await _toggle_callback(interaction, "crew")


class ExplorationLaunchButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:expe:launch$",
):
    """The ⛵ cast-off — the ONLY step that consumes the token."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(strings["launch_button"])[:80],
                custom_id="kingdom:expe:launch",
                style=discord.ButtonStyle.success,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "ExplorationLaunchButton":
        return cls(_strings(_locale(interaction)))

    async def callback(self, interaction: discord.Interaction) -> None:
        from .common import wiring

        strings = _strings(_locale(interaction))
        stack = wiring()
        lord = await _require_expedition_lord(interaction, stack, strings)
        if lord is None:
            return
        kingdom_id = str(lord.kingdom_id)
        try:
            doc = await stack.economy.launch_expedition(kingdom_id)
        except Exception as exc:  # noqa: BLE001 — every refusal is a note
            await _note(interaction, _refusal(strings, exc))
            return
        kingdom = await _kingdom_of(stack, kingdom_id)
        await _note(interaction, strings["launched"])
        guild = interaction.guild
        if kingdom is not None and guild is not None:
            await mask_crew_for_voyage_safe(guild, stack, kingdom)
            await refresh_expedition_panel_safe(guild, stack, kingdom_id)
            await announce_depart_safe(
                guild, str(getattr(kingdom, "name", "")), _locale(interaction)
            )
        logger.info(
            "kingdom exploration: %s cast off (ends at %s)",
            kingdom_id,
            str(doc.get("ends_at")),
        )


class ExplorationQuitButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:expe:quit$",
):
    """The 🚪 quit — boarding: nothing consumed; at sea the captain alone,
    refund + locks lifted."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(strings["quit_button"])[:80],
                custom_id="kingdom:expe:quit",
                style=discord.ButtonStyle.danger,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "ExplorationQuitButton":
        return cls(_strings(_locale(interaction)))

    async def callback(self, interaction: discord.Interaction) -> None:
        from .common import wiring

        strings = _strings(_locale(interaction))
        stack = wiring()
        lord = await _require_expedition_lord(interaction, stack, strings)
        if lord is None:
            return
        kingdom_id = str(lord.kingdom_id)
        try:
            result = await stack.economy.cancel_expedition(kingdom_id, str(lord.id))
        except Exception as exc:  # noqa: BLE001
            await _note(interaction, _refusal(strings, exc))
            return
        kind = str((result or {}).get("kind", "boarding"))
        salon_id = int((result or {}).get("salon_id", 0) or 0)
        guild = interaction.guild
        if kind == "sailing":
            await _note(interaction, strings["quit_sailing"])
            kingdom = await _kingdom_of(stack, kingdom_id)
            if kingdom is not None and guild is not None:
                await unmask_crew_safe(guild, stack, kingdom, [str(lord.id)])
        else:
            await _note(interaction, strings["quit_boarding"])
        if guild is not None:
            await sweep_expedition_salon_safe(guild, salon_id)


class ExplorationUnloadButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:expe:unload$",
):
    """The 🪜 landing — the crew validates the gain, the salon dies."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(strings["unload_button"])[:80],
                custom_id="kingdom:expe:unload",
                style=discord.ButtonStyle.success,
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Item[Any],
        match: re.Match[str],
        /,
    ) -> "ExplorationUnloadButton":
        return cls(_strings(_locale(interaction)))

    async def callback(self, interaction: discord.Interaction) -> None:
        from .common import wiring

        strings = _strings(_locale(interaction))
        stack = wiring()
        lord = await _require_expedition_lord(interaction, stack, strings)
        if lord is None:
            return
        kingdom_id = str(lord.kingdom_id)
        try:
            claimed = await stack.economy.claim_expedition_return(
                kingdom_id, str(lord.id)
            )
        except Exception as exc:  # noqa: BLE001
            await _note(interaction, _refusal(strings, exc))
            return
        await _note(interaction, strings["claimed"])
        guild = interaction.guild
        kingdom = await _kingdom_of(stack, kingdom_id)
        aboard = [str(item) for item in (claimed or {}).get("crew", []) if item]
        chef = str((claimed or {}).get("chef_lord_id", "") or "")
        ids = ([chef] if chef else []) + aboard
        if guild is not None and kingdom is not None:
            await unmask_crew_safe(guild, stack, kingdom, ids)
            await announce_return_safe(
                guild,
                _locale(interaction),
                str(getattr(kingdom, "name", "")),
                str((claimed or {}).get("gain_kind", "") or ""),
                str((claimed or {}).get("gain_value", "") or ""),
            )
        if guild is not None:
            await sweep_expedition_salon_safe(
                guild, int((claimed or {}).get("salon_id", 0) or 0)
            )


async def _require_expedition_lord(
    interaction: discord.Interaction, stack: Any, strings: dict[str, str]
) -> Any:
    from .common import lord_of

    lord = await lord_of(stack.kingdoms, str(interaction.user.id), interaction)
    if lord is None or getattr(lord, "kingdom_id", None) is None:
        await _note(interaction, strings["not_a_lord"])
        return None
    return lord


async def _kingdom_of(stack: Any, kingdom_id: str) -> Any:
    try:
        return next(
            (
                k
                for k in await stack.kingdoms.kingdoms()
                if str(k.id) == str(kingdom_id)
            ),
            None,
        )
    except Exception:  # noqa: BLE001
        return None


def _refusal(strings: dict[str, str], exc: Exception) -> str:
    raw = str(exc).strip()
    return str(strings["refused"]).format(error=(raw[:120] or "…"))


async def _note(interaction: discord.Interaction, text: str) -> None:
    try:
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(text, ephemeral=True)
    except Exception:  # noqa: BLE001 — the note never breaks the flow
        try:
            await interaction.followup.send(text, ephemeral=True)
        except Exception:  # noqa: BLE001
            logger.warning("kingdom exploration: note followup failed", exc_info=True)


# ---------------------------------------------------------------------------
# The tick hooks (the auto-launch and the resolve ride the economy pass)
# ---------------------------------------------------------------------------


async def handle_auto_launches(bot: Any, stack: Any, launches: list[Any]) -> None:
    """The tick's auto-launches: cast-off without a click — the mask, the
    panel and the VAGUE departure all ride; the cancelled boardings
    sweep their boat."""
    for kingdom, kind, _value, salon_id in launches:
        for guild in list(getattr(bot, "guilds", []) or []):
            kingdom_id = str(getattr(kingdom, "id", ""))
            if kind == "launched":
                await mask_crew_for_voyage_safe(guild, stack, kingdom)
                await refresh_expedition_panel_safe(guild, stack, kingdom_id)
                try:
                    from .phases import _guild_locale

                    locale = await _guild_locale(bot, str(guild.id))
                except Exception:  # noqa: BLE001
                    locale = "fr"
                await announce_depart_safe(
                    guild, str(getattr(kingdom, "name", "")), locale
                )
            elif kind == "cancelled":
                await sweep_expedition_salon_safe(guild, int(salon_id or 0))


async def handle_returns(bot: Any, stack: Any, returns: list[Any]) -> None:
    """The tick's resolves: the returned face lands in the boat salon —
    the crew unloads it with 🪜 (no auto-fallback, Drasah's call)."""
    for kingdom, _kind, _value, salon_id in returns:
        for guild in list(getattr(bot, "guilds", []) or []):
            await refresh_expedition_panel_safe(
                guild, stack, str(getattr(kingdom, "id", ""))
            )


def exploration_dynamic_items() -> tuple:
    """The Exploration's persistent buttons."""
    return (
        ExplorationChefButton,
        ExplorationCrewButton,
        ExplorationLaunchButton,
        ExplorationQuitButton,
        ExplorationUnloadButton,
    )
