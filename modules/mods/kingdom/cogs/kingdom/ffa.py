"""The Expédition's persistent surface (ffa-exploration-v2, Drasah 23/12).

The salon that pops at the drawn hour carries three restart-proof
buttons: ⚓ the anonymous join toggle, 🔑 the game ID (the HOST alone —
the first declared — until the 5-minute grace opens it to everyone),
and 🏁 the result declaration (any participant; the FIRST declaration
is the truth and pours the lots, a DIFFERENT one opens the dispute
— the admin rules, the clawback follows). The crews stay anonymous:
the notes carry counts, never names (only the host learns his role,
in his own ephemeral bubble)."""

from __future__ import annotations

import logging
import re
from typing import Any

import discord

from .common import strings_for, wiring

logger = logging.getLogger("kingdom.ffa")


def _ffa_error_note(exc: Exception, strings: dict[str, str]) -> str | None:
    """Map the engine's refusals to their note (None = generic)."""
    from botforge.mods.kingdom.ffa_exploration import (
        FFAError,
        FFAFullError,
        FFAKingdomFullError,
        FFANotOpenError,
    )
    from botforge.mods.kingdom.attacks import LordLockedError

    if isinstance(exc, FFANotOpenError):
        return str(strings["ffa_not_open"])
    if isinstance(exc, FFAFullError):
        return str(strings["ffa_full"])
    if isinstance(exc, FFAKingdomFullError):
        return str(strings["ffa_kingdom_full"])
    if isinstance(exc, LordLockedError):
        return str(strings["ffa_locked"])
    if isinstance(exc, FFAError):
        return str(strings["tavern_error"]).format(str(exc)[:150])
    return None


def _ffa_buttons_view(strings: dict[str, str]) -> discord.ui.LayoutView:
    """The salon's three persistent buttons (the declared surface)."""
    from .common import surface

    return surface(
        "panel:mod:kingdom:ffa",
        discord.ui.ActionRow(
            FFAJoinButton(strings["ffa_join_button"]),
            FFAIdButton(strings["ffa_id_button"]),
            FFADeclareButton(strings["ffa_declare_button"]),
        ),
    )


# the phases imports this for the salon's base message
_ffa_join_view = _ffa_buttons_view


async def _resolve_participant_names(player_id: str) -> dict[str, str]:
    """The participants' display names keyed by LOWERCASE name (the
    ranking parser) — resolved silently, never shown to anyone."""
    stack = wiring()
    ffa_service = getattr(stack, "ffa", None)
    if stack is None or ffa_service is None:
        return {}
    from botforge.mods.kingdom.game_clock import game_now

    ffa = await ffa_service.current(game_now())
    if ffa is None:
        return {}
    lords = {item.id: item for item in await stack.kingdoms.lords()}
    names: dict[str, str] = {}
    for pid in ffa.participants:
        lord = lords.get(str(pid))
        if lord is not None:
            names[str(getattr(lord, "display_name", pid)).strip().lower()] = str(pid)
    return names


class FFAJoinButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:attack:ffajoin$",
):
    """The restart-proof ⚓ anonymous join toggle."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:attack:ffajoin",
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
    ) -> FFAJoinButton:
        return cls(strings_for(interaction)["ffa_join_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        stack = wiring()
        ffa_service = getattr(stack, "ffa", None) if stack is not None else None
        if ffa_service is None:
            await interaction.response.send_message(
                strings["plan_no_service"], ephemeral=True
            )
            return
        from botforge.mods.kingdom.ffa_exploration import FFA_JOINED

        try:
            state, ffa = await ffa_service.enroll(str(interaction.user.id))
        except Exception as exc:  # noqa: BLE001 — every engine refusal is a note
            note = _ffa_error_note(exc, strings)
            if note is None:
                note = str(strings["tavern_error"]).format(str(exc)[:150])
            await interaction.response.send_message(note, ephemeral=True)
            return
        count = len(ffa.participants)
        maximum = int(ffa_service.max_participants())
        # ffa-v2 tranche B: the note NEVER names the clicker — and the
        # FIRST declared learns he is the HOST (his bubble alone).
        if state == FFA_JOINED:
            if str(ffa.host_lord_id) == str(interaction.user.id):
                note = str(strings["ffa_host_note"]).format(count, maximum)
            else:
                note = str(strings["ffa_join_note"]).format(count, maximum)
        else:
            note = str(strings["ffa_left_note"]).format(count, maximum)
        await interaction.response.send_message(note, ephemeral=True)


class FFAIdModal(discord.ui.Modal):
    """The ID entry (one short field)."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(title=str(strings["ffa_id_title"])[:45], timeout=300)
        self.strings = strings
        self.value_input = discord.ui.TextInput(
            label=str(strings["ffa_id_label"])[:45],
            style=discord.TextStyle.short,
            required=True,
            max_length=100,
        )
        self.add_item(self.value_input)


class FFAIdButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:ffa:id$",
):
    """The 🔑 game ID — the host alone, then everyone after the grace."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:ffa:id",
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
    ) -> FFAIdButton:
        return cls(strings_for(interaction)["ffa_id_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        modal = FFAIdModal(strings)
        await interaction.response.send_modal(modal)
        await modal.wait()
        value = str(getattr(modal.value_input, "value", "") or "").strip()
        if not value:
            return
        stack = wiring()
        ffa_service = getattr(stack, "ffa", None) if stack is not None else None
        if ffa_service is None:
            return
        try:
            await ffa_service.record_game_id(str(interaction.user.id), value)
        except Exception as exc:  # noqa: BLE001
            note = _ffa_error_note(exc, strings)
            if note is None:
                note = str(strings["tavern_error"]).format(str(exc)[:150])
            try:
                await interaction.followup.send(note, ephemeral=True)
            except Exception:  # noqa: BLE001
                pass
            return
        # the ID is PUBLIC in the salon — everyone joins the lobby with it
        line = str(strings["ffa_id_line"]).format(value=value[:100])
        try:
            await interaction.followup.send(line)
        except Exception:  # noqa: BLE001
            logger.warning("kingdom: FFA ID line failed", exc_info=True)


class FFADeclareModal(discord.ui.Modal):
    """The ranking entry (one display name per line, best first)."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(title=str(strings["ffa_declare_title"])[:45], timeout=600)
        self.strings = strings
        self.ranking_input = discord.ui.TextInput(
            label=str(strings["ffa_declare_label"])[:45],
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=400,
        )
        self.add_item(self.ranking_input)


class FFADeclareButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:ffa:declare$",
):
    """The 🏁 result declaration — any participant, the truth by trust."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:ffa:declare",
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
    ) -> FFADeclareButton:
        return cls(strings_for(interaction)["ffa_declare_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        modal = FFADeclareModal(strings)
        await interaction.response.send_modal(modal)
        await modal.wait()
        raw = str(getattr(modal.ranking_input, "value", "") or "").strip()
        if not raw:
            return
        # the parser: one display name per line, resolved against the
        # participants (the names AS SEEN in the game lobby)
        lookup = await _resolve_participant_names(str(interaction.user.id))
        ranking: list[str] = []
        for line in [x.strip() for x in raw.splitlines() if x.strip()]:
            pid = lookup.get(line.lower())
            if pid is None:
                await interaction.followup.send(
                    str(strings["ffa_declare_unmatched"]), ephemeral=True
                )
                return
            if pid not in ranking:
                ranking.append(pid)
        stack = wiring()
        ffa_service = getattr(stack, "ffa", None) if stack is not None else None
        if ffa_service is None:
            return
        try:
            state, ffa = await ffa_service.declare_result(
                str(interaction.user.id), ranking
            )
        except Exception as exc:  # noqa: BLE001
            note = _ffa_error_note(exc, strings)
            if note is None:
                note = str(strings["tavern_error"]).format(str(exc)[:150])
            try:
                await interaction.followup.send(note, ephemeral=True)
            except Exception:  # noqa: BLE001
                pass
            return
        lords = {item.id: item for item in await stack.kingdoms.lords()}
        names = [
            str(getattr(lords.get(pid), "display_name", pid))
            for pid in ffa.result_ranking
        ]
        body = "\n".join(f"**{i + 1}.** {name}" for i, name in enumerate(names))
        if state == "declared":
            card = str(strings["ffa_result_declared"]).format(
                ranking=body, minutes=strings["ffa_result_minutes"]
            )
        elif state == "confirmed":
            card = str(strings["ffa_result_confirmed"]).format(ranking=body)
        else:
            card = str(strings["ffa_result_disputed"]).format(ranking=body)
        try:
            await interaction.followup.send(card)
        except Exception:  # noqa: BLE001
            logger.warning("kingdom: FFA result card failed", exc_info=True)




class FFARuleModal(discord.ui.Modal):
    """La saisie du verdict arbitral (un nom par ligne, meilleur en premier)."""

    def __init__(self, strings: dict[str, str]) -> None:
        super().__init__(title=str(strings["ffa_rule_title"])[:45], timeout=600)
        self.strings = strings
        self.ranking_input = discord.ui.TextInput(
            label=str(strings["ffa_declare_label"])[:45],
            style=discord.TextStyle.paragraph,
            required=True,
            max_length=400,
        )
        self.add_item(self.ranking_input)


class FFARuleButton(
    discord.ui.DynamicItem[discord.ui.Button[Any]],
    template=r"kingdom:ffa:rule$",
):
    """⚖️ Le tranchage du litige — l'admin seul, la vérité arbitrale."""

    def __init__(self, label: str) -> None:
        super().__init__(
            discord.ui.Button(
                label=label[:80],
                custom_id="kingdom:ffa:rule",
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
    ) -> FFARuleButton:
        return cls(strings_for(interaction)["ffa_rule_button"])

    async def callback(self, interaction: discord.Interaction) -> None:
        strings = strings_for(interaction)
        # l'admin seul tranche — la garde du mod
        try:
            from .settings_panel import _panel_guard

            if not await _panel_guard(interaction):
                return
        except Exception:  # noqa: BLE001 — une garde muette n'ouvre jamais
            await interaction.response.send_message(
                strings["tavern_error"].format("reserved aux admins"), ephemeral=True
            )
            return
        modal = FFARuleModal(strings)
        await interaction.response.send_modal(modal)
        await modal.wait()
        raw = str(getattr(modal.ranking_input, "value", "") or "").strip()
        if not raw:
            return
        lookup = await _resolve_participant_names(str(interaction.user.id))
        ranking: list[str] = []
        for line in [x.strip() for x in raw.splitlines() if x.strip()]:
            pid = lookup.get(line.lower())
            if pid is None or pid not in ranking:
                ranking.append(pid if pid is not None else "")
        ranking = [pid for pid in ranking if pid]
        if not ranking:
            await interaction.followup.send(
                str(strings["ffa_declare_unmatched"]), ephemeral=True
            )
            return
        stack = wiring()
        ffa_service = getattr(stack, "ffa", None) if stack is not None else None
        if ffa_service is None:
            return
        try:
            state, ffa = await ffa_service.rule_dispute(ranking)
        except Exception as exc:  # noqa: BLE001
            try:
                await interaction.followup.send(
                    str(strings["tavern_error"]).format(str(exc)[:150]),
                    ephemeral=True,
                )
            except Exception:  # noqa: BLE001
                pass
            return
        lords = {item.id: item for item in await stack.kingdoms.lords()}
        names = [
            str(getattr(lords.get(pid), "display_name", pid)) for pid in ffa.ranking
        ]
        body = "\n".join(f"**{i + 1}.** {name}" for i, name in enumerate(names))
        card = (
            str(strings["ffa_result_ruled"]).format(ranking=body)
            if state == "ruled"
            else str(strings["ffa_result_confirmed"]).format(ranking=body)
        )
        try:
            await interaction.followup.send(card)
        except Exception:  # noqa: BLE001
            logger.warning("kingdom: the ruling card failed", exc_info=True)

def ffa_dynamic_items() -> tuple:
    """The Expédition's persistent buttons."""
    return (FFAJoinButton, FFAIdButton, FFADeclareButton, FFARuleButton)
