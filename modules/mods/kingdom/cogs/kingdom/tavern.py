"""The 🍺 Taverne & the 🗡️ Chef Mercenaire (P4.4, #368).

The Taverne is the lords' purse-and-drinks window (taverne-v1): one
purse line, one select of the catalog's drinks (the price and the
combat lock are DATA), one confirm card — the engine debits and poses
the locks, the surface only renders. The Chef Mercenaire stands in
the same Taverne (chef-mercenaire-v1): the live market's lots with
their current highest bid, one bid ladder (the amount strictly above
the highest, capped by the purse — the escrow debits at once), one
withdraw (the escrow refunds). Every engine refusal is a note.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import discord

from .common import lord_of, open_unique_ephemeral, strings_for, surface, wiring

logger = logging.getLogger("kingdom.tavern")


def _civ_names(stack: Any) -> dict[str, str]:
    catalog = getattr(stack.config, "civilizations", ()) or ()
    return {str(civ.key): str(getattr(civ, "display_name", civ.key)) for civ in catalog}


def _error_note(exc: Exception, strings: dict[str, str]) -> str:
    """Every engine refusal is a note — the strings carry the common ones."""
    from botforge.mods.kingdom.mercenary import (
        MercenaryAlreadyHeldError,
        MercenaryInsufficientPurseError,
        MercenaryMarketClosedError,
        MercenarySeasonClosedError,
        MercenarySoldError,
    )
    from botforge.mods.kingdom.service import NoSeasonError
    from botforge.mods.kingdom.tavern import (
        TavernCooldownError,
        TavernInsufficientPurseError,
        TavernSeasonClosedError,
    )

    if isinstance(exc, NoSeasonError):
        return str(strings["tavern_no_season"])
    if isinstance(exc, (TavernSeasonClosedError, MercenarySeasonClosedError)):
        return str(strings["tavern_season_closed"])
    if isinstance(exc, TavernCooldownError):
        return str(strings["tavern_cooldown_note"])
    if isinstance(exc, (TavernInsufficientPurseError, MercenaryInsufficientPurseError)):
        return str(strings["tavern_no_purse"])
    if isinstance(exc, MercenaryMarketClosedError):
        return str(strings["mercenary_closed_note"])
    if isinstance(exc, MercenarySoldError):
        return str(strings["mercenary_sold"])
    if isinstance(exc, MercenaryAlreadyHeldError):
        return str(strings["mercenary_already_held"])
    return str(strings["tavern_error"]).format(str(exc)[:150])


# ---------------------------------------------------------------------------
# The Taverne (the purse + the drinks)
# ---------------------------------------------------------------------------


def _drinks_options(stack: Any, strings: dict[str, str]) -> list[discord.SelectOption]:
    catalog = getattr(getattr(stack.config, "tavern", None), "drinks", ()) or ()
    return [
        discord.SelectOption(
            label=str(strings["tavern_drink_line"]).format(drink.label, drink.price)[:100],
            value=str(drink.key)[:100],
            description=str(strings["tavern_lock_line"]).format(int(drink.lock_minutes))[:100],
        )
        for drink in catalog
    ][:25]


async def _vin_whisper_safe(stack: Any, strings: dict[str, str]) -> str:
    """The 🍷 vin's effect — the SECRET truth of the taverne.

    taverne-vin-expedition-v1 (Drasah 23/12): the drawn Expédition hour
    is PROGRAMMED but secret — and the vin CONSULTS it. The drunk
    whispers the TRUE day and hour, in a rumor's voice: the players
    think a drunk is a drunk, the design keeps its secret. Best effort
    — no draw reachable, the mumble says nothing (the écu was still
    honestly spent: the effect texts never promise a schedule)."""
    try:
        from botforge.mods.kingdom.game_clock import game_now

        ffa = await stack.ffa.draw_or_get(game_now())
        if ffa is None:
            return str(strings["tavern_rumor_vin_empty"])
        tz = "Europe/Paris"
        try:
            from zoneinfo import ZoneInfo

            start = ffa.start_at.astimezone(ZoneInfo(tz))
        except Exception:  # noqa: BLE001 — the whisper never breaks the pour
            start = ffa.start_at
        days = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
        day = days[start.weekday()]
        return str(strings["tavern_rumor_vin"]).format(day, start.hour)
    except Exception:  # noqa: BLE001
        return str(strings["tavern_rumor_vin_empty"])



async def _verre_rumor_safe(
    stack: Any, lord: Any, strings: dict[str, str]
) -> str:
    """Le 🍺 verre's effect — la fenêtre d'écoute des rumeurs.

    taverne-verre-v1 (Drasah 23/12) : les attaques PROGRAMMÉES (la
    planification 24h de « Déclarer une attaque ») sont lues — le
    verre souffle QUI complote contre ton royaume et QUELS territoires
    sont visés, dans une voix de comptoir (évasive, jamais certaine
    — la rumeur reste une rumeur, mais elle dit vrai)."""
    try:
        kingdom_id = str(lord.kingdom_id or "")
        if not kingdom_id:
            return str(strings["tavern_rumor_verre_empty"])
        own_maps = {
            str(territory.map_key)
            for territory in await stack.territories.territories()
            if str(territory.owner_kingdom_id) == kingdom_id
        }
        kingdoms = {str(k.id): k for k in await stack.kingdoms.kingdoms()}
        map_names = {
            str(entry.key): str(getattr(entry, "display_name", entry.key))
            for entry in (getattr(stack.config, "maps", ()) or ())
        }
        rumors: list[str] = []
        for plan in await stack.attacks.plans():
            if str(getattr(plan, "state", "")) != "planned":
                continue
            if str(plan.kingdom_id or "") == kingdom_id:
                continue
            targets = [
                map_names.get(str(choice), str(choice))
                for choice in (plan.choices or [])
                if str(choice) in own_maps
            ]
            if not targets:
                continue
            attacker = kingdoms.get(str(plan.kingdom_id))
            attacker_name = str(getattr(attacker, "name", plan.kingdom_id)) if attacker else str(plan.kingdom_id)
            rumors.append(
                str(strings["tavern_rumor_verre_line"]).format(
                    kingdom=attacker_name, maps=", ".join(targets)
                )
            )
        if not rumors:
            return str(strings["tavern_rumor_verre_empty"])
        return str(strings["tavern_rumor_verre"]).format(
            lines="\n".join(rumors), count=len(rumors)
        )
    except Exception:  # noqa: BLE001 — la rumeur ne casse jamais le versement
        return str(strings["tavern_rumor_verre_empty"])

async def _alcool_deck_pick_safe(
    stack: Any, target: discord.Interaction, lord: Any, strings: dict[str, str]
) -> None:
    """taverne-alcool-v1 (Drasah 23/12) : l'alcool propose les maps non
    sorties — la choisie monte sur la PILE du royaume (le dessus
    sortira en premier à la prochaine révélation : l'Exploration, le
    faucon)."""
    drawn = await stack.territories.drawn_map_keys()
    pool = [
        entry
        for entry in (getattr(stack.config, "maps", ()) or ())
        if str(entry.key) not in drawn
    ][:25]
    if not pool:
        await target.followup.send(str(strings["tavern_alcool_empty"]), ephemeral=True)
        return
    select: discord.ui.Select[Any] = discord.ui.Select(
        custom_id="kingdom:tavern:alcoolpick",
        placeholder=str(strings["tavern_alcool_prompt"])[:100],
        options=[
            discord.SelectOption(
                label=str(getattr(entry, "display_name", entry.key))[:100],
                value=str(entry.key)[:100],
            )
            for entry in pool
        ],
    )

    async def on_pick(pick: discord.Interaction) -> None:
        values = getattr(pick, "data", None) or {}
        chosen = [str(v) for v in values.get("values", [])]
        if not chosen:
            return
        try:
            deck = await stack.economy.push_map_deck(
                str(lord.kingdom_id), str(lord.id), chosen[0]
            )
        except Exception as exc:  # noqa: BLE001
            await pick.response.send_message(
                str(strings["tavern_error"]).format(str(exc)[:150]), ephemeral=True
            )
            return
        entry = next(
            (e for e in pool if str(e.key) == chosen[0]),
            None,
        )
        label = str(getattr(entry, "display_name", chosen[0])) if entry else chosen[0]
        note = str(strings["tavern_alcool_note"]).format(map=label, count=len(deck))
        await pick.response.send_message(note, ephemeral=True)

    select.callback = on_pick  # type: ignore[method-assign, assignment]
    from .common import surface

    await target.followup.send(
        str(strings["tavern_alcool_intro"]),
        view=surface(
            "panel:mod:kingdom:tavern",
            discord.ui.ActionRow(select),
        ),
        ephemeral=True,
    )
def _tavern_view(stack: Any, lord: Any, strings: dict[str, str]) -> discord.ui.LayoutView:
    """The Taverne window — the purse and the honest comptoir.

    comptoir-honnete-v2 (Drasah 23/12): the 🍷 vin's effect is WIRED —
    the pour returns for the wired drinks ONLY (the vin today); the
    verre and the alcool stay listed with the tenancier's word (their
    tranches will come). A payable drink with no effect stays a trap
    — the rule survives the first pour.
    """
    from botforge.mods.kingdom.game_clock import game_now

    now_ts = int(game_now().timestamp())
    purse = int(getattr(lord, "purse", 0) or 0)
    lines = [f"## {strings['tavern_title']}", str(strings["tavern_purse"]).format(purse)]
    cooldown = getattr(lord, "tavern_next_drink_at", None)
    if cooldown is not None and int(cooldown) > now_ts:
        lines.append(str(strings["tavern_cooldown"]).format(int(cooldown)))
    locked = getattr(lord, "tavern_locked_until", None)
    if locked is not None and int(locked) > now_ts:
        lines.append(str(strings["tavern_locked"]).format(int(locked)))
    wired = ("verre", "vin", "alcool")  # comptoir-honnete-v2 (le verre : les rumeurs ; l'alcool : la pile)
    pourable: list[Any] = []
    for drink in (getattr(getattr(stack.config, "tavern", None), "drinks", ()) or ()):
        effect = strings.get(f"tavern_effect_{drink.key}", strings["tavern_effect_generic"])
        line = str(strings["tavern_drink_line"]).format(drink.label, drink.price)
        if str(drink.key) in wired:
            pourable.append(drink)
        else:
            line += f" · {strings['tavern_menu_soon']}"
        lines.append(line + f" · verrou {drink.lock_minutes} min — {effect}")
    lines.append("")
    if not pourable:
        lines.append(str(strings["tavern_menu_closed"]))
        from .common import surface

        return surface(
            "panel:mod:kingdom:tavern",
            discord.ui.TextDisplay("\n".join(lines)),
        )
    select: discord.ui.Select[Any] = discord.ui.Select(
        custom_id="kingdom:attack:tavernpick",
        placeholder=str(strings["tavern_select"])[:100],
        options=[
            discord.SelectOption(
                label=str(strings["tavern_drink_line"]).format(d.label, d.price)[:100],
                value=str(d.key)[:100],
                description=str(strings["tavern_lock_line"]).format(int(d.lock_minutes))[:100],
            )
            for d in pourable
        ][:25],
    )

    async def on_pick(target: discord.Interaction) -> None:
        values = getattr(target, "data", None) or {}
        chosen = [str(v) for v in values.get("values", [])]
        if not chosen:
            return
        drink = next(
            (
                d
                for d in pourable
                if str(d.key) == chosen[0]
            ),
            None,
        )
        if drink is None:
            return
        body = (
            f"## {strings['tavern_confirm_title']}\n"
            f"**{drink.label}**\n"
            f"{str(strings['tavern_confirm_sub']).format(drink.price, drink.lock_minutes)}"
        )
        yes: discord.ui.Button[Any] = discord.ui.Button(
            label=str(strings["tavern_yes"])[:80],
            custom_id="kingdom:attack:taveryes",
            style=discord.ButtonStyle.success,
        )

        async def on_yes(target: discord.Interaction) -> None:
            await target.response.defer()
            try:
                lord_after, drink_after = await stack.tavern.buy_drink(
                    str(target.user.id), chosen[0]
                )
            except Exception as exc:  # noqa: BLE001 — every refusal is a note
                await target.followup.send(_error_note(exc, strings), ephemeral=True)
                return
            note = str(strings["tavern_drunk"]).format(
                drink_after.label, int(lord_after.purse)
            )
            if str(drink_after.key) == "vin":
                note += "\n\n" + await _vin_whisper_safe(stack, strings)
            if str(drink_after.key) == "verre":
                note += "\n\n" + await _verre_rumor_safe(stack, lord_after, strings)
            try:
                await target.edit_original_response(content=note, view=None)
            except Exception:
                await target.followup.send(note, ephemeral=True)
            if str(drink_after.key) == "alcool":
                # taverne-alcool-v1 : la map choisie monte sur la PILE du
                # royaume — le dessus sortira en premier (LIFO, Drasah).
                try:
                    await _alcool_deck_pick_safe(stack, target, lord_after, strings)
                except Exception:  # noqa: BLE001 — never break the pour
                    logger.warning("kingdom: the alcool deck pick failed", exc_info=True)

        yes.callback = on_yes  # type: ignore[method-assign, assignment]
        no: discord.ui.Button[Any] = discord.ui.Button(
            label=str(strings["tavern_no"])[:80],
            custom_id="kingdom:attack:tavernno",
            style=discord.ButtonStyle.secondary,
        )
        no.callback = lambda target: target.response.defer()  # type: ignore[method-assign, assignment]
        row = discord.ui.ActionRow(select)
        from .common import surface

        await target.response.edit_message(
            content=body,
            view=surface(
                "panel:mod:kingdom:tavern",
                discord.ui.TextDisplay(body),
                row,
                discord.ui.ActionRow(yes, no),
            ),
        )

    select.callback = on_pick  # type: ignore[method-assign, assignment]
    from .common import surface

    return surface(
        "panel:mod:kingdom:tavern",
        discord.ui.TextDisplay("\n".join(lines)),
        discord.ui.ActionRow(select),
    )


def _tavern_view_legacy(stack: Any, lord: Any, strings: dict[str, str]) -> discord.ui.LayoutView:
    """The pour window — kept for the day the tranche-2 effects land."""
    from botforge.mods.kingdom.game_clock import game_now

    now_ts = int(game_now().timestamp())
    purse = int(getattr(lord, "purse", 0) or 0)
    lines = [f"## {strings['tavern_title']}", str(strings["tavern_purse"]).format(purse)]
    cooldown = getattr(lord, "tavern_next_drink_at", None)
    if cooldown is not None and int(cooldown) > now_ts:
        lines.append(str(strings["tavern_cooldown"]).format(int(cooldown)))
    locked = getattr(lord, "tavern_locked_until", None)
    if locked is not None and int(locked) > now_ts:
        lines.append(str(strings["tavern_locked"]).format(int(locked)))
    select: discord.ui.Select[Any] = discord.ui.Select(
        custom_id="kingdom:attack:tavernpick",
        placeholder=str(strings["tavern_select"])[:100],
        options=_drinks_options(stack, strings),
    )

    async def on_pick(target: discord.Interaction) -> None:
        values = getattr(target, "data", None) or {}
        chosen = [str(v) for v in values.get("values", [])]
        if not chosen:
            return
        drink = next(
            (
                drink
                for drink in (getattr(getattr(stack.config, "tavern", None), "drinks", ()) or ())
                if str(drink.key) == chosen[0]
            ),
            None,
        )
        if drink is None:
            return
        body = (
            f"## {strings['tavern_confirm_title']}\n"
            f"**{drink.label}**\n"
            f"{str(strings['tavern_confirm_sub']).format(drink.price, drink.lock_minutes)}"
        )
        yes: discord.ui.Button[Any] = discord.ui.Button(
            label=str(strings["tavern_yes"])[:80],
            custom_id="kingdom:attack:taveryes",
            style=discord.ButtonStyle.success,
        )
        async def on_yes(target: discord.Interaction) -> None:
            await target.response.defer()
            try:
                lord_after, drink_after = await stack.tavern.buy_drink(
                    str(target.user.id), chosen[0]
                )
            except Exception as exc:  # noqa: BLE001 — every refusal is a note
                await target.followup.send(_error_note(exc, strings), ephemeral=True)
                return
            note = str(strings["tavern_drunk"]).format(
                drink_after.label, int(lord_after.purse)
            )
            try:
                await target.edit_original_response(content=note, view=None)
            except Exception:
                await target.followup.send(note, ephemeral=True)

        yes.callback = on_yes  # type: ignore[method-assign, assignment]
        from .common import surface

        view = surface(
            "panel:mod:kingdom:tavern:confirm",
            discord.ui.TextDisplay(body),
            discord.ui.ActionRow(yes),
        )
        await target.response.edit_message(content=None, view=view)

    select.callback = on_pick  # type: ignore[method-assign, assignment]
    from .common import surface

    return surface(
        "panel:mod:kingdom:tavern",
        discord.ui.TextDisplay("\n".join(lines)),
        discord.ui.ActionRow(select),
    )


# ---------------------------------------------------------------------------
# The Chef Mercenaire (the lots + the bid ladder)
# ---------------------------------------------------------------------------


def _market_lines(doc: dict[str, Any], strings: dict[str, str], names: dict[str, str]) -> list[str]:
    """The Chief's table — every unsold contract at its drawn price (v2)."""
    lines = [f"## {strings['mercenary_title']}"]
    for lot in doc.get("lots", []):
        if bool(lot.get("sold", False)):
            continue
        civ = names.get(str(lot.get("civ")), str(lot.get("civ")))
        lines.append(
            str(strings["mercenary_lot_line"]).format(civ, int(lot.get("price", 0) or 0), int(lot.get("uses", 0) or 0))
        )
    if doc.get("closed", False):
        lines.append(str(strings["mercenary_closed_note"]))
    return lines


def _mercenary_view(
    stack: Any,
    doc: dict[str, Any],
    lord: Any,
    strings: dict[str, str],
) -> discord.ui.LayoutView:
    """The stand's window — the table, a pick, a firm signature (v2).

    chef-mercenaire-v2 (Drasah 22/12): no bids, no ladder, no withdraw —
    the Chief's contracts at their drawn prices, one select, one
    confirm, and the signature is FIRM: the signing lord's purse pays,
    the contract belongs to his kingdom.
    """
    names = _civ_names(stack)
    from .common import surface

    lines = _market_lines(doc, strings, names)
    from .tavern_art import taverne_art_item

    merc_art = taverne_art_item("mercenaire")
    head: list[Any] = [discord.ui.MediaGallery(merc_art)] if merc_art is not None else []
    if bool(doc.get("closed", False)):
        return surface(
            "panel:mod:kingdom:mercenary",
            *head,
            discord.ui.TextDisplay("\n".join(lines)),
        )

    options = [
        discord.SelectOption(
            label=str(names.get(str(lot.get("civ")), str(lot.get("civ"))))[:100],
            value=str(lot.get("civ"))[:100],
        )
        for lot in doc.get("lots", [])
        if not bool(lot.get("sold", False))
    ][:25]
    select: discord.ui.Select[Any] = discord.ui.Select(
        custom_id="kingdom:attack:mercenarylot",
        placeholder=str(strings["mercenary_select_lot"])[:100],
        options=options,
    )

    async def on_lot(target: discord.Interaction) -> None:
        values = getattr(target, "data", None) or {}
        chosen = [str(v) for v in values.get("values", [])]
        if not chosen:
            return
        civ = chosen[0]
        lot = next(
            (
                item
                for item in doc.get("lots", [])
                if str(item.get("civ")) == civ and not bool(item.get("sold", False))
            ),
            None,
        )
        if lot is None:
            await target.response.edit_message(
                content=str(strings["mercenary_sold"]), view=None
            )
            return
        body = (
            f"## {strings['mercenary_confirm_title']}\n"
            f"**{names.get(civ, civ)}**\n"
            f"{str(strings['mercenary_confirm_sub']).format(int(lot.get('price', 0) or 0), int(lot.get('uses', 0) or 0))}"
        )
        yes: discord.ui.Button[Any] = discord.ui.Button(
            label=str(strings["mercenary_yes"])[:80],
            custom_id="kingdom:attack:mercenyes",
            style=discord.ButtonStyle.success,
        )

        async def on_yes(target: discord.Interaction) -> None:
            await target.response.defer()
            try:
                lord_after, lot_after = await stack.mercenary.buy_contract(
                    str(target.user.id), civ
                )
            except Exception as exc:  # noqa: BLE001 — every refusal is a note
                await target.followup.send(_error_note(exc, strings), ephemeral=True)
                return
            note = str(strings["mercenary_bought"]).format(
                names.get(civ, civ),
                int(lot_after.get("uses", 0) or 0),
                int(lord_after.purse),
            )
            try:
                await target.edit_original_response(content=note, view=None)
            except Exception:
                await target.followup.send(note, ephemeral=True)

        yes.callback = on_yes  # type: ignore[method-assign, assignment]
        from .common import surface as _surface

        confirm = _surface(
            "panel:mod:kingdom:mercenary:ladder",
            discord.ui.TextDisplay(body),
            discord.ui.ActionRow(yes),
        )
        await target.response.edit_message(content=None, view=confirm)

    select.callback = on_lot  # type: ignore[method-assign, assignment]
    from .common import surface

    return surface(
        "panel:mod:kingdom:mercenary",
        *head,
        discord.ui.TextDisplay("\n".join(lines)),
        discord.ui.ActionRow(select),
    )


# ---------------------------------------------------------------------------
# The panel buttons
# ---------------------------------------------------------------------------


class TavernButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:attack:tavern$",
):
    """The 🍺 « Taverne » button of the declare panel."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:attack:tavern",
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
    ) -> TavernButton:
        return cls(strings_for(interaction)["tavern_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        # Affaire 39 : le bouton du panneau d'attaque et le pin de la
        # Taverne partagent LE MÊME corps (un seul code, deux surfaces).
        await _open_tavern_menu(interaction)


class MercenaryButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:attack:mercenary$",
):
    """The 🗡️ « Mercenaires » button of the declare panel."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:attack:mercenary",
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
    ) -> MercenaryButton:
        return cls(strings_for(interaction)["mercenary_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        stack = wiring()
        if stack is None:
            await open_unique_ephemeral(interaction, strings["plan_no_service"])
            return
        lord = await lord_of(stack.kingdoms, str(interaction.user.id), interaction)
        if lord is None or getattr(lord, "kingdom_id", None) is None:
            await open_unique_ephemeral(interaction, strings["not_a_lord"])
            return
        try:
            doc = await stack.mercenary.ensure_market()
        except Exception:  # noqa: BLE001 — a read failure is a note, never a crash
            doc = None
        if not doc or bool(doc.get("closed", False)):
            await open_unique_ephemeral(interaction, strings["mercenary_none"])
            return
        await open_unique_ephemeral(
            interaction, view=_mercenary_view(stack, doc, lord, strings)
        )


# ---------------------------------------------------------------------------
# The pinned Taverne panel (Affaire 39 — the salon's own surface)
# ---------------------------------------------------------------------------


async def build_tavern_panel(guild_id: str) -> discord.ui.LayoutView:
    """The pinned Taverne panel (deployed by the static-pin core seam).

    taverne-seuil-v1 (Drasah 20/12) : le pin est la DEVANTURE — l'art
    de l'entrée, le titre, un mot d'intro et UNE seule porte, le bouton
    🍺 « Entrer dans la Taverne ». L'intérieur entier (l'art du
    comptoir, l'intro RP, les règles, les boissons, la bourse, le Chef
    Mercenaire) vit dans la fenêtre éphémère du bouton : le joueur ne
    voit la salle qu'en franchissant le seuil, jamais d'aplatissement.
    Les surfaces assemblées restent les mêmes fenêtres éphémères
    (zéro duplication) ; le Chef Mercenaire reste le bouton enregistré
    (un seul DynamicItem, deux surfaces).
    """
    from .panel import _guild_locale
    from .strings import strings
    from .tavern_art import taverne_art_item

    locale = await _guild_locale(guild_id)
    strings_map = strings(locale[:2])
    # taverne-seuil-v1 (Drasah 20/12) : la DEVANTURE — l'art de
    # l'entrée et UNE seule porte. L'intérieur (comptoir, règles,
    # boissons, bourse, Mercenaires) ne se révèle qu'en franchissant le
    # seuil : la fenêtre éphémère du bouton. Le passant voit la façade.
    items: list[Any] = []
    art = taverne_art_item("entree")
    if art is not None:
        items.append(discord.ui.MediaGallery(art))
    items.extend(
        [
            discord.ui.TextDisplay(f"# {strings_map['tavern_pin_title']}"),
            discord.ui.TextDisplay(str(strings_map["tavern_pin_intro"])),
            discord.ui.Separator(),
            discord.ui.ActionRow(
                TavernEnterButton(strings_map["tavern_enter_button"]),
            ),
        ]
    )
    return surface("panel:mod:kingdom:tavern:pin", *items)


class TavernExitButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:tavern:exit$",
):
    """taverne-immersion-v1 (Drasah 20/12) : le 🚪 « Sortir » du comptoir.

    La sortie est ATOMIQUE : le rôle part d'abord (retrouvé sur
    échec — un échec dur laisse le joueur COHÉRENT à l'intérieur),
    puis la cour se rend — chaque deny membre rend ce que l'entrée
    avait trouvé (le snapshot), le royaume du joueur survit à
    l'ivresse.
    """

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(label)[:80],
                custom_id="kingdom:tavern:exit",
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
    ) -> TavernExitButton:
        return cls(strings_for(interaction)["tavern_exit_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        guild = interaction.guild
        role_id = await _tavern_inside_role_id(interaction.client, str(guild.id)) if guild else None
        role = guild.get_role(int(role_id)) if guild and role_id else None
        if guild is None or role is None:
            await interaction.response.defer(ephemeral=True)
            await open_unique_ephemeral(interaction, strings["tavern_exit_note"])
            return
        # the silence of the doors (Drasah 22/12) — and the SAFETY NET:
        # the exit never drops a realm allow silently, snapshot or not.
        await interaction.response.defer()
        from botforge.mods.kingdom.tavern_immersion import exit_tavern

        from .realms import restore_realm_member_allow_safe

        await exit_tavern(
            guild,
            interaction.user,
            role,
            await _taverne_category_id(guild),
            restore=restore_realm_member_allow_safe,
        )


async def _open_tavern_menu(interaction: discord.Interaction) -> None:
    """The shared « Demander à boire » body (pin + attack panel button)."""
    strings = strings_for(interaction)
    stack = wiring()
    if stack is None:
        await open_unique_ephemeral(interaction, strings["plan_no_service"])
        return
    lord = await lord_of(stack.kingdoms, str(interaction.user.id), interaction)
    if lord is None or getattr(lord, "kingdom_id", None) is None:
        await open_unique_ephemeral(interaction, strings["not_a_lord"])
        return
    await open_unique_ephemeral(
        interaction, view=_tavern_view(stack, lord, strings)
    )


class TavernMenuButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:tavern:menu$",
):
    """The 🍺 « Demander à boire » button of the pinned Taverne panel."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:tavern:menu",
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
    ) -> TavernMenuButton:
        return cls(strings_for(interaction)["tavern_menu_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await _open_tavern_menu(interaction)


class TavernInfoButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:tavern:info$",
):
    """The 🗣️ « Demander un renseignement » button — what each drink does."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:tavern:info",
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
    ) -> TavernInfoButton:
        return cls(strings_for(interaction)["tavern_info_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        stack = wiring()
        if stack is None:
            await open_unique_ephemeral(interaction, strings["plan_no_service"])
            return
        lines = [strings["tavern_info_rp"], "", strings["tavern_info_header"]]
        for drink in getattr(getattr(stack.config, "tavern", None), "drinks", ()) or ():
            effect = strings.get(f"tavern_effect_{drink.key}", strings["tavern_effect_generic"])
            lines.append(
                str(strings["tavern_info_line"]).format(
                    drink.label, effect, int(drink.lock_minutes)
                )
            )
        await open_unique_ephemeral(
            interaction, view=surface("panel:mod:kingdom:tavern:info", discord.ui.TextDisplay("\n".join(lines)))
        )


class TavernPurseButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:tavern:purse$",
):
    """The 💰 « Regarder sa bourse » button — the live purse note."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:tavern:purse",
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
    ) -> TavernPurseButton:
        return cls(strings_for(interaction)["tavern_purse_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        stack = wiring()
        if stack is None:
            await open_unique_ephemeral(interaction, strings["plan_no_service"])
            return
        lord = await lord_of(stack.kingdoms, str(interaction.user.id), interaction)
        if lord is None:
            await open_unique_ephemeral(interaction, strings["not_a_lord"])
            return
        await open_unique_ephemeral(
            interaction, content=str(strings["tavern_purse_line"]).format(int(getattr(lord, "purse", 0) or 0))
        )


class TavernEnterButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:tavern:enter$",
):
    """taverne-seuil-v1 (Drasah 20/12) : le 🍺 « Entrer dans la Taverne » du pin.

    La porte s'ouvre sur l'INTÉRIEUR : l'art du COMPTOIR, l'intro RP,
    les règles, puis les boutons de la salle (menu / mercenaire /
    info / bourse) — zéro duplication, la fenêtre ne fait qu'assembler
    les surfaces existantes. Le seuil est une règle de jeu : la salle
    ne se voit qu'une fois entré.
    """

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=str(label)[:80],
                custom_id="kingdom:tavern:enter",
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
    ) -> TavernEnterButton:
        return cls(strings_for(interaction)["tavern_enter_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        """taverne-immersion-v1 (Drasah 20/12) : the door is PHYSICAL.

        Entering gives the invisible tavern_inside role (the band of
        the private Taverne category) and blinds the member on every
        other category — the insider sees ONLY the Taverne. Without the
        provisioned door (no role/category yet), the ephemeral interior
        stays the fallback — never a dead button.
        """
        strings = strings_for(interaction)
        guild = interaction.guild
        role_id = await _tavern_inside_role_id(interaction.client, str(guild.id)) if guild else None
        role = guild.get_role(int(role_id)) if guild and role_id else None
        category_id = await _taverne_category_id(guild) if guild else None
        if guild is None or role is None or category_id is None:
            # the door is not provisioned yet — a NOTE, never a window:
            # the button's ONLY job is the role (Drasah 20/12).
            await interaction.response.defer(ephemeral=True)
            await open_unique_ephemeral(interaction, strings["tavern_door_not_ready"])
            return
        # the silence of the doors (Drasah 22/12): the world's change IS
        # the answer — the role lands, the court vanishes, the Taverne
        # appears. A note would speak into a room the door just closed.
        await interaction.response.defer()
        from botforge.mods.kingdom.tavern_immersion import enter_tavern

        await enter_tavern(guild, interaction.user, role, category_id)


async def _tavern_inside_role_id(client: Any, guild_id: str) -> str | None:
    """Resolve the declared tavern_inside role (the door), None when unreadable."""
    roles_service = getattr(client, "mod_roles_service", None)
    if roles_service is None:
        return None
    try:
        role_id = await roles_service.resolve_role_id(guild_id, "kingdom", "tavern_inside")
    except Exception:
        return None
    return str(role_id) if role_id and str(role_id).isdigit() else None


async def _taverne_category_id(guild: Any) -> int | None:
    """The interior category's id — derived from the comptoir salon.

    The group categories are stored under their DISPLAY names
    (cat:🍺 Taverne), a rename-fragile key (the night's door-key
    lesson): the comptoir salon resolves by its PLAIN key — the same
    seam the pins ride, proven in flight — and its category IS the
    interior.
    """
    from botforge.discord.ui.panels_provisioning import stored_channel_id

    stored = await stored_channel_id(str(getattr(guild, "id", "")), "mod/kingdom", "comptoir")
    if not (stored and str(stored).isdigit()):
        return None
    channel = getattr(guild, "get_channel", lambda _cid: None)(int(stored))
    category = getattr(channel, "category", None)
    return getattr(category, "id", None)


async def sweep_tavern_zone(bot: Any, guild: Any) -> None:
    """Converge the immersion's member layer (the self-heal rattrapage).

    taverne-immersion-v1 (Drasah 20/12): every insider's member denies
    re-converge, every stale deny sweeps — a half-done enter/exit (a
    429, a crash) heals at the pass, never at the player's expense.
    """
    role_id = await _tavern_inside_role_id(bot, str(getattr(guild, "id", "")))
    role = guild.get_role(int(role_id)) if role_id else None
    if role is None:
        return
    from botforge.mods.kingdom.tavern_immersion import sweep_member_denies

    from .realms import restore_realm_member_allow_safe

    await sweep_member_denies(
        guild,
        role,
        await _taverne_category_id(guild),
        restore=restore_realm_member_allow_safe,
    )


async def build_comptoir_panel(guild_id: str) -> discord.ui.LayoutView:
    """The pinned Comptoir panel — the INSIDE of the Taverne.

    taverne-immersion-v1 (Drasah 20/12) : le comptoir est l'intérieur
    PHYSIQUE — l'art du tenancier, l'intro RP, les règles, et les
    boutons de la salle (boire, mercenaire, renseignement, bourse) plus
    la porte de SORTIE en dernier. Le pin ne vit que pour les porteurs
    du rôle tavern_inside (la bande déclarée de la catégorie taverne).
    """
    from .panel import _guild_locale
    from .strings import strings
    from .tavern_art import taverne_art_item

    locale = await _guild_locale(guild_id)
    strings_map = strings(locale[:2])
    items: list[Any] = []
    art = taverne_art_item("comptoir")
    if art is not None:
        items.append(discord.ui.MediaGallery(art))
    items.extend(
        [
            discord.ui.TextDisplay(f"# {strings_map['comptoir_pin_title']}"),
            discord.ui.TextDisplay(
                f"{strings_map['comptoir_pin_intro']}\n\n"
                f"{strings_map['tavern_enter_intro']}\n\n{strings_map['tavern_pin_rules']}"
            ),
            discord.ui.Separator(),
            discord.ui.ActionRow(
                TavernMenuButton(strings_map["tavern_menu_button"]),
                MercenaryButton(strings_map["mercenary_button"]),
            ),
            discord.ui.ActionRow(
                TavernInfoButton(strings_map["tavern_info_button"]),
                TavernPurseButton(strings_map["tavern_purse_button"]),
            ),
            discord.ui.ActionRow(TavernExitButton(strings_map["tavern_exit_button"])),
        ]
    )
    return surface("panel:mod:kingdom:tavern:comptoir", *items)


async def build_mercenaire_panel(guild_id: str) -> discord.ui.LayoutView:
    """The pinned stand of « Le mercenaire » — the Chief's corner inside the Taverne.

    taverne-immersion-v1 (Drasah 20/12) : l'ancien ⚔️ soudoyeur RENOMMÉ —
    le stand du Chef Mercenaire vit physiquement dans la taverne.
    """
    from .panel import _guild_locale
    from .strings import strings

    locale = await _guild_locale(guild_id)
    strings_map = strings(locale[:2])
    items: list[Any] = [
        discord.ui.TextDisplay(f"# {strings_map['mercenaire_pin_title']}"),
        discord.ui.TextDisplay(str(strings_map["mercenaire_pin_intro"])),
        discord.ui.Separator(),
        discord.ui.ActionRow(MercenaryButton(strings_map["mercenary_button"])),
    ]
    return surface("panel:mod:kingdom:mercenaire:pin", *items)


async def _dime_loop(bot: Any) -> None:
    """dime-journaliere-v1 (Drasah 22/12): the daily +1 écu pass.

    One tick every 10 minutes: the ENGINE's marker makes the pay
    idempotent (a lord is paid once per REAL Paris day whatever the
    tick's hour) — a bot downtime never double-pays and never skips.
    """
    import asyncio

    while True:
        await asyncio.sleep(600.0)
        try:
            stack = wiring()
            tavern = getattr(stack, "tavern", None)
            if tavern is None:
                continue
            paid = await tavern.pay_daily_dime()
            if paid:
                logger.info("kingdom: the daily dime landed — %d lord(s) paid", paid)
        except Exception:  # noqa: BLE001 — a failed tick never kills the loop
            logger.warning("kingdom: the daily dime pass failed", exc_info=True)


def start_dime_refresher(bot: Any) -> None:
    """Start the daily dîme loop — never a raise, a failure logs LOUD
    (the boot never hides a loop that failed to start)."""
    import asyncio
    import logging

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_dime_loop(bot))
    logging.getLogger("kingdom.boot").info("kingdom: the daily dime refresher started")


def tavern_dynamic_items() -> tuple:
    """The module's restart-proof items (registered by the cog)."""
    return (
        TavernButton,
        TavernEnterButton,
        TavernExitButton,
        MercenaryButton,
        TavernMenuButton,
        TavernInfoButton,
        TavernPurseButton,
    )
